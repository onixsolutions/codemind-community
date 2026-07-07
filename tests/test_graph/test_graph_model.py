"""Tests for the CodeGraph data model — nodes, edges, and runtime indices."""

import pytest

from codemind.core.graph import (
    EDGE_CALLS,
    EDGE_EXTENDS,
    EDGE_IMPLEMENTS,
    EDGE_INJECTS,
    NODE_CONTROLLER,
    NODE_ENTITY,
    NODE_INTERFACE,
    NODE_REPOSITORY,
    NODE_SERVICE,
    CodeGraph,
    GraphEdge,
    GraphNode,
)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _svc(name: str, pkg: str = "com.app.kpi.business.crud") -> GraphNode:
    return GraphNode(
        id=f"{pkg}.{name}",
        name=name,
        type=NODE_SERVICE,
        language="java",
        package=pkg,
        file=f"src/{name}.java",
        methods=["doSomething", "getById"],
    )


def _edge(src: str, tgt: str, kind: str = EDGE_INJECTS) -> GraphEdge:
    return GraphEdge(source=src, target=tgt, kind=kind)


# ── TestCodeGraph ─────────────────────────────────────────────────────────────


class TestCodeGraph:
    def test_empty_graph_has_no_nodes(self) -> None:
        g = CodeGraph.empty("proj")
        assert len(g.nodes) == 0
        assert len(g.edges) == 0

    def test_add_node_stored(self) -> None:
        g = CodeGraph.empty("proj")
        n = _svc("FooService")
        g.add_node(n)
        assert n.id in g.nodes
        assert g.nodes[n.id] is n

    def test_add_node_upserts(self) -> None:
        g = CodeGraph.empty("proj")
        n1 = _svc("FooService")
        n2 = GraphNode(id=n1.id, name=n1.name, type=NODE_CONTROLLER,
                       language="java", package=n1.package, file=n1.file)
        g.add_node(n1)
        g.add_node(n2)
        assert len(g.nodes) == 1
        assert g.nodes[n1.id].type == NODE_CONTROLLER

    def test_add_edge_stored(self) -> None:
        g = CodeGraph.empty("proj")
        e = _edge("A", "B")
        g.add_edge(e)
        assert len(g.edges) == 1

    def test_edges_from_index_built(self) -> None:
        g = CodeGraph.empty("proj")
        g.add_node(_svc("A"))
        g.add_node(_svc("B"))
        e = _edge("com.app.kpi.business.crud.A", "com.app.kpi.business.crud.B")
        g.add_edge(e)
        from_a = g.edges_from("com.app.kpi.business.crud.A")
        assert len(from_a) == 1
        assert from_a[0].target == "com.app.kpi.business.crud.B"

    def test_edges_to_index_built(self) -> None:
        g = CodeGraph.empty("proj")
        e = _edge("A", "B")
        g.add_edge(e)
        to_b = g.edges_to("B")
        assert len(to_b) == 1
        assert to_b[0].source == "A"

    def test_resolve_by_full_id(self) -> None:
        g = CodeGraph.empty("proj")
        n = _svc("FooService")
        g.add_node(n)
        assert g.resolve(n.id) is n

    def test_resolve_by_simple_name(self) -> None:
        g = CodeGraph.empty("proj")
        n = _svc("FooService")
        g.add_node(n)
        assert g.resolve("FooService") is n

    def test_resolve_case_insensitive(self) -> None:
        g = CodeGraph.empty("proj")
        n = _svc("FooService")
        g.add_node(n)
        assert g.resolve("fooservice") is n

    def test_resolve_unknown_returns_none(self) -> None:
        g = CodeGraph.empty("proj")
        assert g.resolve("Ghost") is None

    def test_nodes_by_file(self) -> None:
        g = CodeGraph.empty("proj")
        n = _svc("FooService")
        g.add_node(n)
        assert n in g.nodes_by_file("src/FooService.java")
        assert n not in g.nodes_by_file("other.java")

    def test_nodes_by_type(self) -> None:
        g = CodeGraph.empty("proj")
        svc = _svc("FooService")
        ctrl = GraphNode(id="A.Ctrl", name="FooController", type=NODE_CONTROLLER,
                         language="java", package="p", file="f")
        g.add_node(svc)
        g.add_node(ctrl)
        services = list(g.nodes_by_type(NODE_SERVICE))
        assert svc in services
        assert ctrl not in services

    def test_remove_file_removes_nodes_and_edges(self) -> None:
        g = CodeGraph.empty("proj")
        n = _svc("FooService")
        g.add_node(n)
        e = GraphEdge(source=n.id, target="Other", kind=EDGE_CALLS)
        g.add_edge(e)

        g.remove_file("src/FooService.java")

        assert n.id not in g.nodes
        assert len(g.edges) == 0
        assert g.edges_from(n.id) == []

    def test_remove_file_leaves_other_nodes(self) -> None:
        g = CodeGraph.empty("proj")
        a = _svc("ServiceA")
        b = GraphNode(id="p.B", name="ServiceB", type=NODE_SERVICE,
                      language="java", package="p", file="src/ServiceB.java")
        g.add_node(a)
        g.add_node(b)
        g.remove_file("src/ServiceA.java")
        assert b.id in g.nodes

    def test_stats_counts_nodes_and_edges(self) -> None:
        g = CodeGraph.empty("proj")
        g.add_node(_svc("A"))
        g.add_node(_svc("B"))
        g.add_edge(_edge("A", "B"))
        s = g.stats()
        assert s["total_nodes"] == 2
        assert s["total_edges"] == 1

    def test_stats_counts_by_type(self) -> None:
        g = CodeGraph.empty("proj")
        g.add_node(_svc("S"))
        g.add_node(GraphNode(id="e", name="E", type=NODE_ENTITY,
                              language="java", package="p", file="f"))
        s = g.stats()
        assert s.get("type_service") == 1
        assert s.get("type_entity") == 1

    def test_internal_targets_filters_external(self) -> None:
        g = CodeGraph.empty("proj")
        n = _svc("FooService")
        g.add_node(n)
        # Internal edge
        other = _svc("BarService")
        g.add_node(other)
        g.add_edge(GraphEdge(source=n.id, target=other.id, kind=EDGE_INJECTS))
        # External edge (target not in graph)
        g.add_edge(GraphEdge(source=n.id, target="ExternalLib", kind=EDGE_INJECTS))

        internal = g.internal_targets(n.id)
        assert len(internal) == 1
        assert internal[0].target == other.id

    def test_indices_rebuilt_after_remove_file(self) -> None:
        g = CodeGraph.empty("proj")
        n = _svc("S")
        g.add_node(n)
        g.add_edge(GraphEdge(source=n.id, target="X", kind=EDGE_CALLS))
        g.remove_file("src/S.java")
        # Indices must be clean
        assert g._edges_from.get(n.id, []) == []
