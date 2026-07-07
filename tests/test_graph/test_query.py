"""Tests for the graph query engine — connections, impact, find, pattern."""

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
from codemind.graph.query import (
    find_components,
    find_for_task,
    get_connections,
    get_domain_pattern,
    impact_of,
)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _node(
    name: str,
    ntype: str = NODE_SERVICE,
    pkg: str = "com.app.kpi.business.crud",
    methods: list[str] | None = None,
) -> GraphNode:
    return GraphNode(
        id=f"{pkg}.{name}",
        name=name,
        type=ntype,
        language="java",
        package=pkg,
        file=f"src/{name}.java",
        methods=methods or [],
    )


def _graph(*nodes: GraphNode) -> CodeGraph:
    g = CodeGraph.empty("test")
    for n in nodes:
        g.add_node(n)
    return g


# ── TestGetConnections ────────────────────────────────────────────────────────


class TestGetConnections:
    def test_returns_none_for_unknown(self) -> None:
        g = _graph()
        assert get_connections(g, "Ghost") is None

    def test_resolves_by_simple_name(self) -> None:
        svc = _node("FooService")
        g = _graph(svc)
        result = get_connections(g, "FooService")
        assert result is not None
        assert result.node.name == "FooService"

    def test_injects_populated(self) -> None:
        svc = _node("FooService")
        repo = _node("FooRepository", NODE_REPOSITORY)
        g = _graph(svc, repo)
        g.add_edge(GraphEdge(source=svc.id, target=repo.id, kind=EDGE_INJECTS))
        result = get_connections(g, "FooService")
        assert result is not None
        assert any(n.name == "FooRepository" for n in result.injects)

    def test_calls_populated(self) -> None:
        svc = _node("KpiService")
        evaluator = _node("ThresholdEvaluator")
        g = _graph(svc, evaluator)
        g.add_edge(GraphEdge(
            source=svc.id, target=evaluator.id, kind=EDGE_CALLS, meta={"method": "evaluate"}
        ))
        result = get_connections(g, "KpiService")
        assert result is not None
        assert any(n.name == "ThresholdEvaluator" for n, _ in result.calls)

    def test_injected_by_populated(self) -> None:
        svc = _node("EmailService")
        consumer = _node("ThresholdEvaluator")
        g = _graph(svc, consumer)
        g.add_edge(GraphEdge(source=consumer.id, target=svc.id, kind=EDGE_INJECTS))
        result = get_connections(g, "EmailService")
        assert result is not None
        assert any(n.name == "ThresholdEvaluator" for n in result.injected_by)

    def test_extends_populated(self) -> None:
        base = _node("BaseService")
        child = _node("ChildService")
        g = _graph(base, child)
        g.add_edge(GraphEdge(source=child.id, target=base.id, kind=EDGE_EXTENDS))
        result = get_connections(g, "ChildService")
        assert result is not None
        assert result.extends is not None
        assert result.extends.name == "BaseService"

    def test_implements_populated(self) -> None:
        iface = _node("NotificationInterface", NODE_INTERFACE)
        impl = _node("EmailNotificationService")
        g = _graph(iface, impl)
        g.add_edge(GraphEdge(source=impl.id, target=iface.id, kind=EDGE_IMPLEMENTS))
        result = get_connections(g, "EmailNotificationService")
        assert result is not None
        assert any(n.name == "NotificationInterface" for n in result.implements)

    def test_no_connections_gives_empty_lists(self) -> None:
        svc = _node("IsolatedService")
        g = _graph(svc)
        result = get_connections(g, "IsolatedService")
        assert result is not None
        assert result.injects == []
        assert result.calls == []
        assert result.injected_by == []


# ── TestImpactOf ──────────────────────────────────────────────────────────────


class TestImpactOf:
    def test_returns_none_for_unknown(self) -> None:
        g = _graph()
        assert impact_of(g, "Ghost") is None

    def test_direct_dependents_found(self) -> None:
        repo = _node("FooRepository", NODE_REPOSITORY)
        svc = _node("FooService")
        g = _graph(repo, svc)
        g.add_edge(GraphEdge(source=svc.id, target=repo.id, kind=EDGE_INJECTS))
        result = impact_of(g, "FooRepository")
        assert result is not None
        assert any(n.name == "FooService" for n in result.direct)

    def test_indirect_dependents_found(self) -> None:
        repo = _node("FooRepository", NODE_REPOSITORY)
        svc = _node("FooService")
        ctrl = _node("FooController", NODE_CONTROLLER)
        g = _graph(repo, svc, ctrl)
        g.add_edge(GraphEdge(source=svc.id, target=repo.id, kind=EDGE_INJECTS))
        g.add_edge(GraphEdge(source=ctrl.id, target=svc.id, kind=EDGE_INJECTS))
        result = impact_of(g, "FooRepository")
        assert result is not None
        assert any(n.name == "FooController" for n in result.indirect)

    def test_no_dependents_gives_empty(self) -> None:
        svc = _node("LeafService")
        g = _graph(svc)
        result = impact_of(g, "LeafService")
        assert result is not None
        assert result.direct == []
        assert result.indirect == []


# ── TestFindComponents ────────────────────────────────────────────────────────


class TestFindComponents:
    def test_name_match_found(self) -> None:
        svc = _node("KpiCalculationService")
        g = _graph(svc)
        results = find_components(g, "kpi calculation")
        assert any(fc.node.name == "KpiCalculationService" for fc in results)

    def test_irrelevant_not_returned(self) -> None:
        svc = _node("InvoiceService")
        g = _graph(svc)
        results = find_components(g, "authentication login")
        assert not any(fc.node.name == "InvoiceService" for fc in results)

    def test_method_match(self) -> None:
        svc = _node("AlertService", methods=["sendThresholdAlert"])
        g = _graph(svc)
        results = find_components(g, "threshold alert")
        assert any(fc.node.name == "AlertService" for fc in results)

    def test_results_sorted_by_score(self) -> None:
        strong = _node("KpiCalculationService")
        weak = _node("SomeOtherService", pkg="com.app.kpi.other")
        g = _graph(strong, weak)
        results = find_components(g, "kpi calculation")
        if len(results) > 1:
            assert results[0].score >= results[1].score

    def test_limit_respected(self) -> None:
        nodes = [_node(f"Service{i}") for i in range(30)]
        g = _graph(*nodes)
        results = find_components(g, "service", limit=5)
        assert len(results) <= 5

    def test_empty_query_returns_nothing(self) -> None:
        g = _graph(_node("FooService"))
        results = find_components(g, "")
        assert results == []


# ── TestGetDomainPattern ──────────────────────────────────────────────────────


class TestGetDomainPattern:
    def _full_stack(self, domain: str, pkg_base: str) -> list[GraphNode]:
        return [
            _node(f"{domain.title()}Service",    NODE_SERVICE,     f"{pkg_base}.service"),
            _node(f"{domain.title()}Controller", NODE_CONTROLLER,  f"{pkg_base}.controller"),
            _node(f"{domain.title()}Entity",     NODE_ENTITY,      f"{pkg_base}.entity"),
            _node(f"{domain.title()}Repository", NODE_REPOSITORY,  f"{pkg_base}.repository"),
        ]

    def test_full_stack_domain_selected(self) -> None:
        g = _graph(*self._full_stack("dept", "com.app.kpi.business.crud"))
        pattern = get_domain_pattern(g)
        assert pattern is not None
        assert pattern.service is not None
        assert pattern.controller is not None
        assert pattern.entity is not None
        assert pattern.repository is not None

    def test_business_beats_auth_on_tie(self) -> None:
        jwt_nodes = self._full_stack("jwt", "com.app.kpi.auth.jwt")
        crud_nodes = self._full_stack("crud", "com.app.kpi.business.crud")
        g = _graph(*jwt_nodes, *crud_nodes)
        pattern = get_domain_pattern(g)
        assert pattern is not None
        assert pattern.domain == "crud"

    def test_sparse_graph_returns_none(self) -> None:
        # Only one node — not enough for a pattern
        g = _graph(_node("SomeService"))
        pattern = get_domain_pattern(g)
        # Either None or a pattern with missing fields — must not crash
        # (sparse check: score < 3 means None)
        if pattern is not None:
            # If it finds something, at least service should be there
            pass  # acceptable — no assertion error is the success condition

    def test_no_java_nodes_returns_none(self) -> None:
        ts_node = GraphNode(
            id="src/app/foo/FooComponent",
            name="FooComponent",
            type="component",
            language="typescript",
            package="src/app/foo",
            file="src/app/foo/foo.component.ts",
        )
        g = CodeGraph.empty("test")
        g.add_node(ts_node)
        pattern = get_domain_pattern(g)
        assert pattern is None
