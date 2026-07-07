"""Tests for gap_detector — orphaned structural node detection."""

from __future__ import annotations

import pytest

from codemind.core.graph import (
    CodeGraph,
    GraphEdge,
    GraphNode,
    EDGE_INJECTS,
    NODE_CLASS,
    NODE_CONTROLLER,
    NODE_ENTITY,
    NODE_INTERFACE,
    NODE_REPOSITORY,
    NODE_SERVICE,
)
from codemind.parser.gap_detector import GapDetector, GapResult


# ── Helpers ────────────────────────────────────────────────────────────────────


def _node(
    name: str,
    ntype: str,
    lang: str = "java",
    pkg: str = "com.example",
) -> GraphNode:
    return GraphNode(
        id=f"{pkg}.{name}",
        name=name,
        type=ntype,
        language=lang,
        package=pkg,
        file=f"src/{name}.java",
    )


def _graph(*nodes: GraphNode, edges: list[GraphEdge] | None = None) -> CodeGraph:
    g = CodeGraph.empty("test")
    for n in nodes:
        g.add_node(n)
    for e in edges or []:
        g.add_edge(e)
    return g


def _edge(src_id: str, tgt_id: str) -> GraphEdge:
    return GraphEdge(source=src_id, target=tgt_id, kind=EDGE_INJECTS)


# ── TestGapDetector ────────────────────────────────────────────────────────────


class TestGapDetector:
    def test_empty_graph_returns_no_gaps(self) -> None:
        g = CodeGraph.empty("t")
        assert GapDetector().detect(g) == []

    def test_isolated_service_is_a_gap(self) -> None:
        svc = _node("FooService", NODE_SERVICE)
        g = _graph(svc)
        gaps = GapDetector().detect(g)
        assert len(gaps) == 1
        assert gaps[0].node_name == "FooService"
        assert gaps[0].node_type == NODE_SERVICE

    def test_service_with_outbound_edge_is_not_gap(self) -> None:
        svc = _node("FooService", NODE_SERVICE)
        repo = _node("FooRepository", NODE_REPOSITORY)
        e = _edge(svc.id, repo.id)
        g = _graph(svc, repo, edges=[e])
        names = {gap.node_name for gap in GapDetector().detect(g)}
        assert "FooService" not in names

    def test_repository_with_incoming_edge_is_not_gap(self) -> None:
        svc = _node("FooService", NODE_SERVICE)
        repo = _node("FooRepository", NODE_REPOSITORY)
        e = _edge(svc.id, repo.id)
        g = _graph(svc, repo, edges=[e])
        names = {gap.node_name for gap in GapDetector().detect(g)}
        assert "FooRepository" not in names

    def test_non_structural_interface_ignored(self) -> None:
        iface = _node("FooInterface", NODE_INTERFACE)
        g = _graph(iface)
        assert GapDetector().detect(g) == []

    def test_generic_class_ignored(self) -> None:
        cls = _node("FooUtil", NODE_CLASS)
        g = _graph(cls)
        assert GapDetector().detect(g) == []

    def test_test_class_excluded(self) -> None:
        tst = _node("FooServiceTest", NODE_SERVICE)
        g = _graph(tst)
        assert GapDetector().detect(g) == []

    def test_test_prefix_excluded(self) -> None:
        tst = _node("TestFooService", NODE_SERVICE)
        g = _graph(tst)
        assert GapDetector().detect(g) == []

    def test_spec_suffix_excluded(self) -> None:
        spec = _node("FooServiceSpec", NODE_SERVICE)
        g = _graph(spec)
        assert GapDetector().detect(g) == []

    def test_python_node_detected(self) -> None:
        svc = _node("OrderService", NODE_SERVICE, lang="python", pkg="app.services")
        g = _graph(svc)
        gaps = GapDetector().detect(g)
        assert any(gap.node_name == "OrderService" for gap in gaps)

    def test_typescript_node_detected(self) -> None:
        svc = _node("KpiService", NODE_SERVICE, lang="typescript", pkg="src/app/kpi")
        g = _graph(svc)
        gaps = GapDetector().detect(g)
        assert any(gap.node_name == "KpiService" for gap in gaps)

    def test_controller_isolated_is_gap(self) -> None:
        ctrl = _node("BrokenController", NODE_CONTROLLER)
        g = _graph(ctrl)
        gaps = GapDetector().detect(g)
        assert any(gap.node_type == NODE_CONTROLLER for gap in gaps)

    def test_entity_isolated_is_gap(self) -> None:
        entity = _node("OrderEntity", NODE_ENTITY)
        g = _graph(entity)
        gaps = GapDetector().detect(g)
        assert any(gap.node_name == "OrderEntity" for gap in gaps)

    def test_gap_result_has_correct_language(self) -> None:
        svc = _node("FooService", NODE_SERVICE, lang="java")
        g = _graph(svc)
        gap = GapDetector().detect(g)[0]
        assert gap.language == "java"

    def test_mixed_graph_only_returns_isolated(self) -> None:
        """Connected + disconnected nodes — only disconnected are returned."""
        svc1 = _node("ConnectedService", NODE_SERVICE)
        repo = _node("FooRepository", NODE_REPOSITORY)
        svc2 = _node("LonelyService", NODE_SERVICE)
        e = _edge(svc1.id, repo.id)
        g = _graph(svc1, repo, svc2, edges=[e])
        names = {gap.node_name for gap in GapDetector().detect(g)}
        assert "LonelyService" in names
        assert "ConnectedService" not in names
        assert "FooRepository" not in names
