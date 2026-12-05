"""The MCP server lists all 12 tools and dispatches each one."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from mcp import types

from codemind.core.graph import CodeGraph, GraphEdge, GraphNode
from codemind.mcp.server import _TOOLS, create_server

EXPECTED_TOOLS = {
    "get_connections", "impact_analysis", "find_components", "find_for_task",
    "get_pattern", "record_decision", "get_decisions", "trace_request",
    "enrich_node", "index_file", "add_component", "view_graph", "find_issues",
}


@pytest.fixture
def codemind_dir(tmp_path: Path) -> Path:
    path = tmp_path / "proj" / ".codemind"
    path.mkdir(parents=True)
    return path


@pytest.fixture
def graph() -> CodeGraph:
    g = CodeGraph.empty("proj")
    g.add_node(GraphNode(id="com.a.DeptController", name="DeptController", type="controller",
                         language="java", package="com.a", file="src/DeptController.java",
                         metadata={"routes": [{"method": "GET", "path": "/api/depts"}]}))
    g.add_node(GraphNode(id="com.a.DeptService", name="DeptService", type="service",
                         language="java", package="com.a", file="src/DeptService.java",
                         methods=["findAll"]))
    g.add_node(GraphNode(id="com.a.DeptRepository", name="DeptRepository", type="repository",
                         language="java", package="com.a", file="src/DeptRepository.java"))
    g.add_edge(GraphEdge("com.a.DeptController", "com.a.DeptService", "injects"))
    g.add_edge(GraphEdge("com.a.DeptService", "com.a.DeptRepository", "injects"))
    return g


def _call(server, name: str, arguments: dict) -> str:
    handler = server.request_handlers[types.CallToolRequest]
    request = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(name=name, arguments=arguments),
    )
    result = asyncio.run(handler(request))
    return result.root.content[0].text


class TestToolList:
    def test_exactly_the_documented_tools(self) -> None:
        assert {t.name for t in _TOOLS} == EXPECTED_TOOLS

    def test_server_lists_the_useful_ones(self, graph: CodeGraph, codemind_dir: Path, monkeypatch) -> None:
        monkeypatch.delenv("CODEMIND_ALL_TOOLS", raising=False)
        server = create_server(graph, codemind_dir)
        result = asyncio.run(server.request_handlers[types.ListToolsRequest](
            types.ListToolsRequest(method="tools/list")
        ))
        assert {t.name for t in result.root.tools} == {
            "get_connections", "impact_analysis", "trace_request", "find_components", "find_issues",
            "view_graph"}

    def test_all_tools_on_request(self, graph: CodeGraph, codemind_dir: Path, monkeypatch) -> None:
        monkeypatch.setenv("CODEMIND_ALL_TOOLS", "1")
        server = create_server(graph, codemind_dir)
        result = asyncio.run(server.request_handlers[types.ListToolsRequest](
            types.ListToolsRequest(method="tools/list")
        ))
        assert {t.name for t in result.root.tools} == EXPECTED_TOOLS

    def test_tool_definitions_stay_small(self) -> None:
        """They are sent to the model on every turn of every session, used or not."""
        import json

        from codemind.mcp.server import LISTED_TOOLS

        def size(tools):
            return sum(len(json.dumps({"name": t.name, "description": t.description,
                                       "inputSchema": t.inputSchema})) for t in tools)

        listed = size([t for t in _TOOLS if t.name in LISTED_TOOLS])
        assert listed < 3000, f"the tools offered by default grew to {listed} characters"
        assert size(_TOOLS) < 5500, "all tools together (CODEMIND_ALL_TOOLS=1) grew too large"

    def test_every_tool_has_a_description_and_object_schema(self) -> None:
        for tool in _TOOLS:
            assert len(tool.description or "") > 20, tool.name
            assert tool.inputSchema.get("type") == "object", tool.name


class TestDispatch:
    @pytest.fixture
    def server(self, graph: CodeGraph, codemind_dir: Path):
        return create_server(graph, codemind_dir)

    def test_get_connections(self, server) -> None:
        text = _call(server, "get_connections", {"component": "DeptService"})
        assert "DeptRepository" in text and "DeptController" in text

    def test_impact_analysis(self, server) -> None:
        assert "DeptController" in _call(server, "impact_analysis", {"component": "DeptService"})

    def test_find_components(self, server) -> None:
        assert "DeptService" in _call(server, "find_components", {"query": "dept"})

    def test_find_for_task(self, server) -> None:
        assert _call(server, "find_for_task", {"description": "list departments"})

    def test_get_pattern(self, server) -> None:
        assert _call(server, "get_pattern", {})

    def test_trace_request(self, server) -> None:
        assert _call(server, "trace_request", {"path": "/api/depts"})

    def test_record_then_get_decisions(self, server, codemind_dir: Path) -> None:
        _call(server, "record_decision", {
            "summary": "Cache department list",
            "components": ["DeptService"],
            "reason": "Called on every page load",
        })
        assert list((codemind_dir / "decisions").glob("*.md"))
        assert "Cache department list" in _call(server, "get_decisions", {"limit": 5})

    def test_enrich_node_persists_notes(self, server, graph: CodeGraph) -> None:
        _call(server, "enrich_node", {"component": "DeptService", "notes": "Hot path"})
        assert "Hot path" in str(graph.resolve("DeptService").metadata)

    def test_add_component_persists_node(self, server, graph: CodeGraph) -> None:
        _call(server, "add_component", {
            "name": "DeptScreen", "node_type": "component",
            "file": "lib/dept_screen.dart", "language": "dart",
        })
        assert graph.resolve("DeptScreen") is not None

    def test_index_file_reads_a_project_file(self, server, codemind_dir: Path) -> None:
        source = codemind_dir.parent / "lib" / "dept_screen.dart"
        source.parent.mkdir(parents=True)
        source.write_text("class DeptScreen {}\n", encoding="utf-8")
        assert "DeptScreen" in _call(server, "index_file", {"path": "lib/dept_screen.dart"})

    def test_unknown_component_is_reported_not_raised(self, server) -> None:
        assert _call(server, "get_connections", {"component": "Nope"})

    def test_a_failing_tool_returns_an_error_message(self, server, monkeypatch) -> None:
        import codemind.mcp.server as server_mod

        def boom(*args, **kwargs):
            raise RuntimeError("kaboom")

        monkeypatch.setattr(server_mod, "tool_get_connections", boom)
        text = _call(server, "get_connections", {"component": "DeptService"})
        assert "kaboom" in text
