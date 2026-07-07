"""Tests for AIEnricher CLAUDE.md context reading."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from codemind.ai.enricher import _read_claude_md, _MAX_CLAUDE_MD_LINES


class TestReadClaudeMd:
    def test_returns_empty_when_no_file(self, tmp_path: Path) -> None:
        assert _read_claude_md(tmp_path) == ""

    def test_returns_content_when_file_exists(self, tmp_path: Path) -> None:
        (tmp_path / "CLAUDE.md").write_text("# Project\nSpring Boot backend", encoding="utf-8")
        result = _read_claude_md(tmp_path)
        assert "Spring Boot" in result

    def test_truncates_to_max_lines(self, tmp_path: Path) -> None:
        lines = [f"line {i}" for i in range(_MAX_CLAUDE_MD_LINES + 20)]
        (tmp_path / "CLAUDE.md").write_text("\n".join(lines), encoding="utf-8")
        result = _read_claude_md(tmp_path)
        assert len(result.splitlines()) == _MAX_CLAUDE_MD_LINES

    def test_returns_empty_on_os_error(self, tmp_path: Path) -> None:
        with patch("builtins.open", side_effect=OSError("permission denied")):
            # Create file first so it "exists"
            (tmp_path / "CLAUDE.md").write_text("x", encoding="utf-8")
            # The read will use Path.read_text which we patch via the module
            with patch.object(Path, "read_text", side_effect=OSError):
                result = _read_claude_md(tmp_path)
        assert result == ""


class TestEnricherUsesClaудeMdContext:
    """Verify CLAUDE.md context is included in the message sent to Claude."""

    def test_claude_md_included_in_user_message(self, tmp_path: Path) -> None:
        from codemind.ai.enricher import AIEnricher
        from codemind.parser.gap_detector import GapResult

        (tmp_path / "CLAUDE.md").write_text(
            "# Project Context\nThis is a Spring Boot KPI system.", encoding="utf-8"
        )

        gap = GapResult(
            node_id="com.app.KpiService",
            node_name="KpiService",
            node_type="service",
            language="java",
            file_path="KpiService.java",
        )
        # Create a fake source file for the gap
        (tmp_path / "KpiService.java").write_text(
            "public class KpiService {}", encoding="utf-8"
        )

        captured: list[str] = []

        def fake_call_claude(self_inner, user_message: str) -> dict:
            captured.append(user_message)
            return {"edges": [], "rules": []}

        enricher = AIEnricher(api_key="test")
        with patch.object(AIEnricher, "_call_claude", fake_call_claude):
            from codemind.core.graph import CodeGraph
            graph = CodeGraph(project="test", scanned_at="2026-01-01")
            enricher.enrich([gap], graph, tmp_path)

        assert captured, "Claude was not called"
        assert "Spring Boot KPI system" in captured[0]
        assert "PROJECT CONTEXT" in captured[0]

    def test_no_claude_md_still_works(self, tmp_path: Path) -> None:
        from codemind.ai.enricher import AIEnricher
        from codemind.parser.gap_detector import GapResult

        gap = GapResult(
            node_id="com.app.OrderService",
            node_name="OrderService",
            node_type="service",
            language="java",
            file_path="OrderService.java",
        )
        (tmp_path / "OrderService.java").write_text(
            "public class OrderService {}", encoding="utf-8"
        )

        captured: list[str] = []

        def fake_call_claude(self_inner, user_message: str) -> dict:
            captured.append(user_message)
            return {"edges": [], "rules": []}

        enricher = AIEnricher(api_key="test")
        with patch.object(AIEnricher, "_call_claude", fake_call_claude):
            from codemind.core.graph import CodeGraph
            graph = CodeGraph(project="test", scanned_at="2026-01-01")
            enricher.enrich([gap], graph, tmp_path)

        assert captured
        assert "PROJECT CONTEXT" not in captured[0]
