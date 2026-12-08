"""MCP tool implementations — thirteen tools.

Each function takes the in-memory CodeGraph and tool arguments, then
returns a plain string (markdown) for the AI to consume.

Tools
-----
get_connections(component)    — direct injection / call / inheritance neighbors
impact_analysis(component)    — BFS: everything that breaks if X changes
find_components(query)        — free-text search across names / packages / methods
find_for_task(description)    — relevant components + gaps for a stated task
get_pattern()                 — best existing full-stack domain as a copy-me template
record_decision(...)          — write a decision record into .codemind/decisions/
get_decisions(limit)          — read recent decision records for session context
trace_request(path)           — trace an HTTP path from frontend to backend (cross-layer)
enrich_node(component, notes) — store AI-discovered notes on a graph node
index_file(path)              — read any source file for you to analyse and index
add_component(name, …)        — persist a component extracted from index_file to the graph
find_issues(component, refactor) — problems with fixes, or the refactoring plan
view_graph(component)         — write and open the interactive graph page
"""

from __future__ import annotations

import re as _re
from pathlib import Path

from codemind.core.excludes import DEFAULT_EXCLUDES
from codemind.core.graph import CodeGraph
from codemind.graph import query as gq


class ToolResult(str):
    """What a tool returns: markdown for people, plus the same facts as JSON-ready data.

    It is a ``str`` (the markdown), so callers that only want text need nothing new. ``data`` is
    sent to MCP clients as structured content. Some clients show the model only the structured
    content and drop the text (Claude Code does), so ``data`` must stand on its own: it carries
    every fact, message and instruction the markdown has. ``data["ok"]`` is false when the tool
    could not do what was asked; ``data["message"]`` then says why and what to do next.
    """

    data: dict

    def __new__(cls, text: str, data: dict) -> ToolResult:
        obj = super().__new__(cls, text)
        obj.data = data
        return obj


# Most results are far below this. It bounds the rare hub component in a very large project so
# a single tool call cannot flood an AI client's context. Counts stay exact; the CLI has no limit.
# Sized for Claude Code, which cuts a tool result off at 25,000 tokens and saves text over
# 50,000 characters to a file: two lists of 100 entries stay under both.
MCP_LIST_LIMIT = 100
FLOW_LIST_LIMIT = 12   # components listed per layer of a request flow


def _ok(text: str, **data: object) -> ToolResult:
    return ToolResult(text, {"ok": True, **data})


def _failed(error: str, text: str, **data: object) -> ToolResult:
    """A tool could not do what was asked. *text* is markdown; the plain form goes in the data."""
    return ToolResult(text, {"ok": False, "error": error, "message": _plain(text), **data})


def _ref_or_id(graph: CodeGraph, node_id: str) -> dict:
    """A component reference; for an id the graph has no node for, the same keys with what is known."""
    node = graph.nodes.get(node_id) or graph.resolve(node_id)
    if node:
        return gq.node_ref(node)
    return {"id": node_id, "name": node_id.rsplit(".", 1)[-1].rsplit("/", 1)[-1], "type": "unknown", "file": ""}


def _indexing_tools_listed() -> bool:
    """index_file and add_component are hidden by default; only point at them when listed."""
    import os

    return os.environ.get("CODEMIND_ALL_TOOLS", "").strip().lower() in ("1", "true", "yes")


def _plain(markdown: str) -> str:
    return _re.sub(r"[*`]", "", markdown).strip()


# Source file extensions that may contain unindexed components
_SOURCE_EXTS: frozenset[str] = frozenset({
    ".dart", ".kt", ".kts", ".swift", ".go", ".rb", ".rs",
    ".cs", ".php", ".java", ".ts", ".tsx", ".py", ".js", ".jsx",
})



def _find_unindexed_files(
    project_root: Path,
    query: str,
    graph: CodeGraph,
    max_results: int = 3,
) -> list[Path]:
    """Glob project for source files whose name matches *query* but aren't in the graph.

    Only files with meaningful (≥5-char) terms in the query are searched to
    avoid flooding results for generic queries like 'mobile' or 'service'.
    Files already tracked in the graph are skipped.
    """
    terms = [w.lower() for w in _re.split(r"\W+", query) if len(w) >= 5]
    if not terms:
        return []

    # Normalise: remove separators for fuzzy matching
    norm_terms = [t.replace("_", "").replace("-", "") for t in terms]

    # Files already indexed — skip them
    indexed_files: set[str] = {n.file for n in graph.nodes.values() if n.file}

    found: list[Path] = []
    try:
        for path in project_root.rglob("*"):
            if not path.is_file():
                continue
            # Skip hidden dirs and known noise dirs
            rel_parts = path.relative_to(project_root).parts
            if any(
                p.startswith(".") or DEFAULT_EXCLUDES.skips_dir(p)
                for p in rel_parts[:-1]
            ):
                continue
            if path.suffix.lower() not in _SOURCE_EXTS:
                continue
            rel_str = "/".join(rel_parts)
            if rel_str in indexed_files:
                continue

            stem_norm = path.stem.lower().replace("_", "").replace("-", "")
            # All query terms must appear in the filename stem
            if all(t in stem_norm for t in norm_terms[:2]):
                found.append(path)
                if len(found) >= max_results:
                    break
    except (PermissionError, OSError):
        pass

    return found


def tool_get_connections(graph: CodeGraph, component: str) -> ToolResult:
    """Return all direct connections of *component*.

    Args:
        graph:     The live code graph.
        component: Simple class name or fully-qualified ID.

    Returns:
        Markdown listing injected deps, calls, inheritance, and dependents.
    """
    result = gq.get_connections(graph, component)
    if result is None:
        return _failed(
            "not_found",
            f"Component `{component}` not found in the graph.\n\n"
            "Run `codemind scan` to (re-)build the knowledge graph, "
            "or use `find_components` to search for the component.",
            query=component,
        )
    return _ok(gq.format_connections(result), **gq.connections_to_dict(result))


def tool_impact_analysis(
    graph: CodeGraph, component: str, max_items: int | None = MCP_LIST_LIMIT
) -> ToolResult:
    """Return the full impact of changing *component*.

    Args:
        graph:     The live code graph.
        component: Simple class name or fully-qualified ID.

    Returns:
        Markdown listing direct and indirect dependents, sorted by distance.
    """
    result = gq.impact_of(graph, component)
    if result is None:
        return _failed(
            "not_found",
            f"Component `{component}` not found in the graph.\n\n"
            "Run `codemind scan` first, or use `find_components` to search for the component.",
            query=component,
        )
    data = gq.impact_to_dict(result, limit=max_items)
    if not result.direct and not result.indirect:
        note = "No known dependents in this project. It is safe to change without cascading effects."
        return _ok(
            f"**`{result.node.name}`** has no known dependents in this project.\n\n"
            f"It is safe to change without cascading effects.",
            **data, message=note,
        )
    return _ok(gq.format_impact(result, limit=max_items), **data)


def tool_find_components(graph: CodeGraph, codemind_dir: Path, query: str) -> ToolResult:
    """Search for components matching *query* across names, packages, and methods.

    When no match is found in the graph, automatically searches the project
    filesystem for source files whose name matches the query.  If unindexed
    files are found, their content is returned with a mandatory instruction
    to call ``add_component`` for each discovered class/service/widget —
    so the graph is updated without the user needing to ask explicitly.

    Args:
        graph:        The live code graph.
        codemind_dir: The ``.codemind/`` directory (used for filesystem fallback).
        query:        Free-text description (e.g. "LoginScreen", "product service").

    Returns:
        Markdown list of matching components, or file content ready for indexing.
    """
    ranked = gq.rank_components(graph, query)
    results = ranked[:20]
    if results:
        return _ok(
            gq.format_found(results, total=len(ranked)),
            query=query,
            total_matches=len(ranked),
            results=[gq.found_to_dict(fc) for fc in results],
            unindexed_files=[],
        )

    # ── Filesystem fallback ────────────────────────────────────────────────────
    # Even if the graph is empty, search the project for matching source files
    # before giving up — this handles mobile/unsupported-language components.
    project_root = codemind_dir.parent
    unindexed = _find_unindexed_files(project_root, query, graph)

    if not _indexing_tools_listed():
        unindexed = []
    if not unindexed:
        if not graph.nodes:
            return _failed(
                "empty_graph",
                "The knowledge graph is empty. "
                "Run `codemind scan` to build it first.",
                query=query, total_matches=0, results=[], unindexed_files=[],
            )
        hint = (
            "If the component is in a file not yet parsed (e.g. Dart, Kotlin, Swift), "
            "use `index_file(path)` to read the file, then call `add_component` "
            "for each component you find."
            if _indexing_tools_listed() else
            "CodeMind parses Java, TypeScript and Python; search the files directly for anything else."
        )
        return _ok(
            f"*No components matching `{query}` found in the graph.*\n\n{hint}",
            query=query, total_matches=0, results=[], unindexed_files=[],
            message=f"No components matching {query!r} found in the graph. " + _plain(hint),
        )

    # Read each unindexed file and return with mandatory indexing instruction
    from codemind.ai.enricher import AIEnricher
    enricher = AIEnricher()

    parts: list[str] = [
        f"*`{query}` not found in graph — found {len(unindexed)} unindexed "
        f"file(s) on disk.*\n\n"
        "**Before answering the user, call `add_component` for every class, "
        "service, widget, provider, or repository in the files below. "
        "Then use `get_connections` to answer the original question.**\n",
    ]

    files: list[dict] = []
    for fp in unindexed:
        read_result = enricher.read_file_for_indexing(fp, project_root)
        if read_result.error:
            continue
        files.append({
            "file": read_result.rel_path,
            "language": read_result.language,
            "content": read_result.content,
        })
        parts.append(
            f"\n---\n"
            f"### `{read_result.rel_path}` ({read_result.language})\n\n"
            f"```{read_result.language}\n{read_result.content}\n```\n\n"
            f"Use for `add_component`: "
            f"`file=\"{read_result.rel_path}\"`, "
            f"`language=\"{read_result.language}\"`"
        )

    return _ok(
        "\n".join(parts),
        query=query, total_matches=0, results=[], unindexed_files=files,
        message=(
            f"{query!r} is not in the graph, but {len(files)} unindexed file(s) on disk match. "
            "Before answering the user, call add_component for every class, service, widget, "
            "provider, or repository in unindexed_files (use each entry's file and language). "
            "Then use get_connections to answer the original question."
        ),
    )


def tool_find_for_task(graph: CodeGraph, description: str) -> ToolResult:
    """Analyse a task and return relevant components + detected gaps.

    Use this when you're about to implement a feature and want to know:
    - What already exists that is relevant?
    - What is missing or disconnected?
    - Where should the new code plug in?

    Args:
        graph:       The live code graph.
        description: The task in plain English (e.g. "send email when KPI drops below threshold").

    Returns:
        Markdown with relevant components and gap analysis.
    """
    if not graph.nodes:
        return _failed(
            "empty_graph",
            "The knowledge graph is empty. "
            "Run `codemind scan` to build it first.",
            description=description,
        )
    result = gq.find_for_task(graph, description)
    return _ok(gq.format_task_result(result), description=description, **gq.task_to_dict(result))


def tool_record_decision(
    graph: CodeGraph,
    codemind_dir: Path,
    summary: str,
    components: list[str],
    reason: str,
    pattern_notes: str = "",
) -> ToolResult:
    """Write a decision record, enriching component names from the live graph.

    Args:
        graph:         The live code graph (used to resolve component metadata).
        codemind_dir:  The ``.codemind/`` directory for this project.
        summary:       One-line summary of the task completed.
        components:    Component names involved (simple or fully-qualified).
        reason:        Business reason for the decision.
        pattern_notes: Optional notes about the pattern followed.

    Returns:
        Confirmation message with the filename and component count.
    """
    from codemind.mcp.decisions import record_decision

    enriched = []
    refs: list[dict] = []
    for name in components:
        node = graph.resolve(name)
        if node:
            enriched.append(f"{node.name} ({node.type}) — {node.package}")
            refs.append({**gq.node_ref(node), "new": False})
        else:
            enriched.append(f"{name} (new)")
            refs.append({"id": name, "name": name, "type": "unknown", "file": "", "new": True})

    path = record_decision(codemind_dir, summary, enriched, reason, pattern_notes)
    return _ok(
        f"Decision recorded: `{path.name}`\n\n"
        f"{len(enriched)} component(s) captured. "
        f"Future sessions will see this via `get_decisions`.",
        file=path.name, summary=summary, components=refs,
    )


def tool_get_decisions(codemind_dir: Path, limit: int = 5) -> ToolResult:
    """Return recent decision records as markdown.

    Args:
        codemind_dir: The ``.codemind/`` directory for this project.
        limit:        Maximum number of records to return (default 5).

    Returns:
        Markdown summary of recent decisions, or a prompt to start recording.
    """
    from codemind.mcp.decisions import get_decisions

    records = get_decisions(codemind_dir, limit)
    if not records:
        return _ok(
            "No decisions recorded yet. Use `record_decision` at the end of each task.",
            decisions=[],
            message="No decisions recorded yet. Use record_decision at the end of each task.",
        )
    parts = [f"## {len(records)} recent decision(s)\n"]
    for r in records:
        parts.append(f"### {r['file']}\n{r['content']}\n---\n")
    return _ok(
        "\n".join(parts),
        decisions=[{"file": r["file"], "content": r["content"]} for r in records],
    )


def tool_trace_request(graph: CodeGraph, path: str) -> ToolResult:
    """Trace an HTTP request path from frontend to backend.

    Given an API path (e.g. ``/api/offers``), finds:
    - All frontend components calling that path
    - All backend controllers handling that path
    - The connection between them

    Args:
        graph: The live code graph.
        path:  HTTP path to trace, e.g. ``/api/offers`` or ``/api/offers/{id}``.

    Returns:
        Markdown showing the full frontend → backend trace.
    """
    from codemind.router.linker import _paths_match
    from codemind.router.route_extractor import _normalise

    if not graph.nodes:
        return _failed(
            "empty_graph", "The knowledge graph is empty. Run `codemind scan` first.", path=path
        )

    # Normalise user input: structural variables AND literal ID-like segments
    # e.g. /api/offers/123  →  /api/offers/{*}
    #      /api/users/abc-def-123  →  /api/users/{*}
    import re as _re
    _normalised = _normalise(path)
    query_path = _re.sub(
        r"/(?:[0-9]+|[0-9a-f]{8}-[0-9a-f-]{27}|[0-9a-f]{24,})(?=/|$)",
        "/{*}",
        _normalised,
    )

    # Find backend controllers whose routes match the path
    backend_matches: list[tuple[str, str]] = []  # (node_id, matched_route)
    for node in graph.nodes.values():
        routes = node.metadata.get("routes", []) if node.metadata else []
        for route in routes:
            if _paths_match(query_path, route):
                backend_matches.append((node.id, route))
                break

    # Find frontend components whose api_calls match the path
    frontend_matches: list[str] = []
    for node in graph.nodes.values():
        api_calls = node.metadata.get("api_calls", []) if node.metadata else []
        for call in api_calls:
            if _paths_match(query_path, call):
                frontend_matches.append(node.id)
                break

    if not backend_matches and not frontend_matches:
        return _failed(
            "not_found",
            f"No components found for path `{path}`.\n\n"
            "Ensure `codemind scan` has been run on a fullstack project. "
            "The graph needs both frontend and backend source files.",
            path=path, matched_path=query_path, backend=[], frontend=[], cross_layer=[],
        )

    lines = [f"## Request trace: `{path}`\n"]
    backend_data: list[dict] = []
    frontend_data: list[dict] = []

    if backend_matches:
        lines.append("### Backend (handles request)")
        for nid, route in backend_matches:
            node = graph.nodes.get(nid)
            if node:
                lines.append(f"- **`{node.name}`** ({node.type}) — route: `{route}`")
                lines.append(f"  - file: `{node.file}`")
                # Show what the controller injects
                deps = list(dict.fromkeys(
                    e.target for e in graph.edges_from(nid) if e.kind in ("injects", "calls")
                ))
                if deps:
                    lines.append(f"  - depends on: {', '.join(f'`{d}`' for d in deps)}")
                backend_data.append({
                    **gq.node_ref(node),
                    "route": route,
                    "depends_on": [_ref_or_id(graph, d) for d in deps],
                })
        lines.append("")

    if frontend_matches:
        lines.append("### Frontend (calls this endpoint)")
        for nid in frontend_matches:
            node = graph.nodes.get(nid)
            if node:
                lines.append(f"- **`{node.name}`** ({node.type}) — file: `{node.file}`")
                frontend_data.append(gq.node_ref(node))
        lines.append("")

    # EDGE_CROSS_LAYER edges between matched nodes
    cross_pairs = set()
    for edge in graph.edges:
        if edge.kind == "cross_layer":
            if edge.source in set(frontend_matches) and edge.target in {b[0] for b in backend_matches}:
                cross_pairs.add((edge.source, edge.target))
    cross_data: list[dict] = []
    if cross_pairs:
        lines.append("### Cross-layer connections")
        for src, tgt in sorted(cross_pairs):
            src_node = graph.nodes.get(src)
            tgt_node = graph.nodes.get(tgt)
            s = src_node.name if src_node else src
            t = tgt_node.name if tgt_node else tgt
            lines.append(f"- `{s}` (frontend) → `{t}` (backend)")
            cross_data.append({
                "frontend": _ref_or_id(graph, src), "backend": _ref_or_id(graph, tgt),
            })

    extra: dict[str, object] = {}
    # The whole chain around the matched classes: the UI components above the callers, and the
    # services, repositories and entities below the controllers.
    from codemind.analysis.paths import FLOW_COLUMNS, request_flow

    flow = request_flow(graph, frontend_matches, down_from=[nid for nid, _route in backend_matches])
    layers = {r: [c["name"] for c in refs] for r, refs in flow["columns"].items()}
    if sum(len(v) for v in layers.values()) > len(frontend_matches) + len(backend_matches):
        lines.append("\n### Request flow (screen to data)")
        for r, label in FLOW_COLUMNS:
            names = layers[r]
            if names:
                shown = ", ".join(f"`{n}`" for n in names[:FLOW_LIST_LIMIT]) + (
                    f" and {len(names) - FLOW_LIST_LIMIT} more" if len(names) > FLOW_LIST_LIMIT else "")
                lines.append(f"- {label}: {shown}")
            elif r != "other":
                lines.append(f"- {label}: none reached from this chain")
        lines += [f"\n> {n}" for n in flow["notes"]]
    # A hub class can pull in dozens of classes; an assistant pays for every one on each call,
    # so each layer lists a few and says how many there are (`codemind view` shows them all).
    extra["flow"] = {
        "layers": {r: [{"name": c["name"], "file": c["file"]} for c in refs[:FLOW_LIST_LIMIT]]
                   for r, refs in flow["columns"].items()},
        "totals": {r: len(refs) for r, refs in flow["columns"].items()},
        "notes": flow["notes"], "capped": flow["capped"],
    }
    note = gq.incomplete_callers_note(gq.url_taking_components(graph))
    if note:
        lines.append(f"\n> {note}")
        extra["frontend_callers_note"] = note

    return _ok(
        "\n".join(lines),
        path=path, matched_path=query_path,
        backend=backend_data, frontend=frontend_data, cross_layer=cross_data, **extra,
    )


def tool_enrich_node(
    graph: CodeGraph,
    codemind_dir: Path,
    component: str,
    notes: str,
) -> ToolResult:
    """Store AI-discovered notes on a graph node and persist to graph.json.

    Use this when you discover something structural about a component that
    isn't captured in the graph — business rules, non-obvious dependencies,
    architectural intent. The notes survive across sessions.

    Args:
        graph:        The live code graph.
        codemind_dir: The ``.codemind/`` directory for this project.
        component:    Simple class name or fully-qualified ID.
        notes:        Free-text notes to attach to the node.

    Returns:
        Confirmation message, or an error if the component was not found.
    """
    node = graph.resolve(component)
    if node is None:
        return _failed(
            "not_found",
            f"Component `{component}` not found in the graph.\n\n"
            "Use `find_components` to search, then retry with the exact name.",
            query=component,
        )
    if node.metadata is None:
        node.metadata = {}
    node.metadata["ai_notes"] = notes

    from codemind.graph.store import GraphStore
    GraphStore().save(graph, codemind_dir)

    return _ok(
        f"✓ Notes saved for **`{node.name}`** (`{node.type}` — `{node.package}`).\n\n"
        "Available in future sessions via `get_connections`.",
        component=gq.node_detail(node),
    )


def tool_index_file(graph: CodeGraph, codemind_dir: Path, path: str) -> ToolResult:
    """Read a source file and return its content for you to analyse and index.

    Call this when ``find_components`` returns no results for a file written
    in a language not natively parsed by CodeMind (Dart, Kotlin, Swift, Go,
    Ruby, Rust, C#, PHP, …).

    Workflow:
    1. Call ``index_file(path)`` — returns the file content.
    2. Analyse the returned code yourself: identify every class, service,
       provider, widget, or repository.
    3. Call ``add_component(name, type, file, language, ...)`` once per
       component to persist it to the graph permanently.

    No API key required — you are the AI doing the analysis.

    Args:
        graph:        The live code graph.
        codemind_dir: The ``.codemind/`` directory.
        path:         Absolute or project-relative path to the source file.

    Returns:
        File content with extraction instructions, or an error message.
    """
    from codemind.ai.enricher import AIEnricher

    file_path = Path(path)
    project_root = codemind_dir.parent
    if not file_path.exists():
        file_path = project_root / path

    if not file_path.exists():
        return _failed("file_not_found", f"File not found: `{path}`\n\nCheck the path and retry.", path=path)

    enricher = AIEnricher()
    result = enricher.read_file_for_indexing(file_path, project_root)

    if result.error:
        return _failed("read_error", f"Error reading `{Path(path).name}`: {result.error}", path=path)

    return _ok(
        f"## File: `{result.rel_path}` ({result.language})\n\n"
        f"```{result.language}\n{result.content}\n```\n\n"
        "---\n"
        "**Please analyse the code above and call `add_component` once for each "
        "class, service, provider, widget, or repository you find.**\n\n"
        "For each component use:\n"
        f"- `file`: `\"{result.rel_path}\"`\n"
        f"- `language`: `\"{result.language}\"`\n"
        "- `type`: one of `service`, `controller`, `repository`, `entity`, "
        "`component`, `widget`, `provider`, `class`\n"
        "- `methods`: list of public method names\n"
        "- `description`: one-line summary of what this component does",
        file=result.rel_path,
        language=result.language,
        content=result.content,
        message=(
            "Analyse content and call add_component once for each class, service, provider, "
            "widget, or repository you find. For each one pass this file and language, a type "
            "(service, controller, repository, entity, component, widget, provider or class), "
            "methods (public method names) and a one-line description."
        ),
    )


def tool_add_component(
    graph: CodeGraph,
    codemind_dir: Path,
    name: str,
    node_type: str,
    file: str,
    language: str,
    description: str = "",
    methods: list[str] | None = None,
) -> ToolResult:
    """Add a single component to the knowledge graph and persist it.

    Call this after analysing a file with ``index_file``. One call per
    component. The component will be available to ``find_components``,
    ``get_connections``, and ``impact_analysis`` in all future sessions.

    Args:
        graph:        The live code graph.
        codemind_dir: The ``.codemind/`` directory.
        name:         Class / service / widget name, e.g. ``ProductService``.
        node_type:    Component type: service | controller | repository |
                      entity | component | widget | provider | class.
        file:         Project-relative file path, e.g. ``lib/services/product_service.dart``.
        language:     Language name, e.g. ``dart``, ``kotlin``, ``swift``.
        description:  Optional one-line description of what this component does.
        methods:      Optional list of public method names.

    Returns:
        Confirmation message with the component's graph ID.
    """
    from codemind.ai.enricher import add_component_to_graph

    if not name.strip():
        return _failed("invalid_input", "Error: `name` must not be empty.")
    if not file.strip():
        return _failed("invalid_input", "Error: `file` must not be empty.")

    node = add_component_to_graph(
        graph, codemind_dir,
        name=name.strip(),
        node_type=node_type or "class",
        file=file.strip(),
        language=language or "unknown",
        description=description,
        methods=list(methods or []),
    )

    method_summary = f", {len(node.methods)} method(s)" if node.methods else ""
    return _ok(
        f"✓ Added **`{node.name}`** ({node.type}{method_summary}) "
        f"to graph.\n"
        f"  - ID: `{node.id}`\n"
        f"  - File: `{node.file}`\n\n"
        "Use `get_connections` to explore its relationships.",
        component=gq.node_detail(node),
    )


def tool_get_pattern(graph: CodeGraph) -> ToolResult:
    """Return the most complete existing domain as a copy-me module template.

    Use this when creating a new module to follow the project's established
    structure (service + controller + entity + repository).

    Args:
        graph: The live code graph.

    Returns:
        Markdown showing the best existing domain with its file / package layout.
    """
    pattern = gq.get_domain_pattern(graph)
    if pattern is None:
        return _failed(
            "no_pattern",
            "No complete domain pattern found yet. "
            "The graph may not have enough classes, "
            "or `codemind scan` has not been run.",
        )
    return _ok(gq.format_pattern(pattern), **gq.pattern_to_dict(pattern))


def tool_view_graph(graph: CodeGraph, codemind_dir: Path, component: str = "",
                    open_browser: bool = True) -> ToolResult:
    """Write the interactive graph page and open it in the user's browser."""
    from codemind.viewer import write_view

    focus = ""
    note = ""
    if component:
        node = graph.resolve(component)
        if node is None:
            note = f"`{component}` is not in the graph, so the page opens on the overview. "
        else:
            focus = node.name
    out = write_view(graph, codemind_dir / "graph.html", focus or None, root=codemind_dir.parent,
                     codemind_dir=codemind_dir)
    opened = False
    if open_browser:
        import webbrowser

        try:
            opened = webbrowser.open(out.as_uri())
        except Exception:  # noqa: BLE001 - no browser is not an error
            opened = False
    where = "Opened it in the browser." if opened else "Open it in a browser."
    return _ok(
        f"{note}Graph page written to `{out}`. {where}",
        file=str(out), component=focus or None, opened=opened,
        message=f"{note}The graph page is at {out}. {where} It is one local file; nothing is sent anywhere.",
    )


def tool_find_issues(graph: CodeGraph, component: str = "", refactor: bool = False,
                     codemind_dir: Path | None = None) -> ToolResult:
    """Problems in the graph (or, with *refactor*, a refactoring plan), optionally for one component.

    Findings listed in ``.codemind/ignore.yml`` (when *codemind_dir* is given) are left out, and
    the result says how many.
    """
    from codemind.analysis.ignore import mark, read_ignored
    from codemind.analysis.issues import blind_spots, find_issues

    ignored, ignore_error = read_ignored(codemind_dir)
    extra: dict[str, object] = {}
    if ignore_error:
        extra["ignore_file_error"] = ignore_error

    def known_note(n: int) -> str:
        note = (f"\n\n{n} more are marked as known in `.codemind/ignore.yml` and not listed "
                "(`codemind issues --all` shows them).") if n else ""
        return note + (f"\n\n{ignore_error}; nothing is hidden." if ignore_error else "")

    node = None
    if component:
        node = graph.resolve(component)
        if node is None:
            return _failed("not_found", f"Component `{component}` not found in the graph.", query=component)
    if refactor:
        from codemind.analysis.refactor import find_refactorings, not_checked, use_data_missing

        plan = [r for r in find_refactorings(graph) if node is None or node.id in r.components]
        plan, known = mark(plan, ignored)
        if use_data_missing(graph):
            return _ok("The graph predates refactoring data. Run `codemind scan` (or `rebuild_graph`), then ask again.",
                       refactorings=[r.to_dict() for r in plan], total=len(plan), rescan_needed=True,
                       ignored=len(known), **extra)
        lines = [f"## Refactoring plan: {len(plan)} step(s), in the order to do them"
                 + (f", involving `{component}`" if component else "")]
        for k, r in enumerate(plan[:40], 1):
            lines.append(f"{k}. **{r.title}** ({r.effort}). {r.why}")
            lines += [f"   - {s}" for s in r.steps]
        unchecked = not_checked(graph)
        lines += [f"\nNot checked: {n}" for n in unchecked]
        return _ok("\n".join(lines) + known_note(len(known)), refactorings=[r.to_dict() for r in plan[:40]],
                   total=len(plan), ignored=len(known), not_checked=unchecked, **extra)
    found = find_issues(graph)
    if node is not None:
        found = [i for i in found if node.id in i.components]
    found, known = mark(found, ignored)
    lines = [f"## {len(found)} issue(s)" + (f" involving `{component}`" if component else "")]
    for i in found[:60]:
        where = ", ".join(
            f"`{loc['file']}:{loc['line']}`" if loc.get("line") else f"`{loc['file']}`" for loc in i.locations[:2])
        sure = "" if i.confidence == "high" else " (check)"
        lines.append(f"- **{i.severity}**{sure}: {i.title}. {where}. Fix: {i.fix}")
    spots = blind_spots(graph)
    if spots["link_checks_not_run"]:
        lines.append(f"\nNot checked: {spots['link_checks_not_run']}")
    return _ok(
        "\n".join(lines) + known_note(len(known)),
        issues=[i.to_dict() for i in found[:60]], total=len(found), blind_spots=spots,
        ignored=len(known), **extra,
    )
