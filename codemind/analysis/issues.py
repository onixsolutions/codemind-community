"""Find problems in the graph and suggest fixes.

Every issue carries where it is (file and line), how sure CodeMind is, and what to change.
CodeMind reads the code without running it, so some findings depend on things it cannot see:
those are marked ``confidence="check"`` and say why. Nothing here changes any file.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import asdict, dataclass, field

from codemind.analysis.ignore import members_key
from codemind.core.graph import EDGE_CROSS_LAYER, EDGE_INJECTS, CodeGraph, GraphNode
from codemind.router.linker import _paths_match, _segment_match

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}

# Paths a frontend requests that are not backend API routes of this repository.
_ASSET_EXT = re.compile(r"\.(json|svg|png|jpe?g|gif|webp|ico|txt|csv|html?|css|js|map|woff2?|ttf|xml|ya?ml|md|pdf)$")
_FRAMEWORK_PREFIXES = (
    "/assets/", "/oauth", "/actuator", "/management/", "/realms/", "/auth/realms/",
    "/protocol/openid-connect", "/sockjs", "/ws", "/websocket", "/i18n/", "/.well-known/",
)
_FRONTEND_LANGS = {"typescript", "javascript", "tsx", "jsx"}


@dataclass
class Issue:
    kind: str              # see KINDS
    severity: str          # error | warning | info
    confidence: str        # high | check
    title: str
    detail: str
    fix: str
    locations: list[dict] = field(default_factory=list)   # {"component", "file", "line"}
    components: list[str] = field(default_factory=list)   # node ids, the first is the main one
    # What identifies this finding from one scan to the next (kind, component, path or target;
    # never a list position or a line number). `.codemind/ignore.yml` holds these.
    key: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def fix_request(self) -> str:
        """A request a developer can paste into an AI assistant to make the fix."""
        where = "; ".join(_where(loc) for loc in self.locations[:4])
        return f"{self.title}. {self.detail} Location: {where}. Suggested fix: {self.fix}"


KINDS = {
    "unmatched_call": "Frontend call with no backend route",
    "method_mismatch": "HTTP method differs between frontend and backend",
    "duplicate_route": "Two handlers for the same route",
    "dependency_cycle": "Circular dependency injection",
    "uncalled_controller": "Controller no frontend code calls",
}


def _where(loc: dict) -> str:
    return f"{loc['file']}:{loc['line']}" if loc.get("line") else loc.get("file", "")


def _loc(node: GraphNode, line: int = 0) -> dict:
    return {"component": node.name, "file": node.file, "line": line}


def _literal(path: str) -> list[str]:
    return [s for s in path.strip("/").split("/") if s and s != "{*}"]


def _is_api_like(path: str) -> bool:
    if path.startswith("gql:") or _ASSET_EXT.search(path.split("?")[0]):
        return False
    if any(path.startswith(p) or path.startswith("/api" + p) for p in _FRAMEWORK_PREFIXES):
        return False
    return bool(_literal(path))


def _route_index(graph: CodeGraph) -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for node in graph.nodes.values():
        for path in (node.metadata or {}).get("routes", []):
            index.setdefault(path, []).append(node.id)
    return index


def _route_line(node: GraphNode, path: str) -> int:
    for d in (node.metadata or {}).get("route_details", []):
        if d.get("path") == path:
            return d.get("line", 0)
    return 0


def _either(call: str, route: str) -> bool:
    return _paths_match(call, route) or _segment_match(call, route)


def _has_handler(call: str, index: dict[str, list[str]]) -> bool:
    """Some route actually handles this call, not just a controller whose base path is a prefix.

    For drawing links, "/api/logs/daterange" belongs to the controller at "/api/logs". For
    finding missing endpoints it does not count: the route's last segment must line up with the
    call's (equal, or a variable on either side).
    """
    call_last = call.rstrip("/").rsplit("/", 1)[-1]
    for route in index:
        if not _either(call, route):
            continue
        route_last = route.rstrip("/").rsplit("/", 1)[-1]
        if call_last == route_last or "{*}" in (call_last, route_last):
            return True
    return False


_GENERIC = re.compile(r"^(api|rest|public|v\d+)$")


def _meaningful(path: str) -> list[str]:
    """Literal segments after the API prefix: "/kpi/api/v2/system/logs" gives [system, logs]."""
    segs = _literal(path)
    api = [i for i, s in enumerate(segs) if s == "api"]
    if api:
        segs = segs[api[-1] + 1:]  # anything before "api" is a base or context path
    return [s for s in segs if not _GENERIC.match(s)]


def _closest_routes(call: str, index: dict[str, list[str]], limit: int = 3) -> list[tuple[float, str, str]]:
    """Routes the call probably meant: (score, path, controller id). Empty when nothing is close.

    A suggestion needs the same resource (first meaningful segment, as in `/api/orders/...`) and
    a similar last segment, or two meaningful segments in common and a similar last segment.
    A wrong suggestion sends someone to the wrong file, so it is better to offer none.
    """
    call_m = _meaningful(call)
    if not call_m:
        return []
    scored = []
    for route, owners in index.items():
        route_m = _meaningful(route)
        if not route_m:
            continue
        shared = len(set(call_m) & set(route_m))
        tail = difflib.SequenceMatcher(None, call_m[-1], route_m[-1]).ratio()
        same_resource = call_m[0] == route_m[0]
        if (same_resource and tail >= 0.8) or (shared >= 2 and tail >= 0.75):
            scored.extend((shared + 2 * tail + same_resource, route, owner) for owner in owners)
    scored.sort(key=lambda s: -s[0])
    return scored[:limit]


def _unmatched_calls(graph: CodeGraph, index: dict[str, list[str]], unread: list[GraphNode],
                     unreadable: list[str]) -> list[Issue]:
    issues = []
    for node in graph.nodes.values():
        if node.language not in _FRONTEND_LANGS:
            continue
        meta = node.metadata or {}
        details = meta.get("call_details") or [{"path": p, "method": "*", "line": 0, "code": ""}
                                                for p in meta.get("api_calls", [])]
        seen = set()
        for d in details:
            path = d.get("path", "")
            if path in seen or not _is_api_like(path):
                continue
            seen.add(path)
            if _has_handler(path, index):
                continue
            if len(_meaningful(path)) < 2 and not path.startswith("/api/"):
                # Only the end of the URL was readable (its base is built in a way CodeMind does
                # not follow). That is CodeMind's blind spot, not a problem in the code.
                unreadable.append(path)
                continue
            vague = len(_literal(path)) < 2
            guesses = _closest_routes(path, index)
            confidence = "check" if (vague or unread) else "high"
            why = []
            if vague:
                why.append("the URL was only partly readable")
            if unread:
                names = ", ".join(n.name for n in unread[:3]) + (" and others" if len(unread) > 3 else "")
                why.append(f"{len(unread)} controller(s) have mappings CodeMind could not read ({names})")
            if guesses:
                _score, route, owner_id = guesses[0]
                owner = graph.nodes[owner_id]
                line = _route_line(owner, route)
                fix = (f"Did you mean `{route}`? It is served by {owner.name} ({_where(_loc(owner, line))}). "
                       f"Change the URL in {node.name} to match, or add a handler for `{path}`.")
            else:
                fix = (f"Add a backend handler for `{path}`, or correct the URL in {node.name}. "
                       "If another service or a proxy serves this path, ignore this.")
            issues.append(Issue(
                kind="unmatched_call", severity="warning", confidence=confidence,
                title=f"{node.name} calls `{path}`, which no backend route in this repository serves",
                detail=("No controller route matches this call." +
                        (f" To check: {'; '.join(why)}." if why else "")),
                fix=fix,
                locations=[_loc(node, d.get("line", 0))] + (
                    [_loc(graph.nodes[guesses[0][2]], _route_line(graph.nodes[guesses[0][2]], guesses[0][1]))]
                    if guesses else []),
                components=[node.id] + ([guesses[0][2]] if guesses else []),
                key=f"unmatched_call:{node.id}:{path}",
            ))
    return issues


def _method_mismatches(graph: CodeGraph) -> list[Issue]:
    issues = []
    accepted: dict[str, set[str]] = {}
    for node in graph.nodes.values():
        for d in (node.metadata or {}).get("route_details", []):
            accepted.setdefault(d["path"], set()).add(d.get("method", "*"))
    for edge in graph.edges:
        if edge.kind != EDGE_CROSS_LAYER:
            continue
        src, dst = graph.nodes.get(edge.source), graph.nodes.get(edge.target)
        if not src or not dst:
            continue
        # One call can match several routes (GET and PUT on the same path are separate
        # handlers). It is a mismatch only when none of the routes it matches takes its method.
        by_call: dict[tuple[str, str, int], list[dict]] = {}
        for ev in edge.meta.get("evidence", []):
            by_call.setdefault((ev["call"], ev.get("call_method", "*"), ev.get("call_line", 0)), []).append(ev)
        for (_call, cm, _line), evs in by_call.items():
            if cm in ("*", "REQUEST", "QUERY", "MUTATION"):
                continue
            methods = set().union(*(accepted.get(ev["route"], {ev.get("route_method", "*")}) for ev in evs))
            if cm in methods or "*" in methods:
                continue
            ev = evs[0]
            rm = ev.get("route_method", "*")
            issues.append(Issue(
                kind="method_mismatch", severity="error", confidence="high",
                title=f"{src.name} sends {cm} to `{ev['route']}`, but {dst.name} only accepts "
                      f"{', '.join(sorted(methods)) or rm}",
                detail="The request will fail with 405 Method Not Allowed.",
                fix=_method_fix(src, dst, cm, rm, ev["route"]),
                locations=[_loc(src, ev.get("call_line", 0)), _loc(dst, ev.get("route_line", 0))],
                components=[src.id, dst.id],
                key=f"method_mismatch:{src.id}:{cm}:{ev['route']}",
            ))
    return issues


def _method_fix(src: GraphNode, dst: GraphNode, sent: str, accepted: str, route: str) -> str:
    """What to change, most likely first: an existing route that takes the method, a new handler,
    or (only when the call reads data) a different method in the frontend."""
    alternatives = [d for d in (dst.metadata or {}).get("route_details", [])
                    if d.get("method") == sent and d.get("path") != route]
    annotation = f"@{sent.capitalize()}Mapping"
    if alternatives:
        alt = alternatives[0]
        where = f" (line {alt['line']})" if alt.get("line") else ""
        return (f"{dst.name} accepts {sent} on `{alt['path']}`{where}. Call that from {src.name}, "
                f"or add a {annotation} for `{route}` to {dst.name} if the frontend needs this exact path.")
    if sent == "GET":
        return (f"Change the call in {src.name} to {accepted} (`http.{accepted.lower()}`), "
                f"or add a {annotation} for `{route}` to {dst.name}.")
    return (f"Add a {annotation} for `{route}` to {dst.name}, so the {sent} from {src.name} has a handler. "
            f"Changing the frontend to {accepted} would change what the request does.")


def _duplicate_routes(graph: CodeGraph) -> list[Issue]:
    owners: dict[tuple[str, str], list[tuple[GraphNode, int]]] = {}
    for node in graph.nodes.values():
        if node.language not in ("java", "kotlin"):
            continue
        for d in (node.metadata or {}).get("route_details", []):
            if d.get("method", "*") == "*":
                continue  # a class-level prefix, not a handler
            owners.setdefault((d["path"], d["method"]), []).append((node, d.get("line", 0)))
    issues = []
    for (path, method), nodes in owners.items():
        distinct = {n.id: (n, line) for n, line in nodes}
        # A mapping on an abstract parent is inherited, and a child may override it: not a clash.
        names = {n.name for n, _ in distinct.values()}
        found = [(n, line) for n, line in distinct.values()
                 if not n.name.startswith("Abstract") and n.superclass not in names]
        if len(found) < 2:
            continue
        names = " and ".join(n.name for n, _ in found[:3])
        issues.append(Issue(
            kind="duplicate_route", severity="error", confidence="high",
            title=f"{method} `{path}` is handled by both {names}",
            detail="Spring refuses to start with two handlers for the same method and path "
                   "(\"Ambiguous mapping\"), unless they differ in params, headers or media types.",
            fix="Give one of them a different path, or merge the two handlers into one controller.",
            locations=[_loc(n, line) for n, line in found],
            components=[n.id for n, _ in found],
            key=f"duplicate_route:{method}:{path}",
        ))
    return issues


_DI_ANNOTATIONS = {
    "Service", "Component", "Repository", "Controller", "RestController", "Configuration",
    "Named", "Singleton", "ApplicationScoped", "RequestScoped", "Injectable", "Directive", "Pipe",
}


def _managed(node: GraphNode) -> bool:
    """Created by a DI container (Spring, CDI, Angular), so a cycle can stop it from starting."""
    if node.language in _FRONTEND_LANGS:
        return node.type in ("service", "component", "directive", "pipe") or bool(set(node.annotations) & _DI_ANNOTATIONS)
    return bool(set(node.annotations) & _DI_ANNOTATIONS)


def injection_groups(graph: CodeGraph) -> list[list[str]]:
    """Strongly connected groups (two or more components) joined by injection."""
    adj: dict[str, list[str]] = {}
    for e in graph.edges:
        if e.kind == EDGE_INJECTS and e.source in graph.nodes and e.target in graph.nodes and e.source != e.target:
            adj.setdefault(e.source, []).append(e.target)
    index, low, on, stack, out = {}, {}, set(), [], []
    counter = [0]

    def visit(v: str) -> None:
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)

    def strong(v: str) -> None:  # Tarjan, without recursion so deep projects cannot overflow
        work = [(v, iter(adj.get(v, [])))]
        visit(v)
        while work:
            node, it = work[-1]
            for w in it:
                if w not in index:
                    visit(w)
                    work.append((w, iter(adj.get(w, []))))
                    break
                if w in on:
                    low[node] = min(low[node], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    group = []
                    while True:
                        w = stack.pop()
                        on.discard(w)
                        group.append(w)
                        if w == node:
                            break
                    if len(group) > 1:
                        out.append(group)

    for v in list(adj):
        if v not in index:
            strong(v)
    return out


def _cycles(graph: CodeGraph) -> list[Issue]:
    """Injection cycles among container-managed components: these can stop the application starting.

    Cycles among plain classes (``new Helper(this)``) are design problems, not failures; the
    refactoring suggestions cover them.
    """
    adj: dict[str, list[str]] = {}
    for e in graph.edges:
        if e.kind == EDGE_INJECTS and e.source in graph.nodes and e.target in graph.nodes and e.source != e.target:
            adj.setdefault(e.source, []).append(e.target)
    issues = []
    for group in injection_groups(graph):
        if not all(_managed(graph.nodes[i]) for i in group):
            continue
        members = set(group)
        start = min(group, key=lambda i: graph.nodes[i].name)
        path = _cycle_path(adj, start, members)
        names = " → ".join(graph.nodes[i].name for i in path)
        frontend = graph.nodes[start].language in _FRONTEND_LANGS
        issues.append(Issue(
            kind="dependency_cycle", severity="warning", confidence="high",
            title=f"Circular injection: {names}",
            detail=("Angular fails at run time with a circular dependency error (NG0200)." if frontend else
                    "Spring Boot refuses circular constructor injection unless circular references are "
                    "allowed, and such cycles make both classes hard to change or test."),
            fix=("Cut the lightest link in the cycle; the refactor plan (`codemind refactor`) names it "
                 "and the calls it carries."),
            locations=[_loc(graph.nodes[i]) for i in path[:-1]],
            components=path[:-1],
            key=f"dependency_cycle:{members_key(group)}",
        ))
    return issues


def _cycle_path(adj: dict[str, list[str]], start: str, members: set[str]) -> list[str]:
    """A shortest cycle through *start* inside one strongly connected group."""
    prev = {start: None}
    queue = [start]
    for v in queue:
        for w in adj.get(v, []):
            if w not in members:
                continue
            if w == start:
                path = [v]
                while prev[path[-1]] is not None:
                    path.append(prev[path[-1]])
                return list(reversed(path)) + [start]
            if w not in prev:
                prev[w] = v
                queue.append(w)
    return [start, start]


def _uncalled_controllers(graph: CodeGraph) -> list[Issue]:
    called = {e.target for e in graph.edges if e.kind == EDGE_CROSS_LAYER}
    has_frontend_calls = any((n.metadata or {}).get("api_calls") for n in graph.nodes.values()
                             if n.language in _FRONTEND_LANGS)
    if not called or not has_frontend_calls:
        return []  # not a full-stack project as far as CodeMind can tell
    issues = []
    for node in graph.nodes.values():
        routes = (node.metadata or {}).get("routes", [])
        if node.id in called or not routes or node.language in _FRONTEND_LANGS:
            continue
        lines = [d.get("line", 0) for d in (node.metadata or {}).get("route_details", [])]
        issues.append(Issue(
            kind="uncalled_controller", severity="info", confidence="check",
            title=f"No frontend code in this repository calls {node.name}",
            detail=(f"It serves {len(routes)} route(s), e.g. `{routes[0]}`. Another client (a mobile app, "
                    "another service, a scheduled job, an external partner) may still use it."),
            fix=f"If nothing else calls {node.name}, it can be removed; otherwise ignore this.",
            locations=[_loc(node, min((x for x in lines if x), default=0))],
            components=[node.id],
            key=f"uncalled_controller:{node.id}",
        ))
    return issues


def find_issues(graph: CodeGraph) -> list[Issue]:
    """All issues, most serious first."""
    index = _route_index(graph)
    unread = [n for n in graph.nodes.values()
              if n.type == "controller" and n.language in ("java", "kotlin")
              and not (n.metadata or {}).get("routes")]
    issues: list[Issue] = []
    unreadable: list[str] = []
    if index:
        issues += _unmatched_calls(graph, index, unread, unreadable)
        issues += _method_mismatches(graph)
        issues += _duplicate_routes(graph)
        issues += _uncalled_controllers(graph)
    issues += _cycles(graph)
    issues.sort(key=lambda i: (SEVERITY_ORDER[i.severity], i.confidence != "high", i.kind, i.title))
    find_issues.last_unreadable = unreadable  # type: ignore[attr-defined]
    return issues


def blind_spots(graph: CodeGraph) -> dict:
    """What CodeMind could not read, so a clean result is not mistaken for proof."""
    find_issues(graph)
    unread = [n.name for n in graph.nodes.values()
              if n.type == "controller" and n.language in ("java", "kotlin")
              and not (n.metadata or {}).get("routes")]
    with_routes = sum(1 for n in graph.nodes.values() if (n.metadata or {}).get("routes"))
    with_calls = sum(1 for n in graph.nodes.values() if (n.metadata or {}).get("api_calls"))
    return {
        "calls_not_fully_read": sorted(set(getattr(find_issues, "last_unreadable", []))),
        "controllers_without_readable_routes": sorted(unread),
        "components_with_routes": with_routes,
        "components_with_calls": with_calls,
        "link_checks_not_run": link_checks_not_run(graph),
    }


def link_checks_not_run(graph: CodeGraph) -> str:
    """Why the frontend-to-backend checks had nothing to compare, or "" when they ran.

    Routes and HTTP calls are read from the components in the graph, and a component is a
    class (or a React component). Code written as plain functions (an Express router file, a
    FastAPI or Flask endpoint module, a module of API helper functions) is not a component
    yet, so its routes and calls are not seen. An empty list must not read as "all good" then.
    """
    with_routes = any((n.metadata or {}).get("routes") for n in graph.nodes.values())
    with_calls = any((n.metadata or {}).get("api_calls") for n in graph.nodes.values())
    if with_routes and with_calls:
        return ""
    missing = ("no HTTP routes and no HTTP calls" if not with_routes and not with_calls
               else "no HTTP routes" if not with_routes else "no HTTP calls")
    return (f"CodeMind read {missing} in this project, so calls were not compared with routes. It reads "
            "them from classes (Spring and NestJS controllers, Angular services) and React components; "
            "routes and calls written as plain functions (Express routers, FastAPI, Flask or Django "
            "endpoints, modules of API functions, Vue files) are not read yet.")
