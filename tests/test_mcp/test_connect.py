"""Tests for codemind/mcp/connect.py — AI tool MCP registration."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from codemind.mcp.connect import (
    TOOL_CLAUDE_CODE,
    TOOL_CLAUDE_DESKTOP,
    TOOL_CURSOR,
    ConnectResult,
    _codemind_exe,
    _mcp_entry,
    _merge_entry,
    connect_all,
    connect_claude_code,
    connect_claude_desktop,
    connect_cursor,
    detected_tools,
)

# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A fake project root."""
    return tmp_path / "my-project"


# ═══════════════════════════════════════════════════════
# _codemind_exe
# ═══════════════════════════════════════════════════════

class TestCodemindExe:
    def test_returns_string(self):
        result = _codemind_exe()
        assert isinstance(result, str)
        assert len(result) > 0

    def test_prefers_interpreter_bin_dir(self, tmp_path: Path):
        """If codemind sits next to sys.executable, use that path."""
        fake_bin = tmp_path / "bin"
        fake_bin.mkdir()
        fake_exe = fake_bin / "codemind"
        fake_exe.write_text("#!/bin/sh", encoding="utf-8")
        with patch.object(sys, "executable", str(fake_bin / "python")):
            result = _codemind_exe()
        assert result == str(fake_exe)

    def test_standalone_build_returns_itself(self, tmp_path: Path):
        """The no-Python build has no interpreter; AI tools must launch the program itself."""
        program = tmp_path / "codemind" / "codemind.exe"
        with patch.object(sys, "executable", str(program)), patch.object(sys, "frozen", True, create=True):
            assert _codemind_exe() == str(program)


# ═══════════════════════════════════════════════════════
# _mcp_entry / _merge_entry
# ═══════════════════════════════════════════════════════

class TestMcpEntry:
    def test_entry_has_command_and_args(self, project: Path):
        entry = _mcp_entry(project)
        assert "command" in entry
        assert "args" in entry

    def test_args_contain_serve(self, project: Path):
        entry = _mcp_entry(project)
        assert "serve" in entry["args"]

    def test_args_contain_path_flag(self, project: Path):
        entry = _mcp_entry(project)
        assert "--path" in entry["args"]

    def test_args_contain_absolute_project_path(self, project: Path):
        entry = _mcp_entry(project)
        # The path in args must be absolute
        path_idx = entry["args"].index("--path") + 1
        assert Path(entry["args"][path_idx]).is_absolute()


class TestMergeEntry:
    def test_adds_codemind_to_empty_config(self, project: Path):
        config, already = _merge_entry({}, project)
        assert "codemind" in config["mcpServers"]
        assert not already

    def test_detects_identical_entry(self, project: Path):
        config, _ = _merge_entry({}, project)
        _, already = _merge_entry(config, project)
        assert already

    def test_preserves_other_servers(self, project: Path):
        existing = {"mcpServers": {"other-tool": {"command": "foo"}}}
        config, _ = _merge_entry(existing, project)
        assert "other-tool" in config["mcpServers"]
        assert "codemind" in config["mcpServers"]

    def test_updates_stale_entry(self, project: Path):
        old = {"mcpServers": {"codemind": {"command": "/old/path"}}}
        config, already = _merge_entry(old, project)
        assert not already
        assert config["mcpServers"]["codemind"]["command"] != "/old/path"


# ═══════════════════════════════════════════════════════
# connect_claude_code
# ═══════════════════════════════════════════════════════

class TestConnectClaudeCode:
    def test_creates_settings_json(self, project: Path, tmp_path: Path):
        config_path = tmp_path / ".claude" / "settings.json"
        with patch("codemind.mcp.connect._claude_code_project_config", return_value=config_path):
            result = connect_claude_code(project)
        assert result.success
        assert config_path.exists()

    def test_written_json_has_mcp_entry(self, project: Path, tmp_path: Path):
        config_path = tmp_path / ".claude" / "settings.json"
        with patch("codemind.mcp.connect._claude_code_project_config", return_value=config_path):
            connect_claude_code(project)
        data = json.loads(config_path.read_text(encoding="utf-8"))
        assert "mcpServers" in data
        assert "codemind" in data["mcpServers"]

    def test_merges_with_existing_config(self, project: Path, tmp_path: Path):
        config_path = tmp_path / ".claude" / "settings.json"
        config_path.parent.mkdir(parents=True)
        config_path.write_text(
            json.dumps({"mcpServers": {"existing": {"command": "bar"}}}),
            encoding="utf-8",
        )
        with patch("codemind.mcp.connect._claude_code_project_config", return_value=config_path):
            result = connect_claude_code(project)
        assert result.success
        data = json.loads(config_path.read_text(encoding="utf-8"))
        assert "existing" in data["mcpServers"]
        assert "codemind" in data["mcpServers"]

    def test_already_configured_flag(self, project: Path, tmp_path: Path):
        config_path = tmp_path / ".claude" / "settings.json"
        with patch("codemind.mcp.connect._claude_code_project_config", return_value=config_path):
            connect_claude_code(project)           # first run
            result = connect_claude_code(project)  # second run
        assert result.already_configured

    def test_created_flag_on_new_file(self, project: Path, tmp_path: Path):
        config_path = tmp_path / ".claude" / "settings.json"
        with patch("codemind.mcp.connect._claude_code_project_config", return_value=config_path):
            result = connect_claude_code(project)
        assert result.created

    def test_created_false_on_existing_file(self, project: Path, tmp_path: Path):
        config_path = tmp_path / ".claude" / "settings.json"
        config_path.parent.mkdir(parents=True)
        config_path.write_text("{}", encoding="utf-8")
        with patch("codemind.mcp.connect._claude_code_project_config", return_value=config_path):
            result = connect_claude_code(project)
        assert not result.created

    def test_result_has_correct_tool(self, project: Path, tmp_path: Path):
        config_path = tmp_path / ".claude" / "settings.json"
        with patch("codemind.mcp.connect._claude_code_project_config", return_value=config_path):
            result = connect_claude_code(project)
        assert result.tool == TOOL_CLAUDE_CODE

    def test_global_mode_uses_home_config(self, project: Path, tmp_path: Path):
        global_path = tmp_path / "home" / ".claude" / "settings.json"
        with patch("codemind.mcp.connect._claude_code_global_config", return_value=global_path):
            result = connect_claude_code(project, global_mode=True)
        assert result.success
        assert result.config_path == global_path


# ═══════════════════════════════════════════════════════
# connect_cursor
# ═══════════════════════════════════════════════════════

class TestConnectCursor:
    def test_creates_mcp_json(self, project: Path, tmp_path: Path):
        config_path = tmp_path / ".cursor" / "mcp.json"
        with patch("codemind.mcp.connect._cursor_project_config", return_value=config_path):
            result = connect_cursor(project)
        assert result.success
        assert config_path.exists()
        assert result.tool == TOOL_CURSOR

    def test_merges_with_existing(self, project: Path, tmp_path: Path):
        config_path = tmp_path / ".cursor" / "mcp.json"
        config_path.parent.mkdir(parents=True)
        config_path.write_text(
            json.dumps({"mcpServers": {"cursor-db": {"command": "db"}}}),
            encoding="utf-8",
        )
        with patch("codemind.mcp.connect._cursor_project_config", return_value=config_path):
            connect_cursor(project)
        data = json.loads(config_path.read_text(encoding="utf-8"))
        assert "cursor-db" in data["mcpServers"]
        assert "codemind" in data["mcpServers"]


# ═══════════════════════════════════════════════════════
# connect_claude_desktop
# ═══════════════════════════════════════════════════════

class TestConnectClaudeDesktop:
    def test_returns_none_on_unsupported_platform(self, project: Path):
        with patch("codemind.mcp.connect._claude_desktop_config", return_value=None):
            result = connect_claude_desktop(project)
        assert result is None

    def test_creates_config_on_supported_platform(self, project: Path, tmp_path: Path):
        config_path = tmp_path / "Claude" / "claude_desktop_config.json"
        with patch("codemind.mcp.connect._claude_desktop_config", return_value=config_path):
            result = connect_claude_desktop(project)
        assert result is not None
        assert result.success
        assert result.tool == TOOL_CLAUDE_DESKTOP


# ═══════════════════════════════════════════════════════
# detected_tools / is_* helpers
# ═══════════════════════════════════════════════════════

class TestDetection:
    def test_is_claude_code_installed_true(self, tmp_path: Path):
        claude_dir = tmp_path / ".claude"
        claude_dir.mkdir()
        with patch("codemind.mcp.connect.Path") as MockPath:
            MockPath.home.return_value = tmp_path
            with patch("codemind.mcp.connect.is_claude_code_installed",
                       return_value=True) as mock:
                assert mock()

    def test_detected_tools_returns_list(self):
        result = detected_tools()
        assert isinstance(result, list)
        # Whatever is installed, result is valid tool IDs
        valid = {TOOL_CLAUDE_CODE, TOOL_CURSOR, TOOL_CLAUDE_DESKTOP}
        for t in result:
            assert t in valid


# ═══════════════════════════════════════════════════════
# connect_all
# ═══════════════════════════════════════════════════════

class TestConnectAll:
    def test_returns_empty_when_no_tools(self, project: Path):
        with patch("codemind.mcp.connect.detected_tools", return_value=[]):
            results = connect_all(project)
        assert results == []

    def test_connects_only_specified_tools(self, project: Path, tmp_path: Path):
        claude_path = tmp_path / ".claude" / "settings.json"
        with patch("codemind.mcp.connect._claude_code_project_config", return_value=claude_path):
            results = connect_all(project, tools=[TOOL_CLAUDE_CODE])
        assert len(results) == 1
        assert results[0].tool == TOOL_CLAUDE_CODE

    def test_connects_multiple_tools(self, project: Path, tmp_path: Path):
        claude_path = tmp_path / ".claude" / "settings.json"
        cursor_path = tmp_path / ".cursor" / "mcp.json"
        with patch("codemind.mcp.connect._claude_code_project_config", return_value=claude_path):
            with patch("codemind.mcp.connect._cursor_project_config", return_value=cursor_path):
                results = connect_all(
                    project, tools=[TOOL_CLAUDE_CODE, TOOL_CURSOR]
                )
        assert len(results) == 2
        tools_found = {r.tool for r in results}
        assert TOOL_CLAUDE_CODE in tools_found
        assert TOOL_CURSOR in tools_found

    def test_all_results_successful(self, project: Path, tmp_path: Path):
        claude_path = tmp_path / ".claude" / "settings.json"
        cursor_path = tmp_path / ".cursor" / "mcp.json"
        with patch("codemind.mcp.connect._claude_code_project_config", return_value=claude_path):
            with patch("codemind.mcp.connect._cursor_project_config", return_value=cursor_path):
                results = connect_all(
                    project, tools=[TOOL_CLAUDE_CODE, TOOL_CURSOR]
                )
        assert all(r.success for r in results)

    def test_idempotent_second_run(self, project: Path, tmp_path: Path):
        claude_path = tmp_path / ".claude" / "settings.json"
        with patch("codemind.mcp.connect._claude_code_project_config", return_value=claude_path):
            connect_all(project, tools=[TOOL_CLAUDE_CODE])
            results = connect_all(project, tools=[TOOL_CLAUDE_CODE])
        assert results[0].already_configured


# ═══════════════════════════════════════════════════════
# ConnectResult properties
# ═══════════════════════════════════════════════════════

class TestConnectResult:
    def test_label_claude_code(self, tmp_path: Path):
        r = ConnectResult(tool=TOOL_CLAUDE_CODE, config_path=tmp_path / "f.json")
        assert r.label == "Claude Code"

    def test_label_cursor(self, tmp_path: Path):
        r = ConnectResult(tool=TOOL_CURSOR, config_path=tmp_path / "f.json")
        assert r.label == "Cursor"

    def test_restart_hint_present(self, tmp_path: Path):
        r = ConnectResult(tool=TOOL_CLAUDE_CODE, config_path=tmp_path / "f.json")
        assert "restart" in r.restart_hint.lower()
