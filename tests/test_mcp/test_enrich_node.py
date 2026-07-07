"""Tests for tool_enrich_node MCP tool."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from codemind.core.graph import CodeGraph, GraphNode
from codemind.mcp.tools import tool_enrich_node


# ── Helpers ────────────────────────────────────────────────────────────────────


def _make_graph(tmp_path: Path) -> tuple[CodeGraph, Path]:
    """Return a graph with one node and a .codemind/ dir."""
    graph = CodeGraph(project="test", scanned_at="2026-01-01T00:00:00")
    graph.add_node(GraphNode(
        id="com.app.service.EmailService",
        name="EmailService",
        type="service",
        language="java",
        package="com.app.service",
        file="src/EmailService.java",
    ))
    codemind_dir = tmp_path / ".codemind"
    codemind_dir.mkdir()
    # Save graph.json so GraphStore can reload it
    graph_path = codemind_dir / "graph.json"
    graph_path.write_text(
        json.dumps({"project": "test", "scanned_at": "2026-01-01T00:00:00",
                    "languages": [], "frameworks": [], "nodes": {}, "edges": []}),
        encoding="utf-8",
    )
    return graph, codemind_dir


# ── Tests ─────────────────────────────────────────────────────────────────────


class TestToolEnrichNode:
    def test_saves_notes_to_node_metadata(self, tmp_path: Path) -> None:
        graph, codemind_dir = _make_graph(tmp_path)
        result = tool_enrich_node(graph, codemind_dir, "EmailService", "Sends via SMTP port 587")
        node = graph.nodes["com.app.service.EmailService"]
        assert node.metadata["ai_notes"] == "Sends via SMTP port 587"

    def test_returns_confirmation_message(self, tmp_path: Path) -> None:
        graph, codemind_dir = _make_graph(tmp_path)
        result = tool_enrich_node(graph, codemind_dir, "EmailService", "Some notes")
        assert "EmailService" in result
        assert "✓" in result

    def test_persists_to_graph_json(self, tmp_path: Path) -> None:
        graph, codemind_dir = _make_graph(tmp_path)
        tool_enrich_node(graph, codemind_dir, "EmailService", "Important notes")
        saved = json.loads((codemind_dir / "graph.json").read_text(encoding="utf-8"))
        node_data = saved["nodes"]["com.app.service.EmailService"]
        assert node_data["metadata"]["ai_notes"] == "Important notes"

    def test_component_not_found_returns_error(self, tmp_path: Path) -> None:
        graph, codemind_dir = _make_graph(tmp_path)
        result = tool_enrich_node(graph, codemind_dir, "NonExistentService", "notes")
        assert "not found" in result.lower()

    def test_component_not_found_suggests_find_components(self, tmp_path: Path) -> None:
        graph, codemind_dir = _make_graph(tmp_path)
        result = tool_enrich_node(graph, codemind_dir, "Ghost", "notes")
        assert "find_components" in result

    def test_overwrites_existing_notes(self, tmp_path: Path) -> None:
        graph, codemind_dir = _make_graph(tmp_path)
        tool_enrich_node(graph, codemind_dir, "EmailService", "First notes")
        tool_enrich_node(graph, codemind_dir, "EmailService", "Updated notes")
        node = graph.nodes["com.app.service.EmailService"]
        assert node.metadata["ai_notes"] == "Updated notes"

    def test_resolve_by_simple_name(self, tmp_path: Path) -> None:
        graph, codemind_dir = _make_graph(tmp_path)
        result = tool_enrich_node(graph, codemind_dir, "EmailService", "Found by simple name")
        assert "not found" not in result.lower()

    def test_resolve_by_qualified_id(self, tmp_path: Path) -> None:
        graph, codemind_dir = _make_graph(tmp_path)
        result = tool_enrich_node(
            graph, codemind_dir,
            "com.app.service.EmailService", "Found by qualified ID"
        )
        assert "not found" not in result.lower()
