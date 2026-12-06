"""The local listener behind ``codemind trace``.

One HTTP server on 127.0.0.1 does three things: it receives the Java agent's trace export
(``POST /v1/traces``), serves the graph page (``GET /``) and answers the page's questions about
recent requests (``GET /live.json``, ``GET /live/<id>.json``). Nothing is sent anywhere.
"""

from __future__ import annotations

import gzip
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from codemind.trace.otlp import OtlpError, decode_traces
from codemind.trace.store import TraceStore

HOST = "127.0.0.1"
MAX_BODY = 16 * 1024 * 1024
_TRACE_PATH = re.compile(r"^/live/([0-9a-f]{32})\.json$")


def make_server(store: TraceStore, page_html: str, port: int) -> ThreadingHTTPServer:
    """A server bound to 127.0.0.1:*port* (0 picks a free port). Call ``serve_forever()``."""
    page = page_html.encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        server_version = "codemind-trace"

        def _send(self, status: int, content_type: str, body: bytes = b"") -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _local(self) -> bool:
            # A web page elsewhere must not be able to read recorded requests by pointing a
            # host name at 127.0.0.1, so only requests addressed to this computer are answered.
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            return host in ("127.0.0.1", "localhost", "[::1]")

        def do_POST(self) -> None:
            if not self._local():
                return self._send(403, "text/plain", b"forbidden")
            try:
                size = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                size = -1
            if size < 0 or size > MAX_BODY:
                return self._send(413, "text/plain", b"too large")
            body = self.rfile.read(size)
            if self.path == "/v1/traces":
                try:
                    if (self.headers.get("Content-Encoding") or "").lower() == "gzip":
                        body = gzip.decompress(body)
                    store.add(decode_traces(body))
                except (OtlpError, OSError, EOFError):
                    return self._send(400, "text/plain", b"not an OTLP trace export (binary protobuf)")
            elif self.path not in ("/v1/metrics", "/v1/logs"):
                return self._send(404, "text/plain", b"not found")
            # An empty Export...ServiceResponse: everything was accepted.
            self._send(200, "application/x-protobuf")

        def do_GET(self) -> None:
            if not self._local():
                return self._send(403, "text/plain", b"forbidden")
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                return self._send(200, "text/html; charset=utf-8", page)
            if path == "/live.json":
                data: object = {"requests": store.requests(), **store.stats()}
            else:
                match = _TRACE_PATH.match(path)
                data = store.request(match.group(1)) if match else None
                if data is None:
                    return self._send(404, "application/json", b'{"error":"not found"}')
            self._send(200, "application/json", json.dumps(data, separators=(",", ":")).encode("utf-8"))

        def log_message(self, *args: object) -> None:      # the command prints its own lines
            pass

    return ThreadingHTTPServer((HOST, port), Handler)
