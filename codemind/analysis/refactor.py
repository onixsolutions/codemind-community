"""Refactoring suggestions for how components are connected, each a small plan with evidence.

These are opinions backed by the graph, kept apart from issues (things that are broken). Only
rules the graph can show are used: dependencies that are never called, cycles (and the cheapest
link to cut), layers used in the wrong direction, components making HTTP calls themselves, and
classes with so many dependencies that their methods fall into separate groups. Nothing here
changes any file; each suggestion carries a request to paste into an AI assistant.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from codemind.analysis.ignore import members_key
from codemind.analysis.issues import _cycle_path, _loc, _where, injection_groups
from codemind.core.graph import EDGE_CALLS, EDGE_CROSS_LAYER, EDGE_INJECTS, CodeGraph, GraphNode

# A class with at least this many dependencies on other project classes gets a split check.
# Across five real projects (35 to 4,000 components) 95% of classes have five or fewer.
MANY_DEPENDENCIES = 8
# A dependency most methods use (a mapper, a logger, a config) does not separate them.
_SHARED_SHARE = 0.6

# Logging, messages, translation, clocks: used everywhere, never a reason to split a class.
_CROSS_CUTTING = re.compile(r"Log(ger|ging)?\b|Log(ger|ging)?Service|SnackBar|Toast|Translat|I18n|Clock|Notifier|"
                            r"MessageSource|ObjectMapper", re.IGNORECASE)

ORDER = {"break_cycle": 0, "unused_dependency": 1, "wrong_layer": 2, "http_in_component": 3, "split_class": 4}
KINDS = {
    "break_cycle": "Break a dependency cycle",
    "unused_dependency": "Remove a dependency that is never used",
    "wrong_layer": "Use the layers in one direction",
    "http_in_component": "Move HTTP calls out of a UI component",
    "split_class": "Split a class that does several jobs",
}
_LIFECYCLE = {"<init>", "constructor", "ngOnInit", "ngOnDestroy", "ngOnChanges", "ngAfterViewInit",
              "ngAfterContentInit", "ngDoCheck", "init", "afterPropertiesSet", "destroy", "postConstruct"}
_LAYER = {"component": 0, "directive": 0, "controller": 1, "service": 2, "repository": 3, "entity": 4}


@dataclass
class Refactoring:
    kind: str
    title: str
    why: str
    steps: list[str]
    effort: str                                          # small | medium | large
    evidence: list[dict] = field(default_factory=list)   # {"component", "file", "line", "note"}
    affected: list[str] = field(default_factory=list)    # names of components that depend on the change
    components: list[str] = field(default_factory=list)  # node ids, the first is the main one
    key: str = ""                                        # stable identity, see Issue.key

    def to_dict(self) -> dict:
        return asdict(self)

    def request(self) -> str:
        """A request a developer can paste into an AI assistant to carry out the refactoring."""
        steps = " ".join(f"{i}. {s}" for i, s in enumerate(self.steps, 1))
        where = "; ".join(f"{_where(e)} ({e['note']})" if e.get("note") else _where(e) for e in self.evidence[:6])
        checks = f" Components that depend on this and should still work afterwards: {', '.join(self.affected[:12])}." \
            if self.affected else ""
        return (f"Refactor: {self.title}. Why: {self.why} Steps: {steps} Evidence: {where}.{checks} "
                "Keep behaviour unchanged and run the tests after each step.")


def _use(node: GraphNode) -> dict:
    return (node.metadata or {}).get("dependency_use") or {}


def _dependents(graph: CodeGraph, node_id: str) -> list[str]:
    names = {graph.nodes[e.source].name for e in graph.edges
             if e.target == node_id and e.kind in (EDGE_INJECTS, EDGE_CALLS, EDGE_CROSS_LAYER)
             and e.source in graph.nodes and e.source != node_id}
    return sorted(names)


def _injected(graph: CodeGraph) -> dict[str, list[GraphNode]]:
    out: dict[str, list[GraphNode]] = {}
    for e in graph.edges:
        if e.kind == EDGE_INJECTS and e.source in graph.nodes and e.target in graph.nodes and e.source != e.target:
            out.setdefault(e.source, []).append(graph.nodes[e.target])
    return out


def _is_test(node: GraphNode) -> bool:
    f = node.file.replace("\\", "/")
    return "/test/" in f or "/tests/" in f or ".spec." in f or ".test." in f or f.startswith("test")


def _calls_on(node: GraphNode, target: GraphNode) -> dict:
    return _use(node).get("calls", {}).get(target.name) or {}


# ── rules ────────────────────────────────────────────────────────────────────


def _break_cycles(graph: CodeGraph, injected: dict[str, list[GraphNode]]) -> list[Refactoring]:
    adj = {k: [t.id for t in v] for k, v in injected.items()}
    out = []
    for group in injection_groups(graph):
        start = min(group, key=lambda i: graph.nodes[i].name)
        path = _cycle_path(adj, start, set(group))
        links = list(zip(path, path[1:]))
        # The cheapest link to cut is the one used at the fewest places.
        # On a tie, cut the back-reference from the class fewer others depend on (a helper to its owner).
        def cost(link: tuple[str, str]) -> tuple[int, int, int]:
            a, b = graph.nodes[link[0]], graph.nodes[link[1]]
            c = _calls_on(a, b)
            return (c.get("sites", 0), len(c.get("methods", [])), len(_dependents(graph, a.id)))
        a_id, b_id = min(links, key=cost)
        a, b = graph.nodes[a_id], graph.nodes[b_id]
        c = _calls_on(a, b)
        names = " → ".join(graph.nodes[i].name for i in path)
        evidence = [{**_loc(graph.nodes[x]), "line": _calls_on(graph.nodes[x], graph.nodes[y]).get("line", 0),
                     "note": f"uses {graph.nodes[y].name}"} for x, y in links]
        if b.name in (_use(a).get("unused") or []):
            steps = [f"Remove the {b.name} dependency from {a.name}: nothing in {a.name} uses it, so the cycle "
                     "exists only on paper."]
            effort = "small"
        elif not _use(a):
            steps = [f"Cut one link, for example {a.name} → {b.name}. CodeMind could not read which calls it "
                     "carries; look at what each class uses of the other and cut the lighter side.",
                     f"Give {a.name} only what it needs from {b.name} through a small interface or a callback, "
                     "or move the shared logic into a new class that neither depends on."]
            effort = "medium"
        elif not c.get("sites"):
            steps = [f"Cut the link {a.name} → {b.name}: CodeMind found no direct calls through it (it may be "
                     "passed on or used as a method reference). Check, then remove it or pass in only what is used."]
            effort = "small"
        else:
            used = ", ".join(f"`{m}()`" for m in c["methods"][:6])
            steps = [
                f"Cut the link {a.name} → {b.name}; it is the lightest in the cycle ({c['sites']} call(s), "
                f"to {used}, first at {a.file}:{c['line']}).",
                f"Give {a.name} only what it needs: a small interface (or a callback) with {used}, which "
                f"{b.name} implements or passes in, so {a.name} no longer depends on {b.name} itself.",
                "If both classes need the same logic, move it into a new class that neither depends on.",
            ]
            effort = "medium"
        out.append(Refactoring(
            kind="break_cycle", title=f"Break the cycle {names}", effort=effort,
            why=("Classes in a cycle can only be changed, tested and understood together; with constructor "
                 "injection the framework may refuse to start."),
            steps=steps, evidence=evidence, affected=_dependents(graph, a_id),
            components=[a_id, b_id] + [i for i in path[:-1] if i not in (a_id, b_id)],
            key=f"break_cycle:{members_key(group)}",
        ))
    return out


def _unused_dependencies(graph: CodeGraph) -> list[Refactoring]:
    out = []
    for node in graph.nodes.values():
        unused = _use(node).get("unused") or []
        if not unused or _is_test(node):
            continue
        names = ", ".join(unused)
        out.append(Refactoring(
            kind="unused_dependency", effort="small",
            title=f"{node.name} injects {names} but never uses {'it' if len(unused) == 1 else 'them'}",
            why="An unused dependency makes the class look more coupled than it is, and keeps it in "
                "other classes' impact for no reason.",
            steps=[f"Delete the field{'s' if len(unused) > 1 else ''} {names} from {node.name} (and the "
                   "constructor parameter or @Autowired), then compile."],
            evidence=[{**_loc(node, node.line), "note": "declared, never referenced in the class"}],
            components=[node.id] + [n.id for n in graph.nodes.values() if n.name in unused][:4],
            key=f"unused_dependency:{node.id}:{','.join(sorted(unused))}",
        ))
    return out


def _wrong_layers(graph: CodeGraph, injected: dict[str, list[GraphNode]]) -> list[Refactoring]:
    out = []
    holders: dict[str, list[GraphNode]] = {}
    for src_id, targets in injected.items():
        for t in targets:
            holders.setdefault(t.id, []).append(graph.nodes[src_id])
    for src_id, targets in injected.items():
        src = graph.nodes[src_id]
        if _is_test(src) or src.language in ("typescript", "javascript"):
            continue
        for dst in targets:
            if src.type not in _LAYER or dst.type not in _LAYER:
                continue
            skips = src.type == "controller" and dst.type == "repository"
            upward = _LAYER[dst.type] < _LAYER[src.type] and src.type != "component"
            if not (skips or upward):
                continue
            c = _calls_on(src, dst)
            used = ", ".join(f"`{m}()`" for m in c.get("methods", [])[:6]) or "it"
            if skips:
                owner = _owning_service(dst, holders.get(dst.id, []), {t.id for t in targets})
                if owner is not None:
                    already = " (which it already injects)" if owner.id in {t.id for t in targets} else ""
                    steps = [f"{owner.name}{already} already uses {dst.name}. Add methods there for what "
                             f"{src.name} does with {used}.",
                             f"Call those methods from {src.name} and remove its {dst.name} field."]
                else:
                    steps = [f"Create a service for {dst.name} and move what {src.name} does with {used} into it.",
                             f"Inject the service into {src.name} and remove its {dst.name} field."]
                why = ("Controllers should handle HTTP and hand the work to services. Data access in a "
                       "controller cannot be reused by another entry point, and transactions are easy to get wrong.")
                title = f"{src.name} reads and writes {dst.name} itself"
            else:
                steps = [f"{src.name} ({src.type}) depends on {dst.name} ({dst.type}), a layer above it. Move "
                         f"what it needs from {dst.name} ({used}) down into {src.name}'s layer, or pass the "
                         "result in as a parameter.",
                         f"Remove the {dst.name} field from {src.name}."]
                why = "Lower layers that depend on higher ones create hidden cycles and make the layers impossible to test alone."
                title = f"{src.name} depends on {dst.name}, a layer above it"
            out.append(Refactoring(
                kind="wrong_layer", title=title, why=why, steps=steps, effort="small",
                evidence=[{**_loc(src, c.get("line", 0)),
                           "note": f"{c['sites']} call(s) to {dst.name}" if c.get("sites") else f"uses {dst.name}"},
                          _loc(dst, dst.line)],
                affected=_dependents(graph, src.id), components=[src.id, dst.id],
                key=f"wrong_layer:{src.id}:{dst.id}",
            ))
    return out


def _owning_service(repo: GraphNode, holders: list[GraphNode], injected_into_caller: set[str]) -> GraphNode | None:
    """The service a repository's work should go through: one the caller already injects, then the one
    named after the repository's entity, then the one that calls it most."""
    services = [h for h in holders if h.type == "service" and not _is_test(h)]
    if not services:
        return None
    entity = repo.name.removesuffix("Repository").removesuffix("Repo").lower()

    def rank(s: GraphNode) -> tuple:
        named = s.name.lower().removesuffix("serviceimpl").removesuffix("service") == entity
        return (s.id not in injected_into_caller, not named,
                -_calls_on(s, repo).get("sites", 0), s.name)

    best = min(services, key=rank)
    if best.id in injected_into_caller or rank(best)[1] is False or _calls_on(best, repo).get("sites", 0) >= 3:
        return best
    return None


def _http_in_components(graph: CodeGraph) -> list[Refactoring]:
    out = []
    services: dict[str, GraphNode] = {}
    for n in graph.nodes.values():
        if n.type == "service" and n.language in ("typescript", "javascript"):
            for path in (n.metadata or {}).get("api_calls", []):
                literal = [s for s in path.split("{")[0].split("/") if s]
                if len(literal) >= 2:  # "/api" alone says nothing about which API
                    services.setdefault("/" + "/".join(literal), n)
    for node in graph.nodes.values():
        if node.type != "component" or _is_test(node):
            continue
        details = [d for d in (node.metadata or {}).get("call_details") or []
                   if d.get("line") and d.get("code") != "template input"]
        calls = list(dict.fromkeys(d["path"] for d in details))
        if not calls:
            continue
        matches = [(len(p), s) for c in calls for p, s in services.items() if (c + "/").startswith(p + "/")]
        owner = max(matches, key=lambda m: m[0])[1] if matches else None
        listed = ", ".join(f"`{c}`" for c in calls[:4])
        target = (f"{owner.name}, which already calls the same API" if owner else
                  f"a new service (e.g. `{node.name.removesuffix('Component')}Service`)")
        out.append(Refactoring(
            kind="http_in_component", effort="small",
            title=f"{node.name} makes HTTP calls itself",
            why="A component that calls the backend directly mixes display and data access; the call "
                "cannot be reused, cached or mocked in tests.",
            steps=[f"Move the request(s) to {listed} into {target}.",
                   f"Inject that service into {node.name} and call it instead of HttpClient."],
            evidence=[{**_loc(node, d.get("line", 0)), "note": f"{d.get('method', '')} {d.get('path', '')}".strip()}
                      for d in details[:4]] or [_loc(node, node.line)],
            affected=_dependents(graph, node.id), components=[node.id] + ([owner.id] if owner else []),
            key=f"http_in_component:{node.id}",
        ))
    return out


def _method_groups(methods: dict[str, list[str]]) -> tuple[list[tuple[list[str], list[str]]], list[str]]:
    """Group methods that share dependencies. Returns ([(methods, deps)], shared deps)."""
    if not methods:
        return [], []
    count: dict[str, int] = {}
    for deps in methods.values():
        for d in deps:
            count[d] = count.get(d, 0) + 1
    shared = sorted(d for d, k in count.items()
                    if (k / len(methods) >= _SHARED_SHARE and len(methods) > 2) or _CROSS_CUTTING.search(d))
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for m, deps in methods.items():
        own = [d for d in deps if d not in shared]
        find("m:" + m)
        for d in own:
            parent[find("m:" + m)] = find("d:" + d)
    groups: dict[str, tuple[list[str], list[str]]] = {}
    for key in list(parent):
        root = find(key)
        ms, ds = groups.setdefault(root, ([], []))
        (ms if key.startswith("m:") else ds).append(key[2:])
    result = [(sorted(ms), sorted(ds)) for ms, ds in groups.values() if ms and ds]
    result.sort(key=lambda g: (-len(g[1]), g[0]))
    return result, shared


def _split_classes(graph: CodeGraph, injected: dict[str, list[GraphNode]]) -> list[Refactoring]:
    out = []
    for src_id, targets in injected.items():
        node = graph.nodes[src_id]
        names = sorted({t.name for t in targets})
        if len(names) < MANY_DEPENDENCIES or _is_test(node):
            continue
        methods = {m: d for m, d in _use(node).get("methods", {}).items()
                   if m not in _LIFECYCLE and m != node.name}
        groups, shared = _method_groups(methods)
        real = sorted((g for g in groups if len(g[0]) >= 2), key=lambda g: (-len(g[0]), g[0]))
        seen = {d for _ms, ds in real for d in ds} | set(shared)
        if len(real) < 2 or len(seen & set(names)) < 0.6 * len(names):
            continue  # one job, or too little of the class read to say how it divides
        existing = {n.name: n for n in graph.nodes.values()}
        base = node.name
        for suffix in ("ServiceImpl", "Service", "Controller", "Resource", "Component", "Manager"):
            if base.endswith(suffix) and base != suffix:
                base, kind_suffix = base[: -len(suffix)], suffix
                break
        else:
            kind_suffix = ""
        steps = [f"{node.name} has {len(names)} dependencies, and its methods fall into {len(real)} groups that "
                 "use different ones:"]
        for i, (ms, ds) in enumerate(real[:5], 1):
            shown = ", ".join(f"`{m}()`" for m in ms[:6]) + (f" and {len(ms) - 6} more" if len(ms) > 6 else "")
            if i == 1:
                steps.append(f"Keep in {node.name}: {shown}, using {', '.join(ds)}.")
                continue
            anchor = next((d for d in ds if d.endswith("Repository")), ds[0])
            stem = anchor.removesuffix("Repository").removesuffix("ServiceImpl").removesuffix("Service")
            name = f"{stem}{kind_suffix}" if (anchor.endswith("Repository") and kind_suffix == "Service") \
                or stem.startswith(base) else f"{base}{stem}{kind_suffix}"
            into = f"into the existing {name}" if name in existing and name != node.name else f"into a new `{name}`"
            steps.append(f"Move {shown} {into}; they use {', '.join(ds)}, which nothing else in {node.name} needs.")
        if shared:
            steps.append(f"Each new class takes the dependencies all groups share: {', '.join(shared)}.")
        steps.append(f"Keep {node.name} as a thin facade that delegates, so callers do not change at first; "
                     "move callers over afterwards.")
        out.append(Refactoring(
            kind="split_class", effort="large",
            title=f"Split {node.name}: {len(real)} groups of methods share no dependencies",
            why="A class whose methods use separate sets of dependencies is doing several jobs; each change "
                "to one job risks the others, and every caller depends on all of them.",
            steps=steps,
            evidence=[{**_loc(node, node.line), "note": f"{len(names)} dependencies: {', '.join(names)}"}],
            affected=_dependents(graph, node.id), components=[node.id],
            key=f"split_class:{node.id}",
        ))
    return out


def use_data_missing(graph: CodeGraph) -> bool:
    """True when the graph was built before CodeMind recorded how dependencies are used."""
    parsed = [n for n in graph.nodes.values() if n.language in ("java", "typescript")]
    return bool(parsed) and not any("dependency_use" in (n.metadata or {}) for n in parsed)


def find_refactorings(graph: CodeGraph) -> list[Refactoring]:
    """Suggestions in the order to do them: cycles first, splits last."""
    injected = _injected(graph)
    found = (_break_cycles(graph, injected) + _unused_dependencies(graph) + _wrong_layers(graph, injected)
             + _http_in_components(graph) + _split_classes(graph, injected))
    found.sort(key=lambda r: (ORDER[r.kind], r.title))
    return found
