"""Every MCP tool returns structured content that stands on its own.

Some clients show the model only the structured content and drop the text, so the data must
carry every fact and every instruction. These shapes are a public contract: tests here pin the
field names that tools and scripts rely on.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from mcp import types
from typer.testing import CliRunner

from codemind.cli import app
from codemind.core.graph import CodeGraph, GraphEdge, GraphNode
from codemind.graph.store import GraphStore
from codemind.mcp.server import _TOOLS, IndexingState, create_server

NODE_KEYS = {"id", "name", "type", "file"}


def _node(node_id: str, name: str, kind: str, language: str = "java", **extra) -> GraphNode:
    return GraphNode(id=node_id, name=name, type=kind, language=language,
                     package=node_id.rsplit(".", 1)[0], file=f"src/{name}.{language}", **extra)


@pytest.fixture
def codemind_dir(tmp_path: Path) -> Path:
    path = tmp_path / "proj" / ".codemind"
    path.mkdir(parents=True)
    return path


@pytest.fixture
def graph() -> CodeGraph:
    g = CodeGraph.empty("proj")
    g.add_node(_node("com.a.b.c.dept.DeptController", "DeptController", "controller",
                     metadata={"routes": ["/api/depts"]}))
    g.add_node(_node("com.a.b.c.dept.DeptService", "DeptService", "service",
                     methods=[f"method{i}" for i in range(30)]))
    g.add_node(_node("com.a.b.c.dept.DeptRepository", "DeptRepository", "repository"))
    g.add_node(_node("com.a.b.c.dept.Dept", "Dept", "entity"))
    g.add_node(_node("web.DeptApi", "DeptApi", "service", language="ts",
                     metadata={"api_calls": ["/api/depts"]}))
    g.add_edge(GraphEdge("com.a.b.c.dept.DeptController", "com.a.b.c.dept.DeptService", "injects"))
    g.add_edge(GraphEdge("com.a.b.c.dept.DeptService", "com.a.b.c.dept.DeptRepository", "injects"))
    g.add_edge(GraphEdge("web.DeptApi", "com.a.b.c.dept.DeptController", "cross_layer"))
    # A long chain of dependents on the repository: nothing may be cut off.
    previous = "com.a.b.c.dept.DeptService"
    for i in range(25):
        node_id = f"com.a.b.c.chain.Link{i}"
        g.add_node(_node(node_id, f"Link{i}", "service"))
        g.add_edge(GraphEdge(node_id, previous, "injects"))
        previous = node_id
    return g


def _call(server, name: str, arguments: dict) -> tuple[str, dict]:
    handler = server.request_handlers[types.CallToolRequest]
    request = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(name=name, arguments=arguments),
    )
    result = asyncio.run(handler(request)).root
    assert result.isError is False
    json.dumps(result.structuredContent)  # must be plain JSON
    return result.content[0].text, result.structuredContent


@pytest.fixture
def server(graph: CodeGraph, codemind_dir: Path):
    return create_server(graph, codemind_dir)


ARGUMENTS = {
    "get_connections": {"component": "DeptService"},
    "impact_analysis": {"component": "DeptRepository"},
    "find_components": {"query": "dept"},
    "find_for_task": {"description": "export dept report"},
    "get_pattern": {},
    "record_decision": {"summary": "s", "components": ["DeptService", "Brand"], "reason": "r"},
    "get_decisions": {},
    "trace_request": {"path": "/api/depts"},
    "enrich_node": {"component": "DeptService", "notes": "owns departments"},
    "index_file": {"path": "lib/a.dart"},
    "view_graph": {"component": "DeptService"},
    "find_issues": {},
    "add_component": {"name": "AuthService", "node_type": "service",
                      "file": "lib/auth.dart", "language": "dart"},
}


class TestEveryTool:
    def test_arguments_cover_every_tool(self) -> None:
        assert set(ARGUMENTS) == {t.name for t in _TOOLS}

    @pytest.mark.parametrize("name", sorted(ARGUMENTS))
    def test_returns_text_and_structured_content(self, server, codemind_dir: Path, name: str) -> None:
        (codemind_dir.parent / "lib").mkdir()
        (codemind_dir.parent / "lib" / "a.dart").write_text("class A {}", encoding="utf-8")
        text, data = _call(server, name, ARGUMENTS[name])
        assert text.strip()
        assert data["tool"] == name
        assert data["ok"] is True, data

    @pytest.mark.parametrize("name,arguments,error", [
        ("get_connections", {"component": "Nope"}, "not_found"),
        ("impact_analysis", {"component": "Nope"}, "not_found"),
        ("enrich_node", {"component": "Nope", "notes": "x"}, "not_found"),
        ("trace_request", {"path": "/api/nothing"}, "not_found"),
        ("index_file", {"path": "missing.dart"}, "file_not_found"),
        ("add_component", {"name": " ", "node_type": "service", "file": "a.dart",
                           "language": "dart"}, "invalid_input"),
        ("no_such_tool", {}, "unknown_tool"),
    ])
    def test_failures_say_what_went_wrong(self, server, name: str, arguments: dict, error: str) -> None:
        _, data = _call(server, name, arguments)
        assert data["ok"] is False
        assert data["error"] == error
        assert len(data["message"]) > 10
        assert "`" not in data["message"] and "*" not in data["message"]

    def test_empty_graph_is_reported(self, codemind_dir: Path) -> None:
        server = create_server(CodeGraph.empty("proj"), codemind_dir)
        for name, arguments in (("find_for_task", {"description": "x"}),
                                ("trace_request", {"path": "/api/x"}),
                                ("find_components", {"query": "anything"})):
            _, data = _call(server, name, arguments)
            assert data["ok"] is False and data["error"] == "empty_graph", name

    def test_a_crashing_tool_still_returns_structured_content(self, server, monkeypatch) -> None:
        def boom(*args, **kwargs):
            raise RuntimeError("disk on fire")

        monkeypatch.setattr("codemind.mcp.server.tool_get_pattern", boom)
        text, data = _call(server, "get_pattern", {})
        assert data == {"tool": "get_pattern", "ok": False, "error": "internal_error",
                        "message": "Tool get_pattern encountered an error: disk on fire"}
        assert "disk on fire" in text


class TestShapes:
    def test_get_connections(self, server) -> None:
        _, data = _call(server, "get_connections", {"component": "DeptService"})
        assert NODE_KEYS | {"language", "package", "annotations"} <= set(data["component"])
        assert len(data["component"]["methods"]) == 30  # not cut to ten
        assert set(data["injects"][0]) == NODE_KEYS  # list entries stay small
        assert [n["name"] for n in data["injects"]] == ["DeptRepository"]
        assert {n["name"] for n in data["injected_by"]} == {"DeptController", "Link0"}
        for key in ("calls", "implements", "called_by", "calls_backend", "called_by_frontend"):
            assert isinstance(data[key], list)
        assert data["extends"] is None

    def test_get_connections_includes_cross_layer(self, server) -> None:
        text, data = _call(server, "get_connections", {"component": "DeptController"})
        assert [n["name"] for n in data["called_by_frontend"]] == ["DeptApi"]
        assert "DeptApi" in text
        _, front = _call(server, "get_connections", {"component": "DeptApi"})
        assert [n["name"] for n in front["calls_backend"]] == ["DeptController"]

    def test_impact_is_complete_and_has_distances(self, server) -> None:
        text, data = _call(server, "impact_analysis", {"component": "DeptRepository"})
        assert data["direct_count"] == 1 and data["indirect_count"] == 26
        assert len(data["indirect"]) == 26
        assert data["direct"][0] == {**data["direct"][0], "name": "DeptService", "distance": 1}
        assert max(n["distance"] for n in data["indirect"]) == 26
        assert all(set(n) == NODE_KEYS | {"distance"} for n in data["indirect"])
        assert "truncated" not in data
        assert "Link24" in text and "not listed" not in text  # the markdown is complete too

    def test_a_huge_impact_is_bounded_but_counted_exactly(self, graph: CodeGraph) -> None:
        from codemind.mcp.tools import tool_impact_analysis

        limited = tool_impact_analysis(graph, "DeptRepository", max_items=5)
        assert limited.data["indirect_count"] == 26 and len(limited.data["indirect"]) == 5
        assert [n["distance"] for n in limited.data["indirect"]] == [2, 2, 3, 4, 5]  # nearest first
        assert limited.data["truncated"] is True and "--json" in limited.data["message"]
        assert "21 more not listed" in limited
        everything = tool_impact_analysis(graph, "DeptRepository", max_items=None)
        assert len(everything.data["indirect"]) == 26 and "truncated" not in everything.data

    def test_impact_with_no_dependents(self, server) -> None:
        _, data = _call(server, "impact_analysis", {"component": "Link24"})
        assert data["ok"] is True
        assert data["direct"] == [] and data["indirect"] == []
        assert "safe to change" in data["message"]

    def test_find_components_reports_the_total_before_the_cutoff(self, server) -> None:
        text, data = _call(server, "find_components", {"query": "service chain"})
        assert data["total_matches"] > len(data["results"]) == 20
        assert set(data["results"][0]) == NODE_KEYS | {"score", "reason", "method_count"}
        assert str(data["total_matches"]) in text

    def test_find_components_hands_over_unindexed_files(self, server, codemind_dir: Path, monkeypatch) -> None:
        monkeypatch.setenv("CODEMIND_ALL_TOOLS", "1")
        lib = codemind_dir.parent / "lib"
        lib.mkdir()
        (lib / "checkout_screen.dart").write_text("class CheckoutScreen {}", encoding="utf-8")
        _, data = _call(server, "find_components", {"query": "checkout screen"})
        assert data["results"] == []
        assert data["unindexed_files"] == [{"file": "lib/checkout_screen.dart", "language": "dart",
                                            "content": "class CheckoutScreen {}"}]
        assert "add_component" in data["message"]

    def test_find_for_task(self, server) -> None:
        _, data = _call(server, "find_for_task", {"description": "export dept report"})
        assert data["total_matches"] >= len(data["relevant"]) > 0
        assert isinstance(data["gaps"], list) and isinstance(data["suggested_insertions"], list)

    def test_get_pattern(self, server) -> None:
        _, data = _call(server, "get_pattern", {})
        assert data["domain"] == "dept"
        assert data["service"]["name"] == "DeptService"
        assert data["repository"]["name"] == "DeptRepository"
        assert isinstance(data["extras"], list)

    def test_trace_request(self, server) -> None:
        _, data = _call(server, "trace_request", {"path": "/api/depts"})
        assert data["backend"][0]["name"] == "DeptController"
        assert data["backend"][0]["route"] == "/api/depts"
        assert [d["name"] for d in data["backend"][0]["depends_on"]] == ["DeptService"]
        assert set(data["backend"][0]["depends_on"][0]) == NODE_KEYS
        assert data["frontend"][0]["name"] == "DeptApi"
        assert [(c["frontend"]["name"], c["backend"]["name"]) for c in data["cross_layer"]] == [
            ("DeptApi", "DeptController")]
        assert set(data["cross_layer"][0]["backend"]) == NODE_KEYS

    def test_decisions_round_trip(self, server) -> None:
        _, recorded = _call(server, "record_decision", ARGUMENTS["record_decision"])
        assert recorded["file"].endswith(".md")
        assert [(c["name"], c["new"]) for c in recorded["components"]] == [
            ("DeptService", False), ("Brand", True)]
        assert all(NODE_KEYS <= set(c) for c in recorded["components"])
        _, listed = _call(server, "get_decisions", {})
        assert listed["decisions"][0]["file"] == recorded["file"]
        assert "content" in listed["decisions"][0]

    def test_no_decisions_yet(self, server) -> None:
        _, data = _call(server, "get_decisions", {})
        assert data["decisions"] == [] and "record_decision" in data["message"]

    def test_index_file_carries_the_content_and_the_instructions(self, server, codemind_dir: Path) -> None:
        (codemind_dir.parent / "a.kt").write_text("class Cart", encoding="utf-8")
        _, data = _call(server, "index_file", {"path": "a.kt"})
        assert data["file"] == "a.kt" and data["language"] == "kotlin"
        assert data["content"] == "class Cart"
        assert "add_component" in data["message"]

    def test_add_component_and_enrich_node_return_the_component(self, server) -> None:
        _, added = _call(server, "add_component", ARGUMENTS["add_component"])
        assert added["component"]["name"] == "AuthService"
        assert added["component"]["file"] == "lib/auth.dart"
        _, enriched = _call(server, "enrich_node", {"component": "AuthService", "notes": "tokens"})
        assert enriched["component"]["ai_notes"] == "tokens"


class TestIndexingState:
    def test_first_scan_in_progress_is_in_the_data(self, graph: CodeGraph, codemind_dir: Path) -> None:
        server = create_server(graph, codemind_dir, IndexingState(active=True))
        text, data = _call(server, "get_pattern", {})
        assert data["indexing"]["status"] == "indexing"
        assert "again" in data["indexing"]["message"]
        assert "indexing" in text

    def test_no_indexing_key_once_the_graph_is_ready(self, graph: CodeGraph, codemind_dir: Path) -> None:
        server = create_server(graph, codemind_dir, IndexingState())
        assert "indexing" not in _call(server, "get_pattern", {})[1]


class TestCliJson:
    def _project(self, graph: CodeGraph, codemind_dir: Path) -> Path:
        GraphStore().save(graph, codemind_dir)
        (codemind_dir / "config.yml").write_text("project:\n  name: proj\n", encoding="utf-8")
        return codemind_dir.parent

    def test_impact_json_is_only_json(self, graph: CodeGraph, codemind_dir: Path) -> None:
        project = self._project(graph, codemind_dir)
        result = CliRunner().invoke(app, ["impact", "DeptRepository", "--json", "--path", str(project)])
        assert result.exit_code == 0, result.output
        data = json.loads(result.stdout)
        assert data["ok"] is True and data["indirect_count"] == 26

    def test_query_json(self, graph: CodeGraph, codemind_dir: Path) -> None:
        project = self._project(graph, codemind_dir)
        result = CliRunner().invoke(
            app, ["query", "", "--connections", "DeptService", "--json", "--path", str(project)])
        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout)["component"]["name"] == "DeptService"

    def test_not_found_exits_non_zero_with_json(self, graph: CodeGraph, codemind_dir: Path) -> None:
        project = self._project(graph, codemind_dir)
        result = CliRunner().invoke(app, ["impact", "Nope", "--json", "--path", str(project)])
        assert result.exit_code == 1
        assert json.loads(result.stdout)["error"] == "not_found"
