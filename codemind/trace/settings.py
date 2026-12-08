"""Settings for the OpenTelemetry Java agent, generated from the graph.

The agent records HTTP requests and SQL statements on its own, but not a project's own
methods. Its ``otel.instrumentation.methods.include`` setting lists the methods to record, as
``pkg.Class[method1,method2];pkg.Other[method3]``. The graph knows every controller, service
and repository and their public methods, so the list is written from it.

The agent also has a setting that records the framework's call of each controller method
(``otel.instrumentation.common.controller-telemetry.enabled``, before agent 2.34
``...common.experimental.controller-telemetry.enabled``; off by default). It
is turned on: a request the framework rejects before or while calling the controller (a
validation error, a body that is not valid JSON, a path value of the wrong type) then shows
the exception on that call instead of an empty request. The agent's documentation calls the
setting experimental.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from codemind.analysis.paths import role
from codemind.core.graph import CodeGraph

TRACED_ROLES = ("ctl", "svc", "repo")        # in this order when the list must be cut
ROLE_NAMES = {"ctl": "controllers", "svc": "services", "repo": "repositories"}
# The list is cut at this many classes: the largest list that was measured. With agent 2.34.0
# on Spring PetClinic REST (three interleaved runs each) the JVM was ready after 24.5-26.8 s
# with its own 30 classes, 26.0-28.8 s with 2,409 classes and 33.4-35.5 s with 20,000 classes
# (200,000 methods, a 1.2 MB settings file), with no warning. Those classes did not exist in the
# sample, so this is the cost of reading and matching the list. --package chooses what to
# record when a project has more.
MAX_CLASSES = 20_000
_JAVA_NAME = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")
_CLASS_ID = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*(\.[A-Za-z_$][A-Za-z0-9_$]*)*$")


@dataclass
class Selection:
    """Which classes the agent is asked to record, and what was left out."""

    methods: dict[str, list[str]] = field(default_factory=dict)      # class -> method names
    left_out: dict[str, int] = field(default_factory=dict)           # role -> classes over the cut
    outside_packages: int = 0                                        # classes not in --package
    packages: list[str] = field(default_factory=list)

    def stats(self) -> dict:
        return {"classes": len(self.methods), "methods": sum(len(m) for m in self.methods.values()),
                "left_out": dict(self.left_out), "outside_packages": self.outside_packages,
                "packages": list(self.packages), "max_classes": MAX_CLASSES}


def _in_packages(class_id: str, packages: list[str]) -> bool:
    return not packages or any(class_id == p or class_id.startswith(p + ".") for p in packages)


def select_methods(graph: CodeGraph, packages: list[str] | None = None,
                   max_classes: int = MAX_CLASSES) -> Selection:
    """Controllers first, then services, then repositories, up to *max_classes* classes.

    With *packages*, only classes in those packages (or below them) are chosen. Method names are
    deduplicated (the agent records every overload of a name) and the constructor is left out.
    """
    packages = [p.strip().rstrip(".") for p in packages or [] if p.strip().rstrip(".")]
    by_role: dict[str, dict[str, list[str]]] = {r: {} for r in TRACED_ROLES}
    outside = 0
    for node in graph.nodes.values():
        r = role(node)
        if node.language != "java" or r not in TRACED_ROLES or not _CLASS_ID.match(node.id):
            continue
        names = sorted({m for m in node.methods if _JAVA_NAME.match(m) and m != node.name})
        if not names:
            continue
        if not _in_packages(node.id, packages):
            outside += 1
            continue
        by_role[r][node.id] = names
    chosen: dict[str, list[str]] = {}
    left_out: dict[str, int] = {}
    for r in TRACED_ROLES:
        for class_id in sorted(by_role[r]):
            if len(chosen) < max_classes:
                chosen[class_id] = by_role[r][class_id]
            else:
                left_out[ROLE_NAMES[r]] = left_out.get(ROLE_NAMES[r], 0) + 1
    return Selection(dict(sorted(chosen.items())), left_out, outside, packages)


def traced_methods(graph: CodeGraph) -> dict[str, list[str]]:
    """Fully qualified Java class name -> its method names, for controllers, services and
    repositories (all of them, without the cut)."""
    return select_methods(graph, max_classes=10**9).methods


def methods_include(methods: dict[str, list[str]]) -> str:
    return ";".join(f"{cls}[{','.join(names)}]" for cls, names in methods.items())


def agent_properties(graph: CodeGraph, port: int, service: str = "", packages: list[str] | None = None,
                     max_classes: int = MAX_CLASSES) -> tuple[str, dict]:
    """The agent's configuration file and what it covers: ``(text, stats)``.

    ``stats`` has ``classes`` and ``methods`` (what will be recorded), ``left_out`` (classes
    over the cut, by role), ``outside_packages`` and ``packages``. Only traces are exported, to
    this computer, and the agent's own masking of values in SQL is left on.
    """
    selection = select_methods(graph, packages, max_classes)
    lines = [
        "# Written by `codemind trace` for this computer (it holds the port CodeMind listens on).",
        "# Settings for the OpenTelemetry Java agent. Not meant for version control.",
        "# Traces go to CodeMind on this computer only; metrics and logs are not sent.",
        f"otel.service.name={service or graph.project or 'app'}",
        "otel.traces.exporter=otlp",
        "otel.metrics.exporter=none",
        "otel.logs.exporter=none",
        "otel.exporter.otlp.protocol=http/protobuf",
        f"otel.exporter.otlp.endpoint=http://127.0.0.1:{port}",
        "otel.bsp.schedule.delay=500",
        "# Each setting below is written under its current name and the older one, so older agents",
        "# read it too; a recent agent logs a deprecation warning for the older name.",
        "# Values in SQL are replaced with ? by the agent. Keep this on.",
        "otel.instrumentation.common.db.query-sanitization.enabled=true",
        "otel.instrumentation.common.db-statement-sanitizer.enabled=true",
        "# Record the framework's call of each controller method, so a request rejected while it is",
        "# read (validation, malformed JSON) shows where. The agent documents it as experimental.",
        "otel.instrumentation.common.controller-telemetry.enabled=true",
        "otel.instrumentation.common.experimental.controller-telemetry.enabled=true",
    ]
    if selection.methods:
        lines.append(f"otel.instrumentation.methods.include={methods_include(selection.methods)}")
    return "\n".join(lines) + "\n", selection.stats()
