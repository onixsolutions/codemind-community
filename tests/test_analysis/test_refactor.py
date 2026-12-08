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
    _n(g, "B", "service")
    assert not use_data_missing(g)   # no class holds a dependency: nothing could be missing
    _inject(g, "A", "B")
    assert use_data_missing(g)
    g.nodes["x.A"].metadata["dependency_use"] = {"methods": {}, "calls": {}}
    assert not use_data_missing(g)


# ── modules ──────────────────────────────────────────────────────────────────


def _m(g: CodeGraph, package: str, name: str, type_: str, annotation: str = "Service", use=None) -> str:
    node_id = f"{package}.{name}"
    g.add_node(GraphNode(id=node_id, name=name, type=type_, language="java", package=package,
                         file=f"src/{package.replace('.', '/')}/{name}.java", annotations=[annotation], line=5,
                         metadata={"dependency_use": use or {"methods": {}, "calls": {}, "unused": []}}))
    return node_id


def _shop() -> CodeGraph:
    """Two feature modules, orders and billing, each with a service and a repository."""
    g = CodeGraph.empty("shop")
    _m(g, "shop.orders.repository", "OrderRepository", "repository", "Repository")
    _m(g, "shop.orders.service", "OrderService", "service",
       use={"methods": {}, "calls": {"OrderRepository": {"methods": ["save", "findById", "delete"], "line": 20, "sites": 3}}})
    _m(g, "shop.billing.repository", "InvoiceRepository", "repository", "Repository")
    _m(g, "shop.billing.service", "InvoiceService", "service")
    g.add_edge(GraphEdge("shop.orders.service.OrderService", "shop.orders.repository.OrderRepository", "injects"))
    g.add_edge(GraphEdge("shop.billing.service.InvoiceService", "shop.billing.repository.InvoiceRepository", "injects"))
    return g


def test_module_is_the_package_above_the_layer_folder() -> None:
    from codemind.analysis.refactor import module_of

    g = _shop()
    assert module_of(g.nodes["shop.orders.service.OrderService"]) == "shop.orders"
    assert module_of(g.nodes["shop.orders.repository.OrderRepository"]) == "shop.orders"


def test_repository_used_from_another_module_points_at_its_own_service() -> None:
    g = _shop()
    g.nodes["shop.billing.service.InvoiceService"].metadata["dependency_use"] = {
        "methods": {}, "unused": [], "calls": {"OrderRepository": {"methods": ["save"], "line": 31, "sites": 1}}}
    g.add_edge(GraphEdge("shop.billing.service.InvoiceService", "shop.orders.repository.OrderRepository", "injects"))
    found = [r for r in find_refactorings(g) if r.kind == "foreign_repository"]
    assert len(found) == 1
    r = found[0]
    assert r.title == "OrderRepository is used from outside its module by InvoiceService"
    assert "Ask OrderService instead" in r.steps[0] and "`save()`" in r.steps[0]
    assert r.evidence[0]["line"] == 31 and r.key == "foreign_repository:shop.orders.repository.OrderRepository"


def test_reading_another_modules_repository_is_the_mild_form() -> None:
    g = _shop()
    g.nodes["shop.billing.service.InvoiceService"].metadata["dependency_use"] = {
        "methods": {}, "unused": [], "calls": {"OrderRepository": {"methods": ["findById", "existsById"], "line": 31, "sites": 2}}}
    g.add_edge(GraphEdge("shop.billing.service.InvoiceService", "shop.orders.repository.OrderRepository", "injects"))
    r = next(r for r in find_refactorings(g) if r.kind == "foreign_repository")
    assert "is read from outside its module" in r.title and r.effort == "small" and "not urgent" in r.why


def test_foreign_repository_needs_an_owning_service_and_skips_unused_and_nested() -> None:
    g = _shop()
    # No service in the repository's own module uses it: nothing to point at, so nothing is said.
    _m(g, "shop.stock.repository", "StockRepository", "repository", "Repository")
    g.add_edge(GraphEdge("shop.billing.service.InvoiceService", "shop.stock.repository.StockRepository", "injects"))
    # A sub-package of the repository's module is the same family.
    _m(g, "shop.orders.export.service", "OrderExportService", "service")
    g.add_edge(GraphEdge("shop.orders.export.service.OrderExportService", "shop.orders.repository.OrderRepository", "injects"))
    # Injected but never used is the unused-dependency suggestion, not this one.
    _m(g, "shop.mail.service", "MailService", "service",
       use={"methods": {}, "calls": {}, "unused": ["OrderRepository"]})
    g.add_edge(GraphEdge("shop.mail.service.MailService", "shop.orders.repository.OrderRepository", "injects"))
    assert not [r for r in find_refactorings(g) if r.kind == "foreign_repository"]


def test_modules_that_depend_on_each_other_name_the_lighter_direction() -> None:
    g = _shop()
    _m(g, "shop.billing.service", "TaxService", "service")
    g.nodes["shop.orders.service.OrderService"].metadata["dependency_use"]["calls"].update(
        {"InvoiceService": {"methods": ["create", "cancel", "refund"], "line": 40, "sites": 5},
         "TaxService": {"methods": ["rate"], "line": 44, "sites": 2}})
    g.nodes["shop.billing.service.InvoiceService"].metadata["dependency_use"] = {
        "methods": {}, "unused": [], "calls": {"OrderService": {"methods": ["markPaid"], "line": 12, "sites": 1}}}
    g.add_edge(GraphEdge("shop.orders.service.OrderService", "shop.billing.service.InvoiceService", "injects"))
    g.add_edge(GraphEdge("shop.orders.service.OrderService", "shop.billing.service.TaxService", "injects"))
    g.add_edge(GraphEdge("shop.billing.service.InvoiceService", "shop.orders.service.OrderService", "injects"))
    found = [r for r in find_refactorings(g) if r.kind == "module_cycle"]
    assert len(found) == 1
    r = found[0]
    assert r.title == "Modules billing and orders depend on each other"
    assert "billing → orders: 1 link(s), against 2 the other way" in r.steps[0]
    assert "InvoiceService uses OrderService: calls `markPaid()`" in r.steps[1]
    assert r.key == "module_cycle:shop.billing+shop.orders"
    # The class cycle between the two services is reported too, first.
    assert [x.kind for x in find_refactorings(g)][0] == "break_cycle"


def test_one_direction_between_modules_is_fine_and_layer_first_projects_are_silent() -> None:
    from codemind.analysis.refactor import not_checked

    g = _shop()
    g.add_edge(GraphEdge("shop.orders.service.OrderService", "shop.billing.service.InvoiceService", "injects"))
    assert not [r for r in find_refactorings(g) if r.kind in ("module_cycle", "foreign_repository")]
    flat = CodeGraph.empty("flat")
    _m(flat, "shop.service", "OrderService", "service")
    _m(flat, "shop.repository", "OrderRepository", "repository", "Repository")
    flat.add_edge(GraphEdge("shop.service.OrderService", "shop.repository.OrderRepository", "injects"))
    assert not find_refactorings(flat)
    assert any("one module" in n for n in not_checked(flat))


def test_python_classes_are_reported_as_not_checked() -> None:
    from codemind.analysis.refactor import not_checked

    g = CodeGraph.empty("p")
    for name in ("OrderService", "OrderRepository"):
        g.add_node(GraphNode(id=f"app.{name}", name=name, type="service", language="python", package="app",
                             file=f"app/{name}.py"))
    g.add_edge(GraphEdge("app.OrderService", "app.OrderRepository", "injects"))
    notes = not_checked(g)
    assert any("1 python class(es)" in n and "Java and TypeScript only" in n for n in notes)
