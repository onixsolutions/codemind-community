"""The path between two components and the flow of a request, read from the graph's links."""

from __future__ import annotations

import json
import re
from pathlib import Path

from typer.testing import CliRunner

from codemind.analysis.paths import find_path, request_flow, role, same_name
from codemind.cli import app
from codemind.core.graph import CodeGraph, GraphEdge, GraphNode
from codemind.graph.store import GraphStore

LIST, WEB, CTL, SVC, REPO, ENT = "w.OrderList", "w.OrderApi", "c.OrderController", "c.OrderService", \
    "c.OrderRepository", "c.Order"


def _graph(evidence: bool = True) -> CodeGraph:
    g = CodeGraph.empty("shop")
    rows = [
        (LIST, "OrderList", "component", "typescript", "web/order-list.component.ts"),
        (WEB, "OrderApi", "service", "typescript", "web/order.api.ts"),
        (CTL, "OrderController", "controller", "java", "api/OrderController.java"),
        (SVC, "OrderService", "service", "java", "api/OrderService.java"),
        (REPO, "OrderRepository", "repository", "java", "api/OrderRepository.java"),
        (ENT, "Order", "entity", "java", "api/Order.java"),
        ("c.Audit", "Audit", "service", "java", "api/Audit.java"),
        ("c.Mailer", "Mailer", "service", "java", "api/Mailer.java"),
        ("c.Island", "Island", "class", "java", "api/Island.java"),
        ("w.Other", "OtherApi", "service", "typescript", "web/other.api.ts"),
        ("c.OtherController", "OtherController", "controller", "java", "api/OtherController.java"),
        ("c.Util", "Util", "class", "java", "api/Util.java"),
    ]
    for node_id, name, kind, lang, file in rows:
        g.add_node(GraphNode(id=node_id, name=name, type=kind, language=lang, package="", file=file))
    meta = {"via": "http_route", "evidence": [{
        "call": "/api/orders", "call_method": "GET", "call_line": 12, "code": "this.url",
        "route": "/api/orders", "route_method": "GET", "route_line": 30}]} if evidence else {}
    for s, t, kind, m in [
        (LIST, WEB, "injects", {}), (WEB, CTL, "cross_layer", meta), (CTL, SVC, "injects", {}),
        (CTL, SVC, "calls", {"method": "findAll"}), (SVC, REPO, "injects", {}), (REPO, ENT, "calls", {}),
        (SVC, "c.Audit", "injects", {}), ("c.Audit", "c.Mailer", "injects", {}),
        (LIST, "w.Other", "injects", {}), ("w.Other", "c.OtherController", "cross_layer", {}),
        ("c.Util", ENT, "imports", {}),
    ]:
        g.add_edge(GraphEdge(s, t, kind, meta=m))
    return g


def _project(tmp_path: Path) -> Path:
    (tmp_path / ".codemind").mkdir()
    (tmp_path / ".codemind" / "config.yml").write_text("project:\n  name: shop\n", encoding="utf-8")
    GraphStore().save(_graph(), tmp_path / ".codemind")
    return tmp_path


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


# ── path ─────────────────────────────────────────────────────────────────────


def test_path_is_the_shortest_chain_with_kind_and_evidence() -> None:
    result = find_path(_graph(), LIST, REPO)
    assert result["found"] and not result["used_imports"]
    assert [h["to"]["name"] for h in result["hops"]] == ["OrderApi", "OrderController", "OrderService", "OrderRepository"]
    cross = result["hops"][1]["links"][0]
    assert cross["kind"] == "cross_layer" and cross["evidence"]["calls"][0] == {
        "call_method": "GET", "call": "/api/orders", "call_file": "web/order.api.ts", "call_line": 12,
        "route_method": "GET", "route": "/api/orders", "route_file": "api/OrderController.java", "route_line": 30}
    kinds = {link["kind"]: link for link in result["hops"][2]["links"]}     # every link of a hop is listed
    assert set(kinds) == {"injects", "calls"} and kinds["calls"]["evidence"]["method"] == "findAll"


def test_path_works_against_the_arrows_and_says_which_way_each_points() -> None:
    result = find_path(_graph(), REPO, LIST)                # from the data up to the screen
    assert [h["to"]["name"] for h in result["hops"]] == ["OrderService", "OrderController", "OrderApi", "OrderList"]
    first = result["hops"][0]
    assert first["from"]["name"] == "OrderRepository"
    assert first["links"][0]["source"] == "OrderService" and first["links"][0]["target"] == "OrderRepository"


def test_no_path_is_reported_as_not_found_not_as_an_error() -> None:
    result = find_path(_graph(), "c.Island", CTL)
    assert result == {"found": False, "from": result["from"], "to": result["to"], "hops": [], "used_imports": False}


def test_imports_are_used_only_when_nothing_else_connects() -> None:
    result = find_path(_graph(), "c.Util", REPO)
    assert result["found"] and result["used_imports"]
    assert [link["kind"] for link in result["hops"][0]["links"]] == ["imports"]
    assert not find_path(_graph(), LIST, ENT)["used_imports"]


def test_a_link_from_an_older_scan_says_its_evidence_is_missing() -> None:
    hop = find_path(_graph(evidence=False), WEB, CTL)["hops"][0]
    assert hop["links"][0]["evidence"] == {"recorded": False}


def test_same_name_lists_the_other_candidates() -> None:
    g = _graph()
    g.add_node(GraphNode(id="w.OrderService", name="OrderService", type="service", language="typescript",
                         package="", file="web/order.service.ts"))
    assert [n.id for n in same_name(g, g.nodes[SVC])] == ["w.OrderService"]
    assert same_name(g, g.nodes[CTL]) == []


# ── request flow ─────────────────────────────────────────────────────────────


def _names(flow: dict) -> dict[str, list[str]]:
    return {r: [c["name"] for c in refs] for r, refs in flow["columns"].items()}


def test_roles_match_the_columns_of_the_page() -> None:
    g = _graph()
    assert [role(g.nodes[i]) for i in (LIST, WEB, CTL, SVC, REPO, ENT, "c.Island")] == \
        ["ui", "fe", "ctl", "svc", "repo", "ent", "other"]


def test_flow_from_a_controller_goes_up_to_the_screen_and_down_to_the_data() -> None:
    flow = request_flow(_graph(), [CTL])
    assert _names(flow) == {
        "ui": ["OrderList"], "fe": ["OrderApi"], "ctl": ["OrderController"],
        "svc": ["Audit", "OrderService"],            # one hop inside the service layer, not two (no Mailer)
        "other": [], "repo": ["OrderRepository"], "ent": ["Order"]}
    assert flow["urls"] == [{"method": "GET", "path": "/api/orders", "callers": ["OrderApi"],
                             "handlers": ["OrderController"]}]
    assert "not for one endpoint" in flow["notes"][0] and not flow["capped"]


def test_flow_from_a_screen_follows_everything_it_calls() -> None:
    names = _names(request_flow(_graph(), [LIST]))
    assert names["fe"] == ["OrderApi", "OtherApi"] and names["ctl"] == ["OrderController", "OtherController"]


def test_flow_for_an_endpoint_keeps_other_endpoints_out() -> None:
    names = _names(request_flow(_graph(), [WEB], down_from=[CTL]))
    assert names["ui"] == ["OrderList"] and names["ctl"] == ["OrderController"]
    assert "OtherApi" not in names["fe"]


def test_flow_says_when_urls_were_not_recorded() -> None:
    flow = request_flow(_graph(evidence=False), [CTL])
    assert flow["urls"] == [] and "no recorded call and route" in flow["notes"][1]


def test_flow_steps_across_interfaces_the_way_real_spring_code_is_wired() -> None:
    """Found on a real project: the controller injects an interface, the Impl implements it, and
    the Impl injects repository interfaces that other classes implement. Entities have no link."""
    g = CodeGraph.empty("clinic")
    for node_id, name, kind in [
        ("c.OwnerController", "OwnerController", "controller"), ("c.ClinicService", "ClinicService", "interface"),
        ("c.ClinicServiceImpl", "ClinicServiceImpl", "service"), ("c.OwnerRepository", "OwnerRepository", "interface"),
        ("c.JpaOwnerRepository", "JpaOwnerRepository", "repository"), ("c.Owner", "Owner", "entity"),
    ]:
        g.add_node(GraphNode(id=node_id, name=name, type=kind, language="java", package="c", file=f"{name}.java"))
    for s, t, kind in [
        ("c.OwnerController", "c.ClinicService", "injects"), ("c.ClinicServiceImpl", "c.ClinicService", "implements"),
        ("c.ClinicServiceImpl", "c.OwnerRepository", "injects"), ("c.JpaOwnerRepository", "c.OwnerRepository", "implements"),
    ]:
        g.add_edge(GraphEdge(s, t, kind))
    down = _names(request_flow(g, ["c.OwnerController"]))
    assert down["svc"] == ["ClinicServiceImpl"] and down["repo"] == ["JpaOwnerRepository"]
    assert down["other"] == ["ClinicService", "OwnerRepository"]
    assert down["ent"] == []                       # no link leads to the entity: not reached, and the note says so
    assert "not proof" in request_flow(g, ["c.OwnerController"])["notes"][1]
    up = _names(request_flow(g, ["c.JpaOwnerRepository"]))       # from the data back up to the controller
    assert up["ctl"] == ["OwnerController"] and up["svc"] == ["ClinicServiceImpl"]


# ── the command, the tool and the page ───────────────────────────────────────


def test_path_command(tmp_path: Path) -> None:
    root = _project(tmp_path)
    result = CliRunner().invoke(app, ["path", "OrderList", "OrderRepository", "--path", str(root)])
    text = _flat(result.stdout)
    assert result.exit_code == 0 and "OrderList to OrderRepository: 4 links" in text
    assert "cross-layer OrderApi → OrderController" in text and "web/order.api.ts:12" in text
    assert "calls findAll()" in text
    back = _flat(CliRunner().invoke(app, ["path", "OrderRepository", "OrderList", "--path", str(root)]).stdout)
    assert "↑ injects OrderService → OrderRepository" in back


def test_path_command_json_and_misses(tmp_path: Path) -> None:
    root = _project(tmp_path)
    data = json.loads(CliRunner().invoke(app, ["path", "OrderList", "Order", "--json", "--path", str(root)]).stdout)
    assert data["ok"] and data["found"] and data["length"] == 5 and data["hops"][0]["links"][0]["kind"] == "injects"
    none = CliRunner().invoke(app, ["path", "Island", "OrderController", "--path", str(root)])
    assert none.exit_code == 0 and "No path between" in none.stdout
    assert "not in the graph" in _flat(none.stdout) and "run time" in _flat(none.stdout)   # could not tell, not "unrelated"
    as_json = json.loads(CliRunner().invoke(
        app, ["path", "Island", "OrderController", "--json", "--path", str(root)]).stdout)
    assert as_json["ok"] and as_json["found"] is False and as_json["notes"]
    unknown = CliRunner().invoke(app, ["path", "Nope", "OrderController", "--path", str(root)])
    assert unknown.exit_code == 1 and "`Nope` is not in the graph" in unknown.stdout


def test_trace_request_carries_the_flow() -> None:
    from codemind.mcp.tools import tool_trace_request

    g = _graph()
    g.nodes[CTL].metadata = {"routes": ["/api/orders"]}
    g.nodes[WEB].metadata = {"api_calls": ["/api/orders"]}
    result = tool_trace_request(g, "/api/orders")
    layers = {r: [c["name"] for c in refs] for r, refs in result.data["flow"]["layers"].items()}
    assert layers["ui"] == ["OrderList"] and layers["repo"] == ["OrderRepository"] and layers["ent"] == ["Order"]
    assert "OtherApi" not in layers["fe"]
    assert "### Request flow (screen to data)" in str(result) and "Repositories: `OrderRepository`" in str(result)
    assert {"path", "matched_path", "backend", "frontend", "cross_layer"} <= set(result.data)   # nothing removed


def test_page_has_the_flow_view_and_the_path_action() -> None:
    from codemind.viewer import build_view_data, render_html

    html = render_html(build_view_data(_graph()))
    assert 'id="btnFlow"' in html and "function flowOf(" in html and "function findPath(" in html
    assert 'id="pathTo"' in html and "Path to…" in html and "data-flow=" in html
    assert "/^path=(.*?)&to=(.*)$/" in html and "/^flow=(.*)$/" in html     # both have a URL, so Back works
    assert "none reached from this chain" in html                          # an empty column says so, and no more
    assert "it is not proof that nothing is there" in html
    assert "This is not proof that they are unrelated" in html


def test_trace_request_lists_a_few_per_layer_and_gives_the_totals() -> None:
    """A hub class reaches dozens of classes; the tool result must not carry them all."""
    from codemind.mcp.tools import FLOW_LIST_LIMIT, tool_trace_request

    graph = _graph()
    graph.nodes[CTL].metadata = {"routes": ["/api/orders"]}
    graph.nodes[WEB].metadata = {"api_calls": ["/api/orders"]}
    for k in range(FLOW_LIST_LIMIT + 8):
        helper = f"shop.orders.Helper{k:02d}"
        graph.add_node(GraphNode(id=helper, name=f"Helper{k:02d}", type="class", language="java",
                                 package="", file=f"shop/orders/Helper{k:02d}.java"))
        graph.add_edge(GraphEdge(source=SVC, target=helper, kind="injects"))
    flow = tool_trace_request(graph, "/api/orders").data["flow"]
    assert len(flow["layers"]["other"]) == FLOW_LIST_LIMIT
    assert flow["totals"]["other"] >= FLOW_LIST_LIMIT + 8
