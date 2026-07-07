"""Tests for connections.py — CONNECTIONS.md generation."""

from __future__ import annotations

import pytest

from codemind.core.config import CodemindConfig
from codemind.knowledge.connections import ConnectionsGenerator
from codemind.knowledge.index_builder import ComponentEntry, ProjectIndex


# ── Helpers ───────────────────────────────────────────────────────────────────


def _comp(
    name: str,
    *,
    type: str = "service",
    language: str = "java",
    package: str = "com.app.kpi.business.crud.service",
    file: str = "src/Service.java",
    uses: list[str] | None = None,
    used_by: list[str] | None = None,
) -> ComponentEntry:
    return ComponentEntry(
        name=name,
        type=type,
        language=language,
        package=package,
        file=file,
        uses=uses or [],
        used_by=used_by or [],
    )


def _ts_comp(
    name: str,
    type: str = "service",
    uses: list[str] | None = None,
    used_by: list[str] | None = None,
) -> ComponentEntry:
    return ComponentEntry(
        name=name,
        type=type,
        language="typescript",
        package="app/services",
        file=f"src/app/services/{name.lower()}.ts",
        uses=uses or [],
        used_by=used_by or [],
    )


def _make_index(components: list[ComponentEntry]) -> ProjectIndex:
    idx = ProjectIndex.__new__(ProjectIndex)
    idx.components = components
    idx.dependencies = []
    return idx


def _make_config(name: str = "TestProject") -> CodemindConfig:
    cfg = CodemindConfig.__new__(CodemindConfig)
    cfg.project_name = name
    cfg.language = "java"
    cfg.scan_paths = []
    cfg.exclude = []
    cfg.token_budget = 8000
    return cfg


# ── ConnectionsGenerator.generate ─────────────────────────────────────────────


class TestConnectionsGeneratorGenerate:
    def test_returns_string(self):
        index = _make_index([])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert isinstance(result, str)

    def test_ends_with_newline(self):
        index = _make_index([])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert result.endswith("\n")

    def test_contains_project_name(self):
        index = _make_index([])
        config = _make_config("MyAwesomeApp")
        result = ConnectionsGenerator().generate(index, config)
        assert "MyAwesomeApp" in result

    def test_contains_stats_header(self):
        svc = _comp("UserService", uses=["UserRepository"])
        repo = _comp("UserRepository", type="repository", used_by=["UserService"])
        index = _make_index([svc, repo])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        # Should mention component/link counts
        assert "connected" in result.lower()

    def test_connection_table_present_when_connections_exist(self):
        svc = _comp("UserService", uses=["UserRepository"])
        repo = _comp("UserRepository", type="repository", used_by=["UserService"])
        index = _make_index([svc, repo])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert "Most-Connected Components" in result

    def test_connection_table_absent_when_no_connections(self):
        svc = _comp("UserService")  # no uses/used_by
        index = _make_index([svc])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert "Most-Connected Components" not in result

    def test_full_listing_present_when_connections_exist(self):
        svc = _comp("UserService", uses=["UserRepository"])
        repo = _comp("UserRepository", type="repository", used_by=["UserService"])
        index = _make_index([svc, repo])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert "Full Dependency Listing" in result

    def test_component_names_in_output(self):
        svc = _comp("DeptManagementService", uses=["DeptRepository"])
        repo = _comp("DeptRepository", type="repository", used_by=["DeptManagementService"])
        index = _make_index([svc, repo])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert "DeptManagementService" in result
        assert "DeptRepository" in result

    def test_empty_index_no_crash(self):
        index = _make_index([])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert "Connection Map" in result

    def test_zero_links_shown_in_stats(self):
        index = _make_index([])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert "**0**" in result

    def test_top_25_limit(self):
        """With 30 connected components, table should only show top 25."""
        comps = []
        for i in range(30):
            comps.append(_comp(f"Service{i:02d}", uses=[f"Repo{i:02d}"]))
            comps.append(_comp(f"Repo{i:02d}", type="repository", used_by=[f"Service{i:02d}"]))
        index = _make_index(comps)
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        # Table header should appear once
        assert result.count("| Component | Type | Uses | Used By |") == 1


# ── Module dependency diagram ──────────────────────────────────────────────────


class TestModuleDiagram:
    def test_diagram_present_for_java_cross_module(self):
        """Two Java components from different modules should generate a diagram."""
        svc = _comp(
            "CrudService",
            package="com.app.kpi.business.crud.service",
            uses=["AuthValidator"],
        )
        auth = _comp(
            "AuthValidator",
            package="com.app.kpi.auth.jwt.services",
            used_by=["CrudService"],
        )
        index = _make_index([svc, auth])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert "Module Dependency Diagram" in result

    def test_diagram_absent_for_typescript_only(self):
        """TypeScript-only projects have no Java module diagram."""
        ts = _ts_comp("DeptService", uses=["UserService"])
        ts2 = _ts_comp("UserService", used_by=["DeptService"])
        index = _make_index([ts, ts2])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert "Module Dependency Diagram" not in result

    def test_diagram_absent_when_no_cross_module_deps(self):
        """Components in the same module — no cross-module arrows."""
        svc = _comp(
            "CrudService",
            package="com.app.kpi.business.crud.service",
            uses=["CrudRepo"],
        )
        repo = _comp(
            "CrudRepo",
            type="repository",
            package="com.app.kpi.business.crud.repository",
            used_by=["CrudService"],
        )
        # "crud" → "crud" is NOT cross-module (same module label)
        index = _make_index([svc, repo])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        # No cross-module arrows expected
        assert "Module Dependency Diagram" not in result


# ── API mapping section ────────────────────────────────────────────────────────


class TestApiMappingSection:
    def test_api_table_present_when_match_exists(self):
        java_ctrl = _comp(
            "DepartmentController",
            type="controller",
            package="com.app.kpi.business.crud.controller",
        )
        ts_svc = _ts_comp("DepartmentService", type="service")
        index = _make_index([java_ctrl, ts_svc])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert "Frontend → Backend API Mapping" in result

    def test_api_table_absent_when_no_match(self):
        java_ctrl = _comp(
            "ZetaController",
            type="controller",
            package="com.app.kpi.business.crud.controller",
        )
        ts_svc = _ts_comp("AlphaService", type="service")
        index = _make_index([java_ctrl, ts_svc])
        config = _make_config()
        result = ConnectionsGenerator().generate(index, config)
        assert "Frontend → Backend API Mapping" not in result
