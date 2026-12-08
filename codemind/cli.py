"""CodeMind CLI — All commands defined here."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.tree import Tree

from codemind import __version__
from codemind.core.config import CodemindConfig, TechStackConfig
from codemind.core.constants import CODEMIND_DIR
from codemind.core.project import CodemindProject
from codemind.core.support import (
    DONATION_MESSAGE,
    DONATION_URL,
    GITHUB_REPO_URL,
    get_flag,
    set_flag,
)

if TYPE_CHECKING:
    from codemind.core.graph import CodeGraph

# ── App Setup ──
app = typer.Typer(
    name="codemind",
    help="🧠 CodeMind — Local-first intelligence layer for software projects.",
    no_args_is_help=True,
    rich_markup_mode="rich",
)


def _use_utf8_output() -> None:
    """Make output safe on consoles that are not UTF-8 (older Windows, redirected output).

    Without this, printing a symbol such as a check mark raises UnicodeEncodeError when the
    stream uses a legacy code page.
    """
    import sys

    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        if encoding != "utf8" and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


_use_utf8_output()
console = Console()
# MCP protocol owns stdout — all serve-command output must go to stderr
_err = Console(stderr=True)


def _support_line() -> str:
    """The one warm donation line shown after the first-ever ``init``."""
    return (
        "  [red]♥[/red] CodeMind is free & open source. "
        f"If it helps: [cyan]{DONATION_URL}[/cyan]"
    )


def version_callback(value: bool) -> None:
    """Print version and exit."""
    if value:
        console.print(f"[cyan]CodeMind[/cyan] v{__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool | None = typer.Option(
        None, "--version", "-v", help="Show version.", callback=version_callback, is_eager=True
    ),
) -> None:
    """🧠 CodeMind — Your codebase finally remembers everything."""
    pass


# ══════════════════════════════════════
# INIT COMMAND
# ══════════════════════════════════════
@app.command()
def init(
    path: Path | None = typer.Argument(None, help="Project directory (default: current)"),
    name: str | None = typer.Option(None, "--name", "-n", help="Project name"),
    non_interactive: bool = typer.Option(False, "--yes", "-y", help="Skip prompts, use defaults"),
    connect_tools: bool = typer.Option(
        True, "--connect/--no-connect",
        help="Register CodeMind with Claude Code and Cursor for this project "
             "(writes .mcp.json / .cursor/mcp.json in the project).",
    ),
) -> None:
    """Initialize CodeMind in a project directory.

    Creates a .codemind/ directory with knowledge files, templates, and configuration.
    """
    project_root = (path or Path.cwd()).resolve()


    # Check if already initialized
    if (project_root / CODEMIND_DIR).exists():
        console.print(
            f"[yellow]⚠[/yellow]  CodeMind already initialized in [cyan]{project_root}[/cyan]"
        )
        if not Confirm.ask("  Reinitialize? (existing files will be preserved)"):
            raise typer.Exit()

    console.print()
    console.print(
        Panel(
            "[bold cyan]🧠 CodeMind — Project Initialization[/bold cyan]\n\n"
            "This will create a [green].codemind/[/green] directory in your project\n"
            "with knowledge files, templates, and configuration.",
            border_style="cyan",
        )
    )
    console.print()

    # ── Gather project info ──
    config = CodemindConfig()

    if non_interactive:
        config.project_name = name or project_root.name
        config.project_description = ""
        config.tech_stack = _detect_tech_stack(project_root)
    else:
        # Project name
        default_name = name or project_root.name
        config.project_name = Prompt.ask(
            "  [bold]Project name[/bold]", default=default_name
        )

        # Description
        config.project_description = Prompt.ask(
            "  [bold]Short description[/bold]", default=""
        )

        # Auto-detect tech stack
        detected = _detect_tech_stack(project_root)
        if detected:
            console.print()
            console.print("  [green]✓[/green] Detected tech stack:")
            if detected.backend_language:
                console.print(
                    f"    Backend: [cyan]{detected.backend_framework or detected.backend_language}"
                    f"[/cyan]"
                )
            if detected.frontend_language:
                console.print(
                    f"    Frontend: [cyan]{detected.frontend_framework or detected.frontend_language}"
                    f"[/cyan]"
                )
            if detected.database_type:
                console.print(f"    Database: [cyan]{detected.database_type}[/cyan]")
            console.print()

            if Confirm.ask("  Use detected tech stack?", default=True):
                config.tech_stack = detected

    # ── Project structure (fullstack monorepo?) ──
    if not non_interactive:
        console.print()
        is_fullstack = Confirm.ask(
            "  [bold]Is this a fullstack project with separate frontend/backend folders?[/bold]",
            default=False,
        )
        if is_fullstack:
            config.structure.project_type = "fullstack"
            # Suggest common frontend folder names found in project_root
            _fe_hint = _detect_frontend_path(project_root)
            _be_hint = _detect_backend_path(project_root)
            config.structure.frontend_path = Prompt.ask(
                "  [bold]Frontend folder[/bold] (relative path)",
                default=_fe_hint or "frontend/",
            )
            config.structure.backend_path = Prompt.ask(
                "  [bold]Backend folder[/bold] (relative path)",
                default=_be_hint or "backend/",
            )

    # ── Initialize ──
    project = CodemindProject(project_root)
    project.initialize(config)

    # ── Show result ──
    console.print()
    console.print(f"  [green]✓[/green] CodeMind initialized in [cyan]{project_root}[/cyan]")
    console.print()

    # Show directory tree
    tree = Tree(f"[bold]{CODEMIND_DIR}/[/bold]", guide_style="dim")
    _build_tree(project.codemind_dir, tree, project_root)
    console.print(tree)

    # ── Connect AI tools (project-level files only) ───────────────────────────
    # `init` only ever writes inside the project. Claude Desktop keeps one global
    # config shared by every project, so it is registered only by an explicit
    # `codemind connect --tool claude_desktop`.
    from codemind.mcp.connect import (
        TOOL_CLAUDE_CODE,
        TOOL_CURSOR,
        connect_all,
        detected_tools,
    )

    _project_tools = [t for t in detected_tools() if t in (TOOL_CLAUDE_CODE, TOOL_CURSOR)]
    if connect_tools and _project_tools and not non_interactive:
        _names = " and ".join(
            {"claude": "Claude Code", "cursor": "Cursor"}[t] for t in _project_tools
        )
        connect_tools = Confirm.ask(
            f"  Register CodeMind with {_names} for this project?", default=True
        )
    _connect_results = (
        connect_all(project_root, tools=_project_tools)
        if connect_tools and _project_tools else []
    )
    console.print()
    if _connect_results:
        for _r in _connect_results:
            if _r.success and not _r.already_configured:
                console.print(
                    f"  [green]✓[/green]  {_r.label} configured — "
                    f"[dim]{_r.restart_hint}[/dim]"
                )
            elif _r.success and _r.already_configured:
                console.print(
                    f"  [green]✓[/green]  {_r.label} already configured"
                )
    else:
        console.print(
            "  [dim]○  No AI tool registered. "
            "Run [bold cyan]codemind connect[/bold cyan] any time.[/dim]"
        )
    # ── End auto-connect ──────────────────────────────────────────────────────

    console.print()
    console.print("  [dim]Next steps:[/dim]")
    console.print("  [green]1.[/green] Run [bold cyan]codemind scan[/bold cyan] to build your knowledge graph")
    console.print("  [green]2.[/green] Run [bold cyan]codemind serve[/bold cyan] to start MCP for Claude Code / Cursor")
    console.print()

    # ── One-time donation note — shown once ever, across all projects ─────────
    if not get_flag("donation_note_shown"):
        console.print(_support_line())
        console.print(
            "     [dim](run 'codemind support' anytime — this won't be shown again)[/dim]"
        )
        console.print()
        set_flag("donation_note_shown")


# ══════════════════════════════════════
# STATUS COMMAND
# ══════════════════════════════════════
@app.command()
def status(
    path: Path | None = typer.Argument(None, help="Project directory"),
) -> None:
    """Show CodeMind project status and overview."""
    project = _get_project(path)

    config = project.config

    # Header
    console.print()
    console.print(
        Panel(
            f"[bold cyan]🧠 {config.project_name or 'Unnamed Project'}[/bold cyan]\n"
            f"[dim]{config.project_description}[/dim]",
            border_style="cyan",
            subtitle=f"CodeMind v{__version__}",
        )
    )

    # Tech stack
    ts = config.tech_stack
    if ts.backend_language or ts.frontend_language:
        console.print()
        console.print("  [bold]Tech Stack[/bold]")
        if ts.backend_language:
            console.print(
                f"    Backend:  [cyan]{ts.backend_framework} {ts.backend_version}"
                f"[/cyan] ({ts.backend_language})"
            )
        if ts.frontend_language:
            console.print(
                f"    Frontend: [cyan]{ts.frontend_framework} {ts.frontend_version}"
                f"[/cyan] ({ts.frontend_language})"
            )
        if ts.database_type:
            console.print(f"    Database: [cyan]{ts.database_type} {ts.database_version}[/cyan]")
        if ts.auth_provider:
            console.print(f"    Auth:     [cyan]{ts.auth_provider}[/cyan]")

    # Knowledge files status
    console.print()
    console.print("  [bold]Knowledge Files[/bold]")
    from codemind.core.constants import KNOWLEDGE_FILES

    for filename in KNOWLEDGE_FILES:
        filepath = project.knowledge_file(filename)
        if filepath.exists():
            size = filepath.stat().st_size
            if size > 200:  # More than just the header template
                console.print(f"    [green]●[/green] {filename} [dim]({_human_size(size)})[/dim]")
            else:
                console.print(f"    [yellow]○[/yellow] {filename} [dim](empty — needs scan)[/dim]")
        else:
            console.print(f"    [red]✗[/red] {filename} [dim](missing)[/dim]")

    # Modules
    if project.modules_dir.exists():
        modules = sorted(project.modules_dir.glob("*.md"))
        if modules:
            console.print()
            console.print(f"  [bold]Modules[/bold] ({len(modules)})")
            for mod in modules:
                name = mod.stem
                console.print(f"    [green]●[/green] {name}")

    # Tasks
    if project.tasks_dir.exists():
        tasks = sorted(project.tasks_dir.glob("*.tasks.md"))
        if tasks:
            console.print()
            console.print(f"  [bold]Task Lists[/bold] ({len(tasks)})")
            for task in tasks:
                name = task.stem.replace(".tasks", "")
                console.print(f"    [cyan]📋[/cyan] {name}")

    # Knowledge graph status
    console.print()
    console.print("  [bold]Knowledge Graph[/bold]")
    if project.graph_path.exists():
        from codemind.graph.store import GraphStore
        graph = GraphStore().load(project.codemind_dir)
        if graph:
            s = graph.stats()
            console.print(
                f"    [green]●[/green] graph.json — "
                f"[cyan]{s['total_nodes']:,}[/cyan] components, "
                f"[cyan]{s['total_edges']:,}[/cyan] connections"
            )
            console.print(f"    [dim]    Scanned: {graph.scanned_at[:19].replace('T', ' ')} UTC[/dim]")
        else:
            size = project.graph_path.stat().st_size
            console.print(f"    [green]●[/green] graph.json [dim]({_human_size(size)})[/dim]")
    else:
        console.print(
            "    [yellow]○[/yellow] graph.json [dim](run [bold cyan]codemind scan[/bold cyan])[/dim]"
        )

    console.print()
    console.print("  [dim]♥ Free & open source · run 'codemind support'[/dim]")
    console.print()


# ══════════════════════════════════════
# SUPPORT COMMAND
# ══════════════════════════════════════
@app.command()
def support() -> None:
    """Support CodeMind — it's free & open source, and donations keep it that way."""
    lines = [
        "[bold]Thank you for using CodeMind![/bold]",
        "",
        f"[dim]{DONATION_MESSAGE}[/dim]",
        "",
        f"  [red]♥[/red] Donate:  [cyan]{DONATION_URL}[/cyan]",
        f"  [yellow]★[/yellow] GitHub:  [cyan]{GITHUB_REPO_URL}[/cyan]",
    ]

    lines += [
        "",
        "[dim]A star on GitHub helps other developers find CodeMind — "
        "that's worth as much as a coffee.[/dim]",
    ]

    console.print()
    console.print(
        Panel(
            "\n".join(lines),
            title="[red]♥[/red] Support CodeMind",
            border_style="cyan",
            padding=(1, 2),
        )
    )
    console.print()


# ══════════════════════════════════════
# SCAN COMMAND
# ══════════════════════════════════════
@app.command()
def scan(
    path: Path | None = typer.Argument(None, help="Project directory (default: current)"),
    ai: bool = typer.Option(
        False, "--ai",
        help="Also send the source of unconnected files to Claude (your own API key) "
             "to find missing connections.",
    ),
) -> None:
    """Analyze codebase and build the knowledge graph (graph.json).

    Parses all Java and TypeScript source files, extracts components and their
    typed connections (injects, calls, extends, implements), and writes the
    result to .codemind/graph.json.

    The graph is the single source of truth — always human-readable JSON,
    always git-diffable, always queryable via ``codemind query`` or MCP tools.
    """
    from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

    from codemind.graph.builder import GraphBuilder

    project = _get_project(path)

    # AI enrichment sends source to Anthropic, so it runs only when asked for.
    ai_enrich = ai or project.config.ai.enrich
    if ai_enrich:
        from codemind.ai import settings as ai_settings

        ai_settings.configure(project.config.ai.model, project.config.ai.api_key_env)
        if not ai_settings.api_key():
            console.print(
                f"  [yellow]⚠[/yellow]  AI enrichment requested but "
                f"[bold]{ai_settings.api_key_env()}[/bold] is not set — scanning without it."
            )
            ai_enrich = False

    console.print()
    console.print(
        f"  [cyan]Scanning[/cyan] [bold]{project.config.project_name or project.root.name}[/bold]…"
    )
    console.print()

    ai_notes: list[str] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("  [cyan]{task.description}[/cyan]"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    ) as progress:
        t = progress.add_task("Parsing source files and building knowledge graph…", total=None)

        def _scan_progress(msg: str) -> None:
            if msg.startswith("note:"):
                ai_notes.append(msg)
            else:
                progress.update(t, description=msg)

        builder = GraphBuilder()
        graph = builder.build(
            project_root=project.root,
            codemind_dir=project.codemind_dir,
            project_name=project.config.project_name or project.root.name,
            progress_callback=_scan_progress,
            ai_enrich=ai_enrich,
            extra_exclude=project.config.scan.exclude,
        )
        progress.remove_task(t)

    # ── Cross-layer routing enrichment (fullstack projects) ──────────────────
    if project.config.structure.project_type == "fullstack" or _has_fullstack_signals(graph):
        from codemind.graph.store import GraphStore
        from codemind.router.call_extractor import enrich_graph_with_api_calls
        from codemind.router.linker import create_cross_layer_edges, route_first_link
        from codemind.router.route_extractor import enrich_graph_with_routes

        _routes_added = enrich_graph_with_routes(graph, project.root)
        _calls_added = enrich_graph_with_api_calls(graph, project.root)
        _cross_edges = create_cross_layer_edges(graph)
        # Route-first pass: catch any connections missed by call extraction
        # (works for any URL construction pattern: constants, env vars, helpers…)
        _cross_edges += route_first_link(graph, project.root)
        if _cross_edges > 0:
            GraphStore().save(graph, project.codemind_dir)
            console.print(
                f"  [green]✓[/green] Cross-layer routing: "
                f"[cyan]{_cross_edges}[/cyan] frontend→backend connection(s) mapped"
            )
        elif _routes_added > 0 or _calls_added > 0:
            GraphStore().save(graph, project.codemind_dir)
    # ── End cross-layer routing ───────────────────────────────────────────────

    # Generate knowledge files from graph
    from codemind.knowledge.generator import KnowledgeGenerator
    written = KnowledgeGenerator().generate_all(graph, project.codemind_dir, project.config)
    console.print(f"  [green]✓[/green] {len(written)} knowledge file(s) written")
    for label in written:
        console.print(f"    [dim]{label}[/dim]")

    stats = graph.stats()
    nodes = stats.get("total_nodes", 0)
    edges = stats.get("total_edges", 0)

    console.print("  [green]✓[/green] graph.json built")
    console.print()
    console.print("  [bold]Graph summary[/bold]")
    console.print(f"    Components (nodes): [cyan]{nodes:,}[/cyan]")
    console.print(f"    Connections (edges): [cyan]{edges:,}[/cyan]")

    if builder.parse_failures:
        console.print(
            f"    [yellow]⚠[/yellow] {len(builder.parse_failures)} file(s) could not be parsed "
            "and are missing from the graph:"
        )
        for rel, err in builder.parse_failures[:5]:
            console.print(f"      [dim]{rel} — {err}[/dim]")
        if len(builder.parse_failures) > 5:
            console.print(f"      [dim]… and {len(builder.parse_failures) - 5} more[/dim]")

    if graph.languages:
        console.print(f"    Languages: [cyan]{', '.join(graph.languages)}[/cyan]")
    if graph.frameworks:
        console.print(f"    Frameworks: [cyan]{', '.join(graph.frameworks)}[/cyan]")

    # Type breakdown
    type_counts: dict[str, int] = {}
    for key, val in stats.items():
        if key.startswith("type_") and isinstance(val, int) and val > 0:
            type_counts[key[5:]] = val
    if type_counts:
        breakdown = ", ".join(
            f"{count} {t}" for t, count in sorted(type_counts.items(), key=lambda x: -x[1])
        )
        console.print(f"    Types: [dim]{breakdown}[/dim]")

    # Show AI enhancement notes (unsupported stacks, gap count)
    for note in ai_notes:
        clean = note.replace("note: ", "").strip()
        console.print(f"\n  [yellow]○[/yellow]  [dim]{clean}[/dim]")

    console.print()
    console.print("  [dim]To keep the graph live as you code:[/dim]")
    console.print("    [bold cyan]codemind watch[/bold cyan]   [dim]— file watcher only[/dim]")
    console.print("    [bold cyan]codemind serve[/bold cyan]   [dim]— MCP + file watcher, for AI tools[/dim]")
    console.print()


# ══════════════════════════════════════
# WATCH COMMAND
# ══════════════════════════════════════
@app.command()
def watch(
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
) -> None:
    """Watch for file changes and keep graph.json current.

    Monitors .java, .ts, .tsx, and .py files in your project.
    Every save patches graph.json in under 100 ms — no full rescan needed.

    Use this when you don't need the MCP server (e.g. CLI-only workflow).
    For AI tool integration use ``codemind serve`` instead (includes the watcher).

    Press Ctrl+C to stop.
    """
    import time
    from datetime import datetime

    from codemind.graph.store import GraphStore
    from codemind.watcher.handler import CodeMindWatcher

    project = _get_project(path)

    graph = GraphStore().load(project.codemind_dir)
    if graph is None:
        console.print(
            "\n  [red]✗[/red]  No graph.json found. "
            "Run [bold cyan]codemind scan[/bold cyan] first.\n"
        )
        raise typer.Exit(1)

    node_count = len(graph.nodes)
    edge_count = len(graph.edges)

    console.print()
    console.print(
        Panel(
            f"[bold cyan]CodeMind — File Watcher[/bold cyan]\n\n"
            f"Project:  [bold]{project.config.project_name or project.root.name}[/bold]\n"
            f"Watching: [green]{project.root}[/green]\n\n"
            f"[dim]Tracking .java · .ts · .tsx · .py  |  Press [bold]Ctrl+C[/bold] to stop[/dim]",
            border_style="cyan",
        )
    )
    console.print()
    console.print(
        f"  [green]●[/green]  Watcher active — "
        f"[cyan]{node_count:,}[/cyan] nodes · [cyan]{edge_count:,}[/cyan] edges in graph"
    )
    console.print()

    def _on_update(changed_path: Path, g: CodeGraph) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        console.print(
            f"  [green]✓[/green]  [dim]{ts}[/dim]  "
            f"[cyan]{changed_path.name}[/cyan]  →  "
            f"[bold]{len(g.nodes):,}[/bold] nodes · [bold]{len(g.edges):,}[/bold] edges"
        )

    try:
        with CodeMindWatcher(
            graph, project.root, project.codemind_dir, on_update=_on_update
        ):
            while True:
                time.sleep(0.5)
    except KeyboardInterrupt:
        console.print()
        console.print("  [yellow]●[/yellow]  Watcher stopped.")
        console.print()


# ══════════════════════════════════════
# CONTEXT COMMAND
# ══════════════════════════════════════
@app.command()
def context(
    query: str = typer.Argument(..., help="What you want to do (e.g., 'add user authentication')"),
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    clipboard: bool = typer.Option(False, "--clipboard", "-c", help="Copy to clipboard"),
    tokens: int = typer.Option(8000, "--tokens", "-t", help="Max token budget"),
) -> None:
    """Generate context for an AI coding tool.

    Assembles relevant architecture, decisions, patterns, and dependencies
    based on your task description.
    """
    from codemind.context.engine import ContextEngine

    project = _get_project(path)

    console.print()
    console.print(f"  [cyan]🧠[/cyan] Generating context for: [bold]{query}[/bold]")
    console.print(f"  [dim]Token budget: {tokens:,}[/dim]")
    console.print()

    ctx = ContextEngine().get_context(query, project.codemind_dir, tokens)

    # Print context to terminal inside a panel for clarity
    from rich.markdown import Markdown
    console.print(Markdown(ctx))

    if clipboard:
        try:
            import pyperclip
            pyperclip.copy(ctx)
            console.print()
            console.print(f"  [green]✓[/green] Copied to clipboard ({len(ctx):,} chars)")
        except Exception:
            console.print()
            console.print("  [yellow]⚠[/yellow]  Could not copy to clipboard (pyperclip not available)")

    console.print()


# ══════════════════════════════════════
# NOTE COMMAND
# ══════════════════════════════════════
@app.command()
def note(
    text: str = typer.Argument(..., help="Quick annotation to add"),
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
) -> None:
    """Add a quick note/annotation to DECISIONS.md."""
    project = _get_project(path)

    from datetime import datetime

    decisions_path = project.knowledge_file("DECISIONS.md")
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    entry = f"\n### Note — {timestamp}\n\n{text}\n"

    with open(decisions_path, "a", encoding="utf-8") as f:
        f.write(entry)

    console.print("  [green]✓[/green] Note added to DECISIONS.md")


# ══════════════════════════════════════
# DECIDE COMMAND
# ══════════════════════════════════════
@app.command()
def decide(
    summary: str | None = typer.Argument(None, help="One-line summary of what was done"),
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    components: str | None = typer.Option(
        None, "--components", "-c",
        help="Comma-separated component names (e.g. 'KpiAlertService,EmailService')",
    ),
    reason: str | None = typer.Option(
        None, "--reason", "-r", help="Business reason for the decision"
    ),
    pattern_notes: str | None = typer.Option(
        None, "--pattern", help="Optional pattern notes"
    ),
) -> None:
    """Record an architectural decision into .codemind/decisions/.

    Examples:

      codemind decide "Add email alert on KPI drop"
        --components KpiAlertService,EmailService
        --reason "Faculty head must be notified when KPI < 70%"

      codemind decide   (interactive — will prompt for all fields)
    """
    from codemind.graph.store import GraphStore
    from codemind.mcp.decisions import record_decision

    project = _get_project(path)

    console.print()

    # ── Collect inputs (flags or interactive prompts) ──
    if not summary:
        summary = typer.prompt("  Summary (one-line: what was done)")

    if components is None:
        comp_input = typer.prompt(
            "  Components (comma-separated, Enter to skip)", default=""
        )
    else:
        comp_input = components

    component_names = [c.strip() for c in comp_input.split(",") if c.strip()]

    if not reason:
        reason = typer.prompt("  Business reason (why was this done?)")

    # ── Enrich component names from live graph ──
    graph = GraphStore().load(project.codemind_dir)
    enriched: list[str] = []
    unknown: list[str] = []
    for name in component_names:
        if graph:
            node = graph.resolve(name)
            if node:
                enriched.append(f"{node.name} ({node.type}) — {node.package}")
                continue
        enriched.append(f"{name} (new)")
        unknown.append(name)

    # ── Write the decision ──
    path_written = record_decision(
        project.codemind_dir,
        summary=summary,
        components=enriched,
        reason=reason,
        pattern_notes=pattern_notes or "",
    )

    # ── Confirmation ──
    console.print()
    console.print(f"  [green]✓[/green] Decision recorded: [cyan]{path_written.name}[/cyan]")
    if enriched:
        for comp in enriched:
            tag = "[yellow](new)[/yellow]" if "(new)" in comp else "[green](graph)[/green]"
            console.print(f"    {tag} {comp}")
    if not graph and component_names:
        console.print(
            "  [dim]  Tip: run [bold cyan]codemind scan[/bold cyan] first to enrich "
            "component names with type + package.[/dim]"
        )
    console.print()
    console.print(
        "  [dim]Use [bold cyan]codemind decisions[/bold cyan] to review recent decisions.[/dim]"
    )
    console.print()


# ══════════════════════════════════════
# DECISIONS COMMAND
# ══════════════════════════════════════
@app.command()
def decisions(
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    limit: int = typer.Option(5, "--limit", "-n", help="Number of decisions to show"),
    show: str | None = typer.Option(
        None, "--show", "-s",
        help="Show full content of a decision by filename or slug (partial match ok)",
    ),
) -> None:
    """List or show decision records from .codemind/decisions/.

    Examples:

      codemind decisions              (list 5 most recent)

      codemind decisions --limit 10   (list 10 most recent)

      codemind decisions --show kpi-threshold   (show a specific decision)
    """
    from rich.markdown import Markdown

    from codemind.mcp.decisions import get_decisions

    project = _get_project(path)
    decisions_dir = project.codemind_dir / "decisions"

    console.print()

    # ── Show a single decision ──
    if show:
        if not decisions_dir.exists():
            console.print("  [yellow]○[/yellow]  No decisions recorded yet.")
            console.print(
                "  [dim]Use [bold cyan]codemind decide[/bold cyan] to record one.[/dim]"
            )
            console.print()
            return

        # Find the file — exact match first, then partial slug match
        candidates = sorted(decisions_dir.glob("*.md"), reverse=True)
        match = next(
            (f for f in candidates if show in f.name),
            None,
        )
        if not match:
            console.print(f"  [red]✗[/red]  No decision matching [cyan]{show!r}[/cyan]")
            console.print(
                "  [dim]Run [bold cyan]codemind decisions[/bold cyan] to see available decisions.[/dim]"
            )
            console.print()
            raise typer.Exit(1)

        console.print(
            Panel(
                Markdown(match.read_text(encoding="utf-8")),
                title=f"[cyan]{match.name}[/cyan]",
                border_style="cyan",
            )
        )
        console.print()
        return

    # ── List recent decisions ──
    records = get_decisions(project.codemind_dir, limit=limit)

    if not records:
        console.print("  [yellow]○[/yellow]  No decisions recorded yet.")
        console.print()
        console.print("  Record your first decision:")
        console.print(
            '  [bold cyan]codemind decide "What you built" --reason "Why you built it"[/bold cyan]'
        )
        console.print()
        return

    console.print(
        f"  [bold]Recent decisions[/bold] "
        f"[dim]({len(records)} of {len(list(decisions_dir.glob('*.md')))} total)[/dim]"
    )
    console.print()

    from rich.table import Table

    table = Table(show_header=True, header_style="bold cyan", box=None, padding=(0, 2))
    table.add_column("File", style="cyan", no_wrap=True)
    table.add_column("Summary")

    for r in records:
        # Extract first heading from content as summary
        first_line = ""
        for line in r["content"].splitlines():
            if line.startswith("# "):
                first_line = line[2:].strip()
                break
        table.add_row(r["file"], first_line)

    console.print(table)
    console.print()
    console.print(
        "  [dim]Use [bold cyan]codemind decisions --show <slug>[/bold cyan] to read a full decision.[/dim]"
    )
    console.print()


# ══════════════════════════════════════
# QUERY COMMAND
# ══════════════════════════════════════
@app.command()
def query(
    description: str = typer.Argument(..., help="What you want to know or build"),
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    component: str | None = typer.Option(None, "--connections", "-c",
                                             help="Show connections for a specific component"),
    impact: str | None = typer.Option(None, "--impact", "-i",
                                          help="Show impact analysis for a specific component"),
    pattern: bool = typer.Option(False, "--pattern", help="Show the best existing module pattern"),
    as_json: bool = typer.Option(False, "--json", help="Print the result as JSON (for scripts and CI)"),
) -> None:
    """Query the knowledge graph for components relevant to your task.

    Examples:

      codemind query "send email when KPI drops below threshold"

      codemind query "" --connections KpiCalculationService

      codemind query "" --impact ThresholdEvaluator

      codemind query "" --pattern

      codemind query "" --impact ThresholdEvaluator --json
    """
    from rich.markdown import Markdown

    from codemind.graph.store import GraphStore
    from codemind.mcp.tools import (
        tool_find_for_task,
        tool_get_connections,
        tool_get_pattern,
        tool_impact_analysis,
    )

    project = _get_project(path)
    graph = GraphStore().load(project.codemind_dir)

    if graph is None:
        if as_json:
            _print_json({"ok": False, "error": "no_graph",
                         "message": "No graph.json found. Run codemind scan first."})
            raise typer.Exit(1)
        console.print(
            "[red]✗[/red] No graph.json found. Run [bold cyan]codemind scan[/bold cyan] first."
        )
        raise typer.Exit(1)

    if as_json:
        if component:
            result = tool_get_connections(graph, component)
        elif impact:
            result = tool_impact_analysis(graph, impact, max_items=None)
        elif pattern:
            result = tool_get_pattern(graph)
        else:
            result = tool_find_for_task(graph, description)
        _print_json(result.data)
        raise typer.Exit(0 if result.data.get("ok") else 1)

    _warn_if_stale(project)
    console.print()

    if component:
        console.print(f"  [cyan]Connections:[/cyan] [bold]{component}[/bold]")
        console.print()
        result = tool_get_connections(graph, component)
    elif impact:
        console.print(f"  [cyan]Impact analysis:[/cyan] [bold]{impact}[/bold]")
        console.print()
        result = tool_impact_analysis(graph, impact)
    elif pattern:
        console.print("  [cyan]Module pattern:[/cyan] best existing domain")
        console.print()
        result = tool_get_pattern(graph)
    else:
        console.print(f"  [cyan]Task analysis:[/cyan] [bold]{description}[/bold]")
        console.print(f"  [dim]{len(graph.nodes):,} components in graph[/dim]")
        console.print()
        result = tool_find_for_task(graph, description)

    console.print(Markdown(result))
    console.print()


def _print_json(data: dict) -> None:
    """Write *data* to stdout as JSON and nothing else, so scripts can parse it."""
    import json
    import sys

    sys.stdout.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _edit_ignore_file(project: CodemindProject, graph: CodeGraph, ignore: list[str],
                      unignore: list[str], reason: str) -> None:
    """Add or remove entries in .codemind/ignore.yml, say what happened, and stop."""
    from codemind.analysis.ignore import IgnoreFileError, add_ignored, remove_ignored
    from codemind.analysis.issues import find_issues
    from codemind.analysis.refactor import find_refactorings

    known = {f.key: f.title for f in [*find_issues(graph), *find_refactorings(graph)]}
    unknown = [k for k in ignore if k not in known]
    if unknown:
        for k in unknown:
            console.print(f"[red]✗[/red] No finding has the key [bold]{escape(k)}[/bold].")
        console.print("  Keys are printed under each finding by [cyan]codemind issues --all[/cyan] and "
                      "[cyan]codemind refactor --all[/cyan]. Put the key in quotes.")
        raise typer.Exit(1)
    try:
        if ignore:
            path = add_ignored(project.codemind_dir, ignore, reason)
            for k in ignore:
                console.print(f"  [green]✓[/green] Marked as known: {escape(known[k])}")
            console.print(f"  [dim]Recorded in {path.relative_to(project.root).as_posix()}"
                          + (f" with the reason: {escape(reason)}" if reason else
                             "; add --reason \"why\" to record the reason") + ".[/dim]")
        if unignore:
            removed = remove_ignored(project.codemind_dir, unignore)
            for k in unignore:
                if k in removed:
                    console.print(f"  [green]✓[/green] Shown again: {escape(known.get(k, k))}")
                else:
                    console.print(f"  [yellow]○[/yellow] {escape(k)} was not in the ignore file.")
    except IgnoreFileError as exc:
        console.print(f"[red]✗[/red] {escape(str(exc))}. Fix or delete the file, then try again; "
                      "nothing was changed.")
        raise typer.Exit(1) from exc
    raise typer.Exit(0)


def _ignore_notes(graph: CodeGraph, ignored: dict, error: str) -> list[str]:
    """Lines about the ignore file itself: unreadable, or holding keys no finding has any more."""
    from codemind.analysis.issues import find_issues
    from codemind.analysis.refactor import find_refactorings

    if error:
        return [f"[yellow]![/yellow] {escape(error)}. Nothing is hidden until the file is fixed."]
    if not ignored:
        return []
    live = {f.key for f in [*find_issues(graph), *find_refactorings(graph)]}
    gone = sorted(k for k in ignored if k not in live)
    if not gone:
        return []
    shown = ", ".join(escape(k) for k in gone[:3]) + (f" and {len(gone) - 3} more" if len(gone) > 3 else "")
    return [f"[dim]{len(gone)} entr{'y' if len(gone) == 1 else 'ies'} in .codemind/ignore.yml no longer "
            f"match a finding (fixed, renamed or moved): {shown}. Remove with --unignore.[/dim]"]


@app.command()
def issues(
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    as_json: bool = typer.Option(False, "--json", help="Print the issues as JSON"),
    show_all: bool = typer.Option(False, "--all", help="Include informational and ignored findings"),
    ignore: list[str] = typer.Option([], "--ignore", metavar="KEY",
                                     help="Mark a finding as known, by its key (repeatable)"),
    unignore: list[str] = typer.Option([], "--unignore", metavar="KEY",
                                       help="Show a finding again (repeatable)"),
    reason: str = typer.Option("", "--reason", help="With --ignore: why, recorded in the file"),
    fail_on: str | None = typer.Option(
        None, "--fail-on", metavar="SEVERITY",
        help="Exit with status 1 if a finding of this severity or worse is not ignored: "
             "error, warning or info"),
) -> None:
    """Find problems in the graph, each with its location and a suggested fix.

    Frontend calls no backend route serves, HTTP method mismatches, two handlers for one
    route, circular injection between beans, controllers no frontend code calls. Findings CodeMind cannot be sure of are marked "check".

    A finding you have decided about (an endpoint that is planned, say) can be marked as known:
    it is kept in .codemind/ignore.yml by its key and hidden from then on.

    Examples:

      codemind issues

      codemind issues --all

      codemind issues --json

      codemind issues --ignore "unmatched_call:web/orders/OrderService:/api/orders/export" --reason "planned"

      codemind issues --fail-on warning
    """
    from codemind.analysis.ignore import finding_dict, mark, read_ignored
    from codemind.analysis.issues import KINDS, SEVERITY_ORDER, blind_spots, find_issues
    from codemind.graph.store import GraphStore

    if fail_on is not None and fail_on not in SEVERITY_ORDER:
        raise typer.BadParameter("use error, warning or info", param_hint="--fail-on")
    project = _get_project(path)
    graph = GraphStore().load(project.codemind_dir)
    if graph is None:
        console.print("[red]✗[/red] No graph.json found. Run [bold cyan]codemind scan[/bold cyan] first.")
        raise typer.Exit(1)
    if ignore or unignore:
        _edit_ignore_file(project, graph, ignore, unignore, reason)
    found = find_issues(graph)
    ignored, ignore_error = read_ignored(project.codemind_dir)
    live, known = mark(found, ignored)
    failing = [] if fail_on is None else [
        i for i in live if SEVERITY_ORDER[i.severity] <= SEVERITY_ORDER[fail_on]]
    if as_json:
        data = {"ok": True, "issues": [finding_dict(i, ignored) for i in found],
                "blind_spots": blind_spots(graph), "ignored_count": len(known)}
        if ignore_error:
            data["ignore_file_error"] = ignore_error
        if fail_on is not None:
            data["fail_on"] = fail_on
            data["failed"] = bool(failing)
        _print_json(data)
        raise typer.Exit(1 if failing else 0)
    shown = [i for i in found if show_all or (i.severity != "info" and i.key not in ignored)]
    console.print()
    for line in _ignore_notes(graph, ignored, ignore_error):
        console.print(f"  {line}")
        console.print()
    informational = sum(1 for i in live if i.severity == "info")
    not_run = blind_spots(graph)["link_checks_not_run"]
    if not shown:
        rest = [f"{informational} informational"] + ([f"{len(known)} marked as known"] if known else [])
        if not_run:
            console.print(f"  [yellow]○[/yellow] Nothing found, but the main checks could not run ({', '.join(rest)}).")
        else:
            console.print(f"  [green]✓[/green] No problems found ({', '.join(rest)}; see --all).")
    if not_run:
        console.print(f"  [dim]Not checked: {escape(not_run)}[/dim]")
        console.print()
    style = {"error": "red", "warning": "yellow", "info": "cyan"}
    for i in shown:
        sure = "" if i.confidence == "high" else " [dim](check)[/dim]"
        entry = ignored.get(i.key)
        tag = "" if entry is None else (
            " [dim](ignored" + (f": {escape(entry.reason)}" if entry.reason else "")
            + (f", {escape(entry.date)}" if entry.date else "") + ")[/dim]")
        console.print(f"  [{style[i.severity]}]{i.severity}[/{style[i.severity]}]{sure}{tag} {escape(i.title)}")
        for loc in i.locations[:2]:
            where = f"{loc['file']}:{loc['line']}" if loc.get("line") else loc["file"]
            console.print(f"      [dim]{escape(where)}[/dim]")
        console.print(f"      fix: {escape(i.fix)}")
        console.print(f"      [dim]key: {escape(i.key)}[/dim]", soft_wrap=True)
        console.print()
    hidden_info = 0 if show_all else informational
    hidden_known = 0 if show_all else len(known)
    counts = ", ".join(f"{sum(1 for i in found if i.kind == k)} {v.lower()}" for k, v in KINDS.items()
                       if any(i.kind == k for i in found))
    console.print(f"  [dim]{len(found)} finding(s)" + (f": {counts}." if counts else ".") +
                  (f" {hidden_info} informational hidden; --all shows them." if hidden_info else "") +
                  (f" {hidden_known} marked as known hidden; --all shows them." if hidden_known else "") + "[/dim]")
    console.print("  [dim]`codemind view` shows them on the graph, with a fix request to copy. Decided "
                  "about one? `codemind issues --ignore \"<key>\" --reason \"why\"` hides it.[/dim]")
    if fail_on is not None:
        if failing:
            console.print(f"  [red]✗[/red] {len(failing)} finding(s) of severity {fail_on} or worse are not "
                          "marked as known (--fail-on).")
        else:
            console.print(f"  [green]✓[/green] No finding of severity {fail_on} or worse that is not marked "
                          "as known (--fail-on).")
    console.print()
    if failing:
        raise typer.Exit(1)


@app.command()
def refactor(
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    as_json: bool = typer.Option(False, "--json", help="Print the plan as JSON"),
    show_all: bool = typer.Option(False, "--all", help="Include ignored suggestions"),
    ignore: list[str] = typer.Option([], "--ignore", metavar="KEY",
                                     help="Mark a suggestion as known, by its key (repeatable)"),
    unignore: list[str] = typer.Option([], "--unignore", metavar="KEY",
                                       help="Show a suggestion again (repeatable)"),
    reason: str = typer.Option("", "--reason", help="With --ignore: why, recorded in the file"),
) -> None:
    """Suggest how to improve the way components are connected, as an ordered plan.

    Each suggestion says why, gives the steps, the evidence (file:line) and what depends on
    the change: cycles and the lightest link to cut, dependencies that are never used,
    controllers that use repositories, UI components making HTTP calls, and classes whose
    methods fall into groups that could be separate classes. These are suggestions, not errors.

    A suggestion you have decided against can be marked as known: it is kept in
    .codemind/ignore.yml by its key and hidden from then on.

    Examples:

      codemind refactor

      codemind refactor --json

      codemind refactor --ignore "split_class:com.shop.orders.OrderService" --reason "accepted"
    """
    from codemind.analysis.ignore import finding_dict, mark, read_ignored
    from codemind.analysis.refactor import KINDS, find_refactorings, not_checked, use_data_missing
    from codemind.graph.store import GraphStore

    project = _get_project(path)
    graph = GraphStore().load(project.codemind_dir)
    if graph is None:
        console.print("[red]✗[/red] No graph.json found. Run [bold cyan]codemind scan[/bold cyan] first.")
        raise typer.Exit(1)
    if ignore or unignore:
        _edit_ignore_file(project, graph, ignore, unignore, reason)
    found = find_refactorings(graph)
    ignored, ignore_error = read_ignored(project.codemind_dir)
    live, known = mark(found, ignored)
    stale = use_data_missing(graph)
    if as_json:
        data = {"ok": True, "refactorings": [finding_dict(r, ignored) for r in found],
                "rescan_needed": stale, "ignored_count": len(known), "not_checked": not_checked(graph)}
        if ignore_error:
            data["ignore_file_error"] = ignore_error
        _print_json(data)
        raise typer.Exit(0)
    plan = found if show_all else live
    console.print()
    for line in _ignore_notes(graph, ignored, ignore_error):
        console.print(f"  {line}")
        console.print()
    if stale:
        console.print("  [yellow]![/yellow] This graph was built by an older CodeMind and does not record how "
                      "dependencies are used, so most suggestions cannot be made. Run [bold cyan]codemind scan[/bold cyan].")
        console.print()
    if not plan and not stale:
        if known:
            console.print(f"  [green]✓[/green] Nothing else to suggest: {len(known)} suggestion(s) are marked "
                          "as known (see --all).")
        elif not_checked(graph):
            console.print("  [yellow]○[/yellow] Nothing to suggest from what could be read.")
        else:
            console.print("  [green]✓[/green] Nothing to suggest: no cycles, unused dependencies, layer shortcuts or "
                          "classes doing several jobs were found.")
    for k, r in enumerate(plan, 1):
        entry = ignored.get(r.key)
        tag = "" if entry is None else (
            " [dim](ignored" + (f": {escape(entry.reason)}" if entry.reason else "")
            + (f", {escape(entry.date)}" if entry.date else "") + ")[/dim]")
        console.print(f"  [bold]{k}. {escape(r.title)}[/bold] [dim]({KINDS[r.kind].lower()}, {r.effort})[/dim]{tag}")
        console.print(f"     [dim]{escape(r.why)}[/dim]")
        for s in r.steps:
            console.print(f"     • {escape(s)}")
        for e in r.evidence[:3]:
            where = f"{e['file']}:{e['line']}" if e.get("line") else e["file"]
            console.print(f"     [dim]{escape(where)}" + (f" ({escape(e['note'])})" if e.get("note") else "") + "[/dim]")
        if r.affected:
            console.print(f"     [dim]Check afterwards: {', '.join(r.affected[:8])}"
                          + (f" and {len(r.affected) - 8} more" if len(r.affected) > 8 else "") + "[/dim]")
        console.print(f"     [dim]key: {escape(r.key)}[/dim]", soft_wrap=True)
        console.print()
    if plan:
        console.print("  [dim]In order: cycles first, splits last. `codemind view` shows each on the graph "
                      "with a request to copy into Claude Code.[/dim]")
    if known and (plan or stale) and not show_all:
        console.print(f"  [dim]{len(known)} suggestion(s) marked as known are hidden; --all shows them.[/dim]")
    for note in not_checked(graph):
        console.print(f"  [dim]Not checked: {escape(note)}[/dim]")
    console.print()


@app.command("path")
def path_cmd(
    source: str = typer.Argument(..., help="The component to start from (name or full id)"),
    target: str = typer.Argument(..., help="The component to reach"),
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    as_json: bool = typer.Option(False, "--json", help="Print the path as JSON"),
) -> None:
    """Show how two components are connected: the shortest chain of links between them.

    Links are followed in either direction, and each hop shows its kind (injects, calls,
    cross-layer, extends, implements), which way it points and the evidence for it. Imports
    are used only when nothing else connects the two.

    Examples:

      codemind path OrderListComponent OrderRepository

      codemind path OrderController AuditService --json
    """
    from codemind.analysis.paths import find_path, same_name
    from codemind.graph.store import GraphStore

    project = _get_project(path)
    graph = GraphStore().load(project.codemind_dir)
    if graph is None:
        console.print("[red]✗[/red] No graph.json found. Run [bold cyan]codemind scan[/bold cyan] first.")
        raise typer.Exit(1)
    ends = [graph.resolve(source), graph.resolve(target)]
    missing = [name for name, node in zip((source, target), ends) if node is None]
    if missing:
        if as_json:
            _print_json({"ok": False, "error": "not_found", "missing": missing,
                         "message": f"Not in the graph: {', '.join(missing)}."})
        else:
            for name in missing:
                console.print(f"[red]✗[/red] `{escape(name)}` is not in the graph.")
        raise typer.Exit(1)
    result = find_path(graph, ends[0].id, ends[1].id)
    notes = []
    for node in ends:
        twins = same_name(graph, node)
        if twins:
            notes.append(f"{len(twins) + 1} components are named {node.name}; this is {node.id} "
                         f"({node.file}). Pass a full id to pick another: "
                         + ", ".join(t.id for t in twins[:3]) + ".")
    if not result["found"]:
        notes.append("No chain of links joins them in the graph, in either direction. CodeMind reads "
                     "code without running it: a connection made at run time (events, reflection, "
                     "configuration) is not in the graph.")
    elif result["used_imports"]:
        notes.append("They are joined only through imports; no injection, call or inheritance connects them.")
    if as_json:
        _print_json({"ok": True, **result, "length": len(result["hops"]), "notes": notes})
        raise typer.Exit(0)
    a, b = result["from"], result["to"]
    console.print()
    if not result["found"]:
        console.print(f"  [yellow]○[/yellow] No path between [bold]{escape(a['name'])}[/bold] and "
                      f"[bold]{escape(b['name'])}[/bold].")
    elif not result["hops"]:
        console.print(f"  [bold]{escape(a['name'])}[/bold] is the same component.")
    else:
        n = len(result["hops"])
        console.print(f"  [bold]{escape(a['name'])}[/bold] to [bold]{escape(b['name'])}[/bold]: "
                      f"{n} link{'' if n == 1 else 's'}")
        console.print()
        console.print(f"  [bold]{escape(a['name'])}[/bold]  [dim]{escape(a['file'])}[/dim]")
        for hop in result["hops"]:
            for link in hop["links"]:
                forward = link["source"] == hop["from"]["name"]
                arrow = "↓" if forward else "↑"
                console.print(f"    {arrow} [cyan]{link['kind'].replace('_', '-')}[/cyan]  "
                              f"{escape(link['source'])} → {escape(link['target'])}")
                ev = link["evidence"]
                if not ev.get("recorded"):
                    console.print("        [dim]the call and route were not recorded (older scan); "
                                  "run codemind scan[/dim]")
                for c in ev.get("calls", [])[:3]:
                    call_at = f"{c['call_file']}:{c['call_line']}" if c["call_line"] else c["call_file"]
                    route_at = f"{c['route_file']}:{c['route_line']}" if c["route_line"] else c["route_file"]
                    console.print(f"        [dim]{escape(c['call_method'])} {escape(c['call'])}  "
                                  f"{escape(call_at)}[/dim]", soft_wrap=True)
                    console.print(f"        [dim]matches {escape(c['route_method'])} {escape(c['route'])}  "
                                  f"{escape(route_at)}[/dim]", soft_wrap=True)
                if ev.get("method"):
                    console.print(f"        [dim]calls {escape(ev['method'])}()  {escape(ev['file'])}[/dim]",
                                  soft_wrap=True)
                elif ev.get("file") and "calls" not in ev:
                    console.print(f"        [dim]{escape(ev['file'])}[/dim]", soft_wrap=True)
            console.print(f"  [bold]{escape(hop['to']['name'])}[/bold]  [dim]{escape(hop['to']['file'])}[/dim]")
    for note in notes:
        console.print()
        console.print(f"  [dim]{escape(note)}[/dim]")
    console.print()


def _get_agent() -> None:
    """``codemind trace --get-agent``: download the pinned agent release, verify it, keep it."""
    from codemind.trace.agent import (
        AGENT_SIZE,
        AGENT_URL,
        AGENT_VERSION,
        AgentDownloadError,
        agent_path,
        download_agent,
    )

    dest = agent_path()
    if dest.is_file() and dest.stat().st_size == AGENT_SIZE:
        console.print(f"  [green]✓[/green] The agent {AGENT_VERSION} is already here: [cyan]{escape(str(dest))}[/cyan]",
                      soft_wrap=True)
        return
    console.print(f"  Downloading the OpenTelemetry Java agent {AGENT_VERSION} "
                  f"({AGENT_SIZE / 1e6:.1f} MB) from the OpenTelemetry project's releases:")
    console.print(f"      {AGENT_URL}", soft_wrap=True, highlight=False)
    console.print(f"  It will be checked against the SHA-256 pinned in CodeMind and kept in "
                  f"[cyan]{escape(str(dest.parent))}[/cyan].", soft_wrap=True)
    try:
        download_agent(dest)
    except AgentDownloadError as exc:
        console.print(f"[red]✗[/red] Not downloaded: {escape(str(exc))}. Nothing was kept.")
        raise typer.Exit(1) from exc
    console.print(f"  [green]✓[/green] Verified and saved: [cyan]{escape(str(dest))}[/cyan]", soft_wrap=True)
    console.print("      Run [bold cyan]codemind trace[/bold cyan] in your project; it uses this agent.")


@app.command()
def trace(
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    port: int = typer.Option(4318, "--port", help="Port to listen on (127.0.0.1 only)"),
    agent_jar: Path | None = typer.Option(
        None, "--agent-jar", help="Where your opentelemetry-javaagent.jar is, to print a ready command"),
    package: list[str] | None = typer.Option(
        None, "--package", help="Record only classes in this Java package (repeat for more)"),
    get_agent: bool = typer.Option(
        False, "--get-agent", help="Download the OpenTelemetry Java agent (pinned release, checksum "
                                   "verified) into ~/.codemind/agents, then exit"),
    shell: str | None = typer.Option(
        None, "--shell", help="Print start commands for: posix, powershell or cmd (default: this computer's)"),
    no_open: bool = typer.Option(False, "--no-open", help="Do not open the page in the browser"),
) -> None:
    """Show real requests of a running Java backend on the graph (for development).

    Listens on this computer only, receives traces from the OpenTelemetry Java agent, and
    serves the graph page with a Live list of recent requests: what ran, in what order, how
    long it took, which SQL ran and where it threw. Requests are kept in memory (the most
    recent 50) and are gone when you stop this command. No headers, request bodies or
    response bodies are kept; values in SQL are masked by the agent.

    You start your backend yourself, with the agent attached; this command prints how.
    CodeMind does not download the agent unless you run it with --get-agent.
    """
    import sys
    import webbrowser

    if get_agent:
        _get_agent()
        return
    if shell is None:
        shell = "powershell" if sys.platform == "win32" else "posix"
    if shell not in ("posix", "powershell", "cmd"):
        console.print("[red]✗[/red] --shell is one of: posix, powershell, cmd.")
        raise typer.Exit(2)

    from codemind.core.constants import TRACE_SETTINGS_FILE
    from codemind.graph.store import GraphStore
    from codemind.trace.agent import stored_agent
    from codemind.trace.commands import start_commands
    from codemind.trace.server import HOST, make_server
    from codemind.trace.settings import agent_properties
    from codemind.trace.store import TraceStore
    from codemind.viewer.render import build_view_data, render_html

    project = _get_project(path)
    graph = GraphStore().load(project.codemind_dir)
    if graph is None:
        console.print("[red]✗[/red] No graph.json found. Run [bold cyan]codemind scan[/bold cyan] first.")
        raise typer.Exit(1)
    has_java = any(n.language == "java" for n in graph.nodes.values())

    store = TraceStore(graph)
    try:
        server = make_server(store, "", port)
    except OSError as exc:
        console.print(f"[red]✗[/red] Cannot listen on {HOST}:{port} ({escape(str(exc))}). Try another [bold]--port[/bold].")
        raise typer.Exit(1) from exc
    port = server.server_address[1]

    text, stats = agent_properties(graph, port, packages=package)
    settings_file = project.codemind_dir / TRACE_SETTINGS_FILE
    tmp = settings_file.with_name(f".{settings_file.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(settings_file)
    project.ensure_ignored(TRACE_SETTINGS_FILE, "Written per computer by codemind trace (it holds a port)")
    server.set_page(render_html({
        **build_view_data(graph, root=project.root, codemind_dir=project.codemind_dir),
        "live": True, "ids": list(graph.nodes), "trace": stats}))

    jar_path = agent_jar.resolve() if agent_jar else stored_agent()
    jar = str(jar_path) if jar_path else "/path/to/opentelemetry-javaagent.jar"
    url = f"http://{HOST}:{port}/"
    console.print("  Records what a Java backend you start with the OpenTelemetry Java agent ran: for development, "
                  "not production.")
    if not has_java:
        console.print("  [yellow]○[/yellow] The graph has no Java code. codemind trace works with Java backends "
                      "(the OpenTelemetry Java agent) only: requests can be listed, but not matched to "
                      "components. Python, Node.js and other backends are not supported.")
    console.print(f"  [green]✓[/green] Agent settings written: [cyan]{escape(str(settings_file))}[/cyan] "
                  "(ignored by git)", soft_wrap=True)
    if stats["classes"]:
        console.print(f"      {stats['methods']} methods of {stats['classes']} controllers, services and "
                      "repositories will be recorded, with HTTP requests and SQL.")
    elif has_java:
        console.print("      [yellow]○[/yellow] No Java controllers, services or repositories were chosen: "
                      "only HTTP requests, controller calls and SQL will be recorded.")
    if stats["left_out"]:
        left = ", ".join(f"{n} {r}" for r, n in stats["left_out"].items())
        console.print(f"      [yellow]○[/yellow] Left out to keep the list at {stats['max_classes']} classes: {left}. "
                      "Choose packages with [bold]--package[/bold] to record those.")
    if stats["outside_packages"]:
        console.print(f"      {stats['outside_packages']} classes outside {', '.join(stats['packages'])} are not recorded.")
    console.print()
    console.print("  Start your backend with the agent:")
    for label, command in start_commands(jar, str(settings_file), shell, project.root):
        console.print(f"    [dim]{escape(label)}:[/dim]")
        console.print(f"      {escape(command)}", soft_wrap=True, highlight=False)
    if agent_jar and not jar_path.is_file():
        console.print(f"      [yellow]○[/yellow] {escape(str(jar_path))} does not exist.", soft_wrap=True)
    if not jar_path:
        console.print("      [dim]The agent is one file, opentelemetry-javaagent.jar, from the OpenTelemetry "
                      "project's releases. CodeMind does not download it on its own; "
                      "[bold]codemind trace --get-agent[/bold] downloads it on request.[/dim]")
    console.print()
    console.print(f"  [green]✓[/green] Listening on [cyan]{url}[/cyan] (this computer only). Open it and choose Live.")
    console.print("      [dim]Ctrl+C to stop. Recorded requests are kept in memory only.[/dim]")
    if not no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        console.print()
        console.print("  Stopped.")
    finally:
        server.server_close()


@app.command()
def view(
    component: str | None = typer.Argument(None, help="Start on this component instead of the overview"),
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    output: Path | None = typer.Option(None, "--output", "-o", help="Where to write the page"),
    no_open: bool = typer.Option(False, "--no-open", help="Write the page without opening it"),
    no_editor_links: bool = typer.Option(
        False, "--no-editor-links",
        help="Leave this computer's folder path out of the page (for a page you will share)"),
) -> None:
    """Open an interactive picture of the graph in your browser.

    Writes one self-contained HTML file (default .codemind/graph.html). It needs no internet
    connection and sends nothing anywhere. File locations on the page open in your editor
    (VS Code, Cursor or IntelliJ IDEA); for that the page holds the project's folder path.

    Examples:

      codemind view

      codemind view OfferController

      codemind view --output docs/architecture.html --no-open --no-editor-links
    """
    import webbrowser

    from codemind.graph.store import GraphStore
    from codemind.viewer import write_view

    project = _get_project(path)
    graph = GraphStore().load(project.codemind_dir)
    if graph is None:
        console.print(
            "[red]✗[/red] No graph.json found. Run [bold cyan]codemind scan[/bold cyan] first."
        )
        raise typer.Exit(1)
    if component and graph.resolve(component) is None:
        console.print(f"  [yellow]○[/yellow]  `{component}` is not in the graph; opening the overview.")
        component = None
    elif component:
        component = graph.resolve(component).name

    out = write_view(graph, (output or project.codemind_dir / "graph.html").resolve(), component,
                     root=None if no_editor_links else project.root, codemind_dir=project.codemind_dir)
    console.print(f"  [green]✓[/green] Graph page written: [cyan]{out}[/cyan]")
    from codemind.analysis.ignore import read_ignored

    _entries, ignore_error = read_ignored(project.codemind_dir)
    if ignore_error:
        console.print(f"  [yellow]![/yellow] {escape(ignore_error)}. Nothing is hidden on the page until "
                      "the file is fixed.")
    if not no_open:
        webbrowser.open(out.as_uri())


# ══════════════════════════════════════
# SERVE COMMAND
# ══════════════════════════════════════
@app.command()
def serve(
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
) -> None:
    """Start the MCP server for AI tool integration (Claude Code, Cursor, etc.).

    Always includes the file watcher — graph.json is kept current on every
    save so the AI always gets structural facts, never stale data.

    To connect from Claude Code, add to ~/.claude/mcp.json:

      {
        "mcpServers": {
          "codemind": {
            "command": "codemind",
            "args": ["serve", "--path", "/path/to/your/project"]
          }
        }
      }
    """
    import asyncio

    from codemind.mcp.server import run_server

    project = _project_for_serve(path)

    # All output goes to stderr — stdout is reserved exclusively for MCP protocol
    _err.print()
    _err.print(
        Panel(
            f"[bold cyan]CodeMind MCP Server[/bold cyan]\n\n"
            f"Project: [bold]{project.config.project_name or project.root.name}[/bold]\n"
            f"Graph:   [green]{project.graph_path}[/green]\n\n"
            f"[dim]Transport: stdio (MCP protocol) · File watcher: always active[/dim]",
            border_style="cyan",
        )
    )
    _err.print()
    _err.print("  [green]●[/green] File watcher active — graph updates on every save")
    _err.print("  [dim]Waiting for MCP connections…[/dim]")
    _err.print()

    # No .codemind/ means a project with nothing to index: serve an empty graph and
    # write nothing (no watcher, since it would create .codemind/ on the first save).
    asyncio.run(
        run_server(
            project.codemind_dir,
            watch=project.is_initialized,
            index_if_missing=project.is_initialized,
        )
    )


def _project_for_serve(path: Path | None) -> CodemindProject:
    """Resolve the project for ``serve``, setting it up silently if needed.

    An AI tool starts ``serve`` on whatever folder the user opened, so it must work
    without a prior ``init`` and ``scan``. A project that has source files but no
    ``.codemind/`` gets one here: defaults only, no prompts, nothing written outside
    ``.codemind/``, no AI-tool registration. The first scan then runs in the
    background (see ``run_server``). A folder with no source files is left untouched.
    """
    if path:
        project = CodemindProject(path.resolve())
    else:
        project = CodemindProject.find_project() or CodemindProject(Path.cwd())

    if project.is_initialized:
        return project

    from codemind.graph.builder import GraphBuilder

    if not project.root.is_dir() or not GraphBuilder().has_source_files(project.root):
        return project

    config = CodemindConfig(project_name=project.root.name)
    config.tech_stack = _detect_tech_stack(project.root)
    project.initialize(config)
    _err.print(f"  [green]✓[/green] Set up CodeMind in {project.codemind_dir} — indexing…")
    return project


# ══════════════════════════════════════
# SHOW COMMAND
# ══════════════════════════════════════
@app.command()
def show(
    what: str = typer.Argument(..., help="'architecture' or a module name"),
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
) -> None:
    """Show a generated knowledge file.

    Examples:

      codemind show architecture

      codemind show auth

      codemind show business-kpibuilder
    """
    from rich.markdown import Markdown

    project = _get_project(path)

    console.print()

    if what.lower() == "architecture":
        arch_path = project.codemind_dir / "ARCHITECTURE.md"
        if not arch_path.exists():
            console.print(
                "  [yellow]○[/yellow]  ARCHITECTURE.md not found. "
                "Run [bold cyan]codemind scan[/bold cyan] to generate it."
            )
            console.print()
            raise typer.Exit(1)
        console.print(Markdown(arch_path.read_text(encoding="utf-8")))
        console.print()
        return

    # Module lookup — exact match first, then partial
    modules_dir = project.codemind_dir / "modules"
    if not modules_dir.exists():
        console.print(
            "  [yellow]○[/yellow]  No modules directory found. "
            "Run [bold cyan]codemind scan[/bold cyan] to generate it."
        )
        console.print()
        raise typer.Exit(1)

    exact = modules_dir / f"{what}.md"
    if exact.exists():
        match = exact
    else:
        candidates = sorted(modules_dir.glob("*.md"))
        match = next((f for f in candidates if what in f.stem), None)

    if match is None:
        console.print(
            f"  [red]✗[/red]  No module matching [cyan]{what!r}[/cyan] found."
        )
        available = [f.stem for f in sorted(modules_dir.glob("*.md"))]
        if available:
            console.print(f"  [dim]Available modules: {', '.join(available)}[/dim]")
        else:
            console.print(
                "  [dim]Run [bold cyan]codemind scan[/bold cyan] to generate module files.[/dim]"
            )
        console.print()
        raise typer.Exit(1)

    console.print(Markdown(match.read_text(encoding="utf-8")))
    console.print()


# ══════════════════════════════════════
# SCAFFOLD COMMAND
# ══════════════════════════════════════
@app.command()
def scaffold(
    what: str = typer.Argument(..., help="module | service | api | component"),
    name: str = typer.Argument(..., help="Name (e.g. KpiAlert, Attendance)"),
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    dry_run: bool = typer.Option(False, "--dry-run", "-d", help="Preview without writing"),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite existing files"),
) -> None:
    """Generate code scaffolding from graph patterns.

    Examples:

      codemind scaffold service KpiAlert

      codemind scaffold module Attendance

      codemind scaffold api ReportExport --dry-run

      codemind scaffold component UserProfile
    """
    from rich.table import Table

    from codemind.graph.query import get_domain_pattern
    from codemind.graph.store import GraphStore
    from codemind.scaffold.generator import ScaffoldGenerator
    from codemind.scaffold.pattern_extractor import PatternExtractor

    _VALID_TYPES = {"service", "module", "api", "component"}
    if what not in _VALID_TYPES:
        console.print(
            f"[red]✗[/red] Unknown scaffold type [bold]{what!r}[/bold]. "
            f"Expected one of: {', '.join(sorted(_VALID_TYPES))}."
        )
        raise typer.Exit(1)

    project = _get_project(path)

    # Load graph (optional — falls back to defaults if missing)
    graph = GraphStore().load(project.codemind_dir)
    pattern = get_domain_pattern(graph) if graph else None

    ctx = PatternExtractor().extract(name, pattern, graph)

    console.print()
    if dry_run:
        console.print(
            f"  [cyan]Scaffold (dry-run):[/cyan] [bold]{what} {ctx.base_name}[/bold]"
        )
    else:
        console.print(f"  [cyan]Scaffold:[/cyan] [bold]{what} {ctx.base_name}[/bold]")

    if pattern:
        console.print(f"  [dim]Pattern: {pattern.domain} domain[/dim]")
    console.print(f"  [dim]Package: {ctx.domain_package}[/dim]")
    console.print()

    files = ScaffoldGenerator().generate(
        scaffold_type=what,
        ctx=ctx,
        project_root=project.root,
        codemind_dir=project.codemind_dir,
        dry_run=dry_run,
        force=force,
    )

    # Display results table
    table = Table(show_header=True, header_style="bold cyan", box=None, padding=(0, 2))
    table.add_column("File")
    table.add_column("Status")

    task_file = None
    for gf in files:
        if gf.label.endswith(".tasks.md"):
            task_file = gf
            continue
        if dry_run:
            status = "[dim]dry-run[/dim]"
        elif gf.existed:
            status = "[yellow]skipped[/yellow] (exists)"
        else:
            status = "[green]created[/green]"
        table.add_row(str(gf.path.relative_to(project.root)), status)

    console.print(table)

    if task_file:
        console.print()
        if dry_run:
            console.print(f"  [dim]Task file (dry-run): {task_file.path}[/dim]")
        elif task_file.existed:
            console.print(f"  [yellow]○[/yellow]  Task file already exists: {task_file.path}")
        else:
            console.print(f"  [green]✓[/green]  Task file: {task_file.path}")

    if not dry_run:
        console.print()
        console.print("  [dim]Run [bold cyan]codemind scan[/bold cyan] to update the knowledge graph.[/dim]")
    console.print()


# ══════════════════════════════════════
# CHECK COMMAND
# ══════════════════════════════════════
@app.command()
def check(
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    quick: bool = typer.Option(False, "--quick", help="Fast checks only (naming + layer violations)"),
    pre_commit: bool = typer.Option(False, "--pre-commit", help="Git hook mode: exit 1 on errors"),
) -> None:
    """Run health checks on the knowledge graph.

    Checks for:

      naming          — component names match their semantic type

      layer_violation — controller injects repository directly (error)

      missing_test    — services/controllers without a test class

      orphan          — structural nodes with no connections

      domain_incomplete — domains missing key layers

    Use --quick for fast pre-save checks (naming + layer only).
    Use --pre-commit as a git hook to block bad commits.
    """

    from codemind.graph.store import GraphStore
    from codemind.health.checker import HealthChecker

    project = _get_project(path)
    graph = GraphStore().load(project.codemind_dir)

    if graph is None:
        if not pre_commit:
            console.print(
                "[red]✗[/red] No graph.json found. "
                "Run [bold cyan]codemind scan[/bold cyan] first."
            )
        raise typer.Exit(1)

    if not pre_commit:
        console.print()
        console.print(
            f"  [cyan]Health check:[/cyan] "
            f"[bold]{project.config.project_name or project.root.name}[/bold]"
        )
        console.print(
            f"  [dim]{len(graph.nodes):,} components · "
            f"{'fast mode' if quick else 'full analysis'}[/dim]"
        )
        console.print()

    report = HealthChecker().run(graph, quick=quick)

    # ── Pre-commit mode: compact output, exit 1 on errors ──
    if pre_commit:
        for v in report.errors:
            loc = f"  [{v.file}]" if v.file else ""
            console.print(f"[red]✗ {v.rule}:[/red] {v.message}{loc}")
        if report.errors:
            console.print(
                f"\n[red]{len(report.errors)} error(s) found. Commit blocked.[/red]"
            )
            raise typer.Exit(1)
        raise typer.Exit(0)

    # ── Full output ──
    if not report.violations:
        console.print("  [green]✓[/green]  All checks passed — no violations found.")
        console.print()
        return

    if report.errors:
        console.print(f"  [bold red]Errors[/bold red]  ({len(report.errors)})")
        for v in report.errors:
            console.print(f"    [red]✗[/red]  [bold]{v.component}[/bold]")
            console.print(f"       {v.message}")
            if v.file:
                console.print(f"       [dim]{v.file}[/dim]")
        console.print()

    if report.warnings:
        console.print(f"  [bold yellow]Warnings[/bold yellow]  ({len(report.warnings)})")
        for v in report.warnings:
            console.print(f"    [yellow]⚠[/yellow]  [bold]{v.component}[/bold]")
            console.print(f"       {v.message}")
            if v.file:
                console.print(f"       [dim]{v.file}[/dim]")
        console.print()

    # Summary line
    if report.passed:
        console.print(
            f"  [green]✓[/green]  {len(report.warnings)} warning(s) — no blocking errors"
        )
    else:
        console.print(
            f"  [red]✗[/red]  {len(report.errors)} error(s), "
            f"{len(report.warnings)} warning(s)"
        )
        console.print()
        console.print(
            "  [dim]Fix errors before committing. "
            "Install as a git hook: [bold cyan]codemind check --pre-commit[/bold cyan][/dim]"
        )
    console.print()


def _warn_if_stale(project: CodemindProject) -> None:
    """Print a warning when graph.json is older than the newest source file."""
    from codemind.graph.store import is_graph_stale
    if is_graph_stale(project.root, project.codemind_dir):
        console.print(
            "  [yellow]⚠[/yellow]  [bold]graph.json is out of date[/bold] — "
            "source files changed since last scan."
        )
        console.print(
            "  [dim]Run [bold cyan]codemind scan[/bold cyan] to rebuild, "
            "or [bold cyan]codemind watch[/bold cyan] to keep it live automatically.[/dim]"
        )
        console.print(
            "  [dim]Showing results from last scan.[/dim]"
        )
        console.print()


def _require_api_key(project: CodemindProject) -> str:
    """Return the user's API key (per the project's ``ai`` config) or exit with help."""
    from codemind.ai import settings as ai_settings

    ai_settings.configure(project.config.ai.model, project.config.ai.api_key_env)
    key = ai_settings.api_key()
    if not key:
        env_name = ai_settings.api_key_env()
        console.print(
            f"\n  [red]✗[/red]  [bold]{env_name}[/bold] not set.\n\n"
            "  AI features use your own Anthropic API key (you pay Anthropic directly):\n"
            f"    [bold cyan]export {env_name}=sk-ant-...[/bold cyan]\n"
        )
        raise typer.Exit(1)
    return key


@app.command()
def review(
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    force: bool = typer.Option(False, "--force", "-f", help="Regenerate even if cached"),
) -> None:
    """AI Architectural Review — analyse risks and patterns from the graph.

    Sends a compact graph summary to Claude and returns structured feedback:
    strengths, risks, recommendations, and key metrics.
    Output is written to ``.codemind/REVIEW.md`` and cached.

    Requires ``ANTHROPIC_API_KEY`` (BYOK — you pay Anthropic directly).

    Example::

      codemind review
      codemind review --force   # regenerate even if cached
    """
    from codemind.ai.pro_features import generate_review
    from codemind.graph.store import GraphStore

    project = _get_project(path)
    api_key = _require_api_key(project)
    graph = GraphStore().load(project.codemind_dir)

    if graph is None:
        console.print(
            "[red]✗[/red] No graph found. Run [bold cyan]codemind scan[/bold cyan] first."
        )
        raise typer.Exit(1)

    _warn_if_stale(project)
    console.print()
    console.print(
        f"  [cyan]AI Architectural Review:[/cyan] [bold]{project.config.project_name or project.root.name}[/bold]"
    )
    console.print(f"  [dim]{len(graph.nodes):,} components · analysing with Claude...[/dim]")
    console.print()

    try:
        content, was_cached = generate_review(graph, project.codemind_dir, api_key, force=force)
    except Exception as exc:
        console.print(f"  [red]✗[/red]  AI review failed: {exc}")
        raise typer.Exit(1)

    console.print(content)
    console.print()
    out = project.codemind_dir / "REVIEW.md"
    if was_cached:
        console.print(f"  [dim](cached) Written to [cyan]{out}[/cyan][/dim]")
    else:
        console.print(f"  [green]✓[/green]  Written to [cyan]{out}[/cyan]")
    console.print()


@app.command()
def brief(
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    force: bool = typer.Option(False, "--force", "-f", help="Regenerate even if cached"),
) -> None:
    """AI Onboarding Brief — new-developer guide generated from the graph.

    Generates: what the system does, the 5 most important components,
    the 3 domains to understand first, key patterns, and a glossary.
    Output is written to ``.codemind/BRIEF.md`` and cached.

    Requires ``ANTHROPIC_API_KEY`` (BYOK — you pay Anthropic directly).

    Example::

      codemind brief
      codemind brief --force
    """
    from codemind.ai.pro_features import generate_brief
    from codemind.graph.store import GraphStore

    project = _get_project(path)
    api_key = _require_api_key(project)
    graph = GraphStore().load(project.codemind_dir)

    if graph is None:
        console.print(
            "[red]✗[/red] No graph found. Run [bold cyan]codemind scan[/bold cyan] first."
        )
        raise typer.Exit(1)

    _warn_if_stale(project)
    console.print()
    console.print(
        f"  [cyan]AI Onboarding Brief:[/cyan] [bold]{project.config.project_name or project.root.name}[/bold]"
    )
    console.print(f"  [dim]{len(graph.nodes):,} components · generating with Claude...[/dim]")
    console.print()

    try:
        content, was_cached = generate_brief(graph, project.codemind_dir, api_key, force=force)
    except Exception as exc:
        console.print(f"  [red]✗[/red]  AI brief failed: {exc}")
        raise typer.Exit(1)

    console.print(content)
    console.print()
    out = project.codemind_dir / "BRIEF.md"
    if was_cached:
        console.print(f"  [dim](cached) Written to [cyan]{out}[/cyan][/dim]")
    else:
        console.print(f"  [green]✓[/green]  Written to [cyan]{out}[/cyan]")
    console.print()


@app.command()
def impact(
    component: str = typer.Argument(..., help="Component name (simple or fully-qualified)"),
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    ai: bool = typer.Option(False, "--ai", help="Add AI risk assessment (requires API key)"),
    as_json: bool = typer.Option(False, "--json", help="Print the structural result as JSON"),
) -> None:
    """Impact analysis — what breaks if a component changes.

    Without ``--ai``: runs the structural BFS (same as ``codemind query --impact``).
    With ``--ai``: adds Claude's risk assessment on top of the structural result.

    Requires ``ANTHROPIC_API_KEY`` for ``--ai`` (BYOK — you pay Anthropic directly).

    Examples::

      codemind impact ThresholdEvaluator
      codemind impact ThresholdEvaluator --ai
      codemind impact ThresholdEvaluator --json
    """
    from codemind.graph import query as gq
    from codemind.graph.store import GraphStore

    project = _get_project(path)
    graph = GraphStore().load(project.codemind_dir)

    if as_json:
        from codemind.mcp.tools import tool_impact_analysis

        if graph is None:
            _print_json({"ok": False, "error": "no_graph",
                         "message": "No graph found. Run codemind scan first."})
            raise typer.Exit(1)
        data = tool_impact_analysis(graph, component, max_items=None).data
        _print_json(data)
        raise typer.Exit(0 if data.get("ok") else 1)

    if graph is None:
        console.print(
            "[red]✗[/red] No graph found. Run [bold cyan]codemind scan[/bold cyan] first."
        )
        raise typer.Exit(1)

    _warn_if_stale(project)
    console.print()

    # Structural impact (always)
    result = gq.impact_of(graph, component)
    if result is None:
        console.print(
            f"  [red]✗[/red]  Component `{component}` not found in the graph.\n"
            "  Use [bold cyan]codemind query[/bold cyan] to search for it."
        )
        raise typer.Exit(1)

    console.print(gq.format_impact(result))

    if not ai:
        return

    # AI-enhanced risk assessment
    api_key = _require_api_key(project)
    console.print()
    console.print("  [cyan]AI risk assessment...[/cyan]")
    console.print()

    from codemind.ai.pro_features import predict_impact
    try:
        prediction = predict_impact(graph, component, api_key)
        console.print(prediction)
    except Exception as exc:
        console.print(f"  [yellow]⚠[/yellow]  AI assessment failed: {exc}")
    console.print()


# ══════════════════════════════════════
# CONNECT COMMAND
# ══════════════════════════════════════
@app.command()
def connect(
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    global_mode: bool = typer.Option(False, "--global", "-g", help="Register globally (~/.claude/settings.json etc.)"),
    tool: str | None = typer.Option(None, "--tool", "-t", help="Specific tool: claude, cursor, claude_desktop (default: all detected)"),
) -> None:
    """Register CodeMind as an MCP server with your AI coding tools.

    Auto-detects Claude Code, Cursor, and Claude Desktop and writes the
    correct config file for each so the AI tool launches ``codemind serve``
    automatically when you open the project.

    Run once per project. Restart your AI tool to activate.

    Examples::

      codemind connect                      # auto-detect all tools, project-level
      codemind connect --global             # register in global config (~/.claude/)
      codemind connect --tool claude        # Claude Code only
      codemind connect --tool cursor        # Cursor only
    """
    from codemind.mcp.connect import (
        connect_all,
        detected_tools,
    )

    project_root = (path or Path.cwd()).resolve()
    tools = [tool] if tool else None

    console.print()

    results = connect_all(project_root, global_mode=global_mode, tools=tools)

    if not results:
        found = detected_tools()
        if not found:
            console.print(
                "  [yellow]○[/yellow]  No supported AI tools detected on this machine.\n"
                "  Install [bold]Claude Code[/bold], [bold]Cursor[/bold], or "
                "[bold]Claude Desktop[/bold] then run [bold cyan]codemind connect[/bold cyan] again."
            )
        else:
            console.print(
                f"  [yellow]○[/yellow]  Tool [bold]{tool}[/bold] not recognised. "
                f"Available: claude, cursor, claude_desktop"
            )
        console.print()
        raise typer.Exit(1)

    any_fail = False
    for r in results:
        if not r.success:
            console.print(f"  [red]✗[/red]  {r.label}: {r.error}")
            any_fail = True
        elif r.already_configured:
            console.print(
                f"  [green]✓[/green]  {r.label}: already configured "
                f"([dim]{r.config_path}[/dim])"
            )
        else:
            action = "created" if r.created else "updated"
            console.print(
                f"  [green]✓[/green]  {r.label}: {action} "
                f"[dim]{r.config_path}[/dim]"
            )
            console.print(
                f"  [dim]     → {r.restart_hint}[/dim]"
            )

    console.print()
    if any_fail:
        raise typer.Exit(1)


@app.command("install-hook")
def install_hook(
    path: Path | None = typer.Option(None, "--path", "-p", help="Project directory"),
    uninstall: bool = typer.Option(False, "--uninstall", help="Remove the pre-commit hook"),
) -> None:
    """Install (or remove) codemind as a git pre-commit hook.

    The hook runs ``codemind check --pre-commit`` before every commit.
    If health errors are found the commit is blocked.

    Examples::

      codemind install-hook           # install in current project
      codemind install-hook --uninstall  # remove the hook
    """
    import stat

    root = path or Path.cwd()
    git_dir = root / ".git"
    if not git_dir.is_dir():
        console.print(
            "[red]✗[/red]  No `.git/` directory found. "
            "Run this command from inside a git repository."
        )
        raise typer.Exit(1)

    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(exist_ok=True)
    hook_file = hooks_dir / "pre-commit"

    _HOOK_MARKER = "# codemind-managed"
    _HOOK_BODY = f"""#!/bin/sh
{_HOOK_MARKER}
codemind check --pre-commit
"""

    console.print()

    if uninstall:
        if hook_file.exists():
            content = hook_file.read_text(encoding="utf-8")
            if _HOOK_MARKER in content:
                hook_file.unlink()
                console.print("  [green]✓[/green]  Pre-commit hook removed.")
            else:
                console.print(
                    "  [yellow]⚠[/yellow]  Pre-commit hook exists but was not installed by CodeMind. "
                    "Remove it manually: [dim].git/hooks/pre-commit[/dim]"
                )
        else:
            console.print("  [yellow]○[/yellow]  No pre-commit hook found.")
        console.print()
        return

    if hook_file.exists():
        content = hook_file.read_text(encoding="utf-8")
        if _HOOK_MARKER in content:
            console.print(
                "  [green]✓[/green]  Pre-commit hook already installed — no changes made."
            )
            console.print()
            return
        else:
            console.print(
                "[red]✗[/red]  A pre-commit hook already exists at `.git/hooks/pre-commit` "
                "and was not created by CodeMind.\n"
                "  Add this line manually to the hook:\n\n"
                "    [bold cyan]codemind check --pre-commit[/bold cyan]\n"
            )
            console.print()
            return

    hook_file.write_text(_HOOK_BODY, encoding="utf-8")
    # Make executable
    current = hook_file.stat().st_mode
    hook_file.chmod(current | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    console.print("  [green]✓[/green]  Pre-commit hook installed at `.git/hooks/pre-commit`.")
    console.print(
        "  [dim]Every commit will now run [bold cyan]codemind check --pre-commit[/bold cyan].[/dim]"
    )
    console.print(
        "  [dim]Errors block the commit. Warnings are advisory only.[/dim]"
    )
    console.print()


# ══════════════════════════════════════
# HELPER FUNCTIONS
# ══════════════════════════════════════

_SKIP_DIRS = frozenset({
    "node_modules", "target", "dist", ".git", "__pycache__", ".venv", ".codemind",
})


def _find_first(root: Path, filename: str, max_depth: int = 2) -> Path | None:
    """Return the first file matching filename up to max_depth directory levels below root."""
    candidate = root / filename
    if candidate.exists():
        return candidate
    if max_depth <= 0:
        return None
    try:
        for child in sorted(root.iterdir()):
            if child.is_dir() and child.name not in _SKIP_DIRS and not child.name.startswith("."):
                result = _find_first(child, filename, max_depth - 1)
                if result:
                    return result
    except PermissionError:
        pass
    return None


def _find_all(root: Path, filename: str, max_depth: int = 5) -> list[Path]:
    """Return all files matching filename up to max_depth directory levels below root."""
    results: list[Path] = []
    candidate = root / filename
    if candidate.exists():
        results.append(candidate)
    if max_depth <= 0:
        return results
    try:
        for child in sorted(root.iterdir()):
            if child.is_dir() and child.name not in _SKIP_DIRS and not child.name.startswith("."):
                results.extend(_find_all(child, filename, max_depth - 1))
    except PermissionError:
        pass
    return results


def _get_project(path: Path | None = None) -> CodemindProject:
    """Find and validate a CodeMind project."""
    if path:
        project = CodemindProject(path)
    else:
        project = CodemindProject.find_project() or CodemindProject(Path.cwd())

    if not project.is_initialized:
        console.print(
            "[red]✗[/red] No CodeMind project found. Run [bold cyan]codemind init[/bold cyan] first."
        )
        raise typer.Exit(1)

    return project


def _detect_tech_stack(project_root: Path) -> TechStackConfig:
    """Auto-detect tech stack from project files, searching up to 2 levels deep."""
    import json
    import re

    config = TechStackConfig()

    # Java / Spring Boot — search up to 2 levels deep
    pom = _find_first(project_root, "pom.xml", max_depth=2)
    if pom:
        config.backend_language = "java"
        config.backend_build_tool = "maven"
        content = pom.read_text(encoding="utf-8")
        if "spring-boot" in content:
            config.backend_framework = "spring-boot"
            m = re.search(r"<spring-boot[^>]*version>([^<]+)", content)
            if m:
                config.backend_version = m.group(1)

    if not config.backend_language:
        gradle = _find_first(project_root, "build.gradle", max_depth=2)
        if gradle:
            config.backend_language = "java"
            config.backend_build_tool = "gradle"

    # TypeScript / Angular / React — search up to 2 levels deep
    # Prefer angular.json location so package.json is found in the same dir
    angular_json = _find_first(project_root, "angular.json", max_depth=2)
    if angular_json:
        pkg_candidate = angular_json.parent / "package.json"
        package_json = pkg_candidate if pkg_candidate.exists() else _find_first(project_root, "package.json", max_depth=2)
    else:
        package_json = _find_first(project_root, "package.json", max_depth=2)

    if package_json and package_json.exists():
        try:
            pkg = json.loads(package_json.read_text(encoding="utf-8"))
            deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}

            if "@angular/core" in deps or angular_json:
                config.frontend_language = "typescript"
                config.frontend_framework = "angular"
                config.frontend_version = deps.get("@angular/core", "").lstrip("^~")
            elif "react" in deps:
                config.frontend_language = "typescript" if "typescript" in deps else "javascript"
                config.frontend_framework = "react"
                config.frontend_version = deps.get("react", "").lstrip("^~")
            elif "vue" in deps:
                config.frontend_language = "typescript" if "typescript" in deps else "javascript"
                config.frontend_framework = "vue"
                config.frontend_version = deps.get("vue", "").lstrip("^~")
        except (json.JSONDecodeError, KeyError):
            pass

    # Python / Django / FastAPI — search up to 2 levels deep
    pyproject = _find_first(project_root, "pyproject.toml", max_depth=2)
    requirements = _find_first(project_root, "requirements.txt", max_depth=2)
    if (pyproject or requirements) and not config.backend_language:
        config.backend_language = "python"
        content = ""
        if pyproject:
            content = pyproject.read_text(encoding="utf-8")
        elif requirements:
            content = requirements.read_text(encoding="utf-8")
        if "django" in content.lower():
            config.backend_framework = "django"
        elif "fastapi" in content.lower():
            config.backend_framework = "fastapi"
        elif "flask" in content.lower():
            config.backend_framework = "flask"

    # Database / auth detection — search all subfolders for Spring config files
    for config_filename in ["application.yml", "application.properties"]:
        for app_config in _find_all(project_root, config_filename, max_depth=5):
            content = app_config.read_text(encoding="utf-8").lower()
            if not config.database_type:
                if "oracle" in content:
                    config.database_type = "oracle"
                elif "postgresql" in content or "postgres" in content:
                    config.database_type = "postgresql"
                elif "mysql" in content:
                    config.database_type = "mysql"
            if not config.auth_provider and "keycloak" in content:
                config.auth_provider = "keycloak"
            if config.database_type and config.auth_provider:
                break
        if config.database_type and config.auth_provider:
            break

    return config


def _build_tree(directory: Path, tree: Tree, root: Path) -> None:
    """Build a Rich tree from directory contents."""
    try:
        entries = sorted(
            directory.iterdir(),
            key=lambda p: (not p.is_dir(), p.name.lower()),
        )
    except PermissionError:
        return

    for entry in entries:
        if entry.name.startswith(".") and entry.name != ".gitignore":
            continue
        if entry.is_dir():
            branch = tree.add(f"[bold blue]{entry.name}/[/bold blue]")
            _build_tree(entry, branch, root)
        else:
            size = entry.stat().st_size
            tree.add(f"{entry.name} [dim]({_human_size(size)})[/dim]")


def _human_size(size: int) -> str:
    """Convert bytes to human readable."""
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f}{unit}" if unit == "B" else f"{size:.1f}{unit}"
        size /= 1024
    return f"{size:.1f}GB"


# Common frontend folder names (checked in order)
_FRONTEND_HINTS = ("frontend", "client", "web", "ui", "app", "angular", "react", "vue")
# Common backend folder names
_BACKEND_HINTS = ("backend", "server", "api", "service", "java", "spring")


def _has_fullstack_signals(graph: CodeGraph) -> bool:
    """Return True if the graph looks like a fullstack project.

    Detects:
    - Java + TypeScript (Spring Boot + Angular/React)
    - TypeScript + TypeScript monorepo (NestJS + React/Angular): must have both
      frontend ``component`` nodes and backend ``class``/``controller`` nodes.
    """
    langs = {n.language for n in graph.nodes.values()}
    # Classic Spring + Angular/React
    if "java" in langs and "typescript" in langs:
        return True
    # TypeScript monorepo: NestJS (class/controller) + React/Angular (component)
    if "typescript" in langs:
        ts_types = {n.type for n in graph.nodes.values() if n.language == "typescript"}
        has_frontend = "component" in ts_types
        has_backend = bool(ts_types & {"class", "controller"})
        if has_frontend and has_backend:
            return True
    return False


def _detect_frontend_path(project_root: Path) -> str:
    """Suggest a frontend folder based on common names found in the project root."""
    for name in _FRONTEND_HINTS:
        candidate = project_root / name
        if candidate.is_dir():
            return name + "/"
    # Look for package.json one level deep
    for child in project_root.iterdir():
        if child.is_dir() and (child / "package.json").exists():
            return child.name + "/"
    return ""


def _detect_backend_path(project_root: Path) -> str:
    """Suggest a backend folder based on common names found in the project root."""
    for name in _BACKEND_HINTS:
        candidate = project_root / name
        if candidate.is_dir():
            return name + "/"
    # Look for pom.xml one level deep
    for child in project_root.iterdir():
        if child.is_dir() and (child / "pom.xml").exists():
            return child.name + "/"
    return ""
