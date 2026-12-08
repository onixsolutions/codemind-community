"""Live request tracing: reading the agent's export, the settings written for the agent,
matching spans to the graph, and turning one request's spans into ordered steps.

Test bytes are built here with a small encoder. A real export is never used as a fixture: it
carries the machine's host name, user name and paths.
"""

from __future__ import annotations

import gzip
import json
import struct
import threading
import urllib.error
import urllib.request

import pytest

from codemind.core.graph import CodeGraph, GraphNode
from codemind.trace.otlp import OtlpError, decode_traces
from codemind.trace.server import make_server
from codemind.trace.settings import agent_properties, methods_include, traced_methods
from codemind.trace.store import (
    MAX_REQUESTS,
    TraceStore,
    build_steps,
    class_of,
    node_for,
    parse_frames,
)
from codemind.viewer.render import build_view_data, render_html

PKG = "com.shop"


# ── a minimal protobuf encoder, for test input only ──────────────────────────
def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _len(number: int, payload: bytes) -> bytes:
    return _varint(number << 3 | 2) + _varint(len(payload)) + payload


def _int(number: int, value: int) -> bytes:
    return _varint(number << 3) + _varint(value)


def _fixed64(number: int, value: int) -> bytes:
    return _varint(number << 3 | 1) + struct.pack("<Q", value)


def _attr(key: str, value: object) -> bytes:
    if isinstance(value, bool):
        any_value = _int(2, int(value))
    elif isinstance(value, int):
        any_value = _int(3, value)
    else:
        any_value = _len(1, str(value).encode())
    return _len(1, key.encode()) + _len(2, any_value)


def _span(span_id: int, parent: int, name: str, kind: int, start: int, end: int, attrs: dict | None = None,
          events: list[tuple[str, dict]] | None = None, error: bool = False, trace: int = 1) -> bytes:
    body = _len(1, trace.to_bytes(16, "big")) + _len(2, span_id.to_bytes(8, "big"))
    if parent:
        body += _len(4, parent.to_bytes(8, "big"))
    body += _len(5, name.encode()) + _int(6, kind) + _fixed64(7, start * 1_000_000) + _fixed64(8, end * 1_000_000)
    body += _varint(16 << 3 | 5) + struct.pack("<I", 1)          # flags: a fixed32 the reader skips
    for key, value in (attrs or {}).items():
        body += _len(9, _attr(key, value))
    for event_name, event_attrs in events or []:
        body += _len(11, _len(2, event_name.encode()) + b"".join(_len(3, _attr(k, v)) for k, v in event_attrs.items()))
    if error:
        body += _len(15, _int(3, 2))
    return body


def _export(spans: list[bytes], scope: str = "io.opentelemetry.methods", service: str = "shop") -> bytes:
    resource = _len(1, _attr("service.name", service)) + _len(1, _attr("host.name", "secret-host"))
    scope_spans = _len(1, _len(1, scope.encode())) + b"".join(_len(2, s) for s in spans)
    return _len(1, _len(1, resource) + _len(2, scope_spans))


def _method(cls: str, method: str) -> dict:
    return {"code.namespace": f"{PKG}.{cls}", "code.function": method}


STACK = f"""java.lang.IllegalStateException: no stock
\tat {PKG}.OrderService.place(OrderService.java:42)
\tat {PKG}.OrderService.place(OrderService.java)
\tat java.base/java.lang.reflect.Method.invoke(Method.java:568)
\tat org.springframework.aop.Thing.proceed(Thing.java:10)
\tat {PKG}.OrderController$$SpringCGLIB$$0.create(<generated>)
\tat {PKG}.OrderController.create(OrderController.java:17)
"""


def _request_spans(trace: int = 1, fail: bool = False) -> list[bytes]:
    """GET /orders/{id}: controller -> service -> repository (an interface) -> 3 equal queries."""
    exc = [("exception", {"exception.type": "java.lang.IllegalStateException", "exception.message": "no stock",
                          "exception.stacktrace": STACK})] if fail else []
    sql = {"db.statement": "select * from orders where id=?", "db.sql.table": "orders"}
    return [
        _span(5, 4, "SELECT shop.orders", 3, 30, 31, sql, trace=trace),
        _span(6, 4, "SELECT shop.orders", 3, 32, 33, sql, trace=trace),
        _span(7, 4, "SELECT shop.orders", 3, 34, 35, sql, trace=trace),
        _span(4, 3, "OrderRepository.findById", 1, 25, 40, _method("OrderRepository", "findById"), trace=trace),
        _span(8, 3, "Helper.check", 1, 41, 42, _method("util.Helper", "check"), trace=trace),
        _span(3, 2, "OrderService.place", 1, 20, 50, _method("OrderService", "place"), events=exc, error=fail, trace=trace),
        _span(9, 2, "Transaction.commit", 1, 51, 52, trace=trace),
        _span(2, 1, "OrderController.create", 1, 10, 60, _method("OrderController$$SpringCGLIB$$0", "create"),
              events=exc, error=fail, trace=trace),
        _span(1, 0, "GET /orders/{id}", 2, 0, 70, {
            "http.request.method": "GET", "http.route": "/orders/{id}", "http.response.status_code": 500 if fail else 200,
            "url.query": "token=secret", "user_agent.original": "curl/8", "client.address": "client-nine"}, trace=trace),
    ]


def _graph() -> CodeGraph:
    g = CodeGraph.empty("shop")
    for name, kind, methods in [
        ("OrderController", "controller", ["create", "list", "create"]),
        ("OrderService", "service", ["place", "OrderService"]),
        ("OrderRepository", "repository", ["findById", "save"]),
        ("Order", "entity", ["getId"]),
        ("Mapper", "class", ["map"]),
    ]:
        g.add_node(GraphNode(id=f"{PKG}.{name}", name=name, type=kind, language="java", package=PKG,
                             file=f"src/{name}.java", methods=methods))
    g.add_node(GraphNode(id="src/app/order.service", name="OrderService", type="service", language="typescript",
                         package="src/app", file="src/app/order.service.ts", methods=["load"]))
    return g


# ── reading the export ───────────────────────────────────────────────────────
def test_decode_reads_ids_times_kind_attributes_events_and_status() -> None:
    spans = decode_traces(_export(_request_spans(fail=True)))
    assert len(spans) == 9
    root = next(s for s in spans if s["kind"] == "server")
    assert root["trace_id"] == f"{1:032x}" and root["span_id"] == f"{1:016x}" and root["parent_id"] == ""
    assert root["name"] == "GET /orders/{id}" and (root["start"], root["end"]) == (0, 70_000_000)
    assert root["attrs"]["http.response.status_code"] == 500 and root["service"] == "shop"
    service = next(s for s in spans if s["name"] == "OrderService.place")
    assert service["parent_id"] == f"{2:016x}" and service["status"] == "error" and service["scope"] == "io.opentelemetry.methods"
    assert service["events"][0]["name"] == "exception"
    assert service["events"][0]["attrs"]["exception.type"] == "java.lang.IllegalStateException"


def test_decode_skips_fields_it_does_not_know_and_rejects_what_is_not_an_export() -> None:
    unknown = _len(99, b"later addition") + _int(98, 7) + _fixed64(97, 1)
    assert len(decode_traces(unknown + _export(_request_spans()))) == 9
    assert decode_traces(b"") == []
    with pytest.raises(OtlpError):
        decode_traces(b"\x0a\xff\xff\xff\xff\x0f")           # a length that runs past the end
    with pytest.raises(OtlpError):
        decode_traces(_export([_len(1, b"short")]))            # a span without proper ids


# ── settings for the agent ───────────────────────────────────────────────────
def test_traced_methods_are_the_java_controllers_services_and_repositories() -> None:
    methods = traced_methods(_graph())
    assert methods == {
        f"{PKG}.OrderController": ["create", "list"],           # a repeated name once: every overload is recorded
        f"{PKG}.OrderRepository": ["findById", "save"],
        f"{PKG}.OrderService": ["place"],                       # the constructor is left out
    }                                                           # no entity, no plain class, no TypeScript
    assert methods_include(methods) == (
        f"{PKG}.OrderController[create,list];{PKG}.OrderRepository[findById,save];{PKG}.OrderService[place]")


def test_agent_properties_send_traces_only_to_this_computer_and_keep_sql_masked() -> None:
    text, stats = agent_properties(_graph(), 4318)
    props = dict(line.split("=", 1) for line in text.splitlines() if line and not line.startswith("#"))
    assert props["otel.exporter.otlp.endpoint"] == "http://127.0.0.1:4318"
    assert props["otel.exporter.otlp.protocol"] == "http/protobuf"
    assert props["otel.metrics.exporter"] == "none" and props["otel.logs.exporter"] == "none"
    assert props["otel.instrumentation.common.db-statement-sanitizer.enabled"] == "true"     # older agents
    assert props["otel.instrumentation.common.db.query-sanitization.enabled"] == "true"      # 2.34 and later
    assert props["otel.instrumentation.common.controller-telemetry.enabled"] == "true"
    assert props["otel.instrumentation.common.experimental.controller-telemetry.enabled"] == "true"
    assert props["otel.service.name"] == "shop"
    assert props["otel.instrumentation.methods.include"].startswith(f"{PKG}.OrderController[")
    assert (stats["classes"], stats["methods"], stats["left_out"], stats["outside_packages"]) == (3, 5, {}, 0)
    empty, stats = agent_properties(CodeGraph.empty("x"), 1)
    assert "methods.include" not in empty and (stats["classes"], stats["methods"]) == (0, 0)


# ── matching spans to the graph ──────────────────────────────────────────────
def test_a_span_matches_a_component_by_its_full_class_name_only() -> None:
    g = _graph()
    assert class_of(_method("OrderService", "place")) == (f"{PKG}.OrderService", "place")
    assert class_of({"code.function.name": f"{PKG}.OrderService.place"}) == (f"{PKG}.OrderService", "place")   # newer name
    assert class_of(_method("OrderController$$SpringCGLIB$$0", "create"))[0] == f"{PKG}.OrderController"       # a Spring proxy
    assert class_of({"db.statement": "select 1"}) == ("", "")
    assert node_for(g, f"{PKG}.OrderService") == f"{PKG}.OrderService"
    assert node_for(g, "OrderService") == ""                    # a simple name is never matched
    assert node_for(g, "other.pkg.OrderService") == ""          # nor the same name in another package
    assert node_for(g, "src/app/order.service") == ""           # nor a component of another language
    assert node_for(g, "") == ""


def test_stack_frames_keep_only_classes_in_the_graph_with_their_file_and_line() -> None:
    frames, total = parse_frames(_graph(), STACK)
    assert total == 6
    assert frames == [
        {"node": f"{PKG}.OrderService", "method": "place", "file": "src/OrderService.java", "line": 42},
        {"node": f"{PKG}.OrderController", "method": "create", "file": "src/OrderController.java", "line": 0},
        {"node": f"{PKG}.OrderController", "method": "create", "file": "src/OrderController.java", "line": 17},
    ]                                                           # the agent's repeat of OrderService.place is dropped
    assert parse_frames(_graph(), "no frames here") == ([], 0)


# ── spans of one request -> ordered steps ────────────────────────────────────
def test_steps_are_in_call_order_with_depth_and_equal_neighbours_merged() -> None:
    view = build_steps(_graph(), decode_traces(_export(_request_spans())))
    rows = [(s["depth"], s["kind"], s["name"], s["count"]) for s in view["steps"]]
    assert rows == [
        (0, "request", "GET /orders/{id}", 1),
        (1, "method", "OrderController.create", 1),
        (2, "method", "OrderService.place", 1),
        (3, "method", "OrderRepository.findById", 1),
        (4, "sql", "SELECT shop.orders", 3),                    # one query run three times
        (3, "method", "Helper.check", 1),
        (2, "other", "Transaction.commit", 1),
    ]
    sql = view["steps"][4]
    assert sql["sql"] == "select * from orders where id=?" and sql["ms"] == 3.0 and sql["inside"] == f"{PKG}.OrderRepository"
    assert view["steps"][1]["ms"] == 50.0 and view["steps"][1]["at"] == 10.0
    assert (view["method"], view["route"], view["status"], view["ms"], view["error"]) == ("GET", "/orders/{id}", 200, 70.0, False)
    assert (view["spans"], view["methods"], view["mapped"], view["unmapped"], view["sql"], view["other"]) == (9, 4, 3, 1, 3, 1)


def test_a_span_that_matches_nothing_is_shown_as_itself_never_dropped_or_guessed() -> None:
    view = build_steps(_graph(), decode_traces(_export(_request_spans())))
    helper = next(s for s in view["steps"] if s["name"] == "Helper.check")
    assert helper["node"] == "" and helper["cls"] == f"{PKG}.util.Helper"
    assert view["steps"][1]["node"] == f"{PKG}.OrderController"          # matched through the proxy name


def test_an_exception_is_reported_where_it_was_thrown_and_marked_on_the_callers() -> None:
    view = build_steps(_graph(), decode_traces(_export(_request_spans(fail=True))))
    assert view["status"] == 500 and view["error"] and view["exception"] == "java.lang.IllegalStateException"
    controller, service = view["steps"][1], view["steps"][2]
    assert service["exception"]["message"] == "no stock" and "propagated" not in service["exception"]
    assert service["exception"]["frames"][0] == {
        "node": f"{PKG}.OrderService", "method": "place", "file": "src/OrderService.java", "line": 42}
    assert controller["exception"]["propagated"] is True
    assert controller["error"] and service["error"]


def test_nothing_from_headers_query_strings_or_the_machine_reaches_the_page() -> None:
    store = TraceStore(_graph())
    store.add(decode_traces(_export(_request_spans(fail=True))))
    sent = json.dumps([store.requests(), store.request(f"{1:032x}")])
    for private in ("token=secret", "curl/8", "client-nine", "secret-host", "url.query", "user_agent"):
        assert private not in sent


# ── the store ────────────────────────────────────────────────────────────────
def test_a_trace_becomes_a_request_when_its_server_span_arrives_even_in_a_later_batch() -> None:
    store = TraceStore(_graph())
    spans = decode_traces(_export(_request_spans()))
    store.add(spans[:5])
    assert store.requests() == [] and store.stats()["waiting"] == 1
    store.add(spans[5:])
    listed = store.requests()
    assert [r["route"] for r in listed] == ["/orders/{id}"] and "steps" not in listed[0]
    stats = store.stats()
    assert {k: stats[k] for k in ("received", "dropped", "waiting", "kept", "max_requests")} == {
        "received": 9, "dropped": 0, "waiting": 0, "kept": 1, "max_requests": MAX_REQUESTS}
    assert len(store.request(listed[0]["id"])["steps"]) == 7
    assert store.request("f" * 32) is None


def test_only_the_most_recent_requests_are_kept_and_work_without_a_request_is_not_listed() -> None:
    store = TraceStore(_graph())
    store.add(decode_traces(_export([_span(1, 0, "CREATE TABLE", 3, 0, 1, {"db.statement": "create table t"}, trace=999)])))
    for n in range(1, MAX_REQUESTS + 6):
        store.add(decode_traces(_export([_span(1, 0, "GET /x", 2, n, n + 1, {"http.route": "/x"}, trace=n)])))
    listed = store.requests()
    assert len(listed) == MAX_REQUESTS
    assert listed[0]["id"] == f"{MAX_REQUESTS + 5:032x}" and listed[-1]["id"] == f"{6:032x}"       # newest first
    assert store.stats()["waiting"] == 1                         # the startup statement: kept aside, not a request


# ── the listener ─────────────────────────────────────────────────────────────
@pytest.fixture()
def listener():
    store = TraceStore(_graph())
    server = make_server(store, "<html>page</html>", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", server
    server.shutdown()
    server.server_close()


def _http(url: str, data: bytes | None = None, headers: dict | None = None) -> tuple[int, str, bytes]:
    request = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as err:
        return err.code, err.headers.get("Content-Type", ""), err.read()


def test_listener_takes_an_export_serves_the_page_and_answers_the_page(listener) -> None:
    base, server = listener
    assert server.server_address[0] == "127.0.0.1"                # this computer only
    body = _export(_request_spans())
    assert _http(f"{base}/v1/traces", body, {"Content-Type": "application/x-protobuf"}) == (200, "application/x-protobuf", b"")
    gz = gzip.compress(_export(_request_spans(trace=2)))
    assert _http(f"{base}/v1/traces", gz, {"Content-Encoding": "gzip"})[0] == 200
    assert _http(f"{base}/v1/metrics", b"x")[0] == 200            # accepted and ignored
    assert _http(f"{base}/v1/traces", b"\x0a\xff\xff\xff\xff\x0f")[0] == 400
    assert _http(f"{base}/elsewhere", b"x")[0] == 404

    status, content_type, page = _http(f"{base}/")
    assert status == 200 and content_type.startswith("text/html") and page == b"<html>page</html>"
    live = json.loads(_http(f"{base}/live.json")[2])
    assert live["received"] == 18 and len(live["requests"]) == 2
    detail = json.loads(_http(f"{base}/live/{live['requests'][0]['id']}.json")[2])
    assert detail["steps"][0]["kind"] == "request"
    assert _http(f"{base}/live/{'0' * 32}.json")[0] == 404
    assert _http(f"{base}/live/../secret.json")[0] == 404


def test_listener_answers_only_requests_addressed_to_this_computer(listener) -> None:
    base, _ = listener
    assert _http(f"{base}/live.json", headers={"Host": "evil.example"})[0] == 403
    assert _http(f"{base}/v1/traces", b"", {"Host": "evil.example"})[0] == 403


# ── the page ─────────────────────────────────────────────────────────────────
def test_the_static_page_has_no_live_view_and_the_served_page_turns_it_on() -> None:
    g = _graph()
    data = build_view_data(g)
    static = render_html(data)
    assert '"live":true' not in static and '"ids":' not in static
    assert 'id="btnLive"' not in static                           # the button is only created when live is on
    served = render_html({**data, "live": True, "ids": list(g.nodes)})
    assert '"live":true' in served and f'"{PKG}.OrderService"' in served
