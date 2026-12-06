"""MCP server — exposes thirteen CodeMind tools over the MCP protocol.

The server is started by ``codemind serve`` (or ``codemind serve --watch``).
It communicates over stdio so any MCP-compatible host (Claude Code, Cursor,
etc.) can connect simply by pointing at the process.

Tools exposed
-------------
  get_connections   — direct injection / call / inheritance graph for a component
  impact_analysis   — everything that would break if a component changes
  find_components   — free-text search across the graph
  find_for_task     — relevant components + gaps for a stated engineering task
  get_pattern       — best existing full-stack domain as a copy-me template
  record_decision   — write a decision record into .codemind/decisions/
  get_decisions     — read recent decision records for session context
  trace_request     — trace HTTP path from frontend component to backend controller
  enrich_node       — store AI-discovered notes on a graph node
  index_file        — read any source file for you to analyse and index
  add_component     — persist a component extracted from index_file to the graph
  find_issues       — problems with a suggested fix; with refactor, the refactoring plan
  view_graph        — write and open the interactive graph page

Six are listed by default (get_connections, impact_analysis, trace_request,
find_components, find_issues, view_graph); CODEMIND_ALL_TOOLS=1 lists all thirteen.

The CodeGraph is loaded from graph.json on startup; if ``--watch`` is active,
the graph is kept current by the file watcher and the server always answers
with up-to-date structural facts.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from codemind.core.graph import CodeGraph
from codemind.graph.store import GraphStore
from codemind.mcp.tools import (
    ToolResult,
    tool_add_component,
    tool_enrich_node,
    tool_find_components,
    tool_find_for_task,
    tool_find_issues,
    tool_get_connections,
    tool_get_decisions,
    tool_get_pattern,
    tool_impact_analysis,
    tool_index_file,
    tool_record_decision,
    tool_trace_request,
    tool_view_graph,
)

logger = logging.getLogger(__name__)

# ── Tool schemas ───────────────────────────────────────────────────────────────

# Every tool definition is sent to the model on each turn of every session, used or not, so the
# wording is kept short. Tests pin the total size (tests/test_mcp/test_server.py).

_COMPONENT = {"type": "string", "description": "Class name, or its full id."}


def _tool(name: str, description: str, properties: dict[str, Any], required: list[str]) -> Tool:
    return Tool(
        name=name,
        description=description,
        inputSchema={"type": "object", "properties": properties, "required": required},
    )


def _text(description: str) -> dict[str, str]:
    return {"type": "string", "description": description}


_TOOLS: list[Tool] = [
    _tool(
        "get_connections",
        "Everything directly connected to a component: what it injects, calls, extends and "
        "implements, what depends on it, and frontend-to-backend links (which frontend classes "
        "call a controller, which controllers a frontend class calls). Use before changing a class.",
        {"component": _COMPONENT}, ["component"],
    ),
    _tool(
        "impact_analysis",
        "Everything affected if a component changes: direct dependents and, transitively, "
        "theirs, each with its distance. Use before refactoring.",
        {"component": _COMPONENT}, ["component"],
    ),
    _tool(
        "find_components",
        "Search components by name, package, method or type, to see what exists before writing "
        "new code. If nothing matches, it returns matching unindexed source files: call "
        "add_component for each class in them before answering.",
        {"query": _text("Search words, e.g. 'email notification'.")}, ["query"],
    ),
    _tool(
        "find_for_task",
        "For a planned feature: the existing components that are relevant, and gaps such as "
        "missing implementations. Use at the start of a feature.",
        {"description": _text("The task in plain words.")}, ["description"],
    ),
    _tool(
        "get_pattern",
        "The most complete existing module (service, controller, entity, repository) to copy "
        "when creating a new one.",
        {}, [],
    ),
    _tool(
        "record_decision",
        "Record what a finished task built and why, so later sessions have the context.",
        {
            "summary": _text("One line: what was done."),
            "components": {"type": "array", "items": {"type": "string"},
                           "description": "Names of components created or changed."},
            "reason": _text("Why: the requirement or context."),
            "pattern_notes": _text("Optional: which existing module was followed."),
        },
        ["summary", "components", "reason"],
    ),
    _tool(
        "get_decisions",
        "Recent decision records: what was built before and why. Use before touching an "
        "existing feature.",
        {"limit": {"type": "integer", "description": "How many (default 5)."}}, [],
    ),
    _tool(
        "trace_request",
        "Follow an HTTP path across the stack: the backend controller that serves it and the "
        "frontend classes that call it.",
        {"path": _text("API path with a leading slash, e.g. '/api/users/{id}'.")}, ["path"],
    ),
    _tool(
        "enrich_node",
        "Save a note on a component (a business rule, a non-obvious dependency). It is shown by "
        "get_connections in later sessions.",
        {"component": _COMPONENT, "notes": _text("The note.")}, ["component", "notes"],
    ),
    _tool(
        "index_file",
        "Read a source file in a language CodeMind does not parse (Dart, Kotlin, Swift, Go, "
        "Ruby, Rust, C#, PHP) so you can index it: then call add_component once per class in it.",
        {"path": _text("File path, absolute or relative to the project.")}, ["path"],
    ),
    _tool(
        "find_issues",
        "Problems in the code structure (calls to missing routes, HTTP method mismatches, duplicate "
        "routes, circular injection), each with file:line and a fix. refactor=true: a refactoring plan instead.",
        {"component": _text("Optional: only those involving this component."),
         "refactor": {"type": "boolean", "description": "Refactoring suggestions instead of problems."}}, [],
    ),
    _tool(
        "view_graph",
        "Open an interactive picture of the graph in the user's browser (a local file). "
        "Only when the user asks to see the graph.",
        {"component": _text("Optional: start on this component.")}, [],
    ),
    _tool(
        "add_component",
        "Add one component to the graph permanently. Use after index_file, once per class.",
        {
            "name": _text("Class name."),
            "node_type": _text(
                "service, controller, repository, entity, component, widget, provider or class."
            ),
            "file": _text("File path relative to the project."),
            "language": _text("e.g. 'dart'."),
            "description": _text("Optional one-line description."),
            "methods": {"type": "array", "items": {"type": "string"},
                        "description": "Optional public method names."},
        },
        ["name", "node_type", "file", "language"],
    ),
]


# Tools offered to the AI client by default. Three benchmarks (156 runs, December 2026) showed
# Claude Code using only get_connections, impact_analysis and trace_request; every listed tool
# costs context on each turn, so the rest are hidden. They still answer if called, and
# CODEMIND_ALL_TOOLS=1 lists them again.
LISTED_TOOLS = ("get_connections", "impact_analysis", "trace_request", "find_components",
                "find_issues", "view_graph")


def listed_tools() -> list[Tool]:
    import os

    if os.environ.get("CODEMIND_ALL_TOOLS", "").strip().lower() in ("1", "true", "yes"):
        return _TOOLS
    return [t for t in _TOOLS if t.name in LISTED_TOOLS]


# ── Server ─────────────────────────────────────────────────────────────────────


@dataclass
class IndexingState:
    """Progress of the first scan when the server starts in an unscanned project."""

    active: bool = False
    error: str = ""

    def state(self) -> dict[str, Any] | None:
        """The same warning as :meth:`note`, for structured tool output. None when all is well."""
        if self.active:
            return {
                "status": "indexing",
                "message": (
                    "CodeMind is indexing this project for the first time. The graph is not "
                    "complete yet, so this result may be empty or partial. Call the tool again "
                    "in a few seconds."
                ),
            }
        if self.error:
            return {"status": "failed", "message": f"CodeMind could not index this project: {self.error}"}
        return None

    def note(self) -> str:
        """Text to put in front of a tool result while the graph is incomplete."""
        if self.active:
            return (
                "> **CodeMind is indexing this project for the first time.** The graph is "
                "not complete yet, so results below may be empty or partial. Call the tool "
                "again in a few seconds.\n\n"
            )
        if self.error:
            return f"> **CodeMind could not index this project:** {self.error}\n\n"
        return ""


def create_server(
    graph: CodeGraph, codemind_dir: Path, indexing: IndexingState | None = None
) -> Server:
    """Build and configure the MCP server with the given graph.

    Both *graph* and *codemind_dir* are captured by closure. The file watcher
    mutates *graph* in-place, so the server always reads current data.

    Args:
        graph:        The live code graph (mutated in-place by the file watcher).
        codemind_dir: The ``.codemind/`` directory (for decision record I/O).
    """
    server = Server("codemind")

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return listed_tools()

    @server.call_tool()
    async def call_tool(
        name: str, arguments: dict[str, Any]
    ) -> tuple[list[TextContent], dict[str, Any]]:
        """Run a tool. Returns its markdown and the same result as structured content."""
        text: str
        try:
            if name == "get_connections":
                text = tool_get_connections(graph, arguments.get("component", ""))
            elif name == "impact_analysis":
                text = tool_impact_analysis(graph, arguments.get("component", ""))
            elif name == "find_components":
                text = tool_find_components(graph, codemind_dir, arguments.get("query", ""))
            elif name == "find_for_task":
                text = tool_find_for_task(graph, arguments.get("description", ""))
            elif name == "get_pattern":
                text = tool_get_pattern(graph)
            elif name == "record_decision":
                text = tool_record_decision(
                    graph,
                    codemind_dir,
                    arguments.get("summary", ""),
                    arguments.get("components", []),
                    arguments.get("reason", ""),
                    arguments.get("pattern_notes", ""),
                )
            elif name == "get_decisions":
                text = tool_get_decisions(codemind_dir, arguments.get("limit", 5))
            elif name == "trace_request":
                text = tool_trace_request(graph, arguments.get("path", ""))
            elif name == "enrich_node":
                text = tool_enrich_node(
                    graph,
                    codemind_dir,
                    arguments.get("component", ""),
                    arguments.get("notes", ""),
                )
            elif name == "index_file":
                text = tool_index_file(graph, codemind_dir, arguments.get("path", ""))
            elif name == "find_issues":
                text = tool_find_issues(graph, arguments.get("component", ""), bool(arguments.get("refactor")),
                                        codemind_dir=codemind_dir)
            elif name == "view_graph":
                text = tool_view_graph(graph, codemind_dir, arguments.get("component", ""))
            elif name == "add_component":
                text = tool_add_component(
                    graph,
                    codemind_dir,
                    name=arguments.get("name", ""),
                    node_type=arguments.get("node_type", "class"),
                    file=arguments.get("file", ""),
                    language=arguments.get("language", "unknown"),
                    description=arguments.get("description", ""),
                    methods=arguments.get("methods", []),
                )
            else:
                text = ToolResult(
                    f"Unknown tool: `{name}`",
                    {"ok": False, "error": "unknown_tool", "message": f"Unknown tool: {name}"},
                )
        except Exception as exc:
            logger.exception("Tool %s failed: %s", name, exc)
            text = ToolResult(
                f"Tool `{name}` encountered an error: {exc}",
                {"ok": False, "error": "internal_error",
                 "message": f"Tool {name} encountered an error: {exc}"},
            )

        data: dict[str, Any] = {"tool": name, **getattr(text, "data", {"ok": True})}
        if indexing is not None:
            state = indexing.state()
            if state:
                data["indexing"] = state
            text = indexing.note() + text
        return [TextContent(type="text", text=str(text))], data

    return server


def _index_in_background(
    graph: CodeGraph,
    project_root: Path,
    codemind_dir: Path,
    state: IndexingState,
    on_done: Callable[[], None] | None = None,
) -> threading.Thread:
    """Scan the project on a thread and hand the result to the live *graph*."""
    state.active = True

    def work() -> None:
        try:
            from codemind.graph.builder import GraphBuilder

            built = GraphBuilder().build_with_routing(
                project_root, codemind_dir, project_name=project_root.name
            )
            graph.adopt(built)
            logger.info("First index complete: %d nodes", len(graph.nodes))
        except Exception as exc:
            state.error = f"{type(exc).__name__}: {exc}"
            logger.exception("First index failed: %s", exc)
        finally:
            state.active = False
            if on_done is not None:
                on_done()

    thread = threading.Thread(target=work, name="codemind-first-index", daemon=True)
    thread.start()
    return thread


async def run_server(
    codemind_dir: Path, watch: bool = True, index_if_missing: bool = False
) -> None:
    """Load the graph and run the MCP server over stdio.

    Args:
        codemind_dir:     The ``.codemind/`` directory.
        watch:            If True, start a file watcher to keep the graph current.
        index_if_missing: If True and there is no graph.json yet, scan the project
                          in the background instead of serving an empty graph.
    """
    store = GraphStore()
    graph = store.load(codemind_dir)
    project_root = codemind_dir.parent
    state = IndexingState()
    watchers: list[Any] = []

    def start_watcher() -> None:
        if not watch:
            return
        from codemind.watcher.handler import CodeMindWatcher

        watcher = CodeMindWatcher(graph, project_root, codemind_dir)
        watcher.start()
        watchers.append(watcher)

    if graph is None:
        from codemind.core.graph import CodeGraph

        graph = CodeGraph.empty(project_root.name)
        if index_if_missing:
            # The watcher starts once the first index has been handed over.
            _index_in_background(graph, project_root, codemind_dir, state, start_watcher)
        else:
            logger.warning(
                "graph.json not found in %s — run 'codemind scan' first.", codemind_dir
            )
            start_watcher()
    else:
        start_watcher()

    server = create_server(graph, codemind_dir, state)

    try:
        async with stdio_server() as (read_stream, write_stream):
            await server.run(
                read_stream,
                write_stream,
                server.create_initialization_options(),
            )
    finally:
        for watcher in watchers:
            watcher.stop()
