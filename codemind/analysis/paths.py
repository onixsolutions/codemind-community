"""How two components are connected, and what a request passes through.

Both answers are read straight from the graph's links. CodeMind reads code without running
it, so a connection made at run time (events, reflection, configuration) is not there: a miss
means "no chain of links in the graph", never "these are unrelated".
"""

from __future__ import annotations

from collections import deque

from codemind.core.graph import CodeGraph, GraphEdge, GraphNode

# "imports" says the least (in TypeScript it is most of the edges), so a path through the other
# kinds is preferred and imports are used only when nothing else connects the two.
STRONG_KINDS = ("cross_layer", "injects", "calls", "extends", "implements")
ALL_KINDS = (*STRONG_KINDS, "imports")

_FRONTEND = {"typescript", "javascript", "tsx", "jsx", "dart"}
_UI_TYPES = {"component", "directive", "pipe", "widget", "page"}

# The columns of a request, left to right, and how far down the stack each one is.
FLOW_COLUMNS = (
    ("ui", "UI components"), ("fe", "Frontend services"), ("ctl", "Controllers"), ("svc", "Services"),
    ("other", "Other classes"), ("repo", "Repositories"), ("ent", "Entities"),
)
_RANK = {"ui": 0, "fe": 1, "ctl": 2, "svc": 3, "other": 3, "repo": 4, "ent": 5}
_FLOW_KINDS = ("cross_layer", "injects", "calls")
# A class is usually injected through its interface: `Controller injects ClinicService`, and
# `ClinicServiceImpl implements ClinicService`. The walk steps across that, or it would stop at
# every interface.
_IMPL_KINDS = ("implements", "extends")
FLOW_MAX = 80


def role(node: GraphNode) -> str:
    """The column a component belongs to. The graph page uses the same rule."""
    kind = (node.type or "").lower()
    if node.language in _FRONTEND:
        if kind in _UI_TYPES:
            return "ui"
        return "ctl" if kind == "controller" else "fe"
    if kind == "controller" or (node.metadata or {}).get("routes"):
        return "ctl"
    return {"service": "svc", "repository": "repo", "entity": "ent"}.get(kind, "other")


def _links(graph: CodeGraph, kinds: tuple[str, ...]) -> tuple[dict, dict]:
    """Links between known components: (outgoing, incoming), each id -> [(other id, edge)]."""
    out: dict[str, list[tuple[str, GraphEdge]]] = {}
    inc: dict[str, list[tuple[str, GraphEdge]]] = {}
    resolved: dict[tuple[str, str], str | None] = {}

    def known(ref: str, seen_from: str) -> str | None:
        if ref in graph.nodes:
            return ref
        if (ref, seen_from) not in resolved:
            node = graph.resolve_ref(ref, seen_from)
            resolved[(ref, seen_from)] = node.id if node else None
        return resolved[(ref, seen_from)]

    for e in graph.edges:
        if e.kind not in kinds:
            continue
        s = e.source if e.source in graph.nodes else None
        t = known(e.target, e.source) if s else None
        if s is None or t is None or s == t:
            continue
        out.setdefault(s, []).append((t, e))
        inc.setdefault(t, []).append((s, e))
    return out, inc


def _ref(node: GraphNode) -> dict:
    return {"id": node.id, "name": node.name, "type": node.type, "file": node.file}


def _evidence(edge: GraphEdge, source: GraphNode, target: GraphNode) -> dict:
    """Why a link exists, as far as the graph recorded it."""
    meta = edge.meta or {}
    if edge.kind == "cross_layer":
        if "evidence" not in meta:
            return {"recorded": False}
        return {"recorded": True, "via": meta.get("via", ""), "calls": [
            {"call_method": ev.get("call_method", "*"), "call": ev.get("call", ""),
             "call_file": source.file, "call_line": ev.get("call_line", 0),
             "route_method": ev.get("route_method", "*"), "route": ev.get("route", ""),
             "route_file": target.file, "route_line": ev.get("route_line", 0)}
            for ev in meta["evidence"][:6]]}
    found = {"recorded": True, "file": source.file}
    if meta.get("method"):
        found["method"] = meta["method"]
    return found


def same_name(graph: CodeGraph, node: GraphNode) -> list[GraphNode]:
    """Other components with the same name, so a result can say which one was meant."""
    return [n for n in graph.nodes.values() if n.name == node.name and n.id != node.id]


def find_path(graph: CodeGraph, source_id: str, target_id: str) -> dict:
    """The shortest chain of links between two components, in either direction.

    Links are followed both ways (``A injects B`` connects B to A as well); each hop reports
    the real direction. Kinds other than imports are tried first.

    Returns:
        ``{"found", "from", "to", "hops", "used_imports"}``. Each hop has ``from`` and ``to``
        (in walking order) and ``links``: every link between the two, each with ``kind``,
        ``source``, ``target`` (the real direction) and ``evidence``.
    """
    a, b = graph.nodes[source_id], graph.nodes[target_id]
    result = {"found": False, "from": _ref(a), "to": _ref(b), "hops": [], "used_imports": False}
    if source_id == target_id:
        result["found"] = True
        return result
    for kinds in (STRONG_KINDS, ALL_KINDS):
        out, inc = _links(graph, kinds)
        prev: dict[str, str | None] = {source_id: None}
        queue = deque([source_id])
        while queue and target_id not in prev:
            u = queue.popleft()
            for v, _e in [*out.get(u, []), *inc.get(u, [])]:
                if v not in prev:
                    prev[v] = u
                    queue.append(v)
        if target_id not in prev:
            continue
        chain = [target_id]
        while prev[chain[-1]] is not None:
            chain.append(prev[chain[-1]])
        chain.reverse()
        for u, v in zip(chain, chain[1:]):
            links, seen = [], set()
            for src, dst in ((u, v), (v, u)):
                for other, e in out.get(src, []):
                    if other != dst or (e.kind, src) in seen:
                        continue
                    seen.add((e.kind, src))
                    links.append({"kind": e.kind, "source": graph.nodes[src].name,
                                  "target": graph.nodes[dst].name,
                                  "evidence": _evidence(e, graph.nodes[src], graph.nodes[dst])})
            result["hops"].append({"from": _ref(graph.nodes[u]), "to": _ref(graph.nodes[v]), "links": links})
        result["found"] = True
        result["used_imports"] = kinds is ALL_KINDS
        return result
    return result


def request_flow(graph: CodeGraph, start_ids: list[str], down_from: list[str] | None = None) -> dict:
    """What a request passes through, from the screen to the data, around the given components.

    From each start it walks up the stack (who calls it: frontend services, then the UI
    components that use them) and down (services, repositories, entities), one layer at a time,
    allowing one hop inside the service layer (a service using another service or a helper).
    Going down it steps from an interface or base class to the classes that implement it; going
    up, from a class to the interfaces it implements, since that is what its callers inject.

    A layer with nothing in it was not reached by this walk; that is not proof nothing is there.

    With *down_from*, the two walks start in different places: up from *start_ids* (the classes
    that call an endpoint) and down from *down_from* (the controllers that serve it), so the
    other endpoints those callers use stay out of the picture.

    The graph records which class uses which, not which handler method does, so the result is
    the chain for the whole class and says so.

    Returns:
        ``{"columns": {role: [refs]}, "urls": [...], "capped": bool, "notes": [...]}``.
    """
    out, inc = _links(graph, (*_FLOW_KINDS, *_IMPL_KINDS))
    ups = [s for s in start_ids if s in graph.nodes]
    downs = ups if down_from is None else [s for s in down_from if s in graph.nodes]
    members: dict[str, None] = dict.fromkeys([*ups, *downs])
    capped = False

    def walk(start: str, down: bool) -> None:
        nonlocal capped
        side = {start: 0}
        queue = deque([start])
        while queue:
            u = queue.popleft()
            ru = _RANK[role(graph.nodes[u])]
            for v, e in (out if down else inc).get(u, []):
                if e.kind not in _FLOW_KINDS:
                    continue
                rv = _RANK[role(graph.nodes[v])]
                further = rv > ru if down else rv < ru
                same = rv == ru and ru in (1, 3) and side[u] < 1
                if not (further or same) or v in side:
                    continue
                if v not in members and len(members) >= FLOW_MAX:
                    capped = True
                    continue
                side[v] = 0 if further else side[u] + 1
                members[v] = None
                queue.append(v)
            for v, e in (inc if down else out).get(u, []):   # across an interface, at no cost
                if e.kind not in _IMPL_KINDS or v in side:
                    continue
                if v not in members and len(members) >= FLOW_MAX:
                    capped = True
                    continue
                side[v] = side[u]
                members[v] = None
                queue.append(v)

    for s in downs:
        walk(s, True)
    for s in ups:
        walk(s, False)

    columns: dict[str, list[dict]] = {r: [] for r, _label in FLOW_COLUMNS}
    for node_id in members:
        node = graph.nodes[node_id]
        columns[role(node)].append(_ref(node))
    for refs in columns.values():
        refs.sort(key=lambda r: r["name"])

    urls: dict[tuple[str, str], dict] = {}
    unrecorded = 0
    for s in members:
        for t, e in out.get(s, []):
            if e.kind != "cross_layer" or t not in members:
                continue
            items = (e.meta or {}).get("evidence")
            if not items:
                unrecorded += 1
                continue
            for ev in items:
                key = (ev.get("route_method", "*"), ev.get("route", ""))
                row = urls.setdefault(key, {"method": key[0], "path": key[1], "callers": [], "handlers": []})
                for field, name in (("callers", graph.nodes[s].name), ("handlers", graph.nodes[t].name)):
                    if name not in row[field]:
                        row[field].append(name)
    notes = ["The graph records which class uses which, not which handler method does: this is the "
             "chain for the whole class, not for one endpoint.",
             "The chain follows injection, calls and implemented interfaces, with one extra step inside "
             "the service layer. A layer with nothing listed was not reached that way; that is not proof "
             "nothing is there (entities used only as types have no link in the graph)."]
    if unrecorded:
        notes.insert(1, f"{unrecorded} frontend-to-backend link(s) in this chain have no recorded call and "
                     "route (the graph is from an older scan); run `codemind scan` to see their URLs.")
    if capped:
        notes.append(f"Stopped at {FLOW_MAX} components; the chain is longer than shown.")
    return {"columns": columns, "urls": sorted(urls.values(), key=lambda u: (u["path"], u["method"])),
            "capped": capped, "notes": notes}
