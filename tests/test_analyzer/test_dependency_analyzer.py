"""Tests for DependencyAnalyzer — pom.xml, package.json, requirements.txt, pyproject.toml."""

from pathlib import Path

import pytest

from codemind.analyzer.dependency_analyzer import (
    AnalyzedDependency,
    DependencyAnalyzer,
    DependencyResult,
    _categorize_maven,
    _categorize_npm,
    _categorize_pip,
    _parse_req_line,
    _resolve_property,
    _strip_version_prefix,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def analyzer() -> DependencyAnalyzer:
    return DependencyAnalyzer()


@pytest.fixture
def maven_project(tmp_path: Path) -> Path:
    """A Spring Boot pom.xml mirroring the KPI project structure."""
    (tmp_path / "pom.xml").write_text(
        """\
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>

  <parent>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-parent</artifactId>
    <version>3.2.1</version>
  </parent>

  <groupId>com.example</groupId>
  <artifactId>kpi-manager</artifactId>
  <version>1.0.0</version>

  <properties>
    <keycloak.version>23.0.3</keycloak.version>
    <oracle.driver.version>19.8.0.0</oracle.driver.version>
  </properties>

  <dependencies>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-web</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-data-jpa</artifactId>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-security</artifactId>
    </dependency>
    <dependency>
      <groupId>com.oracle.database.jdbc</groupId>
      <artifactId>ojdbc8</artifactId>
      <version>${oracle.driver.version}</version>
    </dependency>
    <dependency>
      <groupId>org.keycloak</groupId>
      <artifactId>keycloak-spring-boot-starter</artifactId>
      <version>${keycloak.version}</version>
    </dependency>
    <dependency>
      <groupId>org.projectlombok</groupId>
      <artifactId>lombok</artifactId>
      <optional>true</optional>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-test</artifactId>
      <scope>test</scope>
    </dependency>
  </dependencies>
</project>
""",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def angular_project(tmp_path: Path) -> Path:
    """An Angular package.json with typical Angular deps."""
    (tmp_path / "package.json").write_text(
        """\
{
  "name": "ut-kpi-app-flex",
  "version": "0.0.1",
  "dependencies": {
    "@angular/core": "^17.0.0",
    "@angular/common": "^17.0.0",
    "@angular/router": "^17.0.0",
    "rxjs": "~7.8.0",
    "zone.js": "~0.14.0",
    "keycloak-angular": "^16.0.1",
    "keycloak-js": "^23.0.3",
    "primeng": "^17.0.0",
    "bootstrap": "^5.3.2",
    "axios": "^1.6.5"
  },
  "devDependencies": {
    "@angular/cli": "~17.0.0",
    "@angular/compiler-cli": "~17.0.0",
    "typescript": "~5.2.0",
    "karma": "~6.4.0",
    "jasmine-core": "~5.1.0",
    "@types/jasmine": "~5.1.0"
  }
}
""",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def requirements_project(tmp_path: Path) -> Path:
    """A FastAPI requirements.txt project."""
    (tmp_path / "requirements.txt").write_text(
        """\
# Production deps
fastapi>=0.110.0
uvicorn[standard]>=0.29.0
sqlalchemy>=2.0.0
psycopg2-binary>=2.9.9
pydantic>=2.6.0
python-jose[cryptography]>=3.3.0

# Dev / test
pytest>=8.0.0
pytest-cov>=5.0.0
httpx>=0.27.0
""",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def pyproject_poetry(tmp_path: Path) -> Path:
    """A Poetry pyproject.toml (mirrors the CodeMind project itself)."""
    (tmp_path / "pyproject.toml").write_text(
        """\
[tool.poetry]
name = "codemind"
version = "0.1.0"

[tool.poetry.dependencies]
python = "^3.11"
typer = "^0.12"
rich = "^13.7"
pyyaml = "^6.0"
tree-sitter = "^0.25"

[tool.poetry.group.dev.dependencies]
pytest = "^8.0"
pytest-cov = "^5.0"
ruff = "^0.5"
mypy = "^1.10"
""",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def pyproject_pep621(tmp_path: Path) -> Path:
    """A PEP 621 pyproject.toml (non-Poetry)."""
    (tmp_path / "pyproject.toml").write_text(
        """\
[project]
name = "my-app"
version = "2.0.0"
dependencies = [
    "django>=4.2",
    "psycopg2-binary>=2.9",
    "redis>=5.0",
    "pytest>=8.0",
]
""",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def nested_project(tmp_path: Path) -> Path:
    """A KPI-style nested project with both Maven and Angular build files."""
    backend = tmp_path / "kpi-manager (backend)"
    backend.mkdir()
    (backend / "pom.xml").write_text(
        """\
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <groupId>com.example</groupId>
  <artifactId>backend</artifactId>
  <version>1.0.0</version>
  <parent>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-parent</artifactId>
    <version>3.2.1</version>
  </parent>
  <dependencies>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-web</artifactId>
    </dependency>
  </dependencies>
</project>
""",
        encoding="utf-8",
    )

    frontend = tmp_path / "ut-kpi-app-flex (front-end)"
    frontend.mkdir()
    (frontend / "package.json").write_text(
        '{"name":"ut-kpi-app-flex","version":"0.0.1",'
        '"dependencies":{"@angular/core":"^17.0.0","rxjs":"~7.8.0"}}',
        encoding="utf-8",
    )

    # Files inside excluded directories — must be ignored
    node_modules = frontend / "node_modules" / "some-lib"
    node_modules.mkdir(parents=True)
    (node_modules / "package.json").write_text(
        '{"name":"some-lib","version":"1.0.0"}', encoding="utf-8"
    )

    target = backend / "target"
    target.mkdir()
    (target / "pom.xml").write_text("<project/>", encoding="utf-8")

    return tmp_path


# ── TestDependencyResult properties ───────────────────────────────────────────


class TestDependencyResultProperties:
    def _make_result(self, deps: list[AnalyzedDependency]) -> DependencyResult:
        return DependencyResult(
            source_file=Path("pom.xml"),
            source_type="maven",
            language="java",
            project_name="test",
            project_version="1.0",
            framework="",
            framework_version="",
            dependencies=deps,
        )

    def test_production_deps_excludes_test_and_dev(self) -> None:
        deps = [
            AnalyzedDependency("a", "1.0", "compile", "framework"),
            AnalyzedDependency("b", "1.0", "test", "test"),
            AnalyzedDependency("c", "1.0", "dev", "test"),
            AnalyzedDependency("d", "1.0", "runtime", "other"),
        ]
        result = self._make_result(deps)
        names = [d.name for d in result.production_deps]
        assert "a" in names
        assert "d" in names
        assert "b" not in names
        assert "c" not in names

    def test_test_deps_includes_test_and_dev(self) -> None:
        deps = [
            AnalyzedDependency("prod", "1.0", "compile", "framework"),
            AnalyzedDependency("test-lib", "1.0", "test", "test"),
            AnalyzedDependency("dev-tool", "1.0", "dev", "test"),
        ]
        result = self._make_result(deps)
        names = [d.name for d in result.test_deps]
        assert "test-lib" in names
        assert "dev-tool" in names
        assert "prod" not in names

    def test_by_category_groups_correctly(self) -> None:
        deps = [
            AnalyzedDependency("spring-web", "3.2", "compile", "framework"),
            AnalyzedDependency("ojdbc8", "19.8", "compile", "database"),
            AnalyzedDependency("keycloak", "23.0", "compile", "auth"),
            AnalyzedDependency("spring-boot-test", "3.2", "test", "test"),
        ]
        result = self._make_result(deps)
        groups = result.by_category
        assert "framework" in groups
        assert "database" in groups
        assert "auth" in groups
        assert "test" in groups
        assert len(groups["framework"]) == 1
        assert len(groups["database"]) == 1


# ── TestPomXml ────────────────────────────────────────────────────────────────


class TestPomXml:
    def test_source_type_and_language(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        results = analyzer.analyze(maven_project)
        assert len(results) == 1
        r = results[0]
        assert r.source_type == "maven"
        assert r.language == "java"

    def test_project_coordinates(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        assert r.project_name == "kpi-manager"
        assert r.project_version == "1.0.0"

    def test_spring_boot_framework_from_parent(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        assert r.framework == "spring-boot"
        assert r.framework_version == "3.2.1"

    def test_property_substitution(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["ojdbc8"].version == "19.8.0.0"
        assert dep_map["keycloak-spring-boot-starter"].version == "23.0.3"

    def test_test_scope_categorization(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["spring-boot-starter-test"].scope == "test"
        assert dep_map["spring-boot-starter-test"].category == "test"

    def test_optional_scope(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["lombok"].scope == "optional"

    def test_oracle_is_database(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["ojdbc8"].category == "database"

    def test_keycloak_is_auth(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["keycloak-spring-boot-starter"].category == "auth"

    def test_spring_web_is_framework(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["spring-boot-starter-web"].category == "framework"

    def test_security_is_auth(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["spring-boot-starter-security"].category == "auth"

    def test_lombok_is_utility(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["lombok"].category == "utility"

    def test_group_and_artifact_ids_populated(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        ojdbc = dep_map["ojdbc8"]
        assert ojdbc.group_id == "com.oracle.database.jdbc"
        assert ojdbc.artifact_id == "ojdbc8"

    def test_dependency_count(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        r = analyzer.analyze(maven_project)[0]
        # spring-web, spring-data-jpa, spring-security, ojdbc8, keycloak, lombok, spring-test
        assert len(r.dependencies) == 7

    def test_no_namespace_in_name(
        self, analyzer: DependencyAnalyzer, maven_project: Path
    ) -> None:
        """Namespace stripping must not leak into dependency names."""
        r = analyzer.analyze(maven_project)[0]
        for dep in r.dependencies:
            assert "{" not in dep.name
            assert "}" not in dep.name


# ── TestPackageJson ───────────────────────────────────────────────────────────


class TestPackageJson:
    def test_source_type_and_language(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        results = analyzer.analyze(angular_project)
        assert len(results) == 1
        r = results[0]
        assert r.source_type == "npm"
        assert r.language == "typescript"

    def test_project_name_and_version(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        assert r.project_name == "ut-kpi-app-flex"
        assert r.project_version == "0.0.1"

    def test_angular_framework_detected(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        assert r.framework == "angular"
        assert r.framework_version == "17.0.0"

    def test_prod_deps_have_compile_scope(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["@angular/core"].scope == "compile"
        assert dep_map["rxjs"].scope == "compile"

    def test_dev_deps_have_dev_scope(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["typescript"].scope == "dev"
        assert dep_map["karma"].scope == "dev"
        assert dep_map["@angular/cli"].scope == "dev"

    def test_angular_packages_are_framework(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["@angular/core"].category == "framework"
        assert dep_map["@angular/common"].category == "framework"
        assert dep_map["rxjs"].category == "framework"

    def test_keycloak_angular_is_auth(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["keycloak-angular"].category == "auth"
        assert dep_map["keycloak-js"].category == "auth"

    def test_primeng_is_ui(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["primeng"].category == "ui"

    def test_bootstrap_is_ui(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["bootstrap"].category == "ui"

    def test_axios_is_http(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["axios"].category == "http"

    def test_jasmine_is_test(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["jasmine-core"].category == "test"
        assert dep_map["@types/jasmine"].category == "test"

    def test_typescript_is_utility(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["typescript"].category == "utility"

    def test_version_prefix_stripped(
        self, analyzer: DependencyAnalyzer, angular_project: Path
    ) -> None:
        r = analyzer.analyze(angular_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        # "^17.0.0" → "17.0.0"
        assert dep_map["@angular/core"].version == "17.0.0"
        # "~7.8.0" → "7.8.0"
        assert dep_map["rxjs"].version == "7.8.0"


# ── TestRequirementsTxt ───────────────────────────────────────────────────────


class TestRequirementsTxt:
    def test_source_type_and_language(
        self, analyzer: DependencyAnalyzer, requirements_project: Path
    ) -> None:
        results = analyzer.analyze(requirements_project)
        assert len(results) == 1
        r = results[0]
        assert r.source_type == "pip"
        assert r.language == "python"

    def test_fastapi_framework_detected(
        self, analyzer: DependencyAnalyzer, requirements_project: Path
    ) -> None:
        r = analyzer.analyze(requirements_project)[0]
        assert r.framework == "fastapi"
        assert "0.110.0" in r.framework_version

    def test_dep_names_extracted(
        self, analyzer: DependencyAnalyzer, requirements_project: Path
    ) -> None:
        r = analyzer.analyze(requirements_project)[0]
        names = [d.name for d in r.dependencies]
        assert "fastapi" in names
        assert "uvicorn" in names
        assert "sqlalchemy" in names
        assert "psycopg2-binary" in names
        assert "pydantic" in names
        assert "python-jose" in names
        assert "pytest" in names
        assert "pytest-cov" in names
        assert "httpx" in names

    def test_comments_and_blank_lines_skipped(
        self, analyzer: DependencyAnalyzer, requirements_project: Path
    ) -> None:
        r = analyzer.analyze(requirements_project)[0]
        names = [d.name for d in r.dependencies]
        # Comment line "# Production deps" must not produce a dep
        assert "" not in names

    def test_categories(
        self, analyzer: DependencyAnalyzer, requirements_project: Path
    ) -> None:
        r = analyzer.analyze(requirements_project)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["fastapi"].category == "framework"
        assert dep_map["sqlalchemy"].category == "database"
        assert dep_map["psycopg2-binary"].category == "database"
        assert dep_map["python-jose"].category == "auth"
        assert dep_map["pydantic"].category == "utility"
        assert dep_map["pytest"].category == "test"
        assert dep_map["pytest-cov"].category == "test"

    def test_extras_stripped_from_name(
        self, analyzer: DependencyAnalyzer, requirements_project: Path
    ) -> None:
        r = analyzer.analyze(requirements_project)[0]
        names = [d.name for d in r.dependencies]
        # "uvicorn[standard]" → name should be "uvicorn"
        assert "uvicorn" in names
        # "python-jose[cryptography]" → name should be "python-jose"
        assert "python-jose" in names

    def test_all_scopes_are_compile(
        self, analyzer: DependencyAnalyzer, requirements_project: Path
    ) -> None:
        r = analyzer.analyze(requirements_project)[0]
        for dep in r.dependencies:
            assert dep.scope == "compile"


# ── TestPyprojectPoetry ───────────────────────────────────────────────────────


class TestPyprojectPoetry:
    def test_source_type_is_poetry(
        self, analyzer: DependencyAnalyzer, pyproject_poetry: Path
    ) -> None:
        r = analyzer.analyze(pyproject_poetry)[0]
        assert r.source_type == "poetry"

    def test_project_coordinates(
        self, analyzer: DependencyAnalyzer, pyproject_poetry: Path
    ) -> None:
        r = analyzer.analyze(pyproject_poetry)[0]
        assert r.project_name == "codemind"
        assert r.project_version == "0.1.0"

    def test_python_dep_skipped(
        self, analyzer: DependencyAnalyzer, pyproject_poetry: Path
    ) -> None:
        r = analyzer.analyze(pyproject_poetry)[0]
        names = [d.name for d in r.dependencies]
        assert "python" not in names

    def test_prod_deps_have_compile_scope(
        self, analyzer: DependencyAnalyzer, pyproject_poetry: Path
    ) -> None:
        r = analyzer.analyze(pyproject_poetry)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["typer"].scope == "compile"
        assert dep_map["rich"].scope == "compile"

    def test_dev_group_deps_have_dev_scope(
        self, analyzer: DependencyAnalyzer, pyproject_poetry: Path
    ) -> None:
        r = analyzer.analyze(pyproject_poetry)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["pytest"].scope == "dev"
        assert dep_map["ruff"].scope == "dev"
        assert dep_map["mypy"].scope == "dev"

    def test_pytest_is_test_category(
        self, analyzer: DependencyAnalyzer, pyproject_poetry: Path
    ) -> None:
        r = analyzer.analyze(pyproject_poetry)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["pytest"].category == "test"

    def test_typer_and_rich_are_utility(
        self, analyzer: DependencyAnalyzer, pyproject_poetry: Path
    ) -> None:
        r = analyzer.analyze(pyproject_poetry)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["typer"].category == "utility"
        assert dep_map["rich"].category == "utility"


# ── TestPyprojectPep621 ───────────────────────────────────────────────────────


class TestPyprojectPep621:
    def test_source_type_is_pip(
        self, analyzer: DependencyAnalyzer, pyproject_pep621: Path
    ) -> None:
        r = analyzer.analyze(pyproject_pep621)[0]
        assert r.source_type == "pip"

    def test_project_coordinates(
        self, analyzer: DependencyAnalyzer, pyproject_pep621: Path
    ) -> None:
        r = analyzer.analyze(pyproject_pep621)[0]
        assert r.project_name == "my-app"
        assert r.project_version == "2.0.0"

    def test_django_framework_detected(
        self, analyzer: DependencyAnalyzer, pyproject_pep621: Path
    ) -> None:
        r = analyzer.analyze(pyproject_pep621)[0]
        assert r.framework == "django"

    def test_dep_names_extracted(
        self, analyzer: DependencyAnalyzer, pyproject_pep621: Path
    ) -> None:
        r = analyzer.analyze(pyproject_pep621)[0]
        names = [d.name for d in r.dependencies]
        assert "django" in names
        assert "psycopg2-binary" in names
        assert "redis" in names
        assert "pytest" in names

    def test_categories(
        self, analyzer: DependencyAnalyzer, pyproject_pep621: Path
    ) -> None:
        r = analyzer.analyze(pyproject_pep621)[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["django"].category == "framework"
        assert dep_map["psycopg2-binary"].category == "database"
        assert dep_map["pytest"].category == "test"


# ── TestNestedProjectAnalysis ─────────────────────────────────────────────────


class TestNestedProjectAnalysis:
    def test_finds_both_build_files(
        self, analyzer: DependencyAnalyzer, nested_project: Path
    ) -> None:
        results = analyzer.analyze(nested_project)
        source_types = {r.source_type for r in results}
        assert "maven" in source_types
        assert "npm" in source_types

    def test_excludes_node_modules(
        self, analyzer: DependencyAnalyzer, nested_project: Path
    ) -> None:
        results = analyzer.analyze(nested_project)
        source_files = [r.source_file for r in results]
        for sf in source_files:
            assert "node_modules" not in sf.parts

    def test_excludes_target_directory(
        self, analyzer: DependencyAnalyzer, nested_project: Path
    ) -> None:
        results = analyzer.analyze(nested_project)
        source_files = [r.source_file for r in results]
        for sf in source_files:
            assert "target" not in sf.parts

    def test_exactly_two_results(
        self, analyzer: DependencyAnalyzer, nested_project: Path
    ) -> None:
        results = analyzer.analyze(nested_project)
        assert len(results) == 2

    def test_maven_result_has_spring_boot(
        self, analyzer: DependencyAnalyzer, nested_project: Path
    ) -> None:
        results = analyzer.analyze(nested_project)
        maven = next(r for r in results if r.source_type == "maven")
        assert maven.framework == "spring-boot"

    def test_npm_result_has_angular(
        self, analyzer: DependencyAnalyzer, nested_project: Path
    ) -> None:
        results = analyzer.analyze(nested_project)
        npm = next(r for r in results if r.source_type == "npm")
        assert npm.framework == "angular"


# ── TestEdgeCases ─────────────────────────────────────────────────────────────


class TestEdgeCases:
    def test_empty_directory(
        self, analyzer: DependencyAnalyzer, tmp_path: Path
    ) -> None:
        results = analyzer.analyze(tmp_path)
        assert results == []

    def test_pom_without_parent(
        self, analyzer: DependencyAnalyzer, tmp_path: Path
    ) -> None:
        (tmp_path / "pom.xml").write_text(
            """\
<?xml version="1.0"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <groupId>com.example</groupId>
  <artifactId>plain-app</artifactId>
  <version>1.0.0</version>
  <dependencies>
    <dependency>
      <groupId>org.springframework</groupId>
      <artifactId>spring-core</artifactId>
      <version>6.1.0</version>
    </dependency>
  </dependencies>
</project>
""",
            encoding="utf-8",
        )
        results = analyzer.analyze(tmp_path)
        assert len(results) == 1
        r = results[0]
        assert r.project_name == "plain-app"
        # No parent → framework detected from dependency categorization
        dep_map = {d.name: d for d in r.dependencies}
        assert dep_map["spring-core"].category == "framework"

    def test_package_json_without_version_field(
        self, analyzer: DependencyAnalyzer, tmp_path: Path
    ) -> None:
        (tmp_path / "package.json").write_text(
            '{"name":"my-lib","dependencies":{"react":"^18.0.0"}}',
            encoding="utf-8",
        )
        results = analyzer.analyze(tmp_path)
        assert len(results) == 1
        r = results[0]
        assert r.project_version == ""
        assert r.framework == "react"

    def test_requirements_with_only_comments(
        self, analyzer: DependencyAnalyzer, tmp_path: Path
    ) -> None:
        (tmp_path / "requirements.txt").write_text(
            "# nothing here\n\n# another comment\n",
            encoding="utf-8",
        )
        results = analyzer.analyze(tmp_path)
        assert len(results) == 1
        assert results[0].dependencies == []

    def test_pom_version_managed_by_bom(
        self, analyzer: DependencyAnalyzer, tmp_path: Path
    ) -> None:
        """When version is omitted (managed by parent BOM), version should be empty."""
        (tmp_path / "pom.xml").write_text(
            """\
<?xml version="1.0"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <groupId>com.example</groupId>
  <artifactId>bom-app</artifactId>
  <version>1.0.0</version>
  <dependencies>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-starter-web</artifactId>
    </dependency>
  </dependencies>
</project>
""",
            encoding="utf-8",
        )
        results = analyzer.analyze(tmp_path)
        dep_map = {d.name: d for d in results[0].dependencies}
        assert dep_map["spring-boot-starter-web"].version == ""

    def test_react_framework_detected(
        self, analyzer: DependencyAnalyzer, tmp_path: Path
    ) -> None:
        (tmp_path / "package.json").write_text(
            '{"name":"my-app","version":"1.0.0",'
            '"dependencies":{"react":"^18.2.0","react-dom":"^18.2.0"}}',
            encoding="utf-8",
        )
        results = analyzer.analyze(tmp_path)
        r = results[0]
        assert r.framework == "react"
        assert r.framework_version == "18.2.0"

    def test_poetry_with_dict_version_spec(
        self, analyzer: DependencyAnalyzer, tmp_path: Path
    ) -> None:
        (tmp_path / "pyproject.toml").write_text(
            """\
[tool.poetry]
name = "advanced-app"
version = "0.2.0"

[tool.poetry.dependencies]
python = "^3.11"
anthropic = {version = "^0.40", optional = true}
""",
            encoding="utf-8",
        )
        results = analyzer.analyze(tmp_path)
        r = results[0]
        dep_map = {d.name: d for d in r.dependencies}
        assert "anthropic" in dep_map
        assert dep_map["anthropic"].version == "^0.40"


# ── TestHelperFunctions ───────────────────────────────────────────────────────


class TestHelperFunctions:
    def test_resolve_property_substitution(self) -> None:
        props = {"keycloak.version": "23.0.3", "java.version": "17"}
        assert _resolve_property("${keycloak.version}", props) == "23.0.3"
        assert _resolve_property("${java.version}", props) == "17"

    def test_resolve_property_unknown_key(self) -> None:
        assert _resolve_property("${unknown.prop}", {}) == "${unknown.prop}"

    def test_resolve_property_no_placeholder(self) -> None:
        assert _resolve_property("3.2.1", {"x": "y"}) == "3.2.1"

    def test_resolve_property_empty_string(self) -> None:
        assert _resolve_property("", {}) == ""

    def test_strip_version_prefix_caret(self) -> None:
        assert _strip_version_prefix("^17.0.0") == "17.0.0"

    def test_strip_version_prefix_tilde(self) -> None:
        assert _strip_version_prefix("~7.8.0") == "7.8.0"

    def test_strip_version_prefix_plain(self) -> None:
        assert _strip_version_prefix("17.0.0") == "17.0.0"

    def test_parse_req_line_simple(self) -> None:
        name, ver = _parse_req_line("fastapi>=0.110.0")
        assert name == "fastapi"
        assert "0.110.0" in ver

    def test_parse_req_line_with_extras(self) -> None:
        name, ver = _parse_req_line("uvicorn[standard]>=0.29.0")
        assert name == "uvicorn"

    def test_parse_req_line_inline_comment(self) -> None:
        name, ver = _parse_req_line("requests>=2.31 # HTTP client")
        assert name == "requests"

    def test_parse_req_line_empty(self) -> None:
        name, ver = _parse_req_line("")
        assert name == ""
        assert ver == ""

    def test_parse_req_line_comment_line(self) -> None:
        name, ver = _parse_req_line("# This is a comment")
        assert name == ""


class TestCategorizeMaven:
    def test_test_scope_wins(self) -> None:
        assert _categorize_maven("any.group", "any-artifact", "test") == "test"

    def test_oracle_database(self) -> None:
        assert _categorize_maven("com.oracle.database.jdbc", "ojdbc8", "compile") == "database"

    def test_spring_data_jpa_database(self) -> None:
        result = _categorize_maven("org.springframework.boot", "spring-boot-starter-data-jpa", "compile")
        assert result == "database"

    def test_keycloak_auth(self) -> None:
        assert _categorize_maven("org.keycloak", "keycloak-spring-boot-starter", "compile") == "auth"

    def test_spring_security_auth(self) -> None:
        assert _categorize_maven("org.springframework.boot", "spring-boot-starter-security", "compile") == "auth"

    def test_lombok_utility(self) -> None:
        assert _categorize_maven("org.projectlombok", "lombok", "compile") == "utility"

    def test_spring_boot_web_framework(self) -> None:
        assert _categorize_maven("org.springframework.boot", "spring-boot-starter-web", "compile") == "framework"

    def test_redis_cache(self) -> None:
        assert _categorize_maven("org.springframework.boot", "spring-boot-starter-data-redis", "compile") == "cache"

    def test_kafka_messaging(self) -> None:
        assert _categorize_maven("org.springframework.kafka", "spring-kafka", "compile") == "messaging"


class TestCategorizeNpm:
    def test_angular_core_framework(self) -> None:
        assert _categorize_npm("@angular/core", "compile") == "framework"

    def test_rxjs_framework(self) -> None:
        assert _categorize_npm("rxjs", "compile") == "framework"

    def test_karma_test_in_dev(self) -> None:
        assert _categorize_npm("karma", "dev") == "test"

    def test_jasmine_test_in_dev(self) -> None:
        assert _categorize_npm("jasmine-core", "dev") == "test"

    def test_axios_http(self) -> None:
        assert _categorize_npm("axios", "compile") == "http"

    def test_primeng_ui(self) -> None:
        assert _categorize_npm("primeng", "compile") == "ui"

    def test_bootstrap_ui(self) -> None:
        assert _categorize_npm("bootstrap", "compile") == "ui"

    def test_keycloak_auth(self) -> None:
        assert _categorize_npm("keycloak-angular", "compile") == "auth"

    def test_typescript_utility(self) -> None:
        assert _categorize_npm("typescript", "dev") == "utility"


class TestCategorizePip:
    def test_fastapi_framework(self) -> None:
        assert _categorize_pip("fastapi") == "framework"

    def test_django_framework(self) -> None:
        assert _categorize_pip("django") == "framework"

    def test_sqlalchemy_database(self) -> None:
        assert _categorize_pip("sqlalchemy") == "database"

    def test_psycopg_database(self) -> None:
        assert _categorize_pip("psycopg2-binary") == "database"

    def test_pytest_test(self) -> None:
        assert _categorize_pip("pytest") == "test"

    def test_pytest_cov_test(self) -> None:
        assert _categorize_pip("pytest-cov") == "test"

    def test_pydantic_utility(self) -> None:
        assert _categorize_pip("pydantic") == "utility"

    def test_redis_cache(self) -> None:
        assert _categorize_pip("redis") == "cache"

    def test_requests_http(self) -> None:
        assert _categorize_pip("requests") == "http"

    def test_jwt_auth(self) -> None:
        assert _categorize_pip("python-jose") == "auth"
