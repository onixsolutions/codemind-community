"""Tests for codemind.knowledge.generator — domain grouping, markdown generation,
and the KnowledgeGenerator orchestrator.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from codemind.core.graph import (
    CodeGraph,
    GraphEdge,
    GraphNode,
    EDGE_INJECTS,
    EDGE_CALLS,
    NODE_SERVICE,
    NODE_CONTROLLER,
    NODE_ENTITY,
    NODE_REPOSITORY,
    NODE_CLASS,
)
from codemind.knowledge.generator import (
    KnowledgeGenerator,
    _generate_architecture_md,
    _generate_module_md,
    group_nodes_by_domain,
)


# ── Shared fixture ────────────────────────────────────────────────────────────


@pytest.fixture
def sample_graph() -> CodeGraph:
    """Minimal CodeGraph with Java nodes across two domains and one TS domain.

    Java common prefix: ``com.app.kpi`` (length 3)
      - ``auth``          → segment at index 3 = "auth"
      - ``business-kpi``  → segment at index 3 = "business", next = "kpi"
    TypeScript: ``src/app/services`` → "services"
    """
    graph = CodeGraph.empty("MyProject")
    graph.languages = ["java", "typescript"]
    graph.frameworks = ["spring-boot", "angular"]

    # Java — auth domain
    graph.add_node(GraphNode(
        id="com.app.kpi.auth.JwtService",
        name="JwtService",
        type=NODE_SERVICE,
        language="java",
        package="com.app.kpi.auth",
        file="src/main/java/com/app/kpi/auth/JwtService.java",
        methods=["validateToken", "generateToken", "parseToken"],
    ))
    graph.add_node(GraphNode(
        id="com.app.kpi.auth.AuthController",
        name="AuthController",
        type=NODE_CONTROLLER,
        language="java",
        package="com.app.kpi.auth",
        file="src/main/java/com/app/kpi/auth/AuthController.java",
        methods=["login", "logout"],
    ))

    # Java — business-kpi domain
    graph.add_node(GraphNode(
        id="com.app.kpi.business.kpi.KpiCalculationService",
        name="KpiCalculationService",
        type=NODE_SERVICE,
        language="java",
        package="com.app.kpi.business.kpi",
        file="src/main/java/com/app/kpi/business/kpi/KpiCalculationService.java",
        methods=["calculate", "getResult"],
    ))

    # TypeScript — services domain
    graph.add_node(GraphNode(
        id="src/app/services/auth.service",
        name="AuthService",
        type=NODE_SERVICE,
        language="typescript",
        package="src/app/services",
        file="src/app/services/auth.service.ts",
        methods=["login", "logout"],
    ))

    # Edges: AuthController injects JwtService; KpiCalculationService calls JwtService
    graph.add_edge(GraphEdge(
        source="com.app.kpi.auth.AuthController",
        target="JwtService",
        kind=EDGE_INJECTS,
    ))
    graph.add_edge(GraphEdge(
        source="com.app.kpi.business.kpi.KpiCalculationService",
        target="JwtService",
        kind=EDGE_CALLS,
    ))

    return graph


# ══════════════════════════════════════════════════════════════════════════════
# TestDomainGrouping
# ══════════════════════════════════════════════════════════════════════════════


class TestDomainGrouping:
    def test_java_groups_by_third_segment(self, sample_graph: CodeGraph) -> None:
        domains = group_nodes_by_domain(sample_graph)
        assert "auth" in domains

    def test_java_business_appends_fourth_segment(self, sample_graph: CodeGraph) -> None:
        domains = group_nodes_by_domain(sample_graph)
        assert "business-kpi" in domains

    def test_typescript_uses_app_subdir(self, sample_graph: CodeGraph) -> None:
        domains = group_nodes_by_domain(sample_graph)
        assert "services" in domains

    def test_unknown_package_falls_back_core(self) -> None:
        graph = CodeGraph.empty("X")
        graph.add_node(GraphNode(
            id="MyModule",
            name="MyModule",
            type=NODE_CLASS,
            language="typescript",
            package="MyModule",   # no "src/app/" prefix
            file="MyModule.ts",
        ))
        domains = group_nodes_by_domain(graph)
        assert "core" in domains

    def test_multiple_domains_all_present(self, sample_graph: CodeGraph) -> None:
        domains = group_nodes_by_domain(sample_graph)
        assert "auth" in domains
        assert "business-kpi" in domains
        assert "services" in domains

    def test_empty_graph_returns_empty_dict(self) -> None:
        graph = CodeGraph.empty("Empty")
        assert group_nodes_by_domain(graph) == {}


# ══════════════════════════════════════════════════════════════════════════════
# TestArchitectureMd
# ══════════════════════════════════════════════════════════════════════════════


class TestArchitectureMd:
    def test_has_project_heading(self, sample_graph: CodeGraph) -> None:
        md = _generate_architecture_md(sample_graph)
        assert "# MyProject" in md

    def test_has_tech_stack_section(self, sample_graph: CodeGraph) -> None:
        md = _generate_architecture_md(sample_graph)
        assert "## Tech Stack" in md

    def test_has_domains_section(self, sample_graph: CodeGraph) -> None:
        md = _generate_architecture_md(sample_graph)
        assert "## Domains" in md

    def test_domains_table_lists_auth(self, sample_graph: CodeGraph) -> None:
        md = _generate_architecture_md(sample_graph)
        assert "auth" in md

    def test_has_key_components_section(self, sample_graph: CodeGraph) -> None:
        md = _generate_architecture_md(sample_graph)
        assert "## Key Components" in md

    def test_has_connection_summary(self, sample_graph: CodeGraph) -> None:
        md = _generate_architecture_md(sample_graph)
        assert "## Connection Summary" in md

    def test_empty_graph_generates_without_crash(self) -> None:
        graph = CodeGraph.empty("EmptyProject")
        md = _generate_architecture_md(graph)
        assert "# EmptyProject" in md
        assert "## Tech Stack" in md


# ══════════════════════════════════════════════════════════════════════════════
# TestModuleMd
# ══════════════════════════════════════════════════════════════════════════════


class TestModuleMd:
    def _auth_nodes(self, sample_graph: CodeGraph) -> list[GraphNode]:
        domains = group_nodes_by_domain(sample_graph)
        return domains["auth"]

    def test_has_module_heading(self, sample_graph: CodeGraph) -> None:
        nodes = self._auth_nodes(sample_graph)
        md = _generate_module_md("auth", nodes, sample_graph)
        assert "# Module: auth" in md

    def test_services_section_present(self, sample_graph: CodeGraph) -> None:
        nodes = self._auth_nodes(sample_graph)
        md = _generate_module_md("auth", nodes, sample_graph)
        assert "### Services" in md

    def test_component_listed(self, sample_graph: CodeGraph) -> None:
        nodes = self._auth_nodes(sample_graph)
        md = _generate_module_md("auth", nodes, sample_graph)
        assert "JwtService" in md

    def test_methods_shown(self, sample_graph: CodeGraph) -> None:
        nodes = self._auth_nodes(sample_graph)
        md = _generate_module_md("auth", nodes, sample_graph)
        assert "validateToken()" in md

    def test_empty_type_sections_omitted(self, sample_graph: CodeGraph) -> None:
        """Sections for types with 0 nodes must not appear (e.g. Repositories)."""
        nodes = self._auth_nodes(sample_graph)
        md = _generate_module_md("auth", nodes, sample_graph)
        assert "### Repositories" not in md


# ══════════════════════════════════════════════════════════════════════════════
# TestKnowledgeGenerator
# ══════════════════════════════════════════════════════════════════════════════


class TestKnowledgeGenerator:
    def test_writes_architecture_md_file(
        self, tmp_path: Path, sample_graph: CodeGraph
    ) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        KnowledgeGenerator().generate_all(sample_graph, codemind_dir)
        assert (codemind_dir / "ARCHITECTURE.md").exists()

    def test_writes_module_files(
        self, tmp_path: Path, sample_graph: CodeGraph
    ) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        KnowledgeGenerator().generate_all(sample_graph, codemind_dir)
        modules_dir = codemind_dir / "modules"
        module_files = {f.name for f in modules_dir.glob("*.md")}
        assert "auth.md" in module_files
        assert "business-kpi.md" in module_files
        assert "services.md" in module_files

    def test_atomic_no_tmp_leftover(
        self, tmp_path: Path, sample_graph: CodeGraph
    ) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        KnowledgeGenerator().generate_all(sample_graph, codemind_dir)
        tmp_files = list(codemind_dir.rglob("*.md.tmp"))
        assert tmp_files == [], f"Leftover .tmp files: {tmp_files}"

    def test_returns_dict_of_paths(
        self, tmp_path: Path, sample_graph: CodeGraph
    ) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        result = KnowledgeGenerator().generate_all(sample_graph, codemind_dir)
        assert "ARCHITECTURE.md" in result
        assert "modules/auth.md" in result
        assert isinstance(result["ARCHITECTURE.md"], Path)

    def test_modules_dir_created_if_absent(
        self, tmp_path: Path, sample_graph: CodeGraph
    ) -> None:
        codemind_dir = tmp_path / ".codemind"
        codemind_dir.mkdir()
        # modules/ does NOT exist yet
        assert not (codemind_dir / "modules").exists()
        KnowledgeGenerator().generate_all(sample_graph, codemind_dir)
        assert (codemind_dir / "modules").is_dir()
