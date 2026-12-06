"""Settings for the OpenTelemetry Java agent, generated from the graph.

The agent records HTTP requests and SQL statements on its own, but not a project's own
methods. Its ``otel.instrumentation.methods.include`` setting lists the methods to record, as
``pkg.Class[method1,method2];pkg.Other[method3]``. The graph knows every controller, service
and repository and their public methods, so the list is written from it.
"""

from __future__ import annotations

import re

from codemind.analysis.paths import role
from codemind.core.graph import CodeGraph

TRACED_ROLES = ("ctl", "svc", "repo")
_JAVA_NAME = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")
_CLASS_ID = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*(\.[A-Za-z_$][A-Za-z0-9_$]*)*$")


def traced_methods(graph: CodeGraph) -> dict[str, list[str]]:
    """Fully qualified Java class name -> its method names, for controllers, services and
    repositories. Names are deduplicated (the agent records every overload of a name) and the
    constructor is left out."""
    out: dict[str, list[str]] = {}
    for node in graph.nodes.values():
        if node.language != "java" or role(node) not in TRACED_ROLES or not _CLASS_ID.match(node.id):
            continue
        names = sorted({m for m in node.methods if _JAVA_NAME.match(m) and m != node.name})
        if names:
            out[node.id] = names
    return dict(sorted(out.items()))


def methods_include(methods: dict[str, list[str]]) -> str:
    return ";".join(f"{cls}[{','.join(names)}]" for cls, names in methods.items())


def agent_properties(graph: CodeGraph, port: int, service: str = "") -> tuple[str, dict]:
    """The agent's configuration file and what it covers: ``(text, {"classes", "methods"})``.

    Only traces are exported, to this computer, and the agent's own masking of values in SQL
    is left on.
    """
    methods = traced_methods(graph)
    lines = [
        "# Written by `codemind trace`. Settings for the OpenTelemetry Java agent.",
        "# Traces go to CodeMind on this computer only; metrics and logs are not sent.",
        f"otel.service.name={service or graph.project or 'app'}",
        "otel.traces.exporter=otlp",
        "otel.metrics.exporter=none",
        "otel.logs.exporter=none",
        "otel.exporter.otlp.protocol=http/protobuf",
        f"otel.exporter.otlp.endpoint=http://127.0.0.1:{port}",
        "otel.bsp.schedule.delay=500",
        "# Values in SQL are replaced with ? by the agent. Keep this on.",
        "otel.instrumentation.common.db-statement-sanitizer.enabled=true",
    ]
    if methods:
        lines.append(f"otel.instrumentation.methods.include={methods_include(methods)}")
    stats = {"classes": len(methods), "methods": sum(len(m) for m in methods.values())}
    return "\n".join(lines) + "\n", stats
