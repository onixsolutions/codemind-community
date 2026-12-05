"""Refactoring suggestions: each is a plan with evidence, kept apart from issues."""

from __future__ import annotations

from codemind.analysis import find_issues
from codemind.analysis.refactor import find_refactorings
from codemind.core.graph import CodeGraph, GraphEdge, GraphNode


def _n(g: CodeGraph, name: str, type_: str, lang: str = "java", annotations=(), use=None, **meta) -> str:
    node_id = f"x.{name}"
    md = dict(meta)
    if use:
        md["dependency_use"] = use
    g.add_node(GraphNode(id=node_id, name=name, type=type_, language=lang, package="x",
                         file=f"src/{name}.java", annotations=list(annotations), line=10, metadata=md))
    return node_id


def _inject(g: CodeGraph, a: str, b: str) -> None:
    g.add_edge(GraphEdge(f"x.{a}", f"x.{b}", "injects"))


def _kinds(g: CodeGraph) -> list[str]:
    return [r.kind for r in find_refactorings(g)]


def test_cycle_names_the_lightest_link() -> None:
    """Found on a real project: a helper holds a back-reference to the class that creates it."""
    g = CodeGraph.empty("p")
    _n(g, "ImportService", "service", use={"calls": {"JobManager": {"methods": ["submit", "status", "cancel"],
                                                                     "line": 99, "sites": 7}}})
    _n(g, "JobManager", "class", use={"calls": {"ImportService": {"methods": ["runImport"], "line": 80, "sites": 1}}})
    _inject(g, "ImportService", "JobManager")
    _inject(g, "JobManager", "ImportService")
    [r] = find_refactorings(g)
    assert r.kind == "break_cycle" and "JobManager → ImportService" in r.steps[0]
    assert "`runImport()`" in r.steps[0] and "src/JobManager.java:80" in r.steps[0]
    # plain classes: a design problem, not a startup failure
    assert [i.kind for i in find_issues(g)] == []


def test_cycle_between_spring_beans_is_also_an_issue() -> None:
    g = CodeGraph.empty("p")
    _n(g, "A", "service", annotations=["Service"])
    _n(g, "B", "service", annotations=["Service"])
    _inject(g, "A", "B")
    _inject(g, "B", "A")
    assert [i.kind for i in find_issues(g)] == ["dependency_cycle"]
    [r] = find_refactorings(g)
    assert "could not read" in r.steps[0]  # no use data: claim nothing about calls
    g.nodes["x.A"].metadata["dependency_use"] = {"methods": {}, "calls": {}, "unused": ["B"]}
    g.nodes["x.B"].metadata["dependency_use"] = {"methods": {}, "calls": {"A": {"methods": ["x"], "line": 3, "sites": 4}}}
    [r] = [x for x in find_refactorings(g) if x.kind == "break_cycle"]
    assert "nothing in A uses it" in r.steps[0] and r.effort == "small"


def test_controller_with_repository_points_at_the_service_that_owns_it() -> None:
    g = CodeGraph.empty("p")
    _n(g, "AuthController", "controller", use={"calls": {"BusinessRepository": {
        "methods": ["findByEmail", "save"], "line": 87, "sites": 2}}})
    _n(g, "BusinessRepository", "repository")
    _n(g, "BusinessService", "service")
    _inject(g, "AuthController", "BusinessRepository")
    _inject(g, "BusinessService", "BusinessRepository")
    [r] = find_refactorings(g)
    assert r.kind == "wrong_layer" and r.steps[0].startswith("BusinessService already uses BusinessRepository")
    assert "`findByEmail()`, `save()`" in r.steps[0]
    assert "src/AuthController.java:87" in r.request()


def test_unused_dependency() -> None:
    g = CodeGraph.empty("p")
    _n(g, "S", "service", use={"unused": ["AuditService"]})
    [r] = find_refactorings(g)
    assert r.kind == "unused_dependency" and "never uses it" in r.title


def test_split_only_when_methods_use_separate_dependencies() -> None:
    g = CodeGraph.empty("p")
    deps = [f"D{i}" for i in range(9)]
    for d in deps:
        _n(g, d, "repository")
        _inject(g, "Big", d) if False else None
    _n(g, "BigService", "service", use={"methods": {
        "createOrder": ["D0", "D1", "D8"], "cancelOrder": ["D0", "D2", "D8"],
        "sendInvoice": ["D3", "D4", "D8"], "emailInvoice": ["D4", "D5", "D8"],
        "audit": ["D6", "D7", "D8"], "auditAll": ["D6", "D8"], "BigService": ["D1", "D3", "D6"],
        "ngOnInit": ["D0", "D3"]}})
    for d in deps:
        _inject(g, "BigService", d)
    [r] = find_refactorings(g)
    assert r.kind == "split_class" and "3 groups" in r.title
    assert any("D8" in s and "share" in s for s in r.steps)  # used by every method: not a reason to split
    assert any("`cancelOrder()`, `createOrder()`" in s for s in r.steps)

    cohesive = CodeGraph.empty("p")
    for d in deps:
        _n(cohesive, d, "repository")
    _n(cohesive, "BigService", "service", use={"methods": {"a": deps[:5], "b": deps[4:]}})
    for d in deps:
        _inject(cohesive, "BigService", d)
    assert find_refactorings(cohesive) == []


def test_http_in_a_component_points_at_the_service_for_that_api() -> None:
    g = CodeGraph.empty("p")
    _n(g, "SignupComponent", "component", lang="typescript", api_calls=["/api/business/register"],
       call_details=[{"path": "/api/business/register", "method": "POST", "line": 41}])
    _n(g, "BusinessApiService", "service", lang="typescript", api_calls=["/api/business/{*}"])
    [r] = find_refactorings(g)
    assert r.kind == "http_in_component" and "BusinessApiService, which already calls the same API" in r.steps[0]


def test_http_owner_needs_more_than_api() -> None:
    g = CodeGraph.empty("p")
    _n(g, "ReportComponent", "component", lang="typescript",
       call_details=[{"path": "/api/reports/monthly", "method": "GET", "line": 12, "code": "url"}])
    _n(g, "GenericApiService", "service", lang="typescript", api_calls=["/api/{*}"])
    [r] = find_refactorings(g)
    assert "a new service" in r.steps[0]


def test_old_graph_is_flagged() -> None:
    from codemind.analysis.refactor import use_data_missing

    g = CodeGraph.empty("p")
    _n(g, "A", "service")
    assert use_data_missing(g)
    g.nodes["x.A"].metadata["dependency_use"] = {"methods": {}, "calls": {}}
    assert not use_data_missing(g)
