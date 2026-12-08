"""Making it easy to start: the printed start commands, and --get-agent (with a local server)."""

from __future__ import annotations

import hashlib
import shlex
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from codemind.trace import agent as agent_mod
from codemind.trace.agent import AgentDownloadError, agent_path, download_agent, stored_agent
from codemind.trace.commands import maven_property, start_commands
from tests.test_trace.test_hardening import _run_trace
from tests.test_trace.test_trace import _graph

JAR = "/opt/my tools/opentelemetry-javaagent.jar"
SETTINGS = "/home/me/my project/.codemind/trace-agent.properties"
WIN_JAR = r"C:\Program Files\otel\opentelemetry-javaagent.jar"
WIN_SETTINGS = r"C:\Users\me\my project\.codemind\trace-agent.properties"


def _plexus_split(text: str) -> list[str]:
    """How the Spring Boot Maven plugin splits jvmArguments (plexus CommandLineUtils): on
    spaces, with single or double quotes grouping and removed."""
    out, cur, quote, started = [], "", None, False
    for c in text:
        if quote:
            if c == quote:
                quote = None
            else:
                cur += c
        elif c in "'\"":
            quote, started = c, True
        elif c == " ":
            if cur or started:
                out.append(cur)
            cur, started = "", False
        else:
            cur += c
    if cur or started:
        out.append(cur)
    return out


def test_posix_commands_survive_the_shell_with_spaces_in_paths(tmp_path) -> None:
    (tmp_path / "mvnw").write_text("")
    cmds = dict(start_commands(JAR, SETTINGS, "posix", tmp_path))
    assert shlex.split(cmds["A jar"]) == ["java", "-javaagent:" + JAR, "-Dotel.javaagent.configuration-file=" + SETTINGS,
                                          "-jar", "your-app.jar"]
    maven = shlex.split(cmds["Maven"])
    assert maven[:2] == ["./mvnw", "spring-boot:run"] and len(maven) == 3
    prop = maven[2].split("=", 1)
    assert prop[0] == "-Dspring-boot.run.jvmArguments"
    assert _plexus_split(prop[1]) == ["-javaagent:" + JAR, "-Dotel.javaagent.configuration-file=" + SETTINGS]
    assert start_commands("/a/b.jar", "/c/d.properties", "posix", tmp_path / "none")[1][1].startswith("mvn spring-boot:run")


def test_a_path_with_a_double_quote_switches_the_maven_quotes() -> None:
    value = maven_property('/a "b"/x.jar', "/s.properties").split("=", 1)[1]
    assert _plexus_split(value)[0] == '-javaagent:/a "b"/x.jar'


def _powershell_split(text: str) -> list[str]:
    """PowerShell's parsing of single-quoted arguments ('' is one quote) and bare words."""
    out, i = [], 0
    while i < len(text):
        if text[i] == " ":
            i += 1
            continue
        if text[i] == "'":
            j, cur = i + 1, ""
            while True:
                if text[j] == "'" and j + 1 < len(text) and text[j + 1] == "'":
                    cur, j = cur + "'", j + 2
                elif text[j] == "'":
                    break
                else:
                    cur, j = cur + text[j], j + 1
            out.append(cur)
            i = j + 1
        else:
            j = text.find(" ", i)
            j = len(text) if j < 0 else j
            out.append(text[i:j])
            i = j
    return out


def test_powershell_quotes_every_jvm_option_and_doubles_single_quotes(tmp_path) -> None:
    (tmp_path / "mvnw.cmd").write_text("")
    cmds = dict(start_commands(WIN_JAR, WIN_SETTINGS, "powershell", tmp_path))
    java = cmds["A jar"]
    assert "'-Dotel.javaagent.configuration-file=" in java          # quoted: PowerShell would split -Da.b=c at the dot
    assert _powershell_split(java) == ["java", "-javaagent:" + WIN_JAR, "-Dotel.javaagent.configuration-file=" + WIN_SETTINGS,
                                       "-jar", "your-app.jar"]
    maven = _powershell_split(cmds["Maven"])
    assert maven[:2] == [".\\mvnw.cmd", "spring-boot:run"]
    assert _plexus_split(maven[2].split("=", 1)[1]) == ["-javaagent:" + WIN_JAR,
                                                         "-Dotel.javaagent.configuration-file=" + WIN_SETTINGS]
    odd = dict(start_commands(r"C:\it's\a.jar", r"C:\s.properties", "powershell"))["A jar"]
    assert _powershell_split(odd)[1] == r"-javaagent:C:\it's\a.jar"


def test_cmd_wraps_arguments_with_spaces_in_double_quotes(tmp_path) -> None:
    cmds = dict(start_commands(WIN_JAR, WIN_SETTINGS, "cmd", tmp_path))
    assert cmds["A jar"] == (f'java "-javaagent:{WIN_JAR}" "-Dotel.javaagent.configuration-file={WIN_SETTINGS}" '
                             "-jar your-app.jar")
    assert cmds["Maven"].startswith('mvn spring-boot:run "-Dspring-boot.run.jvmArguments=-javaagent:\'C:\\Program Files')
    plain = dict(start_commands(r"C:\otel\a.jar", r"C:\p\s.properties", "cmd"))["A jar"]
    assert plain == r"java -javaagent:C:\otel\a.jar -Dotel.javaagent.configuration-file=C:\p\s.properties -jar your-app.jar"


def test_gradle_gets_the_build_file_lines_in_both_languages_and_the_jar_route() -> None:
    gradle = dict(start_commands("/a $b/x.jar", r"C:\p\s.properties", "posix"))["Gradle"]
    assert "bootJar" in gradle and "build/libs" in gradle
    assert "bootRun { jvmArgs('-javaagent:/a $b/x.jar', '-Dotel.javaagent.configuration-file=C:\\\\p\\\\s.properties') }" in gradle
    assert 'jvmArgs("-javaagent:/a \\$b/x.jar", ' in gradle             # Kotlin: $ escaped


# ── --get-agent, against a server on this computer ───────────────────────────
@pytest.fixture()
def file_server(tmp_path):
    root = tmp_path / "www"
    root.mkdir()
    (root / "agent.jar").write_bytes(b"pretend agent " * 1000)
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", (root / "agent.jar").read_bytes()
    server.shutdown()
    server.server_close()


def test_download_keeps_the_file_only_when_size_and_checksum_match(tmp_path, file_server) -> None:
    base, data = file_server
    digest = hashlib.sha256(data).hexdigest()
    dest = agent_path(tmp_path)
    assert dest == tmp_path / ".codemind" / "agents" / f"opentelemetry-javaagent-{agent_mod.AGENT_VERSION}.jar"
    with pytest.raises(AgentDownloadError, match="SHA-256"):
        download_agent(dest, f"{base}/agent.jar", "0" * 64, len(data))
    with pytest.raises(AgentDownloadError, match="larger"):
        download_agent(dest, f"{base}/agent.jar", digest, len(data) - 1)
    with pytest.raises(AgentDownloadError, match="expected"):
        download_agent(dest, f"{base}/agent.jar", digest, len(data) + 1)
    with pytest.raises(AgentDownloadError):
        download_agent(dest, f"{base}/missing.jar", digest, len(data))
    assert not dest.exists() and list(dest.parent.iterdir()) == []      # nothing half-written is left
    assert stored_agent(tmp_path) is None
    assert download_agent(dest, f"{base}/agent.jar", digest, len(data)) == dest
    assert dest.read_bytes() == data and stored_agent(tmp_path) == dest


def test_get_agent_says_what_where_and_how_big_then_stores_it_in_the_user_folder(tmp_path, file_server, monkeypatch) -> None:
    from typer.testing import CliRunner

    from codemind.cli import app

    base, data = file_server
    monkeypatch.setattr(agent_mod.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(agent_mod, "AGENT_URL", f"{base}/agent.jar")
    monkeypatch.setattr(agent_mod, "AGENT_SIZE", len(data))
    monkeypatch.setattr(agent_mod, "AGENT_SHA256", hashlib.sha256(data).hexdigest())
    result = CliRunner().invoke(app, ["trace", "--get-agent"])
    out = " ".join(result.output.split())
    assert result.exit_code == 0, result.output
    assert f"{base}/agent.jar" in out and "MB" in out and "SHA-256" in out and "Verified and saved" in out
    assert agent_path(tmp_path).read_bytes() == data
    again = CliRunner().invoke(app, ["trace", "--get-agent"])
    assert "already here" in again.output


def test_get_agent_keeps_nothing_when_the_checksum_differs(tmp_path, file_server, monkeypatch) -> None:
    from typer.testing import CliRunner

    from codemind.cli import app

    base, data = file_server
    monkeypatch.setattr(agent_mod.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(agent_mod, "AGENT_URL", f"{base}/agent.jar")
    monkeypatch.setattr(agent_mod, "AGENT_SIZE", len(data))
    monkeypatch.setattr(agent_mod, "AGENT_SHA256", "0" * 64)
    result = CliRunner().invoke(app, ["trace", "--get-agent"])
    assert result.exit_code == 1 and "Nothing was kept" in " ".join(result.output.split())
    assert not agent_path(tmp_path).exists()


def test_the_pinned_agent_is_an_official_release_over_https() -> None:
    assert agent_mod.AGENT_URL == ("https://github.com/open-telemetry/opentelemetry-java-instrumentation/releases/"
                                   f"download/v{agent_mod.AGENT_VERSION}/opentelemetry-javaagent.jar")
    assert len(agent_mod.AGENT_SHA256) == 64 and agent_mod.AGENT_SIZE > 1_000_000


# ── the command ──────────────────────────────────────────────────────────────
def test_trace_uses_the_stored_agent_and_prints_every_way_to_start(initialized_project, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(agent_mod.Path, "home", classmethod(lambda cls: tmp_path))
    stored = agent_path(tmp_path)
    stored.parent.mkdir(parents=True)
    stored.write_bytes(b"x")
    result, _ = _run_trace(initialized_project, _graph(), monkeypatch, "--shell", "posix")
    out = result.output
    assert result.exit_code == 0, out
    for label in ("A jar:", "Maven:", "Gradle:", "An IDE or another launcher"):
        assert label in out
    assert str(stored) in out.replace("\n", "") and "--get-agent downloads it" not in out


def test_trace_says_clearly_when_the_backend_is_not_java(initialized_project, monkeypatch) -> None:
    from codemind.core.graph import CodeGraph, GraphNode

    g = CodeGraph.empty("py")
    g.add_node(GraphNode(id="app.views", name="views", type="module", language="python", package="app", file="app/views.py"))
    result, _ = _run_trace(initialized_project, g, monkeypatch)
    out = " ".join(result.output.split())
    assert result.exit_code == 0 and "The graph has no Java code" in out and "not supported" in out
    assert "--get-agent downloads it on request" in out


def test_trace_rejects_an_unknown_shell(initialized_project, monkeypatch) -> None:
    result, _ = _run_trace(initialized_project, _graph(), monkeypatch, "--shell", "fish")
    assert result.exit_code == 2
