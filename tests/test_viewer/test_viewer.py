"""The graph page: one self-contained HTML file built from graph.json."""

from __future__ import annotations

import json
import re
from pathlib import Path

from typer.testing import CliRunner

from codemind.cli import app
from codemind.core.graph import CodeGraph, GraphEdge, GraphNode
from codemind.graph.store import GraphStore
from codemind.viewer import build_view_data, render_html, write_view
from codemind.viewer.render import MAX_GROUPS, _groups, _labels


def _graph() -> CodeGraph:
    g = CodeGraph.empty("shop")
    rows = [
        ("web/app/orders/order.service", "OrderService", "service", "typescript", "web/app/orders/order.service.ts"),
        ("web/app/orders/order-list.component", "OrderListComponent", "component", "typescript",
         "web/app/orders/order-list.component.ts"),
        ("com.shop.orders.OrderController", "OrderController", "controller", "java",
         "api/src/main/java/com/shop/orders/OrderController.java"),
        ("com.shop.orders.OrderService", "OrderService", "service", "java",
         "api/src/main/java/com/shop/orders/OrderService.java"),
        ("com.shop.orders.OrderRepository", "OrderRepository", "repository", "java",
         "api/src/main/java/com/shop/orders/OrderRepository.java"),
        ("com.shop.orders.Evil", "</script><script>alert(1)</script>", "class", "java",
         "api/src/main/java/com/shop/orders/Evil.java"),
    ]
    for node_id, name, kind, lang, file in rows:
        g.add_node(GraphNode(id=node_id, name=name, type=kind, language=lang, package="", file=file,
                             metadata={"routes": ["/api/orders"]} if kind == "controller" else {}))
    g.add_edge(GraphEdge("web/app/orders/order-list.component", "web/app/orders/order.service", "injects"))
    g.add_edge(GraphEdge("web/app/orders/order.service", "com.shop.orders.OrderController", "cross_layer"))
    g.add_edge(GraphEdge("com.shop.orders.OrderController", "com.shop.orders.OrderService", "injects"))
    g.add_edge(GraphEdge("com.shop.orders.OrderService", "com.shop.orders.OrderRepository", "injects"))
    g.add_edge(GraphEdge("com.shop.orders.OrderService", "JpaRepository", "implements"))  # not in graph
    return g


def _data_in(html: str) -> dict:
    raw = re.search(r"const DATA = (.*?);\n", html).group(1)
    return json.loads(raw)


def test_data_keeps_known_edges_only() -> None:
    data = build_view_data(_graph())
    assert data["stats"] == {"nodes": 6, "edges": 4, "by_kind": {"injects": 3, "cross_layer": 1}}
    names = [n[0] for n in data["nodes"]]
    assert {(names[s], names[t]) for s, t, _k in data["edges"]} >= {("OrderController", "OrderService")}
    assert data["nodes"][2][6] == {"routes": ["/api/orders"]}


def test_page_is_self_contained_and_safe() -> None:
    html = render_html(build_view_data(_graph()), focus="OrderController")
    assert not re.search(r'(src|href)\s*=\s*["\']?https?://', html)   # nothing loaded from the web
    assert "<script>alert(1)" not in html                           # a name cannot end the script
    data = _data_in(html)
    assert data["focus"] == "OrderController"
    assert "</script><script>alert(1)</script>" in [n[0] for n in data["nodes"]]


def test_write_view_replaces_the_file(tmp_path: Path) -> None:
    out = write_view(_graph(), tmp_path / ".codemind" / "graph.html")
    first = out.read_text(encoding="utf-8")
    write_view(_graph(), out, focus="OrderService")
    assert out.read_text(encoding="utf-8") != first
    assert not list(out.parent.glob(".*.tmp"))


def test_groups_split_deep_packages_and_stay_under_the_limit() -> None:
    files = [f"api/src/main/java/com/x/feature{i}/layer{j}/C{k}.java"
             for i in range(30) for j in range(4) for k in range(3)]
    files += [f"web/app/routes/page{i}/p.component.ts" for i in range(80)]
    groups = _groups(files)
    assert 10 < len(set(groups.values())) <= MAX_GROUPS
    # Deep Java packages are split below the common prefix, not lumped together.
    assert len({g for f, g in groups.items() if f.startswith("api/")}) > 3


def test_labels_are_unique_and_short() -> None:
    labels = _labels(["a/company/data/repository", "a/product/data/repository", "web/app/routes", "x/…"])
    assert len(set(labels)) == 4
    assert labels[2] == "web/routes"
    assert labels[3] == "x (other folders)"


class TestViewCommand:
    def _project(self, tmp_path: Path) -> Path:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        (codemind_dir / "config.yml").write_text("project:\n  name: shop\n", encoding="utf-8")
        GraphStore().save(_graph(), codemind_dir)
        return tmp_path

    def test_writes_and_opens_the_page(self, tmp_path: Path, _no_real_browser) -> None:
        project = self._project(tmp_path)
        result = CliRunner().invoke(app, ["view", "OrderController", "--path", str(project)])
        assert result.exit_code == 0, result.output
        page = project / ".codemind" / "graph.html"
        assert _data_in(page.read_text(encoding="utf-8"))["focus"] == "OrderController"
        assert _no_real_browser == [page.resolve().as_uri()]

    def test_unknown_component_falls_back_to_the_overview(self, tmp_path: Path, _no_real_browser) -> None:
        project = self._project(tmp_path)
        out = tmp_path / "docs" / "arch.html"
        result = CliRunner().invoke(
            app, ["view", "Nope", "--path", str(project), "--output", str(out), "--no-open"])
        assert result.exit_code == 0, result.output
        assert _data_in(out.read_text(encoding="utf-8"))["focus"] == ""
        assert _no_real_browser == []


def test_mcp_tool(tmp_path: Path, _no_real_browser) -> None:
    from codemind.mcp.tools import tool_view_graph

    result = tool_view_graph(_graph(), tmp_path, "OrderRepository")
    assert result.data["ok"] and result.data["component"] == "OrderRepository"
    assert Path(result.data["file"]).exists() and result.data["opened"] is True
    missing = tool_view_graph(_graph(), tmp_path, "Nope", open_browser=False)
    assert missing.data["component"] is None and "not in the graph" in missing.data["message"]


def test_link_evidence_reaches_the_page() -> None:
    g = _graph()
    for e in g.edges:
        if e.kind == "cross_layer":
            e.meta = {"via": "http_route", "evidence": [{
                "call": "/api/orders", "call_method": "GET", "call_line": 12, "code": "this.url",
                "route": "/api/orders", "route_method": "GET", "route_line": 30}]}
    data = build_view_data(g)
    [(index, ev)] = list(data["evidence"].items())
    assert data["kinds"][data["edges"][int(index)][2]] == "cross_layer"
    assert ev["has_evidence"] and ev["items"] == [["GET", "/api/orders", 12, "this.url", "GET", "/api/orders", 30]]


def test_links_from_an_old_graph_say_so() -> None:
    data = build_view_data(_graph())  # no evidence recorded on its links
    assert all(not ev["has_evidence"] for ev in data["evidence"].values())


def test_issues_reach_the_page_with_their_components() -> None:
    g = _graph()
    g.nodes["web/app/orders/order.service"].metadata = {
        "api_calls": ["/api/orders/{*}/archive"],
        "call_details": [{"path": "/api/orders/{*}/archive", "method": "POST", "line": 9, "code": "url"}]}
    data = build_view_data(g)
    names = [n[0] for n in data["nodes"]]
    [issue] = [i for i in data["issues"] if i["kind"] == "unmatched_call"]
    assert names[issue["nodes"][0]] == "OrderService"
    assert "web/app/orders/order.service.ts:9" in issue["request"]
    assert "blind_spots" in data


def test_refactorings_reach_the_page() -> None:
    g = _graph()
    data = build_view_data(g)
    assert isinstance(data["refactorings"], list)
    for r in data["refactorings"]:
        assert r["nodes"] and r["request"].startswith("Refactor:")
