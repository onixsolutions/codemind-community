"""Shared test fixtures for CodeMind."""

from pathlib import Path

import pytest

from codemind.core.config import CodemindConfig
from codemind.core.project import CodemindProject

_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


@pytest.fixture(autouse=True)
def _isolate_global_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Keep tests away from the real home directory and off the network.

    - ``Path.home()`` points into the test's tmp dir, so nothing a test does
      (``init`` registering MCP servers, the one-time state file) can touch the
      developer's real ``~/.claude.json``, Cursor or Claude Desktop config.
    - Any attempt to open a non-loopback socket fails the test at teardown, even
      if the code under test swallowed the error.
    """
    import socket

    import codemind.core.support as support_mod

    fake_home = tmp_path / "fake-home"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    monkeypatch.setattr(support_mod, "STATE_FILE", fake_home / ".codemind" / "state.json")

    attempts: list[object] = []
    real_connect = socket.socket.connect

    def guarded_connect(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else None
        if host is not None and host not in _LOOPBACK:
            attempts.append(address)
            raise OSError(f"network access is blocked in tests: {address!r}")
        return real_connect(self, address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    yield attempts
    assert not attempts, f"Test tried to open network connections: {attempts}"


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


@pytest.fixture(autouse=True)
def _fresh_router_file_search():
    """The router remembers its project file search for a few seconds; tests must not share it."""
    from codemind.router.project_files import clear_cache

    clear_cache()
    yield
    clear_cache()


@pytest.fixture(autouse=True)
def _no_real_browser(monkeypatch):
    """`codemind view` and the view_graph tool open a browser; tests record the call instead."""
    import webbrowser

    opened: list[str] = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url) or True)
    return opened
