"""Tests for Pro AI features — mocked Claude API, no real calls."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from codemind.core.graph import (
    CodeGraph,
    GraphEdge,
    GraphNode,
    EDGE_INJECTS,
    NODE_CONTROLLER,
    NODE_ENTITY,
    NODE_REPOSITORY,
    NODE_SERVICE,
)
from codemind.ai.pro_features import (
    _graph_summary,
    _cache_key,
    generate_review,
    generate_brief,
    predict_impact,
)


# ── Helpers ────────────────────────────────────────────────────────────────────


def _node(name: str, ntype: str = NODE_SERVICE, pkg: str = "com.example.kpi") -> GraphNode:
    return GraphNode(
        id=f"{pkg}.{name}",
        name=name,
        type=ntype,
        language="java",
        package=pkg,
        file=f"src/{name}.java",
    )


def _edge(src: GraphNode, tgt: GraphNode, kind: str = EDGE_INJECTS) -> GraphEdge:
    return GraphEdge(source=src.id, target=tgt.id, kind=kind)


def _make_graph() -> CodeGraph:
    g = CodeGraph.empty("kpi-system")
    svc = _node("KpiService", NODE_SERVICE)
    ctrl = _node("KpiController", NODE_CONTROLLER)
    repo = _node("KpiRepository", NODE_REPOSITORY)
    entity = _node("KpiEntity", NODE_ENTITY)
    g.add_node(svc)
    g.add_node(ctrl)
    g.add_node(repo)
    g.add_node(entity)
    g.add_edge(_edge(ctrl, svc))
    g.add_edge(_edge(svc, repo))
    return g


def _mock_response(text: str) -> MagicMock:
    block = MagicMock()
    block.text = text
    resp = MagicMock()
    resp.content = [block]
    return resp


# ── TestGraphSummary ───────────────────────────────────────────────────────────


class TestGraphSummary:
    def test_includes_project_name(self) -> None:
        g = _make_graph()
        summary = _graph_summary(g)
        assert "kpi-system" in summary

    def test_includes_node_count(self) -> None:
        g = _make_graph()
        summary = _graph_summary(g)
        assert str(len(g.nodes)) in summary

    def test_includes_type_breakdown(self) -> None:
        g = _make_graph()
        summary = _graph_summary(g)
        assert "service" in summary
        assert "controller" in summary

    def test_includes_key_components(self) -> None:
        g = _make_graph()
        summary = _graph_summary(g)
        assert "KpiService" in summary or "KpiController" in summary

    def test_empty_graph_does_not_crash(self) -> None:
        g = CodeGraph.empty("empty")
        summary = _graph_summary(g)
        assert "empty" in summary


# ── TestCacheKey ───────────────────────────────────────────────────────────────


class TestCacheKey:
    def test_same_payload_same_key(self) -> None:
        assert _cache_key("review", "hello") == _cache_key("review", "hello")

    def test_different_payload_different_key(self) -> None:
        assert _cache_key("review", "hello") != _cache_key("review", "world")

    def test_different_kind_different_key(self) -> None:
        assert _cache_key("review", "hello") != _cache_key("brief", "hello")

    def test_key_ends_with_md(self) -> None:
        assert _cache_key("review", "hello").endswith(".md")


# ── TestGenerateReview ─────────────────────────────────────────────────────────


class TestGenerateReview:
    def test_calls_claude_and_returns_content(self, tmp_path: Path) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        g = _make_graph()
        fake_review = "## Architecture Review\n\n### Strengths\n- Good layers."

        with patch("codemind.ai.pro_features._call_claude", return_value=fake_review):
            content, cached = generate_review(g, codemind_dir, "fake-key")

        assert content == fake_review
        assert cached is False

    def test_writes_review_md(self, tmp_path: Path) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        g = _make_graph()

        with patch("codemind.ai.pro_features._call_claude", return_value="Review content"):
            generate_review(g, codemind_dir, "fake-key")

        assert (codemind_dir / "REVIEW.md").exists()
        assert (codemind_dir / "REVIEW.md").read_text() == "Review content"

    def test_caches_result(self, tmp_path: Path) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        g = _make_graph()

        with patch("codemind.ai.pro_features._call_claude", return_value="Cached review") as mock_call:
            generate_review(g, codemind_dir, "fake-key")
            content, cached = generate_review(g, codemind_dir, "fake-key")

        # Claude should only be called once — second call hits cache
        assert mock_call.call_count == 1
        assert cached is True
        assert content == "Cached review"

    def test_force_bypasses_cache(self, tmp_path: Path) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        g = _make_graph()

        with patch("codemind.ai.pro_features._call_claude", return_value="Fresh review") as mock_call:
            generate_review(g, codemind_dir, "fake-key")
            content, cached = generate_review(g, codemind_dir, "fake-key", force=True)

        assert mock_call.call_count == 2
        assert cached is False

    def test_creates_ai_cache_dir(self, tmp_path: Path) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        g = _make_graph()

        with patch("codemind.ai.pro_features._call_claude", return_value="review"):
            generate_review(g, codemind_dir, "fake-key")

        assert (codemind_dir / "ai-cache").is_dir()


# ── TestGenerateBrief ──────────────────────────────────────────────────────────


class TestGenerateBrief:
    def test_calls_claude_and_returns_content(self, tmp_path: Path) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        g = _make_graph()

        with patch("codemind.ai.pro_features._call_claude", return_value="## Brief"):
            content, cached = generate_brief(g, codemind_dir, "fake-key")

        assert "## Brief" in content
        assert cached is False

    def test_writes_brief_md(self, tmp_path: Path) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        g = _make_graph()

        with patch("codemind.ai.pro_features._call_claude", return_value="Brief content"):
            generate_brief(g, codemind_dir, "fake-key")

        assert (codemind_dir / "BRIEF.md").exists()

    def test_caches_result(self, tmp_path: Path) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        g = _make_graph()

        with patch("codemind.ai.pro_features._call_claude", return_value="brief") as mock_call:
            generate_brief(g, codemind_dir, "fake-key")
            _, cached = generate_brief(g, codemind_dir, "fake-key")

        assert mock_call.call_count == 1
        assert cached is True

    def test_force_bypasses_cache(self, tmp_path: Path) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        g = _make_graph()

        with patch("codemind.ai.pro_features._call_claude", return_value="brief") as mock_call:
            generate_brief(g, codemind_dir, "fake-key")
            generate_brief(g, codemind_dir, "fake-key", force=True)

        assert mock_call.call_count == 2


# ── TestPredictImpact ──────────────────────────────────────────────────────────


class TestPredictImpact:
    def test_returns_ai_assessment_for_known_component(self) -> None:
        g = _make_graph()
        with patch("codemind.ai.pro_features._call_claude", return_value="## Impact\n🔴 HIGH"):
            result = predict_impact(g, "KpiRepository", "fake-key")
        assert "HIGH" in result or "Impact" in result

    def test_returns_not_found_for_unknown_component(self) -> None:
        g = _make_graph()
        result = predict_impact(g, "NonExistentComponent", "fake-key")
        assert "not found" in result.lower()

    def test_no_dependents_returns_safe_message(self) -> None:
        # KpiController has no IN edges — but it does have OUT edges
        # Create isolated node
        g = CodeGraph.empty("test")
        isolated = _node("IsolatedService", NODE_SERVICE)
        g.add_node(isolated)
        result = predict_impact(g, "IsolatedService", "fake-key")
        assert "safe" in result.lower() or "no dependents" in result.lower()

    def test_claude_not_called_for_unknown_component(self) -> None:
        g = _make_graph()
        with patch("codemind.ai.pro_features._call_claude") as mock_call:
            predict_impact(g, "Ghost", "fake-key")
        mock_call.assert_not_called()

    def test_claude_not_called_for_zero_impact(self) -> None:
        g = CodeGraph.empty("test")
        isolated = _node("Orphan", NODE_SERVICE)
        g.add_node(isolated)
        with patch("codemind.ai.pro_features._call_claude") as mock_call:
            predict_impact(g, "Orphan", "fake-key")
        mock_call.assert_not_called()
