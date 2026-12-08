"""Issues found in the graph: each must be real, located, and come with a sensible fix.

Several tests pin false alarms found on real projects, so they stay fixed.
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from codemind.analysis import find_issues
from codemind.analysis.issues import blind_spots
from codemind.cli import app
from codemind.core.graph import CodeGraph, GraphEdge, GraphNode
from codemind.graph.store import GraphStore


def _ctl(g: CodeGraph, name: str, routes: list[tuple[str, str, int]], **kw) -> str:
    node_id = f"c.{name}"
    g.add_node(GraphNode(id=node_id, name=name, type="controller", language="java", package="c",
                         file=f"api/{name}.java", metadata={
                             "routes": list(dict.fromkeys(p for p, _m, _l in routes)),
                             "route_details": [{"path": p, "method": m, "line": ln} for p, m, ln in routes]},
                         **kw))
    return node_id


def _svc(g: CodeGraph, name: str, calls: list[tuple[str, str, int]]) -> str:
    node_id = f"w.{name}"
    g.add_node(GraphNode(id=node_id, name=name, type="service", language="typescript", package="",
                         file=f"web/{name}.ts", metadata={
                             "api_calls": [p for p, _m, _l in calls],
                             "call_details": [{"path": p, "method": m, "line": ln, "code": "url"}
                                              for p, m, ln in calls]}))
    return node_id


def _kinds(issues) -> list[str]:
    return [i.kind for i in issues]


def test_a_call_to_a_missing_route_is_reported_with_its_line() -> None:
    g = CodeGraph.empty("p")
    _ctl(g, "LogsController", [("/api/system/logs/running", "GET", 57), ("/api/system/logs", "*", 27)])
    _svc(g, "LogsService", [("/api/system/logs/daterange", "GET", 72), ("/api/system/logs/running", "GET", 60)])
    [issue] = [i for i in find_issues(g) if i.kind == "unmatched_call"]
    assert "/api/system/logs/daterange" in issue.title
    assert issue.locations[0] == {"component": "LogsService", "file": "web/LogsService.ts", "line": 72}
    assert issue.confidence == "high"


def test_a_near_miss_gets_a_did_you_mean() -> None:
    g = CodeGraph.empty("p")
    _ctl(g, "StatsController", [("/api/datasets/statistics", "GET", 88)])
    _svc(g, "StatsService", [("/api/datasets/statistic", "GET", 12)])
    [issue] = find_issues(g)
    assert "Did you mean `/api/datasets/statistics`" in issue.fix and "api/StatsController.java:88" in issue.fix


def test_no_suggestion_from_an_unrelated_resource() -> None:
    """Found on a real project: an action-plan call was pointed at the datasets controller."""
    g = CodeGraph.empty("p")
    _ctl(g, "DatasetController", [("/api/datasets/{*}/status", "GET", 136)])
    _svc(g, "ActionPlanService", [("/api/action-plans/{*}/status", "PUT", 108)])
    [issue] = find_issues(g)
    assert "Did you mean" not in issue.fix


def test_assets_and_partly_read_calls_are_not_issues() -> None:
    g = CodeGraph.empty("p")
    _ctl(g, "X", [("/api/x", "GET", 1)])
    _svc(g, "S", [("/assets/mocks/a.json", "GET", 1), ("/search", "GET", 2), ("/oauth/token", "POST", 3)])
    assert find_issues(g) == []
    assert blind_spots(g)["calls_not_fully_read"] == ["/search"]


def test_method_mismatch_points_at_the_route_that_takes_the_method() -> None:
    g = CodeGraph.empty("p")
    ctl = _ctl(g, "NotificationController", [("/api/notifications", "GET", 41), ("/api/notifications/{*}", "DELETE", 92)])
    svc = _svc(g, "NotificationService", [("/api/notifications", "DELETE", 204)])
    g.add_edge(GraphEdge(svc, ctl, "cross_layer", meta={"via": "http_route", "evidence": [{
        "call": "/api/notifications", "call_method": "DELETE", "call_line": 204, "code": "this.url",
        "route": "/api/notifications", "route_method": "GET", "route_line": 41}]}))
    [issue] = [i for i in find_issues(g) if i.kind == "method_mismatch"]
    assert issue.severity == "error"
    assert "accepts DELETE on `/api/notifications/{*}` (line 92)" in issue.fix
    assert "to GET" not in issue.fix  # never turn a write into a read


def test_no_mismatch_when_another_route_for_the_call_takes_its_method() -> None:
    """Found on a real project: POST /orders was compared with PUT /orders/{id}."""
    g = CodeGraph.empty("p")
    ctl = _ctl(g, "OrderController", [("/api/orders", "POST", 66), ("/api/orders/{*}", "PUT", 88)])
    svc = _svc(g, "OrderService", [("/api/orders", "POST", 36)])
    g.add_edge(GraphEdge(svc, ctl, "cross_layer", meta={"via": "http_route", "evidence": [
        {"call": "/api/orders", "call_method": "POST", "call_line": 36, "code": "",
         "route": "/api/orders", "route_method": "POST", "route_line": 66},
        {"call": "/api/orders", "call_method": "POST", "call_line": 36, "code": "",
         "route": "/api/orders/{*}", "route_method": "PUT", "route_line": 88}]}))
    assert "method_mismatch" not in _kinds(find_issues(g))


def test_duplicate_routes_but_not_an_inherited_override() -> None:
    g = CodeGraph.empty("p")
    _ctl(g, "AController", [("/api/things", "GET", 10)])
    _ctl(g, "BController", [("/api/things", "GET", 20)])
    _ctl(g, "AbstractBase", [("/{*}/assets", "GET", 52)])
    _ctl(g, "Child", [("/{*}/assets", "GET", 50)], superclass="AbstractBase")
    issues = [i for i in find_issues(g) if i.kind == "duplicate_route"]
    assert len(issues) == 1 and "AController" in issues[0].title and "BController" in issues[0].title


def test_circular_injection_is_reported_once_with_the_path() -> None:
    g = CodeGraph.empty("p")
    for name in ("A", "B", "C", "D"):
        g.add_node(GraphNode(id=f"x.{name}", name=name, type="service", language="java", package="x",
                             file=f"{name}.java", annotations=["Service"]))
    for s, t in (("A", "B"), ("B", "C"), ("C", "A"), ("C", "D")):
        g.add_edge(GraphEdge(f"x.{s}", f"x.{t}", "injects"))
    [issue] = [i for i in find_issues(g) if i.kind == "dependency_cycle"]
    assert issue.title == "Circular injection: A → B → C → A"


def test_uncalled_controller_is_informational_and_hedged() -> None:
    g = CodeGraph.empty("p")
    used = _ctl(g, "Used", [("/api/used", "GET", 1)])
    _ctl(g, "Unused", [("/api/unused", "GET", 1)])
    svc = _svc(g, "S", [("/api/used", "GET", 1)])
    g.add_edge(GraphEdge(svc, used, "cross_layer"))
    [issue] = [i for i in find_issues(g) if i.kind == "uncalled_controller"]
    assert issue.severity == "info" and issue.confidence == "check" and "mobile app" in issue.detail


def test_fix_request_is_ready_to_paste() -> None:
    g = CodeGraph.empty("p")
    _ctl(g, "X", [("/api/x", "GET", 1)])
    _svc(g, "S", [("/api/y/z", "GET", 7)])
    request = find_issues(g)[0].fix_request()
    assert "web/S.ts:7" in request and "Suggested fix:" in request


def test_command_and_tool(tmp_path: Path) -> None:
    from codemind.mcp.tools import tool_find_issues

    g = CodeGraph.empty("p")
    _ctl(g, "X", [("/api/x", "GET", 1)])
    _svc(g, "S", [("/api/y/z", "GET", 7)])
    (tmp_path / ".codemind").mkdir()
    (tmp_path / ".codemind" / "config.yml").write_text("project:\n  name: p\n", encoding="utf-8")
    GraphStore().save(g, tmp_path / ".codemind")
    result = CliRunner().invoke(app, ["issues", "--json", "--path", str(tmp_path)])
    data = json.loads(result.stdout)
    assert data["issues"][0]["kind"] == "unmatched_call" and "blind_spots" in data
    text = CliRunner().invoke(app, ["issues", "--path", str(tmp_path)]).stdout
    assert "web/S.ts:7" in text and "fix:" in text
    tool = tool_find_issues(g, "S")
    assert tool.data["total"] == 1 and tool.data["issues"][0]["locations"][0]["line"] == 7


def test_an_empty_list_says_when_the_link_checks_could_not_run() -> None:
    """Routes or calls written as plain functions are not read; that must not look like "all good"."""
    from codemind.analysis.issues import blind_spots, link_checks_not_run
    from codemind.core.graph import CodeGraph, GraphNode

    g = CodeGraph.empty("p")
    g.add_node(GraphNode(id="web/OrderList", name="OrderList", type="component", language="typescript",
                         package="web", file="web/OrderList.tsx", metadata={"api_calls": ["/api/orders"]}))
    assert "no HTTP routes" in link_checks_not_run(g) and "Express" in blind_spots(g)["link_checks_not_run"]
    g.add_node(GraphNode(id="api.OrderController", name="OrderController", type="controller", language="java",
                         package="api", file="api/OrderController.java", metadata={"routes": ["/api/orders"]}))
    assert link_checks_not_run(g) == ""
