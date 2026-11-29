"""Graph builder — orchestrates parsing and assembles the CodeGraph.

Algorithm
---------
1. Walk the project tree; skip excluded directories / files.
2. For each parseable file, call the appropriate parser → ParseResult.
3. Add all nodes to the graph first (so the node name-set is complete).
4. Add all edges; resolve simple-name targets to fully-qualified IDs where
   possible, so edges always point at real graph nodes when the target exists.
5. Detect languages and frameworks from collected data.
6. AI enrichment (optional, Pro): detect orphaned structural nodes, call Claude
   to discover missing edges + generalizable rules, persist rules to cache.
7. Save graph.json atomically.

The builder is also called by the file watcher for incremental updates:
``rebuild_file()`` re-parses a single changed file and patches the graph.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from codemind.core.excludes import Excludes
from codemind.core.graph import CodeGraph, GraphEdge
from codemind.graph.store import GraphStore
from codemind.parser.base import ParseResult
from codemind.parser.registry import ParserRegistry

if TYPE_CHECKING:
    from codemind.ai.enricher import EnrichmentResult

logger = logging.getLogger(__name__)

# Framework detection: dependency artifact substring → framework name
_FRAMEWORK_SIGNALS: list[tuple[str, str]] = [
    ("spring-boot", "Spring Boot"),
    ("spring-web",  "Spring Boot"),
    ("angular",     "Angular"),
    ("nestjs",      "NestJS"),
    ("react",       "React"),
    ("vue",         "Vue"),
    ("fastapi",     "FastAPI"),
    ("django",      "Django"),
]


class GraphBuilder:
    """Builds and incrementally updates a CodeGraph for a project.

    Usage::

        builder = GraphBuilder()
        graph = builder.build(project_root, codemind_dir)
    """

    def __init__(self) -> None:
        self._registry = ParserRegistry()
        self._store = GraphStore()
        # (relative path, error) for every file the last build() could not parse
        self.parse_failures: list[tuple[str, str]] = []

    @property
    def supported_extensions(self) -> list[str]:
        """File extensions the registered parsers can handle."""
        return list(self._registry.supported_extensions)

    # ── Full build ────────────────────────────────────────────────────────────

    def build(
        self,
        project_root: Path,
        codemind_dir: Path,
        project_name: str = "",
        extra_exclude: list[str] | None = None,
        ai_enrich: bool = False,
        progress_callback: Callable[[str], None] | None = None,
    ) -> CodeGraph:
        """Scan the entire project and return a populated CodeGraph.

        Args:
            project_root:       Absolute project directory.
            codemind_dir:       The ``.codemind/`` directory (where graph.json is written).
            project_name:       Human-readable project name (from config).
            extra_exclude:      Additional glob patterns to exclude.
            ai_enrich:          Send the source of unconnected and unsupported files to
                                the model to find missing connections. Off unless the
                                user asked (``scan --ai`` or ``ai.enrich: true``).
            progress_callback:  Optional callable for status messages during scan.

        Returns:
            A fully-built CodeGraph; also persisted to graph.json.
        """
        def _progress(msg: str) -> None:
            if progress_callback:
                progress_callback(msg)

        exclude = Excludes.with_extra(extra_exclude)
        graph = CodeGraph.empty(project_name or project_root.name)

        # Step 1: collect all ParseResults
        self.parse_failures = []
        results: list[ParseResult] = []
        for path in _walk(project_root, exclude):
            if self._registry.can_parse(path):
                try:
                    pr = self._registry.parse(path, project_root)
                    if pr:
                        results.append(pr)
                except Exception as exc:
                    rel = path.relative_to(project_root).as_posix()
                    self.parse_failures.append((rel, f"{type(exc).__name__}: {exc}"))
                    logger.warning("Could not parse %s: %s", rel, exc)

        # Step 2: add all nodes first (builds the known-name set)
        for pr in results:
            for node in pr.nodes:
                graph.add_node(node)

        # Step 3: add edges, resolving simple-name targets → full IDs
        candidates = graph.candidates_by_name()
        for pr in results:
            for edge in pr.edges:
                resolved = _resolve_target(graph, edge.source, edge.target, candidates)
                graph.add_edge(GraphEdge(
                    source=edge.source,
                    target=resolved,
                    kind=edge.kind,
                    meta=edge.meta,
                ))

        _progress(f"tree-sitter: {len(graph.nodes)} nodes, {len(graph.edges)} connections")

        # Step 4: AI enrichment (optional)
        should_enrich = bool(ai_enrich)

        supported_exts = set(self._registry.supported_extensions)

        if should_enrich:
            # Step 4a: Discover completely new stacks (no parser exists)
            stack_results = _run_stack_discovery(
                graph, project_root, supported_exts, _progress
            )
            for sr in stack_results:
                if sr.discovered:
                    _progress(
                        f"AI discovered {sr.language}: +{sr.nodes_added} nodes"
                        f", +{sr.edges_added} connections"
                        + (f", {sr.rules_learned} patterns cached"
                           if sr.rules_learned else "")
                    )

            # Step 4b: Fill edge gaps in already-parsed nodes
            enrich_result = _run_ai_enrichment(graph, project_root, _progress)
            if enrich_result and enrich_result.enhanced:
                _progress(
                    f"AI enhanced: +{enrich_result.edges_added} connections"
                    + (f", {enrich_result.rules_learned} new patterns cached"
                       if enrich_result.rules_learned else "")
                )
        else:
            # Report what AI could improve (both gap fill + new stacks)
            gap_count = _count_gaps(graph)
            unsupported = _count_unsupported_files(project_root, supported_exts)
            hints: list[str] = []
            if gap_count > 0:
                hints.append(f"{gap_count} components may have undetected connections")
            if unsupported:
                from codemind.ai.stack_learner import _EXT_LANG
                lang_list = ", ".join(
                    f"{v} {_EXT_LANG.get(k, k[1:].upper())} files"
                    for k, v in sorted(unsupported.items())
                )
                hints.append(f"unsupported stack: {lang_list}")
            if hints:
                _progress(
                    "note: " + "; ".join(hints)
                    + " (run `codemind scan --ai` to analyse them with your own API key)"
                )

        # Metadata
        graph.languages = sorted({n.language for n in graph.nodes.values()})
        graph.frameworks = _detect_frameworks(project_root)
        graph.scanned_at = datetime.now(UTC).isoformat()

        self._store.save(graph, codemind_dir)
        return graph

    def build_with_routing(
        self,
        project_root: Path,
        codemind_dir: Path,
        project_name: str = "",
        extra_exclude: list[str] | None = None,
    ) -> CodeGraph:
        """Full scan plus frontend-to-backend routing, with no terminal output.

        What ``codemind scan`` produces in graph.json, for callers that are not
        a terminal (the MCP server indexing a project on first start).
        """
        graph = self.build(project_root, codemind_dir, project_name, extra_exclude)
        _reenrich_cross_layer(graph, project_root)
        self._store.save(graph, codemind_dir)
        return graph

    def has_source_files(self, project_root: Path, extra_exclude: list[str] | None = None) -> bool:
        """True if the project holds at least one file a parser can read."""
        exts = set(self.supported_extensions)
        exclude = Excludes.with_extra(extra_exclude)
        return any(path.suffix in exts for path in exclude.walk(project_root))

    # ── Incremental update ────────────────────────────────────────────────────

    def rebuild_file(
        self,
        changed_file: Path,
        project_root: Path,
        graph: CodeGraph,
        codemind_dir: Path,
    ) -> CodeGraph:
        """Re-parse a single changed file and patch the graph in place.

        Called by the file watcher.  Fast: only touches nodes/edges from
        this one file.

        Args:
            changed_file: Absolute path to the file that changed.
            project_root: Project root.
            graph:        The existing in-memory graph to patch.
            codemind_dir: Where to save the updated graph.json.

        Returns:
            The patched CodeGraph (same object, mutated).
        """
        try:
            rel = changed_file.relative_to(project_root)
            file_rel = "/".join(rel.parts)
        except ValueError:
            return graph

        # Remove stale data for this file
        graph.remove_file(file_rel)

        # Re-parse
        if not self._registry.can_parse(changed_file) or not changed_file.exists():
            self._store.save(graph, codemind_dir)
            return graph

        try:
            pr = self._registry.parse(changed_file, project_root)
        except Exception as exc:
            logger.warning("Could not parse %s: %s — its nodes were removed", file_rel, exc)
            self._store.save(graph, codemind_dir)
            return graph

        if pr is None:
            self._store.save(graph, codemind_dir)
            return graph

        # Add new nodes
        for node in pr.nodes:
            graph.add_node(node)

        # Re-attach edges from other files that reference these nodes by name
        graph.link_unresolved_targets()

        # Add new edges (resolve targets)
        candidates = graph.candidates_by_name()
        for edge in pr.edges:
            resolved = _resolve_target(graph, edge.source, edge.target, candidates)
            graph.add_edge(GraphEdge(
                source=edge.source,
                target=resolved,
                kind=edge.kind,
                meta=edge.meta,
            ))

        # BUG-1: regenerate cross-layer routing after the incremental rebuild.
        # `remove_file` above dropped the changed node's cross_layer edges and
        # its router-written metadata (routes / api_calls), and the parser does
        # NOT recreate them. Without this the graph decays after the first scan.
        _reenrich_cross_layer(graph, project_root)

        self._store.save(graph, codemind_dir)
        return graph


# ── Helpers ────────────────────────────────────────────────────────────────────


def _walk(root: Path, exclude: Excludes):
    """Yield all files under root, skipping excluded directories and files."""
    yield from exclude.walk(root)


def _resolve_target(
    graph: CodeGraph, source: str, target: str, candidates: dict[str, list[str]]
) -> str:
    """Resolve an edge target to a node ID if the project has a node for it."""
    if target in graph.nodes:
        return target
    return graph.best_match(target, source, candidates) or target


def _run_stack_discovery(
    graph: CodeGraph,
    project_root: Path,
    supported_extensions: set[str],
    progress: Callable[[str], None],
) -> list:
    """Run StackLearner for unsupported file types; returns list of DiscoveryResult."""
    try:
        from codemind.ai.stack_learner import StackLearner
        from codemind.parser.rule_cache import RuleCache

        if not StackLearner.is_available():
            return []

        learner = StackLearner()
        rule_cache = RuleCache()
        unsupported = learner.unsupported_extensions(project_root, supported_extensions)
        if unsupported:
            lang_list = ", ".join(
                f"{v} {k[1:].upper()} files" for k, v in sorted(unsupported.items())
            )
            progress(f"stack discovery: {lang_list} found, analysing…")
        return learner.discover(project_root, graph, supported_extensions, rule_cache)
    except Exception as exc:
        logger.warning("AI stack discovery failed: %s", exc)
        progress(f"note: AI stack discovery failed ({type(exc).__name__}: {exc})")
        return []


def _count_unsupported_files(project_root: Path, supported_extensions: set[str]) -> dict:
    """Count unsupported files grouped by extension (no API key path)."""
    try:
        from codemind.ai.stack_learner import StackLearner
        learner = StackLearner()
        return learner.unsupported_extensions(project_root, supported_extensions)
    except Exception:
        return {}


def _run_ai_enrichment(
    graph: CodeGraph,
    project_root: Path,
    progress: Callable[[str], None],
) -> EnrichmentResult | None:
    """Run gap detection + AI enrichment; returns None on any error."""
    try:
        from codemind.ai.enricher import AIEnricher
        from codemind.parser.gap_detector import GapDetector
        from codemind.parser.rule_cache import RuleCache

        if not AIEnricher.is_available():
            return None

        gaps = GapDetector().detect(graph, project_root)
        if not gaps:
            return None

        progress(f"gap detection: {len(gaps)} components with no connections, analysing…")
        rule_cache = RuleCache()
        enricher = AIEnricher()
        return enricher.enrich(gaps, graph, project_root, rule_cache)
    except Exception as exc:
        logger.warning("AI enrichment failed: %s", exc)
        progress(f"note: AI enrichment failed ({type(exc).__name__}: {exc})")
        return None


def _count_gaps(graph: CodeGraph) -> int:
    """Count structural nodes with zero connections (no AI key available)."""
    try:
        from codemind.parser.gap_detector import GapDetector
        return len(GapDetector().detect(graph))
    except Exception:
        return 0


def _looks_fullstack(graph: CodeGraph) -> bool:
    """Cheap check: could this graph contain cross-layer (frontend↔backend) edges?

    Mirrors ``cli._has_fullstack_signals`` so single-stack projects pay nothing
    for cross-layer re-enrichment on every incremental save.
    """
    langs = {n.language for n in graph.nodes.values()}
    # Classic Spring/Java backend + Angular/React (TypeScript) frontend
    if "java" in langs and "typescript" in langs:
        return True
    # TypeScript monorepo: NestJS backend (class/controller) + frontend component
    if "typescript" in langs:
        ts_types = {n.type for n in graph.nodes.values() if n.language == "typescript"}
        if "component" in ts_types and (ts_types & {"class", "controller"}):
            return True
    return False


def _reenrich_cross_layer(graph: CodeGraph, project_root: Path) -> None:
    """Regenerate cross-layer routing after an incremental ``rebuild_file``.

    BUG-1 fix. Cross-layer routing (frontend HTTP call → backend route
    ``cross_layer`` edges, powering ``trace_request`` and cross-layer
    ``get_connections``) previously ran ONLY during a full ``codemind scan``.
    The incremental path — ``rebuild_file``, invoked by the watcher on every
    save — re-parsed the changed file but never re-ran the router. Because
    ``CodeGraph.remove_file`` deletes the changed node together with its
    ``cross_layer`` edges and its router-written ``metadata["routes"]`` /
    ``["api_calls"]`` (which the parser does NOT recreate), editing any
    frontend/backend file silently dropped its cross-layer links until the
    next full scan.

    Approach — graph-wide re-link. The linker matches every frontend call
    against the FULL backend route table (and vice-versa), so a change on one
    layer can affect links on the opposite layer. We therefore re-run the whole
    enrichment over the in-memory graph. Route / api_call metadata is recomputed
    cheaply from each node's source, and the linkers dedupe on (source, target),
    so re-running is idempotent and never double-adds.

    PERF (follow-up): this is graph-wide on every save. A tightly-scoped
    "neighbourhood only" re-link is deferred — it ties into the separate P2
    storage/indexing work. Correctness first.
    """
    # Skip single-stack projects: they can never have cross-layer edges, so the
    # (file-reading) enrichment would be pure overhead. Also keeps this a no-op
    # during a full scan, which handles its own enrichment and never calls
    # rebuild_file.
    if not _looks_fullstack(graph):
        return

    try:
        from codemind.router.call_extractor import enrich_graph_with_api_calls
        from codemind.router.linker import create_cross_layer_edges, route_first_link
        from codemind.router.route_extractor import enrich_graph_with_routes

        enrich_graph_with_routes(graph, project_root)
        enrich_graph_with_api_calls(graph, project_root)
        create_cross_layer_edges(graph)
        route_first_link(graph, project_root)
    except Exception as exc:
        # Never let router enrichment crash an incremental rebuild — the parser
        # edges are already applied; cross-layer links catch up on next save/scan.
        logger.warning("Cross-layer re-link failed: %s", exc)


def _detect_frameworks(project_root: Path) -> list[str]:
    """Heuristic framework detection from build files."""
    frameworks: set[str] = set()
    for build_file in ("pom.xml", "build.gradle", "package.json"):
        bf = project_root / build_file
        if bf.exists():
            try:
                content = bf.read_text(encoding="utf-8", errors="ignore").lower()
                for signal, name in _FRAMEWORK_SIGNALS:
                    if signal in content:
                        frameworks.add(name)
            except OSError:
                pass
    return sorted(frameworks)
