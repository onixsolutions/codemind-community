"""Tests for Phase 5 — Health Guardian checks."""

from __future__ import annotations

import pytest

from codemind.core.graph import (
    CodeGraph,
    GraphEdge,
    GraphNode,
    EDGE_INJECTS,
    NODE_CONTROLLER,
    NODE_ENTITY,
    NODE_REPOSITORY,
    NODE_SERVICE,
)
from codemind.health.checker import HealthChecker, HealthReport, HealthViolation
from codemind.health.dependency_check import DomainCompletenessCheck, OrphanCheck
from codemind.health.pattern_check import LayerViolationCheck, NamingCheck
from codemind.health.test_coverage import TestCoverageCheck


# ── Graph builder helpers ──────────────────────────────────────────────────────

def _node(
    name: str,
    node_type: str,
    pkg: str = "com.example.kpi.business.demo.service",
    language: str = "java",
    file: str = "",
) -> GraphNode:
    return GraphNode(
        id=f"{pkg}.{name}",
        name=name,
        type=node_type,
        language=language,
        package=pkg,
        file=file or f"src/main/java/{pkg.replace('.', '/')}/{name}.java",
    )


def _edge(source_id: str, target_name: str, kind: str = EDGE_INJECTS) -> GraphEdge:
    return GraphEdge(source=source_id, target=target_name, kind=kind)


def _graph(*nodes: GraphNode, edges: list[GraphEdge] | None = None) -> CodeGraph:
    g = CodeGraph.empty("test")
    for n in nodes:
        g.add_node(n)
    for e in edges or []:
        g.add_edge(e)
    return g


# ── TestNamingCheck ────────────────────────────────────────────────────────────

class TestNamingCheck:
    def test_correct_service_name_passes(self) -> None:
        g = _graph(_node("KpiService", NODE_SERVICE))
        assert NamingCheck().check(g) == []

    def test_wrong_service_name_warns(self) -> None:
        g = _graph(_node("KpiHandler", NODE_SERVICE))
        violations = NamingCheck().check(g)
        assert len(violations) == 1
        assert violations[0].rule == "naming"
        assert violations[0].severity == "warning"
        assert "KpiHandler" in violations[0].message

    def test_correct_controller_name_passes(self) -> None:
        g = _graph(_node("KpiController", NODE_CONTROLLER,
                          pkg="com.example.kpi.business.demo.controller"))
        assert NamingCheck().check(g) == []

    def test_controller_resource_suffix_passes(self) -> None:
        # JAX-RS style naming
        g = _graph(_node("KpiResource", NODE_CONTROLLER,
                          pkg="com.example.kpi.business.demo.controller"))
        assert NamingCheck().check(g) == []

    def test_correct_repository_name_passes(self) -> None:
        g = _graph(_node("KpiRepository", NODE_REPOSITORY,
                          pkg="com.example.kpi.business.demo.repository"))
        assert NamingCheck().check(g) == []

    def test_repository_dao_suffix_passes(self) -> None:
        g = _graph(_node("KpiDao", NODE_REPOSITORY,
                          pkg="com.example.kpi.business.demo.repository"))
        assert NamingCheck().check(g) == []

    def test_typescript_service_checked(self) -> None:
        svc = _node("KpiHandler", NODE_SERVICE, language="typescript",
                    pkg="src/app/kpi")
        g = _graph(svc)
        violations = NamingCheck().check(g)
        assert any(v.rule == "naming" for v in violations)

    def test_python_node_skipped(self) -> None:
        svc = _node("KpiHandler", NODE_SERVICE, language="python", pkg="app.kpi")
        g = _graph(svc)
        assert NamingCheck().check(g) == []


# ── TestLayerViolationCheck ────────────────────────────────────────────────────

class TestLayerViolationCheck:
    def _ctrl(self) -> GraphNode:
        return _node("KpiController", NODE_CONTROLLER,
                     pkg="com.example.kpi.business.demo.controller")

    def _svc(self) -> GraphNode:
        return _node("KpiService", NODE_SERVICE)

    def _repo(self) -> GraphNode:
        return _node("KpiRepository", NODE_REPOSITORY,
                     pkg="com.example.kpi.business.demo.repository")

    def test_controller_injecting_service_passes(self) -> None:
        ctrl = self._ctrl()
        svc = self._svc()
        edge = _edge(ctrl.id, svc.name)
        g = _graph(ctrl, svc, edges=[edge])
        assert LayerViolationCheck().check(g) == []

    def test_controller_injecting_repository_is_error(self) -> None:
        ctrl = self._ctrl()
        repo = self._repo()
        edge = _edge(ctrl.id, repo.name)
        g = _graph(ctrl, repo, edges=[edge])
        violations = LayerViolationCheck().check(g)
        assert len(violations) == 1
        assert violations[0].severity == "error"
        assert violations[0].rule == "layer_violation"
        assert "KpiController" in violations[0].message
        assert "KpiRepository" in violations[0].message

    def test_service_injecting_repository_passes(self) -> None:
        svc = self._svc()
        repo = self._repo()
        edge = _edge(svc.id, repo.name)
        g = _graph(svc, repo, edges=[edge])
        assert LayerViolationCheck().check(g) == []

    def test_empty_graph_passes(self) -> None:
        assert LayerViolationCheck().check(CodeGraph.empty("t")) == []


# ── TestTestCoverageCheck ──────────────────────────────────────────────────────

class TestTestCoverageCheck:
    def test_service_with_test_passes(self) -> None:
        svc = _node("KpiService", NODE_SERVICE)
        tst = _node("KpiServiceTest", NODE_SERVICE,
                    pkg="com.example.kpi.business.demo.service")
        g = _graph(svc, tst)
        violations = TestCoverageCheck().check(g)
        # KpiServiceTest itself has no test either — filter to just KpiService
        service_violations = [v for v in violations if v.component == "KpiService"]
        assert service_violations == []

    def test_service_without_test_warns(self) -> None:
        svc = _node("AttendanceService", NODE_SERVICE)
        g = _graph(svc)
        violations = TestCoverageCheck().check(g)
        assert any(v.component == "AttendanceService" for v in violations)
        assert all(v.severity == "warning" for v in violations)

    def test_test_class_detected_by_prefix(self) -> None:
        svc = _node("KpiService", NODE_SERVICE)
        tst = _node("KpiServiceTest", NODE_SERVICE)
        g = _graph(svc, tst)
        violations = [v for v in TestCoverageCheck().check(g)
                      if v.component == "KpiService"]
        assert violations == []

    def test_spec_suffix_counts_as_test(self) -> None:
        svc = _node("KpiService", NODE_SERVICE)
        spec = _node("KpiServiceSpec", NODE_SERVICE)
        g = _graph(svc, spec)
        violations = [v for v in TestCoverageCheck().check(g)
                      if v.component == "KpiService"]
        assert violations == []

    def test_controller_without_test_warns(self) -> None:
        ctrl = _node("KpiController", NODE_CONTROLLER,
                     pkg="com.example.kpi.business.demo.controller")
        g = _graph(ctrl)
        violations = TestCoverageCheck().check(g)
        assert any(v.component == "KpiController" for v in violations)


# ── TestOrphanCheck ────────────────────────────────────────────────────────────

class TestOrphanCheck:
    def test_connected_service_passes(self) -> None:
        svc = _node("KpiService", NODE_SERVICE)
        repo = _node("KpiRepository", NODE_REPOSITORY,
                     pkg="com.example.kpi.business.demo.repository")
        edge = _edge(svc.id, repo.name)
        g = _graph(svc, repo, edges=[edge])
        violations = [v for v in OrphanCheck().check(g) if v.component == "KpiService"]
        assert violations == []

    def test_isolated_service_warns(self) -> None:
        svc = _node("UnusedService", NODE_SERVICE)
        g = _graph(svc)
        violations = OrphanCheck().check(g)
        assert any(v.component == "UnusedService" for v in violations)
        assert all(v.severity == "warning" for v in violations)

    def test_non_structural_orphan_ignored(self) -> None:
        from codemind.core.graph import NODE_INTERFACE
        iface = _node("KpiInterface", NODE_INTERFACE)
        g = _graph(iface)
        assert OrphanCheck().check(g) == []

    def test_node_with_incoming_edge_not_orphan(self) -> None:
        svc = _node("KpiService", NODE_SERVICE)
        ctrl = _node("KpiController", NODE_CONTROLLER,
                     pkg="com.example.kpi.business.demo.controller")
        edge = _edge(ctrl.id, svc.name)
        g = _graph(svc, ctrl, edges=[edge])
        # KpiService has an incoming edge — should not be flagged
        violations = [v for v in OrphanCheck().check(g) if v.component == "KpiService"]
        assert violations == []


# ── TestDomainCompletenessCheck ────────────────────────────────────────────────

class TestDomainCompletenessCheck:
    def _domain_nodes(self, domain: str) -> tuple[GraphNode, GraphNode, GraphNode, GraphNode]:
        base = f"com.example.kpi.business.{domain}"
        svc = _node(f"{domain.capitalize()}Service", NODE_SERVICE,
                    pkg=f"{base}.service")
        ctrl = _node(f"{domain.capitalize()}Controller", NODE_CONTROLLER,
                     pkg=f"{base}.controller")
        entity = _node(f"{domain.capitalize()}Entity", NODE_ENTITY,
                       pkg=f"{base}.entity")
        repo = _node(f"{domain.capitalize()}Repository", NODE_REPOSITORY,
                     pkg=f"{base}.repository")
        return svc, ctrl, entity, repo

    def test_complete_domain_passes(self) -> None:
        nodes = self._domain_nodes("kpidemo")
        g = _graph(*nodes)
        violations = [v for v in DomainCompletenessCheck().check(g)
                      if v.component == "kpidemo"]
        assert violations == []

    def test_controller_without_service_warns(self) -> None:
        base = "com.example.kpi.business.broken"
        ctrl = _node("BrokenController", NODE_CONTROLLER, pkg=f"{base}.controller")
        g = _graph(ctrl)
        violations = DomainCompletenessCheck().check(g)
        assert any(v.rule == "domain_incomplete" for v in violations)

    def test_service_entity_without_repo_warns(self) -> None:
        base = "com.example.kpi.business.norepo"
        svc = _node("NorepoService", NODE_SERVICE, pkg=f"{base}.service")
        entity = _node("NorepoEntity", NODE_ENTITY, pkg=f"{base}.entity")
        g = _graph(svc, entity)
        violations = DomainCompletenessCheck().check(g)
        assert any(v.rule == "domain_incomplete" for v in violations)

    def test_service_without_entity_does_not_trigger_repo_check(self) -> None:
        # Service-only domain (no entity) is acceptable — e.g. notification service
        base = "com.example.kpi.business.notif"
        svc = _node("NotifService", NODE_SERVICE, pkg=f"{base}.service")
        g = _graph(svc)
        repo_violations = [v for v in DomainCompletenessCheck().check(g)
                           if "repository" in v.message.lower()]
        assert repo_violations == []


# ── TestHealthChecker ──────────────────────────────────────────────────────────

class TestHealthChecker:
    def _full_graph(self) -> CodeGraph:
        """Graph with a correct full-stack domain + test classes."""
        base = "com.example.kpi.business.demo"
        svc = _node("DemoService", NODE_SERVICE, pkg=f"{base}.service")
        ctrl = _node("DemoController", NODE_CONTROLLER, pkg=f"{base}.controller")
        entity = _node("DemoEntity", NODE_ENTITY, pkg=f"{base}.entity")
        repo = _node("DemoRepository", NODE_REPOSITORY, pkg=f"{base}.repository")
        svc_test = _node("DemoServiceTest", NODE_SERVICE, pkg=f"{base}.service")
        ctrl_test = _node("DemoControllerTest", NODE_CONTROLLER, pkg=f"{base}.controller")
        # Wire them up
        e1 = _edge(ctrl.id, svc.name)
        e2 = _edge(svc.id, repo.name)
        return _graph(svc, ctrl, entity, repo, svc_test, ctrl_test,
                      edges=[e1, e2])

    def test_quick_mode_skips_deep_checks(self) -> None:
        g = self._full_graph()
        report = HealthChecker().run(g, quick=True)
        assert "missing_test" not in report.checks_run
        assert "orphan" not in report.checks_run
        assert "domain_incomplete" not in report.checks_run

    def test_quick_mode_runs_fast_checks(self) -> None:
        g = self._full_graph()
        report = HealthChecker().run(g, quick=True)
        assert "naming" in report.checks_run
        assert "layer_violation" in report.checks_run

    def test_full_mode_runs_all_checks(self) -> None:
        g = self._full_graph()
        report = HealthChecker().run(g, quick=False)
        assert "naming" in report.checks_run
        assert "layer_violation" in report.checks_run
        assert "missing_test" in report.checks_run
        assert "orphan" in report.checks_run
        assert "domain_incomplete" in report.checks_run

    def test_total_checked_equals_node_count(self) -> None:
        g = self._full_graph()
        report = HealthChecker().run(g)
        assert report.total_checked == len(g.nodes)

    def test_health_report_passed_no_errors(self) -> None:
        report = HealthReport(violations=[
            HealthViolation("naming", "X", "msg", "warning")
        ])
        assert report.passed is True

    def test_health_report_failed_has_errors(self) -> None:
        report = HealthReport(violations=[
            HealthViolation("layer_violation", "X", "msg", "error")
        ])
        assert report.passed is False

    def test_layer_violation_is_found_in_full_run(self) -> None:
        ctrl = _node("BadController", NODE_CONTROLLER,
                     pkg="com.example.kpi.business.bad.controller")
        repo = _node("BadRepository", NODE_REPOSITORY,
                     pkg="com.example.kpi.business.bad.repository")
        edge = _edge(ctrl.id, repo.name)
        g = _graph(ctrl, repo, edges=[edge])
        report = HealthChecker().run(g)
        assert not report.passed
        assert any(v.rule == "layer_violation" for v in report.errors)
