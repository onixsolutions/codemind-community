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


# ── a graph from an older scan must not look clean ───────────────────────────


def _fresh_graph() -> CodeGraph:
    g = _graph()
    for node in g.nodes.values():
        node.metadata = {**(node.metadata or {}), "dependency_use": {"methods": {}, "calls": {}}}
    for e in g.edges:
        if e.kind == "cross_layer":
            e.meta = {"via": "http_route", "evidence": [{"call": "/api/orders", "route": "/api/orders"}]}
    return g


def test_an_old_graph_is_flagged_for_the_page() -> None:
    stale = build_view_data(_graph())["stale"]   # no dependency-use data, no link evidence
    assert stale == {"use_data_missing": True, "links": 1, "links_without_evidence": 1, "rescan_needed": True}


def test_a_current_graph_is_not_flagged() -> None:
    stale = build_view_data(_fresh_graph())["stale"]
    assert stale == {"use_data_missing": False, "links": 1, "links_without_evidence": 0, "rescan_needed": False}


def test_a_graph_without_frontend_links_is_judged_on_use_data_alone() -> None:
    g = _fresh_graph()
    g.edges = [e for e in g.edges if e.kind != "cross_layer"]
    stale = build_view_data(g)["stale"]
    assert stale["links"] == 0 and stale["rescan_needed"] is False


def test_page_has_the_rescan_banner_and_says_so_in_the_refactor_panel() -> None:
    html = render_html(build_view_data(_graph()))
    assert 'id="banner"' in html and "bannerClose" in html          # shown from DATA.stale, dismissible
    assert "This graph is from an older scan" in html
    assert "Most of this plan could not be worked out" in html
    assert "This is not a clean result" in html                     # never "nothing to suggest" on old data
    assert _data_in(html)["stale"]["rescan_needed"] is True


def test_legend_is_outside_the_drawing() -> None:
    html = render_html(build_view_data(_graph()))
    legend_css = re.search(r"\n\.legend \{[^}]*\}", html).group(0)
    assert "absolute" not in legend_css                              # it used to sit on top of the graph
    assert re.search(r'<div class="stagebar"><div class="legend" id="legend">', html)
    assert "placeLabels" in html                                     # overlapping folder names are hidden


def test_long_method_lists_say_how_many_are_left_out() -> None:
    from codemind.viewer.render import MAX_METHODS

    g = _graph()
    g.nodes["com.shop.orders.OrderService"].methods = [f"m{i}" for i in range(MAX_METHODS + 5)]
    data = build_view_data(g)
    row = next(n for n in data["nodes"] if n[0] == "OrderService" and n[2] == "java")
    assert len(row[5]) == MAX_METHODS and row[6]["methods_total"] == MAX_METHODS + 5
    short = next(n for n in data["nodes"] if n[0] == "OrderRepository")
    assert "methods_total" not in short[6]
    assert 'id="methodFilter"' in render_html(data)                  # long lists can be searched


# ── open in editor ───────────────────────────────────────────────────────────


def test_page_data_carries_the_project_folder_for_editor_links(tmp_path: Path) -> None:
    root = tmp_path / "My Project"                      # folder names with spaces are real
    root.mkdir()
    data = build_view_data(_graph(), root)
    assert data["root"] == root.resolve().as_posix()
    assert " " in data["root"] and "\\" not in data["root"]
    assert _data_in(render_html(data))["root"] == data["root"]


def test_no_folder_path_unless_asked() -> None:
    assert build_view_data(_graph())["root"] == ""


def test_page_knows_the_three_editors_and_remembers_the_choice() -> None:
    html = render_html(build_view_data(_graph()))
    for scheme in ('"vscode://file"', '"cursor://file"', '"idea://open?file="'):
        assert scheme in html
    assert 'localStorage.getItem("codemind.editor")' in html and 'localStorage.setItem("codemind.editor"' in html
    # Storage can be blocked for a page opened from disk: every use is inside try/catch.
    for line in html.splitlines():
        if "localStorage." in line:
            assert "try {" in line, line
    assert "Copy path" in html and "Copy location" in html   # the copy buttons stay


class TestEditorLinksFromTheCommand:
    def _project(self, tmp_path: Path) -> Path:
        root = tmp_path / "My Project"
        (root / ".codemind").mkdir(parents=True)
        (root / ".codemind" / "config.yml").write_text("project:\n  name: shop\n", encoding="utf-8")
        GraphStore().save(_graph(), root / ".codemind")
        return root

    def test_view_puts_the_project_folder_in_the_page(self, tmp_path: Path, _no_real_browser) -> None:
        project = self._project(tmp_path)
        out = tmp_path / "elsewhere" / "graph.html"     # the folder is the project's, not the page's
        result = CliRunner().invoke(app, ["view", "--path", str(project), "-o", str(out), "--no-open"])
        assert result.exit_code == 0, result.output
        assert _data_in(out.read_text(encoding="utf-8"))["root"] == project.resolve().as_posix()

    def test_a_page_to_share_leaves_it_out(self, tmp_path: Path, _no_real_browser) -> None:
        project = self._project(tmp_path)
        out = tmp_path / "share.html"
        result = CliRunner().invoke(
            app, ["view", "--path", str(project), "-o", str(out), "--no-open", "--no-editor-links"])
        assert result.exit_code == 0, result.output
        html = out.read_text(encoding="utf-8")
        assert _data_in(html)["root"] == "" and project.resolve().as_posix() not in html

    def test_mcp_tool_uses_the_project_folder(self, tmp_path: Path, _no_real_browser) -> None:
        from codemind.mcp.tools import tool_view_graph

        project = self._project(tmp_path)
        result = tool_view_graph(_graph(), project / ".codemind", open_browser=False)
        html = Path(result.data["file"]).read_text(encoding="utf-8")
        assert _data_in(html)["root"] == project.resolve().as_posix()


# ── the side panel never cuts text without saying so ─────────────────────────


def test_shortened_lists_carry_their_totals() -> None:
    from codemind.viewer.render import MAX_NOTE, MAX_PATHS

    g = _graph()
    g.nodes["com.shop.orders.OrderController"].metadata = {
        "routes": [f"/api/orders/r{i}" for i in range(MAX_PATHS + 3)], "ai_notes": "n" * (MAX_NOTE + 10)}
    g.nodes["web/app/orders/order.service"].metadata = {"api_calls": [f"/api/x/{i}" for i in range(MAX_PATHS + 7)]}
    data = build_view_data(g)
    ctl = next(n for n in data["nodes"] if n[0] == "OrderController")[6]
    assert len(ctl["routes"]) == MAX_PATHS and ctl["routes_total"] == MAX_PATHS + 3
    assert ctl["notes"].endswith("…") and len(ctl["notes"]) == MAX_NOTE + 1
    svc = next(n for n in data["nodes"] if n[0] == "OrderService" and n[2] == "typescript")[6]
    assert len(svc["calls"]) == MAX_PATHS and svc["calls_total"] == MAX_PATHS + 7
    html = render_html(data)
    assert "more ${what} not listed here" in html       # the page says what it leaves out


def test_long_names_wrap_inside_panel_rows() -> None:
    html = render_html(build_view_data(_graph()))
    assert re.search(r"aside li \.nm \{[^}]*min-width: 0[^}]*overflow-wrap: anywhere", html)
    assert '<span class="nm">${esc(N[i].name)}</span>' in html
