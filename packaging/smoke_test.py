"""Smoke-test a CodeMind executable the way an MCP client uses it.

    python packaging/smoke_test.py path/to/codemind

Uses only the standard library, a temporary project and a temporary home directory. Prints the
cold and warm start times and exits non-zero if anything is wrong.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

JAVA_CONTROLLER = """package app;
@RestController
@RequestMapping("/api/offers")
public class OfferController {
  private final OfferService offerService;
  public OfferController(OfferService s) { this.offerService = s; }
  @GetMapping
  public String list() { return offerService.list(); }
}
"""
JAVA_SERVICE = """package app;
@Service
public class OfferService {
  public String list() { return ""; }
}
"""
JAVA_NEW = """package app;
@Service
public class LateArrivalService {
  private final OfferService offerService;
  public LateArrivalService(OfferService s) { this.offerService = s; }
}
"""
TS_SERVICE = """import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
@Injectable()
export class OffersService {
  constructor(private http: HttpClient) {}
  list() { return this.http.get('/api/offers'); }
}
"""
PY_MODULE = """class Ledger:
    pass


class Billing:
    def __init__(self, ledger: Ledger):
        self.ledger = ledger
"""


class Client:
    """Minimal MCP stdio client."""

    def __init__(self, exe: str, project: Path, env: dict[str, str]) -> None:
        self.started = time.time()
        self.proc = subprocess.Popen(
            [exe, "serve", "--path", str(project)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env, encoding="utf-8",
        )
        self.next_id = 0

    def request(self, method: str, params: dict | None = None) -> dict:
        self.next_id += 1
        msg = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params or {}}
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise SystemExit("FAIL: server closed.\n" + self.proc.stderr.read()[-2000:])
            reply = json.loads(line)
            if reply.get("id") == self.next_id:
                return reply

    def notify(self, method: str) -> None:
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.proc.stdin.flush()

    def tool(self, name: str, **arguments: str) -> str:
        reply = self.request("tools/call", {"name": name, "arguments": arguments})
        return reply["result"]["content"][0]["text"]

    def tool_data(self, name: str, **arguments: str) -> dict:
        """The structured form of a tool result (what clients such as Claude Code show the model)."""
        reply = self.request("tools/call", {"name": name, "arguments": arguments})
        data = reply["result"].get("structuredContent")
        if not isinstance(data, dict) or data.get("tool") != name:
            raise SystemExit(f"FAIL: {name} returned no structured content: {reply['result']}")
        return data

    def wait_for(self, needle: str, name: str, timeout: float = 60, **arguments: str) -> str:
        deadline = time.time() + timeout
        text = ""
        while time.time() < deadline:
            text = self.tool(name, **arguments)
            if needle in text:
                return text
            time.sleep(0.5)
        raise SystemExit(f"FAIL: {name}{arguments} never mentioned {needle!r}. Last answer:\n{text}")

    def initialize(self) -> float:
        self.request("initialize", {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "smoke", "version": "1"},
        })
        elapsed = time.time() - self.started
        self.notify("notifications/initialized")
        return elapsed

    def close(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


LOG: list[str] = []


def check_trace(exe: str, project: Path, env: dict[str, str]) -> None:
    """`codemind trace`: its help, then the listener itself (which imports the trace module,
    so a build that left the module out fails here), on a free port, stopped afterwards."""
    out = subprocess.run([exe, "trace", "--help"], capture_output=True, encoding="utf-8",
                         env=dict(env, NO_COLOR="1", TERM="dumb", COLUMNS="200"))
    # Help is styled where the terminal allows it, and the styling splits option names.
    plain = re.sub(r"\x1b\[[0-9;]*m", "", out.stdout)
    assert out.returncode == 0 and "get-agent" in plain, f"FAIL: trace --help\n{out.stdout}\n{out.stderr}"
    proc = subprocess.Popen(
        [exe, "trace", "--path", str(project), "--port", "0", "--no-open"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=dict(env, COLUMNS="200", NO_COLOR="1", TERM="dumb"),
        encoding="utf-8",
    )
    lines: list[str] = []
    threading.Thread(target=lambda: lines.extend(proc.stdout), daemon=True).start()
    try:
        deadline, url = time.time() + 60, None
        while time.time() < deadline and url is None and proc.poll() is None:
            found = re.search(r"Listening on (http://127\.0\.0\.1:\d+/)", re.sub(r"\x1b\[[0-9;]*m", "", "".join(lines)))
            url = found.group(1) if found else None
            time.sleep(0.2)
        assert url, "FAIL: trace did not start listening\n" + "".join(lines)
        with urllib.request.urlopen(url, timeout=10) as page:
            assert '"live":true' in page.read().decode("utf-8"), "FAIL: trace serves no live page"
        empty = urllib.request.Request(url + "v1/traces", data=b"", headers={"Content-Type": "application/x-protobuf"})
        with urllib.request.urlopen(empty, timeout=10) as reply:
            assert reply.status == 200, f"FAIL: an empty export got {reply.status}"
        with urllib.request.urlopen(url + "live.json", timeout=10) as reply:
            assert json.loads(reply.read())["requests"] == [], "FAIL: live.json"
        settings = (project / ".codemind" / "trace-agent.properties").read_text(encoding="utf-8")
        assert "app.OfferController[" in settings, f"FAIL: agent settings\n{settings}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def say(message: str) -> None:
    """Print a result line and remember it for the CI annotation."""
    print(message, flush=True)
    LOG.append(message)


def annotate(kind: str, text: str) -> None:
    """On GitHub Actions, publish the results where they can be read without the full log."""
    if os.environ.get("GITHUB_ACTIONS"):
        body = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
        print(f"::{kind} title=smoke test {sys.platform}::{body[-3500:]}", flush=True)


def main() -> None:
    try:
        run()
    except BaseException as exc:  # noqa: BLE001 - report everything, then re-raise
        annotate("error", "\n".join([*LOG, f"{type(exc).__name__}: {exc}"]))
        raise
    annotate("notice", "\n".join(LOG))


def run() -> None:
    exe = str(Path(sys.argv[1]).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        home = root / "home"
        project = root / "project"
        (project / "src" / "main" / "java" / "app").mkdir(parents=True)
        (project / "web").mkdir()
        (project / "tools").mkdir()
        home.mkdir()
        java = project / "src" / "main" / "java" / "app"
        (java / "OfferController.java").write_text(JAVA_CONTROLLER, encoding="utf-8")
        (java / "OfferService.java").write_text(JAVA_SERVICE, encoding="utf-8")
        (project / "web" / "offers.service.ts").write_text(TS_SERVICE, encoding="utf-8")
        (project / "tools" / "billing.py").write_text(PY_MODULE, encoding="utf-8")

        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), NO_COLOR="1")
        env.pop("ANTHROPIC_API_KEY", None)

        t0 = time.time()
        out = subprocess.run([exe, "--version"], capture_output=True, encoding="utf-8", env=env)
        assert out.returncode == 0 and "CodeMind" in out.stdout, out.stdout + out.stderr
        say(f"version: {out.stdout.strip()}  (first run {time.time() - t0:.2f}s)")

        client = Client(exe, project, env)
        say(f"first serve start: initialize after {client.initialize():.2f}s")
        tools = client.request("tools/list")["result"]["tools"]
        assert len(tools) == 6, f"expected 6 listed tools, got {len(tools)}"

        trace = client.wait_for("OfferController", "trace_request", path="/api/offers")
        data = client.tool_data("trace_request", path="/api/offers")
        if not (data["ok"] and data["backend"] and data["frontend"] and data["cross_layer"]):
            raise SystemExit(f"FAIL: structured trace is incomplete: {data}")
        impact = client.tool_data("impact_analysis", component="OfferController")
        if not impact["ok"] or "direct" not in impact:
            raise SystemExit(f"FAIL: structured impact is incomplete: {impact}")
        say("structured output (trace, impact): ok")
        assert "OffersService" in trace, f"FAIL: no cross-layer link in:\n{trace}"
        say("java + typescript + cross-layer: ok")
        client.wait_for("Ledger", "get_connections", component="Billing")
        say("python: ok")

        (java / "LateArrivalService.java").write_text(JAVA_NEW, encoding="utf-8")
        client.wait_for("OfferService", "get_connections", timeout=30, component="LateArrivalService")
        say("live update while serving (file watcher): ok")
        client.close()

        client = Client(exe, project, env)
        say(f"second serve start: initialize after {client.initialize():.2f}s")
        client.close()

        check_trace(exe, project, env)
        say("trace (live request listener and page): ok")

        out = subprocess.run(
            [exe, "scaffold", "service", "SmokeCheck", "--dry-run"],
            capture_output=True, encoding="utf-8", env=env, cwd=project,
        )
        assert out.returncode == 0 and "SmokeCheck" in out.stdout, (
            f"FAIL: scaffold --dry-run\n{out.stdout}\n{out.stderr}"
        )
        say("scaffold templates: ok")

        out = subprocess.run(
            [exe, "review"],
            capture_output=True, encoding="utf-8", env=env, cwd=project,
        )
        text = out.stdout + out.stderr
        assert "Traceback" not in text and "ModuleNotFoundError" not in text, f"FAIL: review\n{text}"
        say("ai command without a key fails cleanly: ok")
    say("SMOKE TEST PASSED")


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # CI consoles on Windows are not UTF-8
        _stream.reconfigure(encoding="utf-8", errors="replace")
    main()
