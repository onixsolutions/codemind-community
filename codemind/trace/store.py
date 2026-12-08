"""Recent requests recorded at run time, matched to the graph.

Spans arrive in batches, children before their request. They are grouped by trace; a trace
becomes a request when its server span lands. Everything is kept in memory only, and only the
attributes named here are kept: no headers, no query strings, no addresses.
"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict

from codemind.core.graph import CodeGraph

MAX_REQUESTS = 50          # finished requests kept
MAX_PENDING = 200          # traces still waiting for their request span
MAX_SPANS = 2000           # spans kept per request
MAX_STEPS = 400            # steps sent to the page per request
MAX_TEXT = 2000            # characters of one SQL statement or exception message
MAX_FRAMES = 12

MAX_CLASSES_SEEN = 5000    # distinct recorded class names remembered for the graph check

# Scopes (instrumentation names) of the agent's spans that this module treats specially.
HANDLER_SCOPE = "io.opentelemetry.spring-webmvc"      # the framework calling a controller method
DATA_SCOPE = "io.opentelemetry.spring-data"           # a Spring Data repository call
# Framework classes: their spans say nothing about whether the graph matches the project.
# Named by package, not "org.springframework." as a whole: Spring's own samples live there.
_FRAMEWORK = ("org.springframework.web.", "org.springframework.boot.", "org.springframework.data.",
              "org.springframework.security.", "org.springframework.http.", "org.springframework.cloud.",
              "org.springdoc.", "springfox.", "io.swagger.", "java.", "javax.", "jakarta.", "org.apache.",
              "org.hibernate.", "io.micrometer.", "com.sun.", "sun.", "kotlin.")

# Spring's and Jackson's messages for a rejected request quote what the client sent. These
# quotes are masked, as the agent masks values in SQL; the rest of the message (field, rule,
# type) is kept. Other messages can still quote a value; the page says so.
MASKED_PATTERNS = (
    # Bean validation: "rejected value [...]; codes [" (up to the codes, so "]]" in a value is masked too)
    (re.compile(r"rejected value \[.*?\](?=; codes \[)", re.S), "rejected value [masked]"),
    (re.compile(r"rejected value \[[^\]]*\]"), "rejected value [masked]"),
    # Type conversion of a path or query value: 'For input string: "abc"'
    (re.compile(r'For input string: "[^"]*"'), "For input string: (masked)"),
    # Jackson: 'from String "abc"', "Text 'abc' could not be parsed", "Unrecognized token 'abc'"
    (re.compile(r'from String "(?:[^"\\]|\\.)*"'), "from String (masked)"),
    (re.compile(r"Text '[^']*' could not be parsed"), "Text (masked) could not be parsed"),
    (re.compile(r"Unrecognized token '[^']*'"), "Unrecognized token (masked)"),
)


def mask_values(message: str) -> str:
    """An exception message with the request values Spring and Jackson quote in it masked."""
    for pattern, replacement in MASKED_PATTERNS:
        message = pattern.sub(replacement, message)
    return message


_PROXY = re.compile(r"\$\$(SpringCGLIB|EnhancerBySpringCGLIB|EnhancerByCGLIB|FastClassBySpringCGLIB)\$\$.*$")
_FRAME = re.compile(r"^\s*at\s+(?:[\w.$-]+/)?([\w.$]+)\.([\w$<>]+)\(([^():]*)(?::(\d+))?\)")


def class_of(attrs: dict) -> tuple[str, str]:
    """(class, method) a span says it ran, or ("", ""). Both the older attribute names
    (``code.namespace`` + ``code.function``) and the newer single ``code.function.name`` are read."""
    cls, method = str(attrs.get("code.namespace") or ""), str(attrs.get("code.function") or "")
    full = str(attrs.get("code.function.name") or "")
    if not cls and "." in full:
        cls, method = full.rsplit(".", 1)
    return _PROXY.sub("", cls), method


def node_for(graph: CodeGraph, cls: str) -> str:
    """The graph node for a fully qualified class name, or "". Exact match only: a simple name
    is never matched, so a span is never guessed onto a component."""
    node = graph.nodes.get(cls) if cls else None
    return node.id if node is not None and node.language == "java" else ""


def parse_frames(graph: CodeGraph, stacktrace: str) -> tuple[list[dict], int]:
    """The stack frames that are in the graph (at most MAX_FRAMES), and how many frames there
    were in all. A frame gives the class, method and line; the file comes from the graph."""
    frames, total = [], 0
    for line in stacktrace.splitlines():
        m = _FRAME.match(line)
        if not m:
            continue
        total += 1
        cls = _PROXY.sub("", m.group(1))
        node_id = node_for(graph, cls)
        if not node_id:
            continue
        frame = {"node": node_id, "method": m.group(2), "file": graph.nodes[node_id].file,
                 "line": int(m.group(4) or 0)}
        # The agent wraps a recorded method, which repeats its frame without a line number.
        if frames and (frames[-1]["node"], frames[-1]["method"]) == (node_id, frame["method"]) and not frame["line"]:
            continue
        if len(frames) < MAX_FRAMES:
            frames.append(frame)
    return frames, total


def _exception(graph: CodeGraph, span: dict) -> dict | None:
    for event in span["events"]:
        if event["name"] != "exception":
            continue
        attrs = event["attrs"]
        frames, total = parse_frames(graph, str(attrs.get("exception.stacktrace") or ""))
        return {"type": str(attrs.get("exception.type") or ""),
                "message": mask_values(str(attrs.get("exception.message") or ""))[:MAX_TEXT],
                "frames": frames, "frames_total": total}
    return None


def build_steps(graph: CodeGraph, spans: list[dict]) -> dict:
    """One request's spans as ordered steps: depth-first, each parent's children by start time.

    A step is ``request`` (the HTTP request), ``method`` (a method of the project, with ``node``
    when its class is in the graph), ``sql`` (a statement) or ``other`` (anything else the agent
    recorded, shown as itself). Neighbouring steps that are the same in everything but time are
    merged into one with a ``count``, so a query run once per row reads as "x 10".
    """
    by_id = {s["span_id"]: s for s in spans}
    children: dict[str, list[dict]] = {}
    roots = []
    for span in spans:
        if span["parent_id"] in by_id:
            children.setdefault(span["parent_id"], []).append(span)
        else:
            roots.append(span)
    server = next((s for s in roots if s["kind"] == "server"), None) or next(
        (s for s in spans if s["kind"] == "server"), None)
    t0 = server["start"] if server else min((s["start"] for s in spans), default=0)

    steps: list[dict] = []

    def describe(span: dict, depth: int, inside: str) -> dict:
        attrs = span["attrs"]
        cls, method = class_of(attrs)
        sql = attrs.get("db.query.text") or attrs.get("db.statement")
        step = {"depth": depth, "name": span["name"], "ms": round((span["end"] - span["start"]) / 1e6, 2),
                "at": round((span["start"] - t0) / 1e6, 2), "error": span["status"] == "error", "count": 1,
                "scope": span.get("scope", "")}
        if span["kind"] == "server":
            step["kind"] = "request"
        elif sql is not None:
            step.update(kind="sql", sql=str(sql)[:MAX_TEXT], inside=inside,
                        table=str(attrs.get("db.collection.name") or attrs.get("db.sql.table") or ""))
        elif cls:
            node_id = node_for(graph, cls)
            step.update(kind="method", cls=cls, method=method, node=node_id)
            if node_id:            # where the class is, read from the code: for "open in editor"
                step.update(file=graph.nodes[node_id].file, line=graph.nodes[node_id].line)
            if str(span.get("scope") or "").startswith(HANDLER_SCOPE):
                step["handler"] = True
        else:
            step.update(kind="other", inside=inside)
        exc = _exception(graph, span)
        if exc:
            step["exception"] = exc
            step["error"] = True
        return step

    def walk(span: dict, depth: int, inside: str, outer: dict | None = None) -> None:
        kids = sorted(children.get(span["span_id"], []), key=lambda s: s["start"])
        if (outer is not None and outer.get("kind") == "method" and outer.get("handler")
                and span.get("scope") != outer.get("scope")
                and class_of(span["attrs"]) == (outer["cls"], outer["method"])):
            # One call, two spans: the framework calling the controller method (controller
            # telemetry) and the method itself (the generated method list). Shown as one step,
            # which now says that the method's own code ran.
            outer["body"] = True
            exc = _exception(graph, span)
            if exc and "exception" not in outer:
                outer["exception"], outer["error"] = exc, True
            for kid in kids:
                walk(kid, depth, inside, None)
            return
        step = describe(span, depth, inside)
        last = steps[-1] if steps else None
        same = (last is not None and not kids and last.get("leaf") and last["depth"] == depth
                and all(last.get(k) == step.get(k) for k in ("kind", "name", "sql", "cls", "method", "error"))
                and "exception" not in step and "exception" not in last)
        if same:
            last["count"] += 1
            last["ms"] = round(last["ms"] + step["ms"], 2)
            return
        step["leaf"] = not kids
        steps.append(step)
        here = step.get("node") or inside
        for kid in kids:
            walk(kid, depth + 1, here, step)

    for root in sorted(roots, key=lambda s: (s["kind"] != "server", s["start"])):
        walk(root, 0, "")
    for n, step in enumerate(steps):
        step.pop("leaf", None)
        step.pop("scope", None)
        # An exception passes up through every recorded caller. Only the innermost step is
        # where it was thrown; the callers are marked so the page shows it once.
        exc = step.get("exception")
        for inner in steps[n + 1:]:
            if exc is None or inner["depth"] <= step["depth"]:
                break
            other = inner.get("exception")
            if other and (other["type"], other["message"]) == (exc["type"], exc["message"]):
                exc["propagated"] = True
                break

    methods = [s for s in steps if s["kind"] == "method"]
    attrs = server["attrs"] if server else {}
    status = attrs.get("http.response.status_code")
    status = int(status) if isinstance(status, int) else None
    error = any(s["error"] for s in steps) or (status is not None and status >= 500)
    nodes: list[str] = []
    for s in methods:
        if s["node"] and s["node"] not in nodes:
            nodes.append(s["node"])
    summary = {
        "method": str(attrs.get("http.request.method") or ""), "route": str(attrs.get("http.route") or ""),
        "name": server["name"] if server else (spans[0]["name"] if spans else ""),
        "status": status,
        "ms": round((server["end"] - server["start"]) / 1e6, 2) if server else 0,
        "started": server["start"] // 1_000_000 if server else 0,          # epoch milliseconds
        "error": error,
        # Failed: a status of 400 or more, or an error recorded on a step.
        "failed": error or (status is not None and status >= 400),
        # The components that ran, in the order they first ran (for "requests through it").
        "nodes": nodes,
        # The last method of a class in the graph that started: how far the request got.
        "last_method": next((s["cls"].rsplit(".", 1)[-1] + "." + s["method"] for s in reversed(methods) if s["node"]), ""),
        "exception": next((s["exception"]["type"] for s in steps if "exception" in s), ""),
        "service": spans[0].get("service", "") if spans else "",
        "spans": len(spans), "sql": sum(s["count"] for s in steps if s["kind"] == "sql"),
        "methods": sum(s["count"] for s in methods),
        "mapped": sum(s["count"] for s in methods if s["node"]),
        "unmapped": sum(s["count"] for s in methods if not s["node"]),
        "other": sum(s["count"] for s in steps if s["kind"] == "other"),
    }
    return {**summary, "steps": steps[:MAX_STEPS], "steps_left_out": max(0, len(steps) - MAX_STEPS)}


class TraceStore:
    """The most recent requests, in memory. Safe to use from several threads."""

    def __init__(self, graph: CodeGraph) -> None:
        self._graph = graph
        self._lock = threading.Lock()
        self._pending: OrderedDict[str, list[dict]] = OrderedDict()
        self._done: OrderedDict[str, dict] = OrderedDict()
        self.received = 0          # spans received in all
        self.dropped = 0           # spans not kept: no request arrived for them, or over a limit
        # Classes of the project the agent recorded by itself (controllers called by the
        # framework, Spring Data repositories), and those of them the graph does not have.
        self._seen: set[str] = set()
        self._missing: set[str] = set()

    def _check_class(self, span: dict) -> None:
        scope = str(span.get("scope") or "")
        if not scope.startswith((HANDLER_SCOPE, DATA_SCOPE)) or len(self._seen) >= MAX_CLASSES_SEEN:
            return
        cls = class_of(span["attrs"])[0]
        if not cls or cls.startswith(_FRAMEWORK) or cls in self._seen:
            return
        self._seen.add(cls)
        if not node_for(self._graph, cls):
            self._missing.add(cls)

    def add(self, spans: list[dict], dropped: int = 0) -> None:
        """Keep a batch of spans. *dropped* counts spans of the batch that were not decoded."""
        with self._lock:
            self.received += len(spans) + dropped
            self.dropped += dropped
            touched = set()
            for span in spans:
                self._check_class(span)
                trace_id = span["trace_id"]
                done = self._done.get(trace_id)
                bucket = done["spans"] if done else self._pending.setdefault(trace_id, [])
                if len(bucket) >= MAX_SPANS:
                    self.dropped += 1
                    (done or {}).update(truncated=True)
                    continue
                bucket.append(span)
                touched.add(trace_id)
            for trace_id in touched:
                spans_of = self._pending.get(trace_id)
                if spans_of is not None and any(s["kind"] == "server" for s in spans_of):
                    del self._pending[trace_id]
                    self._done[trace_id] = {"spans": spans_of, "truncated": len(spans_of) >= MAX_SPANS}
                if trace_id in self._done:
                    self._done[trace_id].pop("view", None)     # rebuilt on the next read
            while len(self._done) > MAX_REQUESTS:
                self._done.popitem(last=False)
            while len(self._pending) > MAX_PENDING:
                _, lost = self._pending.popitem(last=False)
                self.dropped += len(lost)

    def _view(self, trace_id: str) -> dict:
        entry = self._done[trace_id]
        if "view" not in entry:
            entry["view"] = {"id": trace_id, "truncated": entry["truncated"],
                             **build_steps(self._graph, entry["spans"])}
        return entry["view"]

    def requests(self) -> list[dict]:
        """Newest first, without the steps."""
        with self._lock:
            rows = [{k: v for k, v in self._view(t).items() if k not in ("steps", "steps_left_out")}
                    for t in self._done]
        return sorted(rows, key=lambda r: r["started"], reverse=True)

    def request(self, trace_id: str) -> dict | None:
        with self._lock:
            return self._view(trace_id) if trace_id in self._done else None

    def clear(self) -> None:
        """Forget every recorded request (the counts of what was received stay)."""
        with self._lock:
            self._pending.clear()
            self._done.clear()

    def graph_check(self) -> dict:
        """How many of the project classes the agent recorded on its own are in the graph.

        Only controllers called by the framework and Spring Data repositories are counted:
        the methods CodeMind asked the agent to record come from the graph, so they always
        match. ``mismatch`` is true when at least 3 such classes were seen and most of them are
        not in the graph: the graph is then probably from an older scan or another project.
        """
        seen, missing = len(self._seen), len(self._missing)
        return {"classes_seen": seen, "classes_missing": missing,
                "missing_examples": sorted(self._missing)[:5],
                "mismatch": seen >= 3 and missing * 2 > seen}

    def stats(self) -> dict:
        with self._lock:
            return {"received": self.received, "dropped": self.dropped, "waiting": len(self._pending),
                    "kept": len(self._done), "max_requests": MAX_REQUESTS, **self.graph_check()}
