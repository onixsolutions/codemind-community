"""The Claude Code plugin stays consistent with the package it launches."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

import codemind
from codemind.mcp.server import _TOOLS

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"
LAUNCHER = PLUGIN / "bin" / "codemind-mcp"
TOOL_NAMES = {t.name for t in _TOOLS}


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class TestManifests:
    def test_plugin_is_named_codemind(self) -> None:
        assert _json(PLUGIN / ".claude-plugin" / "plugin.json")["name"] == "codemind"

    def test_plugin_version_never_runs_ahead_of_the_package(self) -> None:
        """The plugin names a published release.

        Its version (and the checksums beside the launchers) move to a new release only after
        that release's programs exist, so during a release the plugin may be one version behind.
        """
        plugin = tuple(map(int, _json(PLUGIN / ".claude-plugin" / "plugin.json")["version"].split(".")))
        package = tuple(map(int, codemind.__version__.split(".")))
        assert plugin <= package

    def test_marketplace_points_at_the_plugin_folder(self) -> None:
        market = _json(ROOT / ".claude-plugin" / "marketplace.json")
        entry = next(p for p in market["plugins"] if p["name"] == "codemind")
        assert (ROOT / entry["source"]).resolve() == PLUGIN.resolve()

    def test_mcp_config_launches_the_bundled_launcher_on_the_open_project(self) -> None:
        server = _json(PLUGIN / ".mcp.json")["mcpServers"]["codemind"]
        assert server["command"] == "${CLAUDE_PLUGIN_ROOT}/bin/codemind-mcp"
        assert server["args"] == ["${CLAUDE_PROJECT_DIR}"]


class TestSkillsAndCommands:
    @pytest.mark.parametrize("skill", sorted(p.name for p in (PLUGIN / "skills").iterdir()))
    def test_skill_has_matching_name_and_a_description(self, skill: str) -> None:
        text = (PLUGIN / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
        front = text.split("---")[1]
        assert f"name: {skill}" in front
        assert len(re.search(r"description: (.+)", front).group(1)) > 80

    def test_every_tool_named_in_the_plugin_exists(self) -> None:
        """A skill that tells Claude to call a tool that is not there is a silent failure."""
        mentioned: set[str] = set()
        for path in list(PLUGIN.rglob("*.md")):
            mentioned |= set(re.findall(r"`([a-z_]+)(?:\(|`)", path.read_text(encoding="utf-8")))
        tool_like = {m for m in mentioned if "_" in m and m not in {"cross_layer", "node_type", "frontend_callers_note"}}
        assert tool_like <= TOOL_NAMES, tool_like - TOOL_NAMES

    def test_the_main_skill_covers_every_query_tool(self) -> None:
        text = (PLUGIN / "skills" / "codemind-graph" / "SKILL.md").read_text(encoding="utf-8")
        from codemind.mcp.server import LISTED_TOOLS

        assert all(name in text for name in LISTED_TOOLS)
        hidden = TOOL_NAMES - set(LISTED_TOOLS)
        assert not [name for name in hidden if f"`{name}" in text]  # never point at a hidden tool

    @pytest.mark.parametrize("command", sorted(p.name for p in (PLUGIN / "commands").glob("*.md")))
    def test_command_has_a_description(self, command: str) -> None:
        text = (PLUGIN / "commands" / command).read_text(encoding="utf-8")
        assert text.startswith("---\n") and "description:" in text.split("---")[1]


@pytest.mark.skipif(os.name == "nt", reason="POSIX launcher; Windows launcher comes with the binaries")
class TestLauncher:
    def _run(self, tmp_path: Path, path_dirs: list[Path], **env: str):
        full_env = {"PATH": os.pathsep.join([*map(str, path_dirs), "/usr/bin", "/bin"]),
                    "HOME": str(tmp_path),
                    # Tests never download: point the launcher at a closed port.
                    "CODEMIND_RELEASE_URL": "http://127.0.0.1:9", **env}
        return subprocess.run([str(LAUNCHER), str(tmp_path)], env=full_env,
                              capture_output=True, text=True, timeout=30)

    @staticmethod
    def _fake(bin_dir: Path, name: str, script: str) -> None:
        bin_dir.mkdir(exist_ok=True)
        path = bin_dir / name
        path.write_text("#!/bin/sh\n" + script, encoding="utf-8")
        path.chmod(0o755)

    def test_is_executable(self) -> None:
        assert os.access(LAUNCHER, os.X_OK)

    def test_uses_a_new_enough_codemind_on_path(self, tmp_path: Path) -> None:
        self._fake(tmp_path / "bin", "codemind",
                   'if [ "$1" = "--version" ]; then echo "CodeMind v9.9.9"; else echo "RAN $*"; fi\n')
        result = self._run(tmp_path, [tmp_path / "bin"])
        assert result.stdout.strip() == f"RAN serve --path {tmp_path}"

    def test_skips_an_old_codemind_and_falls_back_to_uvx(self, tmp_path: Path) -> None:
        self._fake(tmp_path / "bin", "codemind", 'echo "CodeMind v0.1.8"\n')
        self._fake(tmp_path / "bin", "uvx", 'echo "UVX $*"\n')
        result = self._run(tmp_path, [tmp_path / "bin"])
        assert result.stdout.startswith("UVX --from codemind-sh>=")
        assert "found CodeMind 0.1.8" in result.stderr

    def test_explains_how_to_install_when_nothing_is_available(self, tmp_path: Path) -> None:
        result = self._run(tmp_path, [])
        assert result.returncode == 1
        assert result.stdout == ""  # stdout belongs to the MCP protocol
        assert "pip install -U codemind-sh" in result.stderr

    def test_launchers_agree_with_the_plugin_version(self) -> None:
        """Both launchers download the program for exactly the plugin's version."""
        plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        posix = re.search(r'^VERSION="([\d.]+)"', LAUNCHER.read_text(encoding="utf-8"), re.M).group(1)
        windows = re.search(
            r'^\$Version = "([\d.]+)"', (PLUGIN / "bin" / "codemind-mcp.ps1").read_text(encoding="utf-8"), re.M
        ).group(1)
        assert posix == windows == plugin["version"]
        assert tuple(map(int, posix.split("."))) >= (0, 3, 0)

    def test_windows_entry_point_sits_next_to_the_posix_launcher(self) -> None:
        """Claude Code on Windows without Git Bash starts `codemind-mcp.cmd` instead."""
        cmd = (PLUGIN / "bin" / "codemind-mcp.cmd").read_text(encoding="utf-8")
        assert "codemind-mcp.ps1" in cmd

    def test_checksums_file_only_lists_this_version(self) -> None:
        version = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
        for line in (PLUGIN / "bin" / "checksums.txt").read_text(encoding="utf-8").splitlines():
            assert re.fullmatch(rf"[0-9a-f]{{64}}  codemind-{re.escape(version)}-[a-z0-9-]+\.tar\.gz", line), line


def test_homebrew_formula_matches_the_plugin_release() -> None:
    """The formula is generated from the plugin's version and checksums; it must not drift."""
    import importlib.util

    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("build_formula", root / "packaging" / "build_formula.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (root / "Formula" / "codemind.rb").read_text(encoding="utf-8") == module.formula()
