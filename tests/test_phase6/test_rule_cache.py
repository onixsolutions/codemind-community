"""Tests for rule_cache — AI-learned parser rule persistence."""

from __future__ import annotations

import json
import pytest

from codemind.parser.rule_cache import LearnedRule, RuleCache


# ── Fixtures ───────────────────────────────────────────────────────────────────


@pytest.fixture
def tmp_cache(tmp_path):
    """RuleCache backed by a temporary directory."""
    return RuleCache(cache_dir=tmp_path)


def _java_rule(pattern_name: str = "test_rule") -> LearnedRule:
    return LearnedRule(
        language="java",
        pattern_name=pattern_name,
        description="Test rule",
        annotation="RequiredArgsConstructor",
        trigger="class_annotation",
        edge_kind="injects",
        source="annotated_class",
        target="final_field_types",
    )


def _ts_rule() -> LearnedRule:
    return LearnedRule(
        language="typescript",
        pattern_name="injectable_constructor",
        description="Angular @Injectable constructor injection",
        annotation="Injectable",
        trigger="class_annotation",
        edge_kind="injects",
        source="annotated_class",
        target="param_types",
    )


# ── TestRuleCache ──────────────────────────────────────────────────────────────


class TestRuleCache:
    def test_load_empty_when_no_cache_file(self, tmp_cache) -> None:
        assert tmp_cache.load("java") == []

    def test_save_and_load_roundtrip(self, tmp_cache) -> None:
        rule = _java_rule()
        tmp_cache.save("java", [rule])
        loaded = tmp_cache.load("java")
        assert len(loaded) == 1
        assert loaded[0].pattern_name == "test_rule"
        assert loaded[0].language == "java"

    def test_append_stores_new_rule(self, tmp_cache) -> None:
        rule = _java_rule()
        tmp_cache.append(rule)
        assert len(tmp_cache.load("java")) == 1

    def test_append_deduplicates_by_pattern_name(self, tmp_cache) -> None:
        rule = _java_rule("dup_rule")
        tmp_cache.append(rule)
        tmp_cache.append(rule)  # second append — same pattern_name
        assert len(tmp_cache.load("java")) == 1

    def test_append_allows_different_pattern_names(self, tmp_cache) -> None:
        tmp_cache.append(_java_rule("rule_a"))
        tmp_cache.append(_java_rule("rule_b"))
        assert len(tmp_cache.load("java")) == 2

    def test_load_all_returns_multiple_languages(self, tmp_cache) -> None:
        tmp_cache.append(_java_rule())
        tmp_cache.append(_ts_rule())
        all_rules = tmp_cache.load_all()
        langs = {r.language for r in all_rules}
        assert "java" in langs
        assert "typescript" in langs

    def test_append_many_skips_duplicates(self, tmp_cache) -> None:
        tmp_cache.append(_java_rule("existing"))
        rules = [_java_rule("existing"), _java_rule("new_one")]
        added = tmp_cache.append_many(rules)
        assert added == 1
        assert len(tmp_cache.load("java")) == 2

    def test_append_many_returns_count_added(self, tmp_cache) -> None:
        rules = [_java_rule("a"), _java_rule("b"), _ts_rule()]
        added = tmp_cache.append_many(rules)
        assert added == 3

    def test_clear_language_removes_file(self, tmp_cache, tmp_path) -> None:
        tmp_cache.append(_java_rule())
        tmp_cache.clear("java")
        assert not (tmp_path / "java-rules.json").exists()

    def test_clear_all_removes_all_files(self, tmp_cache, tmp_path) -> None:
        tmp_cache.append(_java_rule())
        tmp_cache.append(_ts_rule())
        tmp_cache.clear()
        assert list(tmp_path.glob("*-rules.json")) == []

    def test_rule_names_returns_set(self, tmp_cache) -> None:
        tmp_cache.append(_java_rule("r1"))
        tmp_cache.append(_java_rule("r2"))
        names = tmp_cache.rule_names("java")
        assert names == {"r1", "r2"}

    def test_corrupt_cache_returns_empty(self, tmp_cache, tmp_path) -> None:
        (tmp_path / "java-rules.json").write_text("NOT JSON", encoding="utf-8")
        assert tmp_cache.load("java") == []

    def test_saved_file_is_valid_json(self, tmp_cache, tmp_path) -> None:
        tmp_cache.append(_java_rule())
        data = json.loads((tmp_path / "java-rules.json").read_text(encoding="utf-8"))
        assert isinstance(data, list)
        assert data[0]["pattern_name"] == "test_rule"
