"""The Live view on the page served by `codemind trace`, and the static page without it."""

from __future__ import annotations

from codemind.trace.server import CLEAR_HEADER
from codemind.viewer.render import build_view_data, render_html
from tests.test_trace.test_trace import _graph


def _pages() -> tuple[str, str]:
    data = build_view_data(_graph())
    return render_html(data), render_html({**data, "live": True, "ids": list(_graph().nodes), "trace": {}})


def test_the_served_page_has_the_live_list_controls_and_the_static_page_does_not_turn_them_on() -> None:
    static, served = _pages()
    assert '"live":true' in served and '"live":true' not in static
    for text in ("Filter by path", "Clear list", "Failed only", "Recorded requests through it", "newest first"):
        assert text in served
    assert f'"{CLEAR_HEADER}": "1"' in served                      # the header the listener asks for
    assert "if (LIVE.on) {" in static                               # the Live button is only made when live is on


def test_the_page_keeps_the_promise_in_its_words() -> None:
    _, served = _pages()
    assert "rototype" not in served
    assert "No headers, request bodies, response bodies or variable values are kept" in served
    assert "For development, not production." in served
    assert "Recorded while the backend ran, by the OpenTelemetry Java agent; not read from the code." in served
