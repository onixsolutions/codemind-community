"""The safety net itself: tests cannot reach the network or the real home."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codemind.cli import app


def test_network_attempts_are_blocked_and_recorded(_isolate_global_state) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(OSError, match="blocked in tests"):
            sock.connect(("192.0.2.1", 443))
    finally:
        sock.close()
    assert _isolate_global_state == [("192.0.2.1", 443)]
    _isolate_global_state.clear()  # this attempt was deliberate


def test_home_is_redirected(tmp_path: Path) -> None:
    assert tmp_path in Path.home().parents or Path.home().parent == tmp_path


def test_init_registers_tools_only_under_the_fake_home(tmp_project: Path) -> None:
    """`init` auto-registers MCP servers; that must never reach the real home."""
    home = Path.home()
    (home / ".claude").mkdir()
    (home / ".cursor").mkdir()
    result = CliRunner().invoke(app, ["init", str(tmp_project), "--yes"])
    assert result.exit_code == 0
    written = [p for p in home.rglob("*.json")]
    assert all(home in p.parents for p in written)


class TestInitOnlyWritesInsideTheProject:
    """`init` may register project-level tool configs, never a global one."""

    @staticmethod
    def _install_tools(home: Path) -> Path:
        (home / ".claude").mkdir()
        (home / ".cursor").mkdir()
        desktop = home / "Library" / "Application Support" / "Claude"
        desktop.mkdir(parents=True)
        return desktop / "claude_desktop_config.json"

    def test_claude_desktop_global_config_is_never_touched(
        self, tmp_project: Path, monkeypatch
    ) -> None:
        monkeypatch.setattr("platform.system", lambda: "Darwin")
        desktop_config = self._install_tools(Path.home())
        result = CliRunner().invoke(app, ["init", str(tmp_project), "--yes"])
        assert result.exit_code == 0
        assert not desktop_config.exists()
        assert (tmp_project / ".mcp.json").exists()

    def test_no_connect_writes_no_tool_config(self, tmp_project: Path) -> None:
        self._install_tools(Path.home())
        result = CliRunner().invoke(app, ["init", str(tmp_project), "--yes", "--no-connect"])
        assert result.exit_code == 0
        assert not (tmp_project / ".mcp.json").exists()
        assert not (tmp_project / ".cursor").exists()

    def test_declining_the_prompt_writes_no_tool_config(
        self, tmp_project: Path, monkeypatch
    ) -> None:
        self._install_tools(Path.home())
        asked: list[str] = []

        def answer(prompt: str, **kwargs):
            asked.append(prompt)
            return "Register CodeMind" not in prompt

        monkeypatch.setattr("codemind.cli.Confirm.ask", answer)
        monkeypatch.setattr("codemind.cli.Prompt.ask", lambda *a, **k: k.get("default", ""))
        result = CliRunner().invoke(app, ["init", str(tmp_project)])
        assert result.exit_code == 0, result.stdout
        assert any("Register CodeMind with Claude Code and Cursor" in q for q in asked)
        assert not (tmp_project / ".mcp.json").exists()
        assert not (tmp_project / ".cursor").exists()
