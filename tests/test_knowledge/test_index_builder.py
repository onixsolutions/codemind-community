"""Tests for IndexBuilder — index.json generation, save, and load."""

import json
from pathlib import Path

import pytest

from codemind.analyzer.base import AnalyzedClass, AnalyzedMethod, AnalyzerResult
from codemind.analyzer.dependency_analyzer import AnalyzedDependency, DependencyResult
from codemind.core.config import CodemindConfig
from codemind.knowledge.index_builder import (
    ComponentEntry,
    DependencyEntry,
    IndexBuilder,
    ProjectIndex,
    _camel_split,
    _build_keyword_index,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────


def _method(name: str) -> AnalyzedMethod:
    return AnalyzedMethod(name=name, return_type="void", visibility="public")


def _class(
    name: str,
    class_type: str = "service",
    package: str = "com.example.service",
    file_path: str = "src/main/java/UserService.java",
    methods: list[AnalyzedMethod] | None = None,
    annotations: list[str] | None = None,
    superclass: str = "",
    interfaces: list[str] | None = None,
) -> AnalyzedClass:
    return AnalyzedClass(
        name=name,
        file_path=Path(file_path),
        package=package,
        class_type=class_type,
        methods=methods or [],
        annotations=annotations or [],
        superclass=superclass,
        interfaces=interfaces or [],
    )


def _java_result(classes: list[AnalyzedClass], files: int = 3) -> AnalyzerResult:
    return AnalyzerResult(language="java", files_analyzed=files, classes=classes)


def _ts_result(classes: list[AnalyzedClass], files: int = 2) -> AnalyzerResult:
    return AnalyzerResult(language="typescript", files_analyzed=files, classes=classes)


def _dep_result(
    deps: list[AnalyzedDependency],
    source_type: str = "maven",
    framework: str = "spring-boot",
    framework_version: str = "3.2.1",
    language: str = "java",
) -> DependencyResult:
    return DependencyResult(
        source_file=Path("pom.xml"),
        source_type=source_type,
        language=language,
        project_name="app",
        project_version="1.0",
        framework=framework,
        framework_version=framework_version,
        dependencies=deps,
    )


@pytest.fixture
def builder() -> IndexBuilder:
    return IndexBuilder()


@pytest.fixture
def config() -> CodemindConfig:
    return CodemindConfig(project_name="KPI Manager")


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    return tmp_path


# ── TestBuildComponents ───────────────────────────────────────────────────────


class TestBuildComponents:
    def test_component_count(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([
            _class("UserService", "service"),
            _class("UserController", "controller"),
        ])
        index = builder.build([result], [], config, project_root)
        assert len(index.components) == 2

    def test_component_fields(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([
            _class(
                "UserService", "service", "com.example.service",
                methods=[_method("getUser"), _method("getAllUsers")],
                annotations=["@Service"],
                superclass="BaseService",
                interfaces=["IUserService"],
            )
        ])
        index = builder.build([result], [], config, project_root)
        comp = index.components[0]
        assert comp.name == "UserService"
        assert comp.type == "service"
        assert comp.language == "java"
        assert comp.package == "com.example.service"
        assert "getUser" in comp.methods
        assert "@Service" in comp.annotations
        assert comp.superclass == "BaseService"
        assert "IUserService" in comp.interfaces

    def test_relative_file_path(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        file_path = project_root / "src" / "main" / "java" / "UserService.java"
        file_path.parent.mkdir(parents=True)
        cls = AnalyzedClass(
            name="UserService",
            file_path=file_path,
            package="com.example",
            class_type="service",
        )
        result = _java_result([cls])
        index = builder.build([result], [], config, project_root)
        assert "/" in index.components[0].file
        assert "UserService.java" in index.components[0].file

    def test_multiple_languages(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        java = _java_result([_class("UserService", "service")])
        ts = _ts_result([_class("UserComponent", "component", "app/users")])
        index = builder.build([java, ts], [], config, project_root)
        languages = {c.language for c in index.components}
        assert "java" in languages
        assert "typescript" in languages


# ── TestBuildDependencies ─────────────────────────────────────────────────────


class TestBuildDependencies:
    def test_dep_count(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        deps = [
            AnalyzedDependency("spring-web", "3.2", "compile", "framework"),
            AnalyzedDependency("ojdbc8", "19.8", "compile", "database"),
        ]
        index = builder.build([], [_dep_result(deps)], config, project_root)
        assert len(index.dependencies) == 2

    def test_dep_fields(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        deps = [AnalyzedDependency("spring-web", "3.2.1", "compile", "framework")]
        index = builder.build([], [_dep_result(deps)], config, project_root)
        dep = index.dependencies[0]
        assert dep.name == "spring-web"
        assert dep.version == "3.2.1"
        assert dep.category == "framework"
        assert dep.scope == "compile"
        assert dep.source == "maven"

    def test_deduplication_across_build_files(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        """Same dep appearing in two pom.xml files (nested project) → one entry."""
        dep = AnalyzedDependency("spring-web", "3.2", "compile", "framework")
        dr1 = _dep_result([dep], source_type="maven")
        dr2 = _dep_result([dep], source_type="maven")  # same dep, same source
        index = builder.build([], [dr1, dr2], config, project_root)
        names = [d.name for d in index.dependencies]
        assert names.count("spring-web") == 1

    def test_same_dep_different_source_kept(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        """keycloak-angular from npm AND keycloak-spring from maven → both kept."""
        dr_java = _dep_result(
            [AnalyzedDependency("keycloak-spring", "23.0", "compile", "auth")],
            source_type="maven",
        )
        dr_ts = _dep_result(
            [AnalyzedDependency("keycloak-angular", "16.0", "compile", "auth")],
            source_type="npm",
            framework="angular",
            language="typescript",
        )
        index = builder.build([], [dr_java, dr_ts], config, project_root)
        names = [d.name for d in index.dependencies]
        assert "keycloak-spring" in names
        assert "keycloak-angular" in names


# ── TestStats ─────────────────────────────────────────────────────────────────


class TestStats:
    def test_total_classes(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([_class("A"), _class("B"), _class("C")])
        index = builder.build([result], [], config, project_root)
        assert index.stats["total_classes"] == 3

    def test_total_files(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([_class("A")], files=10)
        index = builder.build([result], [], config, project_root)
        assert index.stats["total_files"] == 10

    def test_total_deps(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        deps = [
            AnalyzedDependency("spring-web", "", "compile", "framework"),
            AnalyzedDependency("junit", "", "test", "test"),
        ]
        index = builder.build([], [_dep_result(deps)], config, project_root)
        assert index.stats["total_deps"] == 2

    def test_prod_deps(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        deps = [
            AnalyzedDependency("spring-web", "", "compile", "framework"),
            AnalyzedDependency("junit", "", "test", "test"),
        ]
        index = builder.build([], [_dep_result(deps)], config, project_root)
        assert index.stats["prod_deps"] == 1

    def test_languages_detected(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        java = _java_result([_class("UserService")])
        ts = _ts_result([_class("AppComponent", "component")])
        index = builder.build([java, ts], [], config, project_root)
        assert "java" in index.languages
        assert "typescript" in index.languages

    def test_frameworks_detected(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        dr1 = _dep_result([], framework="spring-boot", language="java")
        dr2 = _dep_result([], framework="angular", language="typescript", source_type="npm")
        index = builder.build([], [dr1, dr2], config, project_root)
        assert "spring-boot" in index.frameworks
        assert "angular" in index.frameworks


# ── TestKeywordIndex ──────────────────────────────────────────────────────────


class TestKeywordIndex:
    def test_user_keyword_maps_to_user_service(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([_class("UserService", "service")])
        index = builder.build([result], [], config, project_root)
        assert "user" in index.keywords
        assert "UserService" in index.keywords["user"]

    def test_service_keyword_from_package(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([_class("UserService", "service", "com.example.service")])
        index = builder.build([result], [], config, project_root)
        # "service" is a stop word in our list — verify it doesn't cause crashes
        assert isinstance(index.keywords, dict)

    def test_camel_case_split(self) -> None:
        assert _camel_split("UserService") == ["User", "Service"]
        assert _camel_split("UserController") == ["User", "Controller"]
        assert _camel_split("HTTPSHandler") == ["HTTPS", "Handler"]

    def test_short_words_excluded(self) -> None:
        comps = [ComponentEntry(
            name="Ab", type="class", language="java",
            package="com.example", file="Ab.java",
        )]
        idx = _build_keyword_index(comps)
        assert "ab" not in idx

    def test_stop_words_excluded(self) -> None:
        comps = [ComponentEntry(
            name="TestUtil", type="class", language="java",
            package="com.example", file="TestUtil.java",
        )]
        idx = _build_keyword_index(comps)
        # "test" and "util" are stop words
        assert "test" not in idx
        assert "util" not in idx


# ── TestSaveAndLoad ───────────────────────────────────────────────────────────


class TestSaveAndLoad:
    def test_round_trip(
        self, builder: IndexBuilder, config: CodemindConfig, tmp_path: Path
    ) -> None:
        result = _java_result([
            _class(
                "UserService", "service",
                methods=[_method("getUser")],
                annotations=["@Service"],
            )
        ])
        deps_dep = AnalyzedDependency("spring-web", "3.2", "compile", "framework")
        dr = _dep_result([deps_dep])
        index = builder.build([result], [dr], config, tmp_path)

        index_path = tmp_path / "index.json"
        builder.save(index, index_path)

        loaded = IndexBuilder.load(index_path)
        assert loaded is not None
        assert loaded.project_name == "KPI Manager"
        assert len(loaded.components) == 1
        assert loaded.components[0].name == "UserService"
        assert len(loaded.dependencies) == 1
        assert loaded.dependencies[0].name == "spring-web"

    def test_saved_file_is_valid_json(
        self, builder: IndexBuilder, config: CodemindConfig, tmp_path: Path
    ) -> None:
        index = builder.build([], [], config, tmp_path)
        path = tmp_path / "index.json"
        builder.save(index, path)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert "project_name" in data
        assert "components" in data
        assert "keywords" in data

    def test_load_missing_file_returns_none(self, tmp_path: Path) -> None:
        result = IndexBuilder.load(tmp_path / "nonexistent.json")
        assert result is None

    def test_load_corrupt_file_returns_none(self, tmp_path: Path) -> None:
        bad = tmp_path / "index.json"
        bad.write_text("not valid json{{{{", encoding="utf-8")
        result = IndexBuilder.load(bad)
        assert result is None

    def test_atomic_write_no_partial_file(
        self, builder: IndexBuilder, config: CodemindConfig, tmp_path: Path
    ) -> None:
        """After save, the .tmp file should not remain."""
        index = builder.build([], [], config, tmp_path)
        path = tmp_path / "index.json"
        builder.save(index, path)
        tmp = path.with_suffix(".json.tmp")
        assert not tmp.exists()

    def test_keywords_preserved_in_round_trip(
        self, builder: IndexBuilder, config: CodemindConfig, tmp_path: Path
    ) -> None:
        result = _java_result([_class("KpiService", "service", "com.example.kpi")])
        index = builder.build([result], [], config, tmp_path)
        path = tmp_path / "index.json"
        builder.save(index, path)
        loaded = IndexBuilder.load(path)
        assert loaded is not None
        assert "kpi" in loaded.keywords

    def test_project_metadata_preserved(
        self, builder: IndexBuilder, config: CodemindConfig, tmp_path: Path
    ) -> None:
        index = builder.build([], [], config, tmp_path)
        path = tmp_path / "index.json"
        builder.save(index, path)
        loaded = IndexBuilder.load(path)
        assert loaded is not None
        assert loaded.project_name == "KPI Manager"
        assert loaded.generated_at != ""


# ── TestEdgeCases ─────────────────────────────────────────────────────────────


class TestEdgeCases:
    def test_empty_results(
        self, builder: IndexBuilder, config: CodemindConfig, project_root: Path
    ) -> None:
        index = builder.build([], [], config, project_root)
        assert index.components == []
        assert index.dependencies == []
        assert index.keywords == {}
        assert index.stats["total_classes"] == 0

    def test_file_path_outside_project_root_graceful(
        self, builder: IndexBuilder, config: CodemindConfig, tmp_path: Path
    ) -> None:
        """File path that can't be made relative → falls back to filename only."""
        cls = AnalyzedClass(
            name="Orphan",
            file_path=Path("/some/other/location/Orphan.java"),
            package="com.other",
            class_type="class",
        )
        result = _java_result([cls])
        index = builder.build([result], [], config, tmp_path)
        assert index.components[0].file == "Orphan.java"
