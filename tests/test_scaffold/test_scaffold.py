"""Tests for scaffold engine — PatternExtractor and ScaffoldGenerator."""

from __future__ import annotations

from pathlib import Path

import pytest

from codemind.core.graph import (
    CodeGraph,
    GraphNode,
    NODE_CONTROLLER,
    NODE_ENTITY,
    NODE_REPOSITORY,
    NODE_SERVICE,
)
from codemind.graph.query import DomainPattern
from codemind.scaffold.generator import ScaffoldGenerator
from codemind.scaffold.pattern_extractor import (
    PatternExtractor,
    ScaffoldContext,
    _to_kebab,
    _to_pascal,
    _to_snake,
)


# ── Fixtures ───────────────────────────────────────────────────────────────────

_SRC = "backend/src/main/java/com/example/kpi/business/kpibuilder"


@pytest.fixture
def java_graph() -> CodeGraph:
    """CodeGraph with a complete kpibuilder domain."""
    graph = CodeGraph.empty("test-project")

    svc = GraphNode(
        id="com.example.kpi.business.kpibuilder.service.KpiBuilderService",
        name="KpiBuilderService",
        type=NODE_SERVICE,
        language="java",
        package="com.example.kpi.business.kpibuilder.service",
        file=f"{_SRC}/service/KpiBuilderService.java",
    )
    ctrl = GraphNode(
        id="com.example.kpi.business.kpibuilder.controller.KpiBuilderController",
        name="KpiBuilderController",
        type=NODE_CONTROLLER,
        language="java",
        package="com.example.kpi.business.kpibuilder.controller",
        file=f"{_SRC}/controller/KpiBuilderController.java",
    )
    entity = GraphNode(
        id="com.example.kpi.business.kpibuilder.entity.KpiBuilderEntity",
        name="KpiBuilderEntity",
        type=NODE_ENTITY,
        language="java",
        package="com.example.kpi.business.kpibuilder.entity",
        file=f"{_SRC}/entity/KpiBuilderEntity.java",
    )
    repo = GraphNode(
        id="com.example.kpi.business.kpibuilder.repository.KpiBuilderRepository",
        name="KpiBuilderRepository",
        type=NODE_REPOSITORY,
        language="java",
        package="com.example.kpi.business.kpibuilder.repository",
        file=f"{_SRC}/repository/KpiBuilderRepository.java",
    )
    for node in (svc, ctrl, entity, repo):
        graph.add_node(node)

    return graph


@pytest.fixture
def java_pattern(java_graph: CodeGraph) -> DomainPattern:
    """DomainPattern built from the java_graph fixture."""
    from codemind.graph.query import get_domain_pattern
    pattern = get_domain_pattern(java_graph)
    assert pattern is not None
    return pattern


@pytest.fixture
def scaffold_ctx(java_pattern: DomainPattern, java_graph: CodeGraph) -> ScaffoldContext:
    """ScaffoldContext for 'KpiAlert' based on the kpibuilder pattern."""
    return PatternExtractor().extract("KpiAlert", java_pattern, java_graph)


# ── TestPatternExtractor ───────────────────────────────────────────────────────

class TestPatternExtractor:
    def test_extracts_java_src_root(self, java_pattern: DomainPattern) -> None:
        ctx = PatternExtractor().extract("KpiAlert", java_pattern, None)
        assert ctx.java_src_root == "backend/src/main/java/"

    def test_extracts_domain_package(self, java_pattern: DomainPattern) -> None:
        # The service package is ...kpibuilder.service → domain is ...kpibuilder
        ctx = PatternExtractor().extract("KpiAlert", java_pattern, None)
        # domain_package should NOT have "service" segment
        assert ctx.domain_package.endswith("kpialert")
        assert "service" not in ctx.domain_package

    def test_new_domain_package_uses_name(self, scaffold_ctx: ScaffoldContext) -> None:
        assert scaffold_ctx.domain_package.endswith(".kpialert")

    def test_api_path_is_kebab_case(self, scaffold_ctx: ScaffoldContext) -> None:
        assert scaffold_ctx.api_path == "/api/kpi-alert"

    def test_table_name_is_snake_case(self, scaffold_ctx: ScaffoldContext) -> None:
        assert scaffold_ctx.table_name == "kpi_alert"

    def test_strips_service_suffix(self, java_pattern: DomainPattern) -> None:
        ctx = PatternExtractor().extract("KpiAlertService", java_pattern, None)
        assert ctx.base_name == "KpiAlert"

    def test_strips_controller_suffix(self, java_pattern: DomainPattern) -> None:
        ctx = PatternExtractor().extract("AttendanceController", java_pattern, None)
        assert ctx.base_name == "Attendance"

    def test_no_pattern_returns_fallback(self) -> None:
        ctx = PatternExtractor().extract("KpiAlert", None, None)
        assert ctx.domain_package == "com.example.app"
        assert ctx.java_src_root == "src/main/java/"

    def test_kebab_input_normalised(self, java_pattern: DomainPattern) -> None:
        ctx = PatternExtractor().extract("kpi-alert", java_pattern, None)
        assert ctx.base_name == "KpiAlert"

    def test_snake_input_normalised(self, java_pattern: DomainPattern) -> None:
        ctx = PatternExtractor().extract("kpi_alert", java_pattern, None)
        assert ctx.base_name == "KpiAlert"


# ── TestScaffoldGenerator ──────────────────────────────────────────────────────

class TestScaffoldGenerator:

    def _gen(
        self,
        scaffold_type: str,
        ctx: ScaffoldContext,
        tmp_path: Path,
        dry_run: bool = False,
        force: bool = False,
    ):
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir(parents=True, exist_ok=True)
        (codemind_dir / "tasks").mkdir(exist_ok=True)
        return ScaffoldGenerator().generate(
            scaffold_type, ctx, tmp_path, codemind_dir,
            dry_run=dry_run, force=force,
        )

    def test_service_has_at_service(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("service", scaffold_ctx, tmp_path)
        svc = next(f for f in files if "Service.java" in f.label)
        assert "@Service" in svc.content

    def test_service_has_package(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("service", scaffold_ctx, tmp_path)
        svc = next(f for f in files if "Service.java" in f.label)
        assert "package com.example" in svc.content

    def test_service_has_class_name(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("service", scaffold_ctx, tmp_path)
        svc = next(f for f in files if "Service.java" in f.label)
        assert "KpiAlertService" in svc.content

    def test_controller_has_rest_controller(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("api", scaffold_ctx, tmp_path)
        ctrl = next(f for f in files if "Controller.java" in f.label)
        assert "@RestController" in ctrl.content

    def test_controller_has_request_mapping(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("api", scaffold_ctx, tmp_path)
        ctrl = next(f for f in files if "Controller.java" in f.label)
        assert "/api/kpi-alert" in ctrl.content

    def test_entity_has_at_entity(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("module", scaffold_ctx, tmp_path)
        entity = next(f for f in files if "Entity.java" in f.label)
        assert "@Entity" in entity.content

    def test_entity_has_table_name(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("module", scaffold_ctx, tmp_path)
        entity = next(f for f in files if "Entity.java" in f.label)
        assert "kpi_alert" in entity.content

    def test_repository_extends_jpa(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("module", scaffold_ctx, tmp_path)
        repo = next(f for f in files if "Repository.java" in f.label)
        assert "JpaRepository" in repo.content

    def test_typescript_service_injectable(self, tmp_path: Path) -> None:
        ctx = PatternExtractor().extract("UserProfile", None, None)
        ctx.language = "typescript"
        files = self._gen("component", ctx, tmp_path)
        svc = next(f for f in files if ".ts" in f.label and "tasks" not in f.label)
        assert "@Injectable" in svc.content

    def test_module_returns_four_java_files(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("module", scaffold_ctx, tmp_path)
        java_files = [f for f in files if f.label.endswith(".java")]
        kinds = {f.label for f in java_files}
        assert any("Service" in k for k in kinds), f"Missing service in {kinds}"
        assert any("Controller" in k for k in kinds), f"Missing controller in {kinds}"
        assert any("Entity" in k for k in kinds), f"Missing entity in {kinds}"
        assert any("Repository" in k for k in kinds), f"Missing repository in {kinds}"

    def test_api_returns_service_controller(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("api", scaffold_ctx, tmp_path)
        java_files = [f for f in files if f.label.endswith(".java")]
        kinds = {f.label for f in java_files}
        assert any("Service" in k for k in kinds)
        assert any("Controller" in k for k in kinds)

    def test_dry_run_no_files_written(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("service", scaffold_ctx, tmp_path, dry_run=True)
        for gf in files:
            assert not gf.path.exists(), f"Dry-run should not write {gf.path}"

    def test_existing_file_skipped(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        # Generate once
        files = self._gen("service", scaffold_ctx, tmp_path)
        # Generate again — without force
        files2 = self._gen("service", scaffold_ctx, tmp_path)
        java_file = next(f for f in files2 if "Service.java" in f.label)
        assert java_file.existed is True

    def test_force_overwrites_existing(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        self._gen("service", scaffold_ctx, tmp_path)
        files2 = self._gen("service", scaffold_ctx, tmp_path, force=True)
        java_file = next(f for f in files2 if "Service.java" in f.label)
        assert java_file.existed is False

    def test_task_file_written_to_tasks_dir(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        files = self._gen("service", scaffold_ctx, tmp_path)
        task = next(f for f in files if f.label.endswith(".tasks.md"))
        assert task.path.exists()
        assert "tasks" in str(task.path)

    def test_unknown_scaffold_type_raises(self, scaffold_ctx: ScaffoldContext, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="Unknown scaffold type"):
            self._gen("invalid_type", scaffold_ctx, tmp_path)


# ── TestNameConversionHelpers ──────────────────────────────────────────────────

class TestNameConversionHelpers:
    def test_to_kebab_pascal(self) -> None:
        assert _to_kebab("KpiAlert") == "kpi-alert"

    def test_to_kebab_already_lower(self) -> None:
        assert _to_kebab("kpialert") == "kpialert"

    def test_to_snake_pascal(self) -> None:
        assert _to_snake("KpiAlert") == "kpi_alert"

    def test_to_pascal_kebab(self) -> None:
        assert _to_pascal("kpi-alert") == "KpiAlert"

    def test_to_pascal_snake(self) -> None:
        assert _to_pascal("kpi_alert") == "KpiAlert"

    def test_to_pascal_already_pascal(self) -> None:
        assert _to_pascal("KpiAlert") == "KpiAlert"
