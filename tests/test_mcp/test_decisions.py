"""Tests for record_decision / get_decisions core logic and MCP tool wrappers."""

from __future__ import annotations

from pathlib import Path

import pytest

from codemind.mcp.decisions import get_decisions, record_decision


# ── Helpers ────────────────────────────────────────────────────────────────────


def _make_codemind_dir(tmp_path: Path) -> Path:
    d = tmp_path / ".codemind"
    d.mkdir()
    return d


# ── TestRecordDecision ─────────────────────────────────────────────────────────


class TestRecordDecision:
    def test_creates_decisions_dir(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        assert not (codemind_dir / "decisions").exists()
        record_decision(codemind_dir, "Add alert", ["AlertService"], "Business need")
        assert (codemind_dir / "decisions").is_dir()

    def test_creates_markdown_file(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        path = record_decision(codemind_dir, "Add alert", ["AlertService"], "Business need")
        assert path.exists()
        assert path.suffix == ".md"

    def test_filename_format(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        path = record_decision(codemind_dir, "Add email alert", [], "Need it")
        # YYYY-MM-DD-HHMM-{slug}.md
        import re
        assert re.match(r"\d{4}-\d{2}-\d{2}-\d{4}-[\w-]+\.md", path.name)

    def test_content_has_summary(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        path = record_decision(codemind_dir, "My Summary", [], "Some reason")
        text = path.read_text(encoding="utf-8")
        assert "My Summary" in text
        assert "## Summary" in text

    def test_content_has_components(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        path = record_decision(codemind_dir, "Task", ["CompA", "CompB"], "Reason")
        text = path.read_text(encoding="utf-8")
        assert "## Components" in text
        assert "- CompA" in text
        assert "- CompB" in text

    def test_content_has_reason(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        path = record_decision(codemind_dir, "Task", [], "The business reason here")
        text = path.read_text(encoding="utf-8")
        assert "## Why" in text
        assert "The business reason here" in text

    def test_pattern_notes_omitted_ok(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        path = record_decision(codemind_dir, "Task", [], "Reason")
        text = path.read_text(encoding="utf-8")
        assert "## Pattern notes" not in text

    def test_pattern_notes_written(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        path = record_decision(
            codemind_dir, "Task", [], "Reason", pattern_notes="Followed KpiService pattern"
        )
        text = path.read_text(encoding="utf-8")
        assert "## Pattern notes" in text
        assert "Followed KpiService pattern" in text

    def test_no_tmp_file_leftover(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        record_decision(codemind_dir, "Task", [], "Reason")
        tmp_files = list((codemind_dir / "decisions").glob("*.tmp"))
        assert tmp_files == []

    def test_returns_path(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        result = record_decision(codemind_dir, "Task", [], "Reason")
        assert isinstance(result, Path)
        assert result.parent.name == "decisions"

    def test_empty_components_placeholder(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        path = record_decision(codemind_dir, "Task", [], "Reason")
        text = path.read_text(encoding="utf-8")
        assert "- (none specified)" in text


# ── TestGetDecisions ───────────────────────────────────────────────────────────


class TestGetDecisions:
    def test_empty_when_no_dir(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        # decisions/ does NOT exist
        result = get_decisions(codemind_dir)
        assert result == []

    def test_empty_when_dir_has_no_files(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        (codemind_dir / "decisions").mkdir()
        result = get_decisions(codemind_dir)
        assert result == []

    def test_most_recent_first(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        decisions_dir = codemind_dir / "decisions"
        decisions_dir.mkdir()
        # Write files with sortable names
        (decisions_dir / "2026-02-01-1000-alpha.md").write_text("alpha", encoding="utf-8")
        (decisions_dir / "2026-02-22-0900-beta.md").write_text("beta", encoding="utf-8")
        (decisions_dir / "2026-02-10-1200-gamma.md").write_text("gamma", encoding="utf-8")
        result = get_decisions(codemind_dir)
        assert result[0]["file"] == "2026-02-22-0900-beta.md"
        assert result[1]["file"] == "2026-02-10-1200-gamma.md"
        assert result[2]["file"] == "2026-02-01-1000-alpha.md"

    def test_limit_respected(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        decisions_dir = codemind_dir / "decisions"
        decisions_dir.mkdir()
        for i in range(10):
            (decisions_dir / f"2026-02-{i+1:02d}-0000-task-{i}.md").write_text(
                f"content {i}", encoding="utf-8"
            )
        result = get_decisions(codemind_dir, limit=3)
        assert len(result) == 3

    def test_content_matches_written_file(self, tmp_path: Path) -> None:
        codemind_dir = _make_codemind_dir(tmp_path)
        path = record_decision(codemind_dir, "Round-trip", ["CompX"], "Test reason")
        result = get_decisions(codemind_dir, limit=1)
        assert len(result) == 1
        assert result[0]["file"] == path.name
        assert "Round-trip" in result[0]["content"]


# ── TestToolFunctions ──────────────────────────────────────────────────────────


class TestToolFunctions:
    def _make_graph(self) -> object:
        """Build a minimal CodeGraph with one known node."""
        from codemind.core.graph import CodeGraph, GraphNode

        graph = CodeGraph.empty("test-project")
        node = GraphNode(
            id="com.app.kpi.KpiAlertService",
            name="KpiAlertService",
            type="service",
            language="java",
            package="com.app.kpi",
            file="src/main/java/com/app/kpi/KpiAlertService.java",
        )
        graph.add_node(node)
        return graph

    def test_tool_record_enriches_known(self, tmp_path: Path) -> None:
        from codemind.mcp.tools import tool_record_decision

        codemind_dir = _make_codemind_dir(tmp_path)
        graph = self._make_graph()
        result = tool_record_decision(
            graph, codemind_dir, "Add alert", ["KpiAlertService"], "Business need"
        )
        # Decision file should contain enriched component string
        decision_file = next((codemind_dir / "decisions").glob("*.md"))
        text = decision_file.read_text(encoding="utf-8")
        assert "KpiAlertService (service) — com.app.kpi" in text
        assert "Decision recorded:" in result

    def test_tool_record_marks_unknown_new(self, tmp_path: Path) -> None:
        from codemind.mcp.tools import tool_record_decision

        codemind_dir = _make_codemind_dir(tmp_path)
        graph = self._make_graph()
        tool_record_decision(
            graph, codemind_dir, "Add widget", ["UnknownWidget"], "Some reason"
        )
        decision_file = next((codemind_dir / "decisions").glob("*.md"))
        text = decision_file.read_text(encoding="utf-8")
        assert "UnknownWidget (new)" in text

    def test_tool_get_no_records_message(self, tmp_path: Path) -> None:
        from codemind.mcp.tools import tool_get_decisions

        codemind_dir = _make_codemind_dir(tmp_path)
        result = tool_get_decisions(codemind_dir)
        assert "No decisions recorded yet" in result
        assert "record_decision" in result
