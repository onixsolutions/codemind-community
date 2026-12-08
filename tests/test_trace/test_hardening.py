"""Limits and safety of the listener, the settings file in git, large projects, a stale graph."""

from __future__ import annotations

import gzip
import json
import threading

import pytest

from codemind.core.graph import CodeGraph, GraphNode
from codemind.core.project import CodemindProject
from codemind.trace import server as server_mod
from codemind.trace.otlp import OtlpError, decode_traces, decode_traces_limited
from codemind.trace.server import TooLargeError, inflate, make_server
from codemind.trace.settings import select_methods
from codemind.trace.store import TraceStore
from tests.test_trace.test_trace import PKG, _export, _graph, _http, _method, _request_spans, _span


@pytest.fixture()
def listener():
    store = TraceStore(_graph())
    server = make_server(store, "<html>page</html>", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", server, store
    server.shutdown()
    server.server_close()


# ── the settings file is per computer and never committed ────────────────────
def test_init_lists_the_settings_file_in_the_codemind_gitignore(tmp_path) -> None:
    from codemind.core.config import CodemindConfig

    project = CodemindProject(tmp_path)
    project.initialize(CodemindConfig(project_name="x"))
    lines = (project.codemind_dir / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "trace-agent.properties" in lines


def test_an_existing_gitignore_gets_the_entry_once_and_keeps_what_it_had(tmp_path) -> None:
    project = CodemindProject(tmp_path)
    project.codemind_dir.mkdir()
    gitignore = project.codemind_dir / ".gitignore"
    gitignore.write_text("index.json", encoding="utf-8")                # no newline at the end
    assert project.ensure_ignored("trace-agent.properties", "why") is True
    assert project.ensure_ignored("trace-agent.properties", "why") is False
    assert gitignore.read_text(encoding="utf-8") == "index.json\n\n# why\ntrace-agent.properties\n"
    other = CodemindProject(tmp_path / "fresh")
    (tmp_path / "fresh").mkdir()
    assert other.ensure_ignored("trace-agent.properties", "why") is True     # no file yet: created
    assert (other.codemind_dir / ".gitignore").read_text(encoding="utf-8") == "# why\ntrace-agent.properties\n"


# ── what the listener accepts ────────────────────────────────────────────────
def test_a_gzip_body_is_refused_when_it_decompresses_to_more_than_the_limit() -> None:
    bomb = gzip.compress(b"\0" * 5000)
    assert len(bomb) < 100
    with pytest.raises(TooLargeError):
        inflate(bomb, limit=4999)
    assert inflate(bomb, limit=5000) == b"\0" * 5000
    with pytest.raises(OtlpError):
        inflate(b"not gzip at all")
    with pytest.raises(OtlpError):
        inflate(gzip.compress(b"abc")[:-6])                               # cut short


def test_the_listener_answers_413_for_a_body_too_large_before_or_after_decompression(listener, monkeypatch) -> None:
    base, _, store = listener
    monkeypatch.setattr(server_mod, "MAX_INFLATED", 1000)
    monkeypatch.setattr(server_mod, "inflate", lambda body: inflate(body, 1000))
    assert _http(f"{base}/v1/traces", gzip.compress(b"\0" * 2000), {"Content-Encoding": "gzip"})[0] == 413
    monkeypatch.setattr(server_mod, "MAX_BODY", 10)
    assert _http(f"{base}/v1/traces", b"x" * 11)[0] == 413
    assert store.stats()["received"] == 0


def test_only_so_many_spans_of_one_batch_are_decoded_and_the_rest_are_counted(listener, monkeypatch) -> None:
    body = _export(_request_spans())
    spans, skipped = decode_traces_limited(body, 4)
    assert (len(spans), skipped) == (4, 5)
    assert decode_traces_limited(body, None) == (decode_traces(body), 0)
    base, _, store = listener
    monkeypatch.setattr(server_mod, "MAX_BATCH_SPANS", 4)
    assert _http(f"{base}/v1/traces", body)[0] == 200
    assert (store.stats()["received"], store.stats()["dropped"]) == (9, 5)


def test_the_listener_is_on_this_computer_only_and_checks_the_host_name(listener) -> None:
    base, server, _ = listener
    assert server.server_address[0] == "127.0.0.1"
    for host in ("evil.example", "evil.example:80", "127.0.0.1.evil.example", ""):
        assert _http(f"{base}/live.json", headers={"Host": host})[0] == 403, host
        assert _http(f"{base}/", headers={"Host": host})[0] == 403, host
    for host in ("127.0.0.1", "localhost:1234"):
        assert _http(f"{base}/live.json", headers={"Host": host})[0] == 200, host


def test_the_list_is_cleared_only_with_the_page_s_header(listener) -> None:
    base, _, store = listener
    _http(f"{base}/v1/traces", _export(_request_spans()))
    assert len(store.requests()) == 1
    assert _http(f"{base}/live/clear", b"")[0] == 403                     # a plain form post cannot clear it
    assert _http(f"{base}/live/clear", b"", {"X-CodeMind-Clear": "1", "Host": "evil.example"})[0] == 403
    assert _http(f"{base}/live/clear", b"", {"X-CodeMind-Clear": "1"}) == (200, "application/json", b'{"cleared":true}')
    assert store.requests() == [] and json.loads(_http(f"{base}/live.json")[2])["received"] == 9


# ── large projects ───────────────────────────────────────────────────────────
def _big_graph(controllers: int, services: int, repositories: int) -> CodeGraph:
    g = CodeGraph.empty("big")
    for kind, count in (("controller", controllers), ("service", services), ("repository", repositories)):
        for n in range(count):
            pkg = f"com.big.{kind}{n % 3}"
            g.add_node(GraphNode(id=f"{pkg}.{kind.title()}{n}", name=f"{kind.title()}{n}", type=kind, language="java",
                                 package=pkg, file=f"src/{kind}{n}.java", methods=["run"]))
    return g


def test_a_long_list_is_cut_controllers_first_then_services_and_says_what_was_left_out() -> None:
    sel = select_methods(_big_graph(4, 5, 6), max_classes=7)
    stats = sel.stats()
    assert stats["classes"] == 7 and sum(1 for c in sel.methods if ".controller" in c) == 4
    assert stats["left_out"] == {"services": 2, "repositories": 6}


def test_packages_choose_what_is_recorded() -> None:
    sel = select_methods(_big_graph(4, 5, 6), packages=["com.big.service1", "com.big.controller0."])
    assert sorted(sel.methods) == ["com.big.controller0.Controller0", "com.big.controller0.Controller3",
                                   "com.big.service1.Service1", "com.big.service1.Service4"]
    assert sel.outside_packages == 11 and sel.packages == ["com.big.service1", "com.big.controller0"]
    assert select_methods(_big_graph(1, 0, 0), packages=["com.big.controller"]).methods == {}   # whole names only


# ── a graph that does not match the running code ─────────────────────────────
def _handled(trace: int, cls: str) -> list[dict]:
    spans = decode_traces(_export([_span(2, 1, f"{cls}.get", 1, 1, 2, {"code.namespace": cls, "code.function": "get"},
                                         trace=trace)], scope="io.opentelemetry.spring-webmvc-6.0"))
    return spans + decode_traces(_export([_span(1, 0, "GET /x", 2, 0, 3, {"http.route": "/x"}, trace=trace)]))


def test_most_recorded_controllers_missing_from_the_graph_means_a_stale_graph() -> None:
    store = TraceStore(_graph())
    store.add(_handled(1, f"{PKG}.OrderController"))
    store.add(_handled(2, "org.springframework.web.servlet.resource.ResourceHttpRequestHandler"))   # framework: not counted
    assert store.stats()["mismatch"] is False and store.stats()["classes_seen"] == 1
    for n, cls in enumerate(["com.renamed.A", "com.renamed.B", "com.renamed.C"], start=3):
        store.add(_handled(n, cls))
    stats = store.stats()
    assert (stats["classes_seen"], stats["classes_missing"], stats["mismatch"]) == (4, 3, True)
    assert stats["missing_examples"] == ["com.renamed.A", "com.renamed.B", "com.renamed.C"]


def test_methods_from_the_generated_list_do_not_count_for_the_graph_check() -> None:
    store = TraceStore(_graph())
    store.add(decode_traces(_export([_span(2, 1, "X.y", 1, 1, 2, _method("gone.X", "y"))])))
    assert store.stats()["classes_seen"] == 0


def test_a_project_in_a_spring_named_package_is_still_checked() -> None:
    store = TraceStore(_graph())
    store.add(_handled(1, "org.springframework.samples.petclinic.OwnerController"))
    assert store.stats()["classes_missing"] == 1


# ── the command ──────────────────────────────────────────────────────────────
def _run_trace(project: CodemindProject, graph: CodeGraph, monkeypatch, *args: str):
    from typer.testing import CliRunner

    from codemind.cli import app
    from codemind.graph.store import GraphStore
    from codemind.trace.server import TraceServer

    GraphStore().save(graph, project.codemind_dir)
    seen = {}

    def stop(self):                                  # the command would serve until Ctrl+C
        seen["page"] = self.page.decode("utf-8")
        raise KeyboardInterrupt

    monkeypatch.setattr(TraceServer, "serve_forever", stop)
    result = CliRunner().invoke(app, ["trace", "--path", str(project.root), "--port", "0", "--no-open", *args])
    return result, seen.get("page", "")


def test_trace_writes_the_settings_keeps_them_out_of_git_and_serves_the_live_page(initialized_project, monkeypatch) -> None:
    gitignore = initialized_project.codemind_dir / ".gitignore"
    gitignore.write_text("index.json\n", encoding="utf-8")             # a project from before this entry
    result, page = _run_trace(initialized_project, _graph(), monkeypatch)
    assert result.exit_code == 0, result.output
    settings = (initialized_project.codemind_dir / "trace-agent.properties").read_text(encoding="utf-8")
    assert "otel.exporter.otlp.endpoint=http://127.0.0.1:" in settings
    assert "trace-agent.properties" in gitignore.read_text(encoding="utf-8").splitlines()
    assert "5 methods of 3 controllers" in " ".join(result.output.split())
    assert '"live":true' in page and '"trace":{' in page and "Stopped." in result.output


def test_trace_with_packages_says_what_is_not_recorded(initialized_project, monkeypatch) -> None:
    result, _ = _run_trace(initialized_project, _big_graph(4, 5, 6), monkeypatch, "--package", "com.big.service1")
    assert result.exit_code == 0, result.output
    assert "13 classes outside com.big.service1 are not recorded" in " ".join(result.output.split())
    settings = (initialized_project.codemind_dir / "trace-agent.properties").read_text(encoding="utf-8")
    assert "com.big.service1.Service1[run];com.big.service1.Service4[run]" in settings
