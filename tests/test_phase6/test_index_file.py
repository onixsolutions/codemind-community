"""Tests for index_file / add_component MCP tools and supporting helpers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from codemind.ai.enricher import (
    _EXT_TO_LANG,
    AIEnricher,
    IndexResult,
    add_component_to_graph,
)
from codemind.core.graph import CodeGraph, GraphNode

# ── Fixtures ──────────────────────────────────────────────────────────────────


def _make_graph() -> CodeGraph:
    return CodeGraph(project="test", scanned_at="2026-01-01T00:00:00")


def _make_codemind_dir(tmp_path: Path) -> Path:
    d = tmp_path / ".codemind"
    d.mkdir(exist_ok=True)
    return d


# ── _EXT_TO_LANG ──────────────────────────────────────────────────────────────


class TestExtToLang:
    def test_dart_mapped(self):
        assert _EXT_TO_LANG[".dart"] == "dart"

    def test_kotlin_mapped(self):
        assert _EXT_TO_LANG[".kt"] == "kotlin"

    def test_swift_mapped(self):
        assert _EXT_TO_LANG[".swift"] == "swift"

    def test_java_mapped(self):
        assert _EXT_TO_LANG[".java"] == "java"

    def test_typescript_mapped(self):
        assert _EXT_TO_LANG[".ts"] == "typescript"

    def test_go_mapped(self):
        assert _EXT_TO_LANG[".go"] == "go"


# ── IndexResult dataclass ─────────────────────────────────────────────────────


class TestIndexResult:
    def test_defaults(self):
        r = IndexResult()
        assert r.nodes_added == 0
        assert r.edges_added == 0
        assert r.new_nodes == []
        assert r.error == ""
        assert r.content == ""
        assert r.language == ""
        assert r.rel_path == ""

    def test_error_field(self):
        r = IndexResult(error="something went wrong")
        assert r.error == "something went wrong"

    def test_new_nodes_not_shared(self):
        r1 = IndexResult()
        r2 = IndexResult()
        r1.new_nodes.append("x")
        assert r2.new_nodes == []


# ── AIEnricher.read_file_for_indexing() ──────────────────────────────────────


class TestReadFileForIndexing:
    def test_missing_file_returns_error(self, tmp_path: Path):
        enricher = AIEnricher(api_key="test")
        result = enricher.read_file_for_indexing(tmp_path / "missing.dart", tmp_path)
        assert result.error != ""
        assert "not found" in result.error.lower()

    def test_returns_content(self, tmp_path: Path):
        f = tmp_path / "product_service.dart"
        f.write_text("class ProductService {}", encoding="utf-8")
        enricher = AIEnricher(api_key="test")
        result = enricher.read_file_for_indexing(f, tmp_path)
        assert "ProductService" in result.content
        assert result.error == ""

    def test_detects_dart_language(self, tmp_path: Path):
        f = tmp_path / "widget.dart"
        f.write_text("class MyWidget extends StatelessWidget {}", encoding="utf-8")
        enricher = AIEnricher(api_key="test")
        result = enricher.read_file_for_indexing(f, tmp_path)
        assert result.language == "dart"

    def test_detects_kotlin_language(self, tmp_path: Path):
        f = tmp_path / "service.kt"
        f.write_text("class OrderService {}", encoding="utf-8")
        enricher = AIEnricher(api_key="test")
        result = enricher.read_file_for_indexing(f, tmp_path)
        assert result.language == "kotlin"

    def test_rel_path_is_relative_to_project(self, tmp_path: Path):
        lib_dir = tmp_path / "lib" / "services"
        lib_dir.mkdir(parents=True)
        f = lib_dir / "auth_service.dart"
        f.write_text("class AuthService {}", encoding="utf-8")
        enricher = AIEnricher(api_key="test")
        result = enricher.read_file_for_indexing(f, tmp_path)
        assert result.rel_path == "lib/services/auth_service.dart"

    def test_truncates_to_max_lines(self, tmp_path: Path):
        from codemind.ai.enricher import _MAX_LINES_PER_FILE
        lines = [f"// line {i}" for i in range(_MAX_LINES_PER_FILE + 50)]
        f = tmp_path / "long_file.dart"
        f.write_text("\n".join(lines), encoding="utf-8")
        enricher = AIEnricher(api_key="test")
        result = enricher.read_file_for_indexing(f, tmp_path)
        assert len(result.content.splitlines()) == _MAX_LINES_PER_FILE


# ── add_component_to_graph() ──────────────────────────────────────────────────


class TestAddComponentToGraph:
    def test_adds_node_to_graph(self, tmp_path: Path):
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        node = add_component_to_graph(
            graph, codemind_dir,
            name="ProductService",
            node_type="service",
            file="lib/services/product_service.dart",
            language="dart",
        )
        assert node.name == "ProductService"
        assert "ProductService" in {n.name for n in graph.nodes.values()}

    def test_node_language_set(self, tmp_path: Path):
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        node = add_component_to_graph(
            graph, codemind_dir,
            name="CartService", node_type="service",
            file="lib/cart_service.dart", language="dart",
        )
        assert node.language == "dart"

    def test_node_type_set(self, tmp_path: Path):
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        node = add_component_to_graph(
            graph, codemind_dir,
            name="OfferWidget", node_type="widget",
            file="lib/widgets/offer_widget.dart", language="dart",
        )
        assert node.type == "widget"

    def test_metadata_source_ai_indexed(self, tmp_path: Path):
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        node = add_component_to_graph(
            graph, codemind_dir,
            name="AuthService", node_type="service",
            file="lib/auth_service.dart", language="dart",
            description="Handles Firebase auth",
        )
        assert node.metadata["source"] == "ai_indexed"
        assert node.metadata["description"] == "Handles Firebase auth"

    def test_methods_stored(self, tmp_path: Path):
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        node = add_component_to_graph(
            graph, codemind_dir,
            name="ApiService", node_type="service",
            file="lib/api_service.dart", language="dart",
            methods=["get", "post", "delete"],
        )
        assert node.methods == ["get", "post", "delete"]

    def test_saves_graph(self, tmp_path: Path):
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        saved_calls = []

        def fake_save(self_inner, g, d):
            saved_calls.append(1)

        with patch("codemind.graph.store.GraphStore.save", fake_save):
            add_component_to_graph(
                graph, codemind_dir,
                name="X", node_type="class",
                file="lib/x.dart", language="dart",
            )
        assert saved_calls


# ── tool_index_file MCP wrapper ───────────────────────────────────────────────


class TestToolIndexFile:
    def test_file_not_found_returns_error(self, tmp_path: Path):
        from codemind.mcp.tools import tool_index_file
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        result = tool_index_file(graph, codemind_dir, "lib/nonexistent.dart")
        assert "not found" in result.lower()

    def test_returns_file_content(self, tmp_path: Path):
        from codemind.mcp.tools import tool_index_file
        dart_file = tmp_path / "product_service.dart"
        dart_file.write_text("class ProductService {}", encoding="utf-8")
        codemind_dir = _make_codemind_dir(tmp_path)
        graph = _make_graph()
        result = tool_index_file(graph, codemind_dir, str(dart_file))
        assert "ProductService" in result

    def test_returns_extraction_instructions(self, tmp_path: Path):
        from codemind.mcp.tools import tool_index_file
        dart_file = tmp_path / "auth_service.dart"
        dart_file.write_text("class AuthService {}", encoding="utf-8")
        codemind_dir = _make_codemind_dir(tmp_path)
        graph = _make_graph()
        result = tool_index_file(graph, codemind_dir, str(dart_file))
        assert "add_component" in result

    def test_no_api_key_needed(self, tmp_path: Path):
        """index_file must work without any API key."""
        from codemind.ai.enricher import AIEnricher
        from codemind.mcp.tools import tool_index_file
        dart_file = tmp_path / "wallet.dart"
        dart_file.write_text("class WalletService {}", encoding="utf-8")
        codemind_dir = _make_codemind_dir(tmp_path)
        graph = _make_graph()
        # Simulate no API key available
        with patch.object(AIEnricher, "is_available", return_value=False):
            # should still work — no API call is made
            result = tool_index_file(graph, codemind_dir, str(dart_file))
        assert "WalletService" in result

    def test_relative_path_resolved_from_project_root(self, tmp_path: Path):
        from codemind.mcp.tools import tool_index_file
        lib_dir = tmp_path / "lib"
        lib_dir.mkdir()
        (lib_dir / "order_service.dart").write_text("class OrderService {}", encoding="utf-8")
        codemind_dir = _make_codemind_dir(tmp_path)
        graph = _make_graph()
        result = tool_index_file(graph, codemind_dir, "lib/order_service.dart")
        assert "OrderService" in result

    def test_shows_language_in_output(self, tmp_path: Path):
        from codemind.mcp.tools import tool_index_file
        dart_file = tmp_path / "service.dart"
        dart_file.write_text("class X {}", encoding="utf-8")
        codemind_dir = _make_codemind_dir(tmp_path)
        graph = _make_graph()
        result = tool_index_file(graph, codemind_dir, str(dart_file))
        assert "dart" in result.lower()


# ── tool_add_component MCP wrapper ────────────────────────────────────────────


class TestToolAddComponent:
    def test_adds_to_graph(self, tmp_path: Path):
        from codemind.mcp.tools import tool_add_component
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        tool_add_component(
            graph, codemind_dir,
            name="ProductService",
            node_type="service",
            file="lib/services/product_service.dart",
            language="dart",
        )
        assert "ProductService" in {n.name for n in graph.nodes.values()}

    def test_returns_confirmation(self, tmp_path: Path):
        from codemind.mcp.tools import tool_add_component
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        result = tool_add_component(
            graph, codemind_dir,
            name="CartService", node_type="service",
            file="lib/cart_service.dart", language="dart",
        )
        assert "✓" in result
        assert "CartService" in result

    def test_includes_node_id_in_output(self, tmp_path: Path):
        from codemind.mcp.tools import tool_add_component
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        result = tool_add_component(
            graph, codemind_dir,
            name="AuthService", node_type="service",
            file="lib/auth_service.dart", language="dart",
        )
        assert "lib/AuthService" in result or "auth_service" in result.lower()

    def test_empty_name_returns_error(self, tmp_path: Path):
        from codemind.mcp.tools import tool_add_component
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        result = tool_add_component(
            graph, codemind_dir,
            name="", node_type="service",
            file="lib/x.dart", language="dart",
        )
        assert "error" in result.lower()

    def test_empty_file_returns_error(self, tmp_path: Path):
        from codemind.mcp.tools import tool_add_component
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        result = tool_add_component(
            graph, codemind_dir,
            name="MyService", node_type="service",
            file="", language="dart",
        )
        assert "error" in result.lower()

    def test_methods_in_confirmation(self, tmp_path: Path):
        from codemind.mcp.tools import tool_add_component
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        result = tool_add_component(
            graph, codemind_dir,
            name="OfferRepository", node_type="repository",
            file="lib/repos/offer_repository.dart", language="dart",
            methods=["findAll", "findById", "save"],
        )
        assert "3 method" in result

    def test_description_stored_in_metadata(self, tmp_path: Path):
        from codemind.mcp.tools import tool_add_component
        graph = _make_graph()
        codemind_dir = _make_codemind_dir(tmp_path)
        tool_add_component(
            graph, codemind_dir,
            name="RedemptionService", node_type="service",
            file="lib/redemption_service.dart", language="dart",
            description="Handles coupon redemption flow",
        )
        node = next(n for n in graph.nodes.values() if n.name == "RedemptionService")
        assert node.metadata["description"] == "Handles coupon redemption flow"


# ── find_components auto-discovery ───────────────────────────────────────────


class TestFindComponentsAutoDiscovery:
    """Offering unindexed files only makes sense when index_file and add_component are listed."""

    @pytest.fixture(autouse=True)
    def _all_tools(self, monkeypatch):
        monkeypatch.setenv("CODEMIND_ALL_TOOLS", "1")

    def test_returns_graph_results_when_found(self, tmp_path: Path):
        from codemind.mcp.tools import tool_find_components
        codemind_dir = _make_codemind_dir(tmp_path)
        graph = _make_graph()
        graph.add_node(GraphNode(
            id="com/ProductService", name="ProductService", type="service",
            language="java", package="com", file="ProductService.java",
        ))
        result = tool_find_components(graph, codemind_dir, "product")
        assert "ProductService" in result

    def test_finds_unindexed_dart_file_on_disk(self, tmp_path: Path):
        from codemind.mcp.tools import tool_find_components
        codemind_dir = _make_codemind_dir(tmp_path)
        lib_dir = tmp_path / "lib"
        lib_dir.mkdir()
        (lib_dir / "login_screen.dart").write_text(
            "class LoginScreen extends ConsumerStatefulWidget {}",
            encoding="utf-8",
        )
        graph = _make_graph()  # empty graph
        result = tool_find_components(graph, codemind_dir, "LoginScreen")
        # Should have found and returned the file content
        assert "login_screen.dart" in result or "LoginScreen" in result

    def test_returned_content_includes_add_component_instruction(self, tmp_path: Path):
        from codemind.mcp.tools import tool_find_components
        codemind_dir = _make_codemind_dir(tmp_path)
        lib_dir = tmp_path / "lib"
        lib_dir.mkdir()
        (lib_dir / "wallet_service.dart").write_text(
            "class WalletService {}", encoding="utf-8"
        )
        graph = _make_graph()
        result = tool_find_components(graph, codemind_dir, "WalletService")
        assert "add_component" in result

    def test_skips_already_indexed_files(self, tmp_path: Path):
        from codemind.mcp.tools import tool_find_components
        codemind_dir = _make_codemind_dir(tmp_path)
        lib_dir = tmp_path / "lib"
        lib_dir.mkdir()
        (lib_dir / "auth_service.dart").write_text(
            "class AuthService {}", encoding="utf-8"
        )
        graph = _make_graph()
        # Pre-index the file
        graph.add_node(GraphNode(
            id="lib/AuthService", name="AuthService", type="service",
            language="dart", package="lib", file="lib/auth_service.dart",
        ))
        result = tool_find_components(graph, codemind_dir, "AuthService")
        # Should find it in the graph directly, not via filesystem
        assert "AuthService" in result
        # Should NOT show add_component instruction (file is already indexed)
        assert "add_component" not in result or "Found **1**" in result

    def test_no_filesystem_search_for_very_short_terms(self, tmp_path: Path):
        from codemind.mcp.tools import tool_find_components
        codemind_dir = _make_codemind_dir(tmp_path)
        lib_dir = tmp_path / "lib"
        lib_dir.mkdir()
        # A file that would match "api" if short-term search were allowed
        (lib_dir / "api_service.dart").write_text("class ApiService {}", encoding="utf-8")
        # Use a non-empty graph so we don't hit the "empty graph" branch
        graph = _make_graph()
        graph.add_node(GraphNode(
            id="com/SomeService", name="SomeService", type="service",
            language="java", package="com", file="SomeService.java",
        ))
        result = tool_find_components(graph, codemind_dir, "api")
        # "api" < 5 chars → no filesystem search → falls back to hint
        assert "index_file" in result or "not found" in result.lower()

    def test_fallback_hint_when_no_file_match(self, tmp_path: Path):
        from codemind.mcp.tools import tool_find_components
        codemind_dir = _make_codemind_dir(tmp_path)
        # Non-empty graph so empty-graph branch isn't taken
        graph = _make_graph()
        graph.add_node(GraphNode(
            id="com/SomeService", name="SomeService", type="service",
            language="java", package="com", file="SomeService.java",
        ))
        result = tool_find_components(graph, codemind_dir, "totally_nonexistent_xyzabc_widget")
        assert "index_file" in result or "not found" in result.lower()

    def test_skips_node_modules(self, tmp_path: Path):
        from codemind.mcp.tools import tool_find_components
        codemind_dir = _make_codemind_dir(tmp_path)
        nm_dir = tmp_path / "node_modules" / "some_pkg"
        nm_dir.mkdir(parents=True)
        (nm_dir / "order_service.dart").write_text("class OrderService {}", encoding="utf-8")
        graph = _make_graph()
        result = tool_find_components(graph, codemind_dir, "OrderService")
        # node_modules file should be skipped
        assert "node_modules" not in result


# ── _find_unindexed_files helper ─────────────────────────────────────────────


class TestFindUnindexedFiles:
    def test_finds_matching_dart_file(self, tmp_path: Path):
        from codemind.mcp.tools import _find_unindexed_files
        lib_dir = tmp_path / "lib"
        lib_dir.mkdir()
        (lib_dir / "product_service.dart").write_text("class ProductService {}")
        graph = _make_graph()
        found = _find_unindexed_files(tmp_path, "ProductService", graph)
        assert len(found) == 1
        assert found[0].name == "product_service.dart"

    def test_skips_indexed_files(self, tmp_path: Path):
        from codemind.mcp.tools import _find_unindexed_files
        lib_dir = tmp_path / "lib"
        lib_dir.mkdir()
        (lib_dir / "auth_service.dart").write_text("class AuthService {}")
        graph = _make_graph()
        graph.add_node(GraphNode(
            id="lib/AuthService", name="AuthService", type="service",
            language="dart", package="lib", file="lib/auth_service.dart",
        ))
        found = _find_unindexed_files(tmp_path, "AuthService", graph)
        assert found == []

    def test_empty_for_short_query(self, tmp_path: Path):
        from codemind.mcp.tools import _find_unindexed_files
        (tmp_path / "api.dart").write_text("class Api {}")
        graph = _make_graph()
        found = _find_unindexed_files(tmp_path, "api", graph)
        assert found == []

    def test_limits_results(self, tmp_path: Path):
        from codemind.mcp.tools import _find_unindexed_files
        lib_dir = tmp_path / "lib"
        lib_dir.mkdir()
        for i in range(5):
            (lib_dir / f"product_service_{i}.dart").write_text(f"class ProductService{i} {{}}")
        graph = _make_graph()
        found = _find_unindexed_files(tmp_path, "ProductService", graph, max_results=3)
        assert len(found) <= 3


def test_add_component_stores_forward_slashes(tmp_path: Path):
    """A path typed the Windows way is stored the same as everywhere else."""
    from codemind.ai.enricher import add_component_to_graph
    from codemind.core.graph import CodeGraph

    (tmp_path / ".codemind").mkdir()
    node = add_component_to_graph(
        CodeGraph(project="t", scanned_at=""), tmp_path / ".codemind", "AuthService", "service",
        "lib\\services\\auth_service.dart", "dart",
    )
    assert node.file == "lib/services/auth_service.dart"
    assert node.package == "lib/services"



def test_without_the_indexing_tools_no_files_are_handed_over(tmp_path: Path, monkeypatch):
    from codemind.mcp.tools import tool_find_components

    monkeypatch.delenv("CODEMIND_ALL_TOOLS", raising=False)
    codemind_dir = _make_codemind_dir(tmp_path)
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "checkout_screen.dart").write_text("class CheckoutScreen {}", encoding="utf-8")
    from codemind.core.graph import CodeGraph
    result = tool_find_components(CodeGraph.empty("p"), codemind_dir, "checkout screen")
    assert result.data["unindexed_files"] == []
    assert "add_component" not in result.data.get("message", "")
