"""Tests for the CodeGraph data model — nodes, edges, and runtime indices."""


from codemind.core.graph import (
    EDGE_CALLS,
    EDGE_INJECTS,
    NODE_CONTROLLER,
    NODE_ENTITY,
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


class TestEdgeLifecycle:
    """Inbound edges must never point at a node ID that no longer exists."""

    @staticmethod
    def _graph() -> CodeGraph:
        g = CodeGraph.empty("p")
        g.add_node(GraphNode(id="com.a.Caller", name="Caller", type="service",
                             language="java", package="com.a", file="src/Caller.java"))
        g.add_node(GraphNode(id="com.a.Dept", name="Dept", type="service",
                             language="java", package="com.a", file="src/Dept.java"))
        g.add_edge(GraphEdge(source="com.a.Caller", target="com.a.Dept", kind="injects"))
        return g

    def test_deleting_a_file_leaves_no_dangling_target_id(self) -> None:
        g = self._graph()
        g.remove_file("src/Dept.java")
        assert [e.target for e in g.edges] == ["Dept"]
        assert all(e.target in g.nodes or "." not in e.target for e in g.edges)

    def test_reparsing_the_same_file_restores_the_inbound_edge(self) -> None:
        g = self._graph()
        g.remove_file("src/Dept.java")
        g.add_node(GraphNode(id="com.a.Dept", name="Dept", type="service",
                             language="java", package="com.a", file="src/Dept.java"))
        assert g.link_unresolved_targets() == 1
        assert [e.source for e in g.edges_to("com.a.Dept")] == ["com.a.Caller"]

    def test_moving_a_class_to_another_package_keeps_its_callers(self) -> None:
        g = self._graph()
        g.remove_file("src/Dept.java")
        g.add_node(GraphNode(id="com.b.Dept", name="Dept", type="service",
                             language="java", package="com.b", file="src/b/Dept.java"))
        g.link_unresolved_targets()
        assert [e.source for e in g.edges_to("com.b.Dept")] == ["com.a.Caller"]

    def test_edges_to_never_returns_the_same_edge_twice(self) -> None:
        g = self._graph()
        # Force the same edge object into both index buckets.
        edge = g.edges[0]
        g._edges_to.setdefault("Dept", []).append(edge)
        assert len(g.edges_to("com.a.Dept")) == 1

    def test_ambiguous_name_resolves_deterministically(self) -> None:
        g = CodeGraph.empty("p")
        for pkg in ("com.z", "com.a", "com.m"):
            g.add_node(GraphNode(id=f"{pkg}.Util", name="Util", type="class",
                                 language="java", package=pkg, file=f"{pkg}/Util.java"))
        assert g.name_index()["Util"] == "com.a.Util"


class TestAmbiguousNames:
    """Two classes with the same simple name: pick the one the source means."""

    @staticmethod
    def _node(nid: str, name: str, language: str) -> GraphNode:
        return GraphNode(id=nid, name=name, type="class", language=language,
                         package=nid.rsplit(".", 1)[0], file=f"{nid}.x")

    def test_same_language_wins_over_a_lower_id(self) -> None:
        g = CodeGraph.empty("p")
        g.add_node(self._node("com.shop.model.Offer", "Offer", "java"))
        g.add_node(self._node("web/src/app/models/Offer", "Offer", "typescript"))
        g.add_node(self._node("web/src/app/services/OfferService", "OfferService", "typescript"))
        assert g.best_match("Offer", "web/src/app/services/OfferService") == (
            "web/src/app/models/Offer"
        )

    def test_nearest_package_wins_within_a_language(self) -> None:
        g = CodeGraph.empty("p")
        g.add_node(self._node("com.app.crud.dto.DepartmentDTO", "DepartmentDTO", "java"))
        g.add_node(self._node("com.app.shared.dto.DepartmentDTO", "DepartmentDTO", "java"))
        g.add_node(self._node("com.app.shared.service.DeptService", "DeptService", "java"))
        assert g.best_match("DepartmentDTO", "com.app.shared.service.DeptService") == (
            "com.app.shared.dto.DepartmentDTO"
        )

    def test_ties_resolve_to_the_lowest_id(self) -> None:
        g = CodeGraph.empty("p")
        g.add_node(self._node("com.b.Util", "Util", "java"))
        g.add_node(self._node("com.a.Util", "Util", "java"))
        g.add_node(self._node("org.x.Caller", "Caller", "java"))
        assert g.best_match("Util", "org.x.Caller") == "com.a.Util"

    def test_unknown_name_is_none(self) -> None:
        assert CodeGraph.empty("p").best_match("Nope", "x") is None


# ── names never cross language families ──────────────────────────────────────


def _two_sided() -> CodeGraph:
    from codemind.core.graph import CodeGraph, GraphEdge, GraphNode

    g = CodeGraph.empty("p")
    g.add_node(GraphNode(id="app.sync.SyncService", name="SyncService", type="service", language="java",
                         package="app.sync", file="src/app/sync/SyncService.java"))
    g.add_node(GraphNode(id="web/models/DataSource", name="DataSource", type="interface", language="typescript",
                         package="web/models", file="web/models/data-source.ts"))
    # `DataSource` in the Java class is javax.sql.DataSource, which is not in the project.
    g.add_edge(GraphEdge("app.sync.SyncService", "DataSource", "injects"))
    return g


def test_a_java_name_is_not_linked_to_a_typescript_class() -> None:
    g = _two_sided()
    assert g.best_match("DataSource", "app.sync.SyncService") is None
    assert g.link_unresolved_targets() == 0
    assert g.resolve_ref("DataSource", "app.sync.SyncService") is None
    assert g.edges_to("web/models/DataSource") == []
    assert g.internal_targets("app.sync.SyncService") == []


def test_a_name_still_links_within_its_own_language_family() -> None:
    from codemind.core.graph import GraphEdge, GraphNode, same_family

    g = _two_sided()
    g.add_node(GraphNode(id="web/pages/SourceList", name="SourceList", type="component", language="typescript",
                         package="web/pages", file="web/pages/source-list.tsx"))
    g.add_edge(GraphEdge("web/pages/SourceList", "DataSource", "imports"))
    assert g.best_match("DataSource", "web/pages/SourceList") == "web/models/DataSource"
    assert g.link_unresolved_targets() == 1
    assert same_family("typescript", "javascript") and same_family("java", "kotlin")
    assert not same_family("java", "typescript") and same_family("", "java")
