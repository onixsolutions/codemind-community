"""A failed request always says something true: what was recorded, and nothing invented.

The span shapes follow what agent 2.34.0 sent for Spring PetClinic REST: with controller
telemetry on, the framework's call of a controller method is a span of the Spring Web MVC
instrumentation; the generated method list adds a span of the "methods" instrumentation for the
same method inside it.
"""

from __future__ import annotations

from codemind.trace.otlp import decode_traces
from codemind.trace.store import TraceStore, build_steps, mask_values
from tests.test_trace.test_trace import PKG, _export, _graph, _method, _span

WEBMVC = "io.opentelemetry.spring-webmvc-6.0"
METHODS = "io.opentelemetry.methods"


def _spans(scoped: list[tuple[str, list[bytes]]]) -> list[dict]:
    """Spans from exports of several instrumentation scopes, as one request."""
    out: list[dict] = []
    for scope, spans in scoped:
        out += decode_traces(_export(spans, scope=scope))
    return out


def _server(status: int, route: str = "/orders", method: str = "POST") -> bytes:
    return _span(1, 0, f"{method} {route}", 2, 0, 100, {
        "http.request.method": method, "http.route": route, "http.response.status_code": status})


def _exc(type_: str, message: str, stack: str = "") -> list[tuple[str, dict]]:
    return [("exception", {"exception.type": type_, "exception.message": message, "exception.stacktrace": stack})]


def test_the_framework_call_and_the_method_are_one_step_that_says_the_method_ran() -> None:
    spans = _spans([
        (WEBMVC, [_span(2, 1, "OrderController.create", 1, 5, 90, _method("OrderController", "create"))]),
        (METHODS, [_span(3, 2, "OrderController.create", 1, 6, 80, _method("OrderController", "create")),
                   _span(4, 3, "OrderService.place", 1, 10, 70, _method("OrderService", "place"))]),
        ("io.opentelemetry.tomcat", [_server(201)]),
    ])
    view = build_steps(_graph(), spans)
    rows = [(s["depth"], s["kind"], s["name"], s.get("handler", False), s.get("body", False)) for s in view["steps"]]
    assert rows == [
        (0, "request", "POST /orders", False, False),
        (1, "method", "OrderController.create", True, True),        # two spans, one step
        (2, "method", "OrderService.place", False, False),
    ]
    assert "scope" not in view["steps"][1]                            # internal only
    assert view["steps"][1]["file"] == "src/OrderController.java"     # for "open in editor"
    assert (view["failed"], view["nodes"]) == (False, [f"{PKG}.OrderController", f"{PKG}.OrderService"])
    assert view["last_method"] == "OrderService.place"


def test_a_method_calling_itself_is_not_merged_away() -> None:
    spans = _spans([
        (METHODS, [_span(2, 1, "OrderService.place", 1, 5, 90, _method("OrderService", "place")),
                   _span(3, 2, "OrderService.place", 1, 6, 80, _method("OrderService", "place"))]),
        ("io.opentelemetry.tomcat", [_server(200)]),
    ])
    assert [s["depth"] for s in build_steps(_graph(), spans)["steps"]] == [0, 1, 2]


def test_a_request_rejected_while_it_is_read_shows_the_exception_on_the_framework_call() -> None:
    message = ("Validation failed for argument [0] with 1 errors: [Field error in object 'order' on field "
               "'email': rejected value [someone@example.org]; codes [Email.order.email]; default message [bad]]")
    spans = _spans([
        (WEBMVC, [_span(2, 1, "OrderController.create", 1, 5, 20, _method("OrderController", "create"),
                        events=_exc("org.springframework.web.bind.MethodArgumentNotValidException", message,
                                    "x: y\n\tat org.springframework.web.Thing.run(Thing.java:1)\n"), error=True)]),
        ("io.opentelemetry.tomcat", [_server(400)]),
    ])
    view = build_steps(_graph(), spans)
    step = view["steps"][1]
    assert step["handler"] and not step.get("body")                  # no step inside the method recorded
    assert step["exception"]["type"].endswith("MethodArgumentNotValidException")
    assert "someone@example.org" not in step["exception"]["message"]  # the value the client sent
    assert "field 'email': rejected value [masked]; codes [Email.order.email]" in step["exception"]["message"]
    assert step["exception"]["frames"] == [] and step["exception"]["frames_total"] == 1
    assert (view["status"], view["failed"], view["error"]) == (400, True, True)


def test_a_failure_with_no_exception_is_still_failed_and_says_how_far_it_got() -> None:
    spans = _spans([
        (WEBMVC, [_span(2, 1, "OrderController.get", 1, 5, 90, _method("OrderController", "get"))]),
        (METHODS, [_span(3, 2, "OrderController.get", 1, 6, 80, _method("OrderController", "get")),
                   _span(4, 3, "OrderRepository.findById", 1, 10, 70, _method("OrderRepository", "findById")),
                   _span(5, 4, "SELECT shop.orders", 3, 11, 12, {"db.statement": "select * from orders where id=?"})]),
        ("io.opentelemetry.tomcat", [_server(404, "/orders/{id}", "GET")]),
    ])
    view = build_steps(_graph(), spans)
    assert (view["status"], view["error"], view["failed"], view["exception"]) == (404, False, True, "")
    assert view["last_method"] == "OrderRepository.findById" and (view["mapped"], view["sql"]) == (2, 1)


def test_a_request_answered_before_any_component_ran_has_no_last_method() -> None:
    # A security filter's 401: the agent records sendError on the response wrapper, no project code.
    spans = _spans([
        ("io.opentelemetry.servlet-javax-common", [_span(2, 1, "HttpServletResponseWrapper.sendError", 1, 5, 6, {
            "code.namespace": "jakarta.servlet.http.HttpServletResponseWrapper", "code.function": "sendError"})]),
        ("io.opentelemetry.tomcat", [_server(401, "/orders", "GET")]),
    ])
    view = build_steps(_graph(), spans)
    assert (view["failed"], view["mapped"], view["unmapped"], view["last_method"], view["nodes"]) == (True, 0, 1, "", [])


def test_values_spring_quotes_in_messages_are_masked_and_the_rest_is_kept() -> None:
    assert mask_values("For input string: \"abc\"") == "For input string: (masked)"
    assert mask_values("rejected value [a; b]; codes [x]") == "rejected value [masked]; codes [x]"
    assert mask_values("rejected value [null]]") == "rejected value [masked]]"
    # a value holding "]]" is masked whole when Spring's "; codes [" follows (seen on PetClinic)
    assert mask_values("field 'a': rejected value [x]] tail]; codes [P.a]") == "field 'a': rejected value [masked]; codes [P.a]"
    # Jackson, as seen on PetClinic with a date that is not one
    jackson = ('JSON parse error: Cannot deserialize value of type `java.time.LocalDate` from String "no-date": '
               "Failed to deserialize (java.time.format.DateTimeParseException) Text 'no-date' could not be parsed at index 0")
    assert "no-date" not in mask_values(jackson) and "from String (masked)" in mask_values(jackson)
    assert mask_values("Unrecognized token 'secret': was expecting") == "Unrecognized token (masked): was expecting"
    assert mask_values("no stock for order 7") == "no stock for order 7"     # the application's own text stays


def test_the_list_marks_failed_requests_and_lists_the_components_each_ran() -> None:
    store = TraceStore(_graph())
    store.add(decode_traces(_export([_server(200, "/a", "GET")])))
    store.add(decode_traces(_export([_span(1, 0, "GET /b", 2, 5, 9, {"http.route": "/b", "http.response.status_code": 404},
                                           trace=2)])))
    rows = {r["route"]: r for r in store.requests()}
    assert (rows["/a"]["failed"], rows["/b"]["failed"]) == (False, True)
    assert rows["/a"]["nodes"] == [] and "steps" not in rows["/a"]


def test_the_page_states_the_failure_in_words() -> None:
    from codemind.viewer.render import build_view_data, render_html

    page = render_html({**build_view_data(_graph()), "live": True, "ids": []})
    assert "Failed, and no exception was recorded." in page
    assert "Why it ended this way was not recorded; the application log may say." in page
    assert "No step inside the method was recorded." in page
    assert "rototype" not in page
