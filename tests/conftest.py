"""Shared test fixtures for CodeMind."""

from pathlib import Path

import pytest

from codemind.core.config import CodemindConfig
from codemind.core.project import CodemindProject


@pytest.fixture(autouse=True)
def _isolate_global_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Keep tests away from the real ~/.codemind and the real license server.

    - state.json / pricing.json are redirected into the test's tmp dir.
    - CODEMIND_LICENSE_SERVER points at an unroutable port so any unmocked
      network call fails instantly (tests must never make real API calls).
    """
    import codemind.license.pricing as pricing_mod
    import codemind.license.state as state_mod

    fake_home = tmp_path / "codemind-home"
    monkeypatch.setattr(state_mod, "STATE_FILE", fake_home / "state.json")
    monkeypatch.setattr(pricing_mod, "PRICING_CACHE_FILE", fake_home / "pricing.json")
    monkeypatch.setenv("CODEMIND_LICENSE_SERVER", "http://127.0.0.1:9")
    yield


@pytest.fixture
def tmp_project(tmp_path: Path) -> Path:
    """Create a temporary project directory."""
    project_dir = tmp_path / "test-project"
    project_dir.mkdir()

    # Create a minimal pom.xml (Spring Boot project)
    pom_xml = project_dir / "pom.xml"
    pom_xml.write_text(
        '<?xml version="1.0"?>\n'
        "<project>\n"
        "  <parent>\n"
        "    <groupId>org.springframework.boot</groupId>\n"
        "    <artifactId>spring-boot-starter-parent</artifactId>\n"
        "    <version>3.2.1</version>\n"
        "  </parent>\n"
        "  <groupId>com.example</groupId>\n"
        "  <artifactId>demo</artifactId>\n"
        "</project>\n",
        encoding="utf-8",
    )

    # Create a minimal package.json (Angular project)
    package_json = project_dir / "package.json"
    package_json.write_text(
        '{\n'
        '  "name": "test-frontend",\n'
        '  "dependencies": {\n'
        '    "@angular/core": "^17.1.0"\n'
        '  },\n'
        '  "devDependencies": {\n'
        '    "typescript": "^5.3.0"\n'
        '  }\n'
        '}\n',
        encoding="utf-8",
    )

    # Create source directories
    java_src = project_dir / "src" / "main" / "java" / "com" / "example" / "demo"
    java_src.mkdir(parents=True)

    # Create a sample Java service
    (java_src / "service").mkdir()
    (java_src / "service" / "UserService.java").write_text(
        "package com.example.demo.service;\n\n"
        "import org.springframework.stereotype.Service;\n\n"
        "@Service\n"
        "public class UserService {\n"
        "    public String getUser(Long id) {\n"
        '        return "User " + id;\n'
        "    }\n"
        "}\n",
        encoding="utf-8",
    )

    # Create application.yml
    resources = project_dir / "src" / "main" / "resources"
    resources.mkdir(parents=True)
    (resources / "application.yml").write_text(
        "spring:\n"
        "  datasource:\n"
        "    url: jdbc:oracle:thin:@localhost:1521:orcl\n"
        "  security:\n"
        "    oauth2:\n"
        "      resourceserver:\n"
        "        jwt:\n"
        "          issuer-uri: http://keycloak:8080/realms/test\n",
        encoding="utf-8",
    )

    return project_dir


@pytest.fixture
def nested_project(tmp_path: Path) -> Path:
    """KPI-style project: backend and frontend as separate subdirectories."""
    project_dir = tmp_path / "kpi-project"
    project_dir.mkdir()

    # Backend module — pom.xml one level deep
    backend = project_dir / "kpi-manager (backend)"
    backend.mkdir()
    (backend / "pom.xml").write_text(
        '<?xml version="1.0"?>\n'
        "<project>\n"
        "  <parent>\n"
        "    <groupId>org.springframework.boot</groupId>\n"
        "    <artifactId>spring-boot-starter-parent</artifactId>\n"
        "    <version>3.2.1</version>\n"
        "  </parent>\n"
        "  <groupId>com.example</groupId>\n"
        "  <artifactId>kpi-manager</artifactId>\n"
        "</project>\n",
        encoding="utf-8",
    )

    # application.yml nested 4 levels deep inside backend module
    resources = backend / "src" / "main" / "resources"
    resources.mkdir(parents=True)
    (resources / "application.yml").write_text(
        "spring:\n"
        "  datasource:\n"
        "    url: jdbc:oracle:thin:@localhost:1521:orcl\n"
        "  security:\n"
        "    oauth2:\n"
        "      resourceserver:\n"
        "        jwt:\n"
        "          issuer-uri: http://keycloak:8080/realms/kpi\n",
        encoding="utf-8",
    )

    # Frontend module — package.json + angular.json one level deep
    frontend = project_dir / "ut-kpi-app-flex (front-end)"
    frontend.mkdir()
    (frontend / "package.json").write_text(
        '{\n'
        '  "name": "ut-kpi-app-flex",\n'
        '  "dependencies": {\n'
        '    "@angular/core": "^17.1.0"\n'
        '  },\n'
        '  "devDependencies": {\n'
        '    "typescript": "^5.3.0"\n'
        '  }\n'
        '}\n',
        encoding="utf-8",
    )
    (frontend / "angular.json").write_text(
        '{"$schema": "./node_modules/@angular/cli/lib/config/schema.json"}\n',
        encoding="utf-8",
    )

    return project_dir


@pytest.fixture
def initialized_project(tmp_project: Path) -> CodemindProject:
    """Create and initialize a CodeMind project."""
    config = CodemindConfig(
        project_name="Test Project",
        project_description="A test project for unit tests",
    )

    project = CodemindProject(tmp_project)
    project.initialize(config)
    return project
