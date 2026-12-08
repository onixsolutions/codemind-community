"""Turn graph.json into one HTML file that draws it in the browser.

The file has no external references: no CDN, no fonts, no network. It can be opened from disk,
attached to a ticket or committed, and works offline, like the rest of CodeMind.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path, PurePosixPath

from codemind.core.graph import CodeGraph

# Edges between components in the graph. "imports" is kept but hidden by default: in TypeScript
# projects it is most of the edges and says little that the others do not.
EDGE_KINDS = ("cross_layer", "injects", "calls", "extends", "implements", "imports")
MAX_GROUPS = 60
MAX_METHODS = 60
MAX_PATHS = 40
MAX_NOTE = 1500


def _groups(files: list[str]) -> dict[str, str]:
    """Split the folder tree into at most MAX_GROUPS groups, largest first.

    Start with everything in one group and keep splitting the biggest group by its next folder
    level. Deep Java packages and shallow frontend folders both end up at a useful level.
    """
    parts = {f: PurePosixPath(f).parent.parts for f in files}
    groups: dict[tuple[str, ...], list[str]] = {(): list(files)}

    def children(prefix: tuple[str, ...], members: list[str]) -> dict[tuple[str, ...], list[str]]:
        out: dict[tuple[str, ...], list[str]] = {}
        for f in members:
            p = parts[f]
            key = p[: len(prefix) + 1] if len(p) > len(prefix) else prefix
            out.setdefault(key, []).append(f)
        return out

    while True:
        candidates = sorted(groups.items(), key=lambda kv: -len(kv[1]))
        for prefix, members in candidates:
            if len(members) < 2 or prefix[-1:] == ("…",):
                continue  # a group of leftovers is not split again
            split = children(prefix, members)
            if len(split) == 1 and prefix in split:
                continue  # nothing deeper
            # One wide folder must not use up all the room: leave some for splitting the big ones.
            room = min(MAX_GROUPS - len(groups) + 1, max(4, MAX_GROUPS // 4))
            if len(split) > room:
                # Too many subfolders: keep the biggest apart and leave the rest together here.
                if room < 3:
                    continue
                ranked = sorted(split.items(), key=lambda kv: -len(kv[1]))
                keep = dict(ranked[: room - 1])
                rest = [f for _k, fs in ranked[room - 1:] for f in fs]
                if not rest or len(rest) == len(members):
                    continue
                split = {**keep, prefix + ("…",): rest}
            del groups[prefix]
            groups.update(split)
            break
        else:
            break
    return {f: "/".join(prefix) or "." for prefix, members in groups.items() for f in members}


_NOISE = {"src", "main", "java", "kotlin", "app", "lib", "projects", "com", "org", "io", "net"}


def _labels(keys: list[str]) -> list[str]:
    """Short folder names, lengthened only where two would read the same."""
    rest = [k.endswith("/…") or k == "…" for k in keys]
    keys = [k[:-2] if k.endswith("/…") else ("." if k == "…" else k) for k in keys]
    parts = [[p for p in k.split("/") if p not in _NOISE] or [k] for k in keys]
    take = [min(2, len(p)) for p in parts]
    for _ in range(8):
        labels = ["/".join(p[-n:]) for p, n in zip(parts, take)]
        seen: dict[str, list[int]] = {}
        for i, lab in enumerate(labels):
            seen.setdefault(lab, []).append(i)
        clashes = [i for ids in seen.values() if len(ids) > 1 for i in ids if take[i] < len(parts[i])]
        if not clashes:
            break
        for i in clashes:
            take[i] += 1
    labels = ["/".join(p[-n:]) for p, n in zip(parts, take)]
    return [f"{lab} (other folders)" if r else lab for lab, r in zip(labels, rest)]


def _stale(graph: CodeGraph, edge_rows: list, evidence: dict, use_missing: bool) -> dict:
    """What an older scan left out, so the page can say "could not tell" instead of "nothing"."""
    cross = [i for i, row in enumerate(edge_rows) if EDGE_KINDS[row[2]] == "cross_layer"]
    bare = sum(1 for i in cross if not evidence.get(str(i), {}).get("has_evidence"))
    return {
        "use_data_missing": use_missing,
        "links": len(cross),
        "links_without_evidence": bare,
        # A rescan is the answer when the graph has no dependency-use data at all, or when none of
        # its frontend-to-backend links say which call and route they came from.
        "rescan_needed": use_missing or (bool(cross) and bare == len(cross)),
    }


def build_view_data(graph: CodeGraph, root: Path | None = None,
                    codemind_dir: Path | None = None) -> dict:
    """The compact data the page needs: nodes, edges between known nodes, folder groups.

    Args:
        graph: The graph to draw.
        root: The project folder. When given, its absolute path goes into the page so file
            locations can open in an editor. The page is written on this computer and sent
            nowhere; leave it out for a page that will be shared.
        codemind_dir: The ``.codemind`` folder. When given, findings listed in its ``ignore.yml``
            reach the page marked as ignored, so it can grey them out.
    """
    nodes = list(graph.nodes.values())
    index = {n.id: i for i, n in enumerate(nodes)}
    group_of = _groups([n.file or n.package or "." for n in nodes])
    group_ids: dict[str, int] = {}
    node_rows = []
    for n in nodes:
        key = group_of[n.file or n.package or "."]
        gid = group_ids.setdefault(key, len(group_ids))
        meta = n.metadata or {}
        row = [n.name, n.type, n.language, n.file, gid, n.methods[:MAX_METHODS]]
        extra = {}
        # Long lists are shortened for the page; the totals let it say how many it leaves out.
        if meta.get("routes"):
            extra["routes"] = meta["routes"][:MAX_PATHS]
            if len(meta["routes"]) > MAX_PATHS:
                extra["routes_total"] = len(meta["routes"])
        if meta.get("api_calls"):
            extra["calls"] = meta["api_calls"][:MAX_PATHS]
            if len(meta["api_calls"]) > MAX_PATHS:
                extra["calls_total"] = len(meta["api_calls"])
        if meta.get("ai_notes"):
            notes = str(meta["ai_notes"])
            extra["notes"] = notes[:MAX_NOTE] + ("…" if len(notes) > MAX_NOTE else "")
        if len(n.methods) > MAX_METHODS:
            extra["methods_total"] = len(n.methods)  # the page says how many it leaves out
        row.append(extra)
        node_rows.append(row)

    seen: set[tuple[int, int, int]] = set()
    edge_rows = []
    evidence: dict[str, list] = {}
    kinds = {k: i for i, k in enumerate(EDGE_KINDS)}
    for e in graph.edges:
        if e.kind not in kinds:
            continue
        s = index.get(e.source)
        t = index.get(e.target)
        if s is None:
            node = graph.resolve(e.source)
            s = index.get(node.id) if node else None
        if t is None:
            node = graph.resolve_ref(e.target, e.source)
            t = index.get(node.id) if node else None
        if s is None or t is None or s == t:
            continue
        key = (s, t, kinds[e.kind])
        if key not in seen:
            seen.add(key)
            edge_rows.append(list(key))
            meta = e.meta or {}
            if e.kind == "cross_layer":
                evidence[str(len(edge_rows) - 1)] = {
                    "via": meta.get("via", ""),
                    "items": [
                        [ev.get("call_method", "*"), ev.get("call", ""), ev.get("call_line", 0),
                         ev.get("code", ""), ev.get("route_method", "*"), ev.get("route", ""),
                         ev.get("route_line", 0)]
                        for ev in meta.get("evidence", [])[:6]
                    ],
                    "has_evidence": "evidence" in meta,
                }
            elif e.kind == "calls" and meta.get("method"):
                evidence[str(len(edge_rows) - 1)] = {"via": "", "method": meta["method"], "items": []}

    from codemind.analysis.ignore import ignore_command, read_ignored
    from codemind.analysis.issues import blind_spots, find_issues

    ignored, ignore_error = read_ignored(codemind_dir)

    def known(key: str, command: str) -> dict:
        """Whether a finding is ignored and why, and the command that changes that."""
        entry = ignored.get(key)
        return {
            "key": key, "ignored": entry is not None,
            "ignore_reason": entry.reason if entry else "", "ignore_date": entry.date if entry else "",
            "ignore_command": ignore_command(command, key, undo=entry is not None),
        }

    issues = []
    for issue in find_issues(graph):
        refs = [index[c] for c in issue.components if c in index]
        if not refs:
            continue
        issues.append({
            "kind": issue.kind, "severity": issue.severity, "confidence": issue.confidence,
            "title": issue.title, "detail": issue.detail, "fix": issue.fix,
            "locations": issue.locations, "nodes": refs, "request": issue.fix_request(),
            **known(issue.key, "issues"),
        })
    from codemind.analysis.refactor import find_refactorings, not_checked, use_data_missing

    refactorings = []
    for r in find_refactorings(graph):
        refs = [index[c] for c in r.components if c in index]
        if refs:
            refactorings.append({
                "kind": r.kind, "title": r.title, "why": r.why, "steps": r.steps, "effort": r.effort,
                "evidence": r.evidence, "affected": r.affected, "nodes": refs, "request": r.request(),
                **known(r.key, "refactor"),
            })
    keys = [k for k, _ in sorted(group_ids.items(), key=lambda kv: kv[1])]
    groups = [{"key": k, "label": lab} for k, lab in zip(keys, _labels(keys))]
    return {
        "project": graph.project,
        "root": Path(root).resolve().as_posix() if root else "",
        "scanned_at": graph.scanned_at,
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "kinds": list(EDGE_KINDS),
        "nodes": node_rows,
        "edges": edge_rows,
        "evidence": evidence,
        "issues": issues,
        "refactorings": refactorings,
        "blind_spots": blind_spots(graph),
        "not_checked": not_checked(graph),
        "ignore_file_error": ignore_error,
        "stale": _stale(graph, edge_rows, evidence, use_data_missing(graph)),
        "groups": groups,
        "stats": {
            "nodes": len(nodes),
            "edges": len(edge_rows),
            "by_kind": dict(Counter(EDGE_KINDS[k] for _, _, k in edge_rows)),
        },
    }


def render_html(data: dict, focus: str | None = None) -> str:
    template = resources.files("codemind.viewer").joinpath("template.html").read_text(encoding="utf-8")
    payload = json.dumps({**data, "focus": focus or ""}, separators=(",", ":"), ensure_ascii=False)
    # Inside <script>, markup such as "</script>" or "<!--" in a class name could break out of the
    # element. "\u003c" is the same character to JavaScript and is never markup.
    payload = payload.replace("<", "\\u003c")
    return template.replace("/*__CODEMIND_DATA__*/null", payload, 1)


def write_view(graph: CodeGraph, out_file: Path, focus: str | None = None,
               root: Path | None = None, codemind_dir: Path | None = None) -> Path:
    """Write the page atomically and return its path. *root* is the project folder and
    *codemind_dir* its ``.codemind`` folder (see :func:`build_view_data`); without the first the
    page shows locations as plain text, without the second no finding is marked as ignored."""
    out_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_file.with_name(f".{out_file.name}.tmp")
    tmp.write_text(render_html(build_view_data(graph, root, codemind_dir), focus), encoding="utf-8")
    tmp.replace(out_file)
    return out_file
