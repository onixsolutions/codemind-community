"""AI is opt-in and config-driven: model, key variable, and scan enrichment."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from codemind.ai import settings as ai_settings
from codemind.cli import app
from codemind.core.config import CodemindConfig
from codemind.core.project import CodemindProject

runner = CliRunner()


@pytest.fixture(autouse=True)
def _reset_settings():
    ai_settings.configure()
    yield
    ai_settings.configure()


class TestSettings:
    def test_defaults(self) -> None:
        assert ai_settings.model() == ai_settings.DEFAULT_MODEL
        assert ai_settings.api_key_env() == "ANTHROPIC_API_KEY"

    def test_configure_overrides_model_and_key_variable(self, monkeypatch) -> None:
        monkeypatch.setenv("MY_KEY", "sk-mine")
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        ai_settings.configure(model="claude-opus-5-5", api_key_env="MY_KEY")
        assert ai_settings.model() == "claude-opus-5-5"
        assert ai_settings.api_key() == "sk-mine"

    def test_defaults_written_by_old_releases_are_treated_as_unset(self) -> None:
        """config.yml files from <= 0.2.0 carry values that were never read."""
        ai_settings.configure(model="claude-sonnet-4-5-20250929", api_key_env="CLAUDE_API_KEY")
        assert ai_settings.model() == ai_settings.DEFAULT_MODEL
        assert ai_settings.api_key_env() == "ANTHROPIC_API_KEY"


class TestConfigLoading:
    def test_unknown_ai_keys_do_not_break_loading(self, tmp_path: Path) -> None:
        cfg = tmp_path / "config.yml"
        cfg.write_text("ai:\n  model: claude-haiku-4-5\n  some_future_key: 1\n", encoding="utf-8")
        assert CodemindConfig.load(cfg).ai.model == "claude-haiku-4-5"

    def test_enrich_round_trips(self, tmp_path: Path) -> None:
        config = CodemindConfig()
        config.ai.enrich = True
        config.save(tmp_path / "config.yml")
        assert CodemindConfig.load(tmp_path / "config.yml").ai.enrich is True


class TestScanEnrichmentIsOptIn:
    """A key in the environment must never, by itself, send source anywhere."""

    def _scan(self, project: CodemindProject, *args: str):
        with patch("codemind.graph.builder._run_ai_enrichment") as enrich, \
             patch("codemind.graph.builder._run_stack_discovery", return_value=[]) as discover:
            result = runner.invoke(app, ["scan", str(project.root), *args])
        return result, enrich, discover

    def test_key_present_without_flag_does_not_enrich(
        self, initialized_project: CodemindProject, monkeypatch
    ) -> None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        result, enrich, discover = self._scan(initialized_project)
        assert result.exit_code == 0
        enrich.assert_not_called()
        discover.assert_not_called()

    def test_ai_flag_enriches(self, initialized_project: CodemindProject, monkeypatch) -> None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        result, enrich, _ = self._scan(initialized_project, "--ai")
        assert result.exit_code == 0
        enrich.assert_called_once()

    def test_config_enrich_true_enriches(
        self, initialized_project: CodemindProject, monkeypatch
    ) -> None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        initialized_project.config.ai.enrich = True
        initialized_project.config.save(initialized_project.codemind_dir / "config.yml")
        result, enrich, _ = self._scan(initialized_project)
        assert result.exit_code == 0
        enrich.assert_called_once()

    def test_ai_flag_without_key_warns_and_scans_anyway(
        self, initialized_project: CodemindProject, monkeypatch
    ) -> None:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        result, enrich, _ = self._scan(initialized_project, "--ai")
        assert result.exit_code == 0
        assert "ANTHROPIC_API_KEY" in result.stdout
        enrich.assert_not_called()
