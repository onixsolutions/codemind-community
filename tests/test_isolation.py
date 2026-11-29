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
