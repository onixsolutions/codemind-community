"""Tests for ArchitectureGenerator — ARCHITECTURE.md generation."""

from pathlib import Path

import pytest

from codemind.analyzer.base import AnalyzedClass, AnalyzedMethod, AnalyzerResult
from codemind.analyzer.dependency_analyzer import AnalyzedDependency, DependencyResult
from codemind.core.config import CodemindConfig, TechStackConfig
from codemind.knowledge.architecture import ArchitectureGenerator


# ── Fixtures ──────────────────────────────────────────────────────────────────


def _method(name: str, return_type: str = "void") -> AnalyzedMethod:
    return AnalyzedMethod(name=name, return_type=return_type, visibility="public")


def _class(
    name: str,
    class_type: str = "class",
    package: str = "com.example",
    annotations: list[str] | None = None,
    methods: list[AnalyzedMethod] | None = None,
    file_path: Path | None = None,
) -> AnalyzedClass:
    return AnalyzedClass(
        name=name,
        file_path=file_path or Path(f"src/{name}.java"),
        package=package,
        class_type=class_type,
        annotations=annotations or [],
        methods=methods or [],
    )


def _java_result(classes: list[AnalyzedClass], files: int = 3) -> AnalyzerResult:
    return AnalyzerResult(language="java", files_analyzed=files, classes=classes)


def _ts_result(classes: list[AnalyzedClass], files: int = 2) -> AnalyzerResult:
    return AnalyzerResult(language="typescript", files_analyzed=files, classes=classes)


def _dep_result(
    framework: str = "spring-boot",
    framework_version: str = "3.2.1",
    language: str = "java",
    source_type: str = "maven",
    deps: list[AnalyzedDependency] | None = None,
) -> DependencyResult:
    return DependencyResult(
        source_file=Path("pom.xml"),
        source_type=source_type,
        language=language,
        project_name="kpi-manager",
        project_version="1.0.0",
        framework=framework,
        framework_version=framework_version,
        dependencies=deps or [],
    )


@pytest.fixture
def generator() -> ArchitectureGenerator:
    return ArchitectureGenerator()


@pytest.fixture
def config() -> CodemindConfig:
    return CodemindConfig(
        project_name="KPI Manager",
        project_description="University KPI performance system.",
    )


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    return tmp_path


# ── TestHeader ────────────────────────────────────────────────────────────────


class TestHeader:
    def test_contains_project_name(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        content = generator.generate([], [], config, project_root)
        assert "KPI Manager" in content

    def test_contains_architecture_title(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        content = generator.generate([], [], config, project_root)
        assert "Architecture" in content

    def test_contains_generated_by(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        content = generator.generate([], [], config, project_root)
        assert "CodeMind" in content

    def test_contains_date(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        from datetime import date
        today = date.today().isoformat()
        content = generator.generate([], [], config, project_root)
        assert today in content


# ── TestOverview ──────────────────────────────────────────────────────────────


class TestOverview:
    def test_description_included(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        content = generator.generate([], [], config, project_root)
        assert "University KPI performance system." in content

    def test_no_description_fallback(
        self, generator: ArchitectureGenerator, project_root: Path
    ) -> None:
        cfg = CodemindConfig(project_name="Test")
        content = generator.generate([], [], cfg, project_root)
        assert "Overview" in content
        # Should have fallback text
        assert "codemind scan" in content.lower() or "config.yml" in content.lower()


# ── TestTechStack ─────────────────────────────────────────────────────────────


class TestTechStack:
    def test_spring_boot_from_dep_result(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        deps = [_dep_result("spring-boot", "3.2.1", "java", "maven")]
        content = generator.generate([], deps, config, project_root)
        assert "Spring-Boot" in content or "Spring Boot" in content or "spring-boot" in content.lower()
        assert "3.2.1" in content

    def test_angular_from_dep_result(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        deps = [_dep_result("angular", "17.0.0", "typescript", "npm")]
        content = generator.generate([], deps, config, project_root)
        assert "Angular" in content
        assert "17.0.0" in content

    def test_oracle_from_database_dep(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        ojdbc = AnalyzedDependency(
            name="ojdbc8", version="19.8.0.0", scope="compile", category="database",
            group_id="com.oracle.database.jdbc", artifact_id="ojdbc8",
        )
        deps = [_dep_result(deps=[ojdbc])]
        content = generator.generate([], deps, config, project_root)
        assert "Oracle" in content

    def test_keycloak_from_auth_dep(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        keycloak = AnalyzedDependency(
            name="keycloak-spring-boot-starter", version="23.0.3",
            scope="compile", category="auth",
        )
        deps = [_dep_result(deps=[keycloak])]
        content = generator.generate([], deps, config, project_root)
        assert "Keycloak" in content
        assert "23.0.3" in content

    def test_tech_stack_table_has_headers(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        deps = [_dep_result("spring-boot", "3.2.1")]
        content = generator.generate([], deps, config, project_root)
        assert "Layer" in content
        assert "Technology" in content
        assert "Version" in content

    def test_config_fallback_database(
        self, generator: ArchitectureGenerator, project_root: Path
    ) -> None:
        """If no database dep found, fall back to config.tech_stack.database_type."""
        cfg = CodemindConfig(project_name="Test")
        cfg.tech_stack = TechStackConfig(database_type="oracle")
        content = generator.generate([], [], cfg, project_root)
        assert "Oracle" in content

    def test_config_fallback_auth(
        self, generator: ArchitectureGenerator, project_root: Path
    ) -> None:
        cfg = CodemindConfig(project_name="Test")
        cfg.tech_stack = TechStackConfig(auth_provider="keycloak")
        content = generator.generate([], [], cfg, project_root)
        assert "Keycloak" in content

    def test_no_duplicate_frameworks(
        self, generator: ArchitectureGenerator, project_root: Path
    ) -> None:
        """Same framework from dep_result and config.tech_stack → only one row."""
        cfg = CodemindConfig(project_name="Test")
        cfg.tech_stack = TechStackConfig(backend_framework="spring-boot", backend_version="3.2.1")
        deps = [_dep_result("spring-boot", "3.2.1")]
        content = generator.generate([], deps, cfg, project_root)
        assert content.count("Spring-Boot") <= 1 or content.count("spring-boot") <= 1


# ── TestModuleMap ─────────────────────────────────────────────────────────────


class TestModuleMap:
    def test_module_map_section_exists(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([_class("UserService", "service")])
        content = generator.generate([result], [], config, project_root)
        assert "Module Map" in content

    def test_java_section_label(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([_class("UserService", "service")])
        content = generator.generate([result], [], config, project_root)
        assert "Java" in content

    def test_typescript_section_label(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _ts_result([_class("UserComponent", "component", "app/users")])
        content = generator.generate([result], [], config, project_root)
        assert "TypeScript" in content

    def test_class_names_in_output(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([
            _class("UserService", "service"),
            _class("UserController", "controller"),
        ])
        content = generator.generate([result], [], config, project_root)
        assert "UserService" in content
        assert "UserController" in content

    def test_class_type_headings(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([
            _class("UserService", "service"),
            _class("UserController", "controller"),
            _class("UserRepository", "repository"),
        ])
        content = generator.generate([result], [], config, project_root)
        assert "Services" in content
        assert "Controllers" in content
        assert "Repositories" in content

    def test_method_names_in_table(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        svc = _class(
            "UserService", "service",
            methods=[_method("getUser"), _method("getAllUsers")],
        )
        result = _java_result([svc])
        content = generator.generate([result], [], config, project_root)
        assert "getUser" in content
        assert "getAllUsers" in content

    def test_more_than_five_methods_truncated(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        methods = [_method(f"method{i}") for i in range(8)]
        svc = _class("BigService", "service", methods=methods)
        result = _java_result([svc])
        content = generator.generate([result], [], config, project_root)
        assert "more" in content

    def test_file_count_in_section(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([_class("Foo", "service")], files=7)
        content = generator.generate([result], [], config, project_root)
        assert "7" in content

    def test_empty_results_skipped(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        result = AnalyzerResult(language="java", files_analyzed=0, classes=[])
        content = generator.generate([result], [], config, project_root)
        # Module Map section should be present but Java subsection omitted
        assert "Java" not in content or "0 classes" not in content


# ── TestDependencies ──────────────────────────────────────────────────────────


class TestDependencies:
    def _make_dep_result(
        self, deps: list[AnalyzedDependency], source_type: str = "maven"
    ) -> DependencyResult:
        return DependencyResult(
            source_file=Path("pom.xml"),
            source_type=source_type,
            language="java",
            project_name="app",
            project_version="1.0",
            framework="",
            framework_version="",
            dependencies=deps,
        )

    def test_dependencies_section_exists(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        dr = self._make_dep_result([
            AnalyzedDependency("spring-web", "3.2", "compile", "framework"),
        ])
        content = generator.generate([], [dr], config, project_root)
        assert "Dependencies" in content

    def test_framework_category_heading(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        dr = self._make_dep_result([
            AnalyzedDependency("spring-boot-starter-web", "", "compile", "framework"),
        ])
        content = generator.generate([], [dr], config, project_root)
        assert "Frameworks" in content

    def test_database_category_heading(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        dr = self._make_dep_result([
            AnalyzedDependency("ojdbc8", "19.8", "compile", "database"),
        ])
        content = generator.generate([], [dr], config, project_root)
        assert "Database" in content

    def test_auth_category_heading(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        dr = self._make_dep_result([
            AnalyzedDependency("keycloak-spring-boot-starter", "23.0.3", "compile", "auth"),
        ])
        content = generator.generate([], [dr], config, project_root)
        assert "Authentication" in content

    def test_dep_version_in_table(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        dr = self._make_dep_result([
            AnalyzedDependency("ojdbc8", "19.8.0.0", "compile", "database"),
        ])
        content = generator.generate([], [dr], config, project_root)
        assert "19.8.0.0" in content

    def test_no_dep_results_no_section(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        content = generator.generate([], [], config, project_root)
        # Statistics section should be there, but Dependencies should be absent
        assert "## Dependencies" not in content


# ── TestStatistics ────────────────────────────────────────────────────────────


class TestStatistics:
    def test_statistics_section_exists(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([_class("Foo", "service")], files=5)
        content = generator.generate([result], [], config, project_root)
        assert "Statistics" in content

    def test_files_analyzed_count(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        result = _java_result([_class("Foo", "service")], files=12)
        content = generator.generate([result], [], config, project_root)
        assert "12" in content

    def test_class_count(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        classes = [_class(f"Cls{i}", "service") for i in range(7)]
        result = _java_result(classes, files=7)
        content = generator.generate([result], [], config, project_root)
        assert "7" in content

    def test_dep_count_included(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        dr = DependencyResult(
            source_file=Path("pom.xml"), source_type="maven", language="java",
            project_name="app", project_version="1.0",
            framework="spring-boot", framework_version="3.2.1",
            dependencies=[
                AnalyzedDependency("spring-web", "", "compile", "framework"),
                AnalyzedDependency("junit", "", "test", "test"),
            ],
        )
        content = generator.generate([], [dr], config, project_root)
        # Total deps = 2
        assert "2" in content


# ── TestEdgeCases ─────────────────────────────────────────────────────────────


class TestEdgeCases:
    def test_empty_everything(
        self, generator: ArchitectureGenerator, project_root: Path
    ) -> None:
        cfg = CodemindConfig(project_name="Empty")
        content = generator.generate([], [], cfg, project_root)
        assert "Empty" in content
        assert content.endswith("\n")

    def test_returns_string(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        content = generator.generate([], [], config, project_root)
        assert isinstance(content, str)
        assert len(content) > 0

    def test_multiple_languages(
        self, generator: ArchitectureGenerator, config: CodemindConfig, project_root: Path
    ) -> None:
        java = _java_result([_class("UserService", "service")])
        ts = _ts_result([_class("UserComponent", "component", "app/users")])
        content = generator.generate([java, ts], [], config, project_root)
        assert "Java" in content
        assert "TypeScript" in content
