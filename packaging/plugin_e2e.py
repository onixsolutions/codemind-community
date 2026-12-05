"""End-to-end check of the Claude Code plugin with a freshly built standalone archive.

    python packaging/plugin_e2e.py dist/codemind-<version>-<target>.tar.gz [--allow-slow-first]
    python packaging/plugin_e2e.py --released [--allow-slow-first]   # committed plugin, real release

Needs the `claude` command (Claude Code) on PATH; no login is required. It serves the archive
from a local web server, installs the plugin from this checkout into a temporary Claude Code
configuration, and asks Claude Code to connect to the plugin's MCP server twice: the first
connection must download and verify the program, the second must reuse it.
"""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def annotate(kind: str, text: str) -> None:
    if os.environ.get("GITHUB_ACTIONS"):
        body = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
        print(f"::{kind} title=plugin end to end {sys.platform}::{body[-3000:]}", flush=True)


def launcher_output(market: Path, project: Path, env: dict[str, str]) -> str:
    """Run the plugin's launcher directly with no input and return what it printed."""
    bin_dir = market / "plugin" / "bin"
    if sys.platform == "win32":
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
               "-File", str(bin_dir / "codemind-mcp.ps1"), str(project)]
    else:
        cmd = ["sh", str(bin_dir / "codemind-mcp"), str(project)]
    env = dict(env, CLAUDE_PLUGIN_DATA=str(market / "data-by-hand"))
    try:
        out = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                             encoding="utf-8", errors="replace", timeout=120)
        return f"exit {out.returncode}\nstdout: {out.stdout[-600:]}\nstderr: {out.stderr[-1500:]}"
    except subprocess.TimeoutExpired as exc:
        return f"still running after 120s (so it started)\nstderr: {(exc.stderr or b'')[-1500:]!r}"


def main() -> None:
    released = "--released" in sys.argv
    if released:
        # The committed plugin, untouched, against the real release it points at.
        archive = None
        version = json.loads((ROOT / "plugin" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    else:
        archive = Path(sys.argv[1]).resolve()
        version = archive.name.split("-")[1]
    claude = shutil.which("claude")
    if not claude:
        raise SystemExit("claude is not on PATH")
    if shutil.which("codemind"):
        raise SystemExit("codemind is on PATH; uninstall it so the download path is what gets tested")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        served = root / "releases" / f"v{version}"
        served.mkdir(parents=True)
        if archive:
            shutil.copy(archive, served / archive.name)
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root / "releases"))
        handler.log_message = lambda *args: None  # type: ignore[method-assign]
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        # Spaces on purpose: Windows home folders often contain one.
        market = root / "market place"
        shutil.copytree(ROOT / ".claude-plugin", market / ".claude-plugin")
        shutil.copytree(ROOT / "plugin", market / "plugin")
        if archive:
            # The committed plugin points at the last published release; test the one just built.
            for launcher, pattern in (("codemind-mcp", r'^VERSION="[\d.]+"'), ("codemind-mcp.ps1", r'^\$Version = "[\d.]+"')):
                path = market / "plugin" / "bin" / launcher
                text = path.read_text(encoding="utf-8")
                new = re.sub(pattern, lambda m: re.sub(r"[\d.]+", version, m.group(0)), text, count=1, flags=re.M)
                assert new != text or version in text, f"could not set the version in {launcher}"
                path.write_bytes(new.encode("utf-8"))
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            (market / "plugin" / "bin" / "checksums.txt").write_text(f"{digest}  {archive.name}\n", encoding="utf-8")

        project = root / "my project"
        project.mkdir()
        (project / "a.py").write_text("class A:\n    pass\n", encoding="utf-8")

        # Since Claude Code 2.1.337, servers of a folder nobody has trusted are not started by
        # `claude mcp list`. A user trusts the folder when Claude Code first asks; the test
        # records the same answer in its own, throwaway config.
        config_dir = root / "claude config"
        config_dir.mkdir()
        (config_dir / ".claude.json").write_text(json.dumps({
            # Windows: Claude Code keys projects by the path with forward slashes.
            "projects": {p: {"hasTrustDialogAccepted": True} for p in {str(project), project.as_posix()}},
        }), encoding="utf-8")
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(config_dir))
        env.pop("CODEMIND_RELEASE_URL", None)
        if archive:
            env["CODEMIND_RELEASE_URL"] = f"http://127.0.0.1:{server.server_address[1]}"

        def claude_run(*args: str) -> str:
            out = subprocess.run(
                [claude, *args], cwd=project, env=env, capture_output=True,
                encoding="utf-8", errors="replace", timeout=300,
            )
            return out.stdout + out.stderr

        log = [claude_run("--version").strip()]
        log.append((claude_run("plugin", "marketplace", "add", str(market)).strip().splitlines() or ["(no output)"])[-1])
        log.append((claude_run("plugin", "install", "codemind@onixsolutions").strip().splitlines() or ["(no output)"])[-1])
        try:
            for attempt in ("first connection (downloads)", "second connection (cached)"):
                health = claude_run("mcp", "list")
                line = next((ln for ln in health.splitlines() if "codemind" in ln), health)
                status = line.rsplit(" - ", 1)[-1]
                log.append(f"{attempt}: {status}")
                if "timed out" in line and "first" in attempt and "--allow-slow-first" in sys.argv:
                    # Old or heavily scanned machines: the first start can exceed the client's
                    # 30 s limit. The download must still be in place for the next connection.
                    continue
                if "Connected" not in line:
                    raise SystemExit(f"FAIL: {attempt}\n{health}\n--- launcher run by hand:\n{launcher_output(market, project, env)}")
                cached = [p for p in (root / "claude config").rglob("codemind*") if p.is_file() and p.parent.name == "codemind" and p.parent.parent.name == version]
                if not cached:
                    raise SystemExit(f"FAIL: {attempt}: no downloaded program under the plugin data folder")
            log.append("PLUGIN END TO END PASSED")
        except BaseException as exc:
            annotate("error", "\n".join([*log, str(exc)]))
            raise
        finally:
            server.shutdown()
        print("\n".join(log))
        annotate("notice", "\n".join(log))


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # CI consoles on Windows are not UTF-8
        _stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        main()
    except BaseException as exc:
        if not isinstance(exc, SystemExit) or not str(exc).startswith("FAIL"):
            import traceback

            annotate("error", "".join(traceback.format_exception(exc))[-2500:])
        raise
