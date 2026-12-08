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

ORDER = {"break_cycle": 0, "unused_dependency": 1, "wrong_layer": 2, "foreign_repository": 3,
         "module_cycle": 4, "http_in_component": 5, "split_class": 6}
KINDS = {
    "break_cycle": "Break a dependency cycle",
    "unused_dependency": "Remove a dependency that is never used",
    "wrong_layer": "Use the layers in one direction",
    "foreign_repository": "Keep a repository inside its module",
    "module_cycle": "Make two modules depend one way",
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


# Package segments that name a layer, not a feature. A class's module is its package without
# these at the end: `shop.orders.service` and `shop.orders.repository` are both module
# `shop.orders`. A project laid out by layer only (`shop.service`, `shop.repository`) is one
# module, and the module rules stay silent on it.
_LAYER_SEGMENTS = {
    "controller", "controllers", "service", "services", "repository", "repositories", "repo", "repos",
    "entity", "entities", "model", "models", "dto", "dtos", "impl", "config", "configuration",
    "mapper", "mappers", "web", "rest", "api", "dao", "util", "utils", "helper", "helpers",
    "component", "components", "enums", "exception", "exceptions", "scheduler", "schedulers",
    "job", "jobs", "scheduled", "event", "events", "listener", "listeners", "validator", "validators",
}


def module_of(node: GraphNode) -> str:
    """The feature package a Java class belongs to, or "" when it cannot be told."""
    if node.language != "java":
        return ""
    parts = (node.package or node.id.rsplit(".", 1)[0]).split(".")
    while len(parts) > 1 and parts[-1].lower() in _LAYER_SEGMENTS:
        parts.pop()
    return ".".join(parts)


def _short_modules(graph: CodeGraph) -> dict[str, str]:
    """Every module's name without the package prefix all of them share (`com.shop.orders` -> `orders`)."""
    modules = {m for m in (module_of(n) for n in graph.nodes.values() if not _is_test(n)) if m}
    split = [m.split(".") for m in modules]
    common = 0
    if len(split) > 1:
        for column in zip(*split, strict=False):
            if len(set(column)) > 1:
                break
            common += 1
        common = min(common, min(len(p) for p in split) - 1)
    return {m: ".".join(m.split(".")[common:]) or m for m in modules}


def _apart(a: str, b: str) -> bool:
    """Two different modules, neither inside the other (a package and its sub-package are one family)."""
    return bool(a and b) and a != b and not a.startswith(b + ".") and not b.startswith(a + ".")


_READS = ("find", "get", "exists", "count", "read", "load", "query", "search", "list", "fetch", "is", "has")


def _only_reads(src: GraphNode, dst: GraphNode) -> bool:
    """Every call *src* makes on *dst* is a lookup by its name. False when the calls were not read."""
    methods = _calls_on(src, dst).get("methods", [])
    return bool(methods) and all(m.lower().startswith(_READS) for m in methods)


def _managed_links(graph: CodeGraph, injected: dict[str, list[GraphNode]]) -> list[tuple[GraphNode, GraphNode]]:
    """Injection between container-managed Java classes of different modules, tests left out."""
    from codemind.analysis.issues import _managed

    links = []
    for src_id, targets in injected.items():
        src = graph.nodes[src_id]
        if src.language != "java" or _is_test(src) or not _managed(src):
            continue
        for dst in targets:
            if dst.language == "java" and _managed(dst) and not _is_test(dst) and \
                    _apart(module_of(src), module_of(dst)):
                links.append((src, dst))
    return links


def _use_note(src: GraphNode, dst: GraphNode) -> tuple[str, int, int]:
    """How *src* uses *dst*: (text, line, call sites). Says so when the calls were not read."""
    if "dependency_use" not in (src.metadata or {}):
        return "how it is used was not read", 0, 0
    c = _calls_on(src, dst)
    if dst.name in _use(src).get("unused", []):
        return "injected but never used", c.get("line", 0), 0
    methods = ", ".join(f"`{m}()`" for m in c.get("methods", [])[:5])
    if not methods:
        return "no direct calls found", c.get("line", 0), 0
    more = len(c.get("methods", [])) - 5
    return f"calls {methods}" + (f" and {more} more" if more > 0 else ""), c.get("line", 0), c.get("sites", 0)


def _foreign_repositories(graph: CodeGraph, injected: dict[str, list[GraphNode]]) -> tuple[list[Refactoring], set]:
    """Repositories queried from another module although their own module has a service for them.

    Returns the suggestions and the (user id, repository id) pairs they cover, so the module
    rule does not count the same links again.
    """
    holders: dict[str, list[GraphNode]] = {}
    for src_id, targets in injected.items():
        for t in targets:
            holders.setdefault(t.id, []).append(graph.nodes[src_id])
    by_repo: dict[str, list[GraphNode]] = {}
    for src, dst in _managed_links(graph, injected):
        # A controller using a repository is the layer rule's finding; configuration classes wire things up.
        # An injected repository that is never used has its own suggestion (remove it).
        if dst.type == "repository" and src.type not in ("controller", "configuration") \
                and dst.name not in _use(src).get("unused", []):
            by_repo.setdefault(dst.id, []).append(src)
    out, covered = [], set()
    short = _short_modules(graph)
    for repo_id, users in sorted(by_repo.items()):
        repo = graph.nodes[repo_id]
        home = [h for h in holders.get(repo_id, []) if module_of(h) == module_of(repo)]
        owner = _owning_service(repo, home, set())
        if owner is None:
            continue
        users = sorted(users, key=lambda n: n.name)
        reads = all(_only_reads(u, repo) for u in users)
        steps, evidence, sites = [], [], 0
        for u in users:
            note, line, n = _use_note(u, repo)
            sites += n
            steps.append(f"{u.name} (module {short[module_of(u)]}): {note} on {repo.name}. Ask {owner.name} "
                         f"instead; add a method there if none fits. Then remove {repo.name} from {u.name}.")
            evidence.append({**_loc(u, line), "note": note})
            covered.add((u.id, repo_id))
        evidence.append({**_loc(owner, owner.line), "note": f"the service of module {short[module_of(repo)]} that already uses {repo.name}"})
        names = ", ".join(u.name for u in users[:3]) + (f" and {len(users) - 3} more" if len(users) > 3 else "")
        out.append(Refactoring(
            kind="foreign_repository",
            title=f"{repo.name} is {'read' if reads else 'used'} from outside its module by {names}",
            why=(f"A repository is its module's private storage. {repo.name} belongs to module "
                 f"{short[module_of(repo)]}, where {owner.name} already works with it; classes in other "
                 f"modules that query it directly skip whatever {owner.name} checks or records, and the "
                 "data cannot change shape without touching all of them."
                 + (" Here the other modules only look data up, the mildest form: worth doing when you "
                    "next change this repository, not urgent." if reads else "")),
            steps=steps, effort="small" if reads or (len(users) == 1 and sites <= 2) else "medium",
            evidence=evidence[:6], affected=[u.name for u in users],
            components=[repo.id, owner.id] + [u.id for u in users],
            key=f"foreign_repository:{repo.id}",
        ))
    return out, covered


def _module_cycles(graph: CodeGraph, injected: dict[str, list[GraphNode]], covered: set) -> list[Refactoring]:
    """Pairs of modules whose classes inject each other, with the lighter direction to cut."""
    between: dict[tuple[str, str], list[tuple[GraphNode, GraphNode]]] = {}
    for src, dst in _managed_links(graph, injected):
        if (src.id, dst.id) not in covered:
            between.setdefault((module_of(src), module_of(dst)), []).append((src, dst))
    out = []
    short = _short_modules(graph)
    for (a, b), forward in sorted(between.items()):
        back = between.get((b, a))
        if not back or a > b:
            continue

        # Fewest call sites to rewrite; by number of links when some of the calls were not read.
        all_read = all("dependency_use" in (s.metadata or {}) for s, _d in [*forward, *back])

        def weight(links: list) -> tuple[int, int]:
            sites = sum(_use_note(s, d)[2] for s, d in links)
            return (sites, len(links)) if all_read else (len(links), sites)

        cut, keep, x, y = (forward, back, a, b) if weight(forward) <= weight(back) else (back, forward, b, a)
        steps = [f"Cut the lighter direction, {short[x]} → {short[y]}: {len(cut)} link(s), against "
                 f"{len(keep)} the other way."]
        evidence = []
        for s, d in sorted(cut, key=lambda p: (p[0].name, p[1].name)):
            note, line, _n = _use_note(s, d)
            steps.append(f"{s.name} uses {d.name}: {note}.")
            evidence.append({**_loc(s, line), "note": f"uses {d.name} ({short[y]})"})
        steps.append(f"For each, one of: move the class to the module that uses it most; put a small "
                     f"interface in {short[x]} with the methods it needs, which {short[y]} implements; or, "
                     f"if the call only tells {short[y]} that something happened, publish an event that "
                     f"{short[y]} listens to.")
        first = sorted(keep, key=lambda p: (p[0].name, p[1].name))[0]
        evidence.append({**_loc(first[0], _use_note(*first)[1]),
                         "note": f"the other direction, for example: uses {first[1].name} ({short[x]})"})
        out.append(Refactoring(
            kind="module_cycle",
            title=f"Modules {short[a]} and {short[b]} depend on each other",
            why=("Two modules that use each other cannot be understood, tested or changed separately: "
                 "a change in either can break the other. One direction should remain."),
            steps=steps, effort="medium" if len(cut) <= 2 else "large",
            evidence=evidence[:7], affected=sorted({s.name for s, _d in cut}),
            components=list(dict.fromkeys([n.id for pair in cut for n in pair] + [n.id for pair in keep[:6] for n in pair])),
            key=f"module_cycle:{a}+{b}",
        ))
    return out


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
    holders = {e.source for e in graph.edges if e.kind == EDGE_INJECTS}
    parsed = [n for n in graph.nodes.values() if n.language in ("java", "typescript") and n.id in holders]
    return bool(parsed) and not any("dependency_use" in (n.metadata or {}) for n in parsed)


def not_checked(graph: CodeGraph) -> list[str]:
    """What the plan could not look at, in words, so an empty plan is not read as "all good"."""
    notes = []
    holders = {e.source for e in graph.edges if e.kind == EDGE_INJECTS}
    by_lang: dict[str, int] = {}
    for n in graph.nodes.values():
        if n.id in holders and n.language not in ("java", "typescript") and not _is_test(n):
            by_lang[n.language or "unknown"] = by_lang.get(n.language or "unknown", 0) + 1
    for lang, count in sorted(by_lang.items()):
        notes.append(f"{count} {lang} class(es) with dependencies were not checked for unused dependencies, "
                     "layer shortcuts or splits: how a class uses its dependencies is read for Java and "
                     "TypeScript only.")
    java = [n for n in graph.nodes.values() if n.language == "java" and not _is_test(n)]
    if java and len({module_of(n) for n in java}) <= 1:
        notes.append("The Java code is in one module (packages are laid out by layer, not by feature), so "
                     "the module rules had nothing to compare.")
    elif not java and any(n.language not in ("typescript", "javascript") for n in graph.nodes.values()):
        notes.append("Module rules (a repository used from another module, modules that depend on each "
                     "other) read Java packages only.")
    return notes


def find_refactorings(graph: CodeGraph) -> list[Refactoring]:
    """Suggestions in the order to do them: cycles first, splits last."""
    injected = _injected(graph)
    foreign, covered = _foreign_repositories(graph, injected)
    found = (_break_cycles(graph, injected) + _unused_dependencies(graph) + _wrong_layers(graph, injected)
             + foreign + _module_cycles(graph, injected, covered)
             + _http_in_components(graph) + _split_classes(graph, injected))
    found.sort(key=lambda r: (ORDER[r.kind], r.title))
    return found
