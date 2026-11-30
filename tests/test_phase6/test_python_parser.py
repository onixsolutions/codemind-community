"""Tests for the Python AST parser."""

from __future__ import annotations

import tempfile
import textwrap
from pathlib import Path

from codemind.core.graph import (
    EDGE_EXTENDS,
    EDGE_INJECTS,
    NODE_CLASS,
    NODE_CONTROLLER,
    NODE_ENTITY,
    NODE_REPOSITORY,
    NODE_SERVICE,
)
from codemind.parser.base import ParseResult
from codemind.parser.python_parser import PythonParser

# ── Helpers ────────────────────────────────────────────────────────────────────


def _parse(src: str, filename: str = "test.py", root: str = ".") -> ParseResult:
    parser = PythonParser()
    tmp = Path(tempfile.mkdtemp()) / filename
    tmp.write_text(textwrap.dedent(src), encoding="utf-8")
    return parser.parse(tmp, Path(root))


def _parse_file(path: Path, root: Path) -> ParseResult:
    return PythonParser().parse(path, root)


# ── TestNodeDetection ──────────────────────────────────────────────────────────


class TestNodeDetection:
    def test_service_suffix_detected(self) -> None:
        result = _parse("""
            class OrderService:
                def get_order(self): ...
        """)
        assert len(result.nodes) == 1
        assert result.nodes[0].type == NODE_SERVICE
        assert result.nodes[0].name == "OrderService"

    def test_controller_suffix_detected(self) -> None:
        result = _parse("""
            class OrderController:
                def list(self): ...
        """)
        assert result.nodes[0].type == NODE_CONTROLLER

    def test_repository_suffix_detected(self) -> None:
        result = _parse("""
            class OrderRepository:
                pass
        """)
        assert result.nodes[0].type == NODE_REPOSITORY

    def test_pydantic_base_model_is_entity(self) -> None:
        result = _parse("""
            from pydantic import BaseModel

            class OrderSchema(BaseModel):
                id: int
                name: str
        """)
        assert result.nodes[0].type == NODE_ENTITY

    def test_generic_class_is_node_class(self) -> None:
        result = _parse("""
            class Utils:
                pass
        """)
        assert result.nodes[0].type == NODE_CLASS

    def test_language_is_python(self) -> None:
        result = _parse("""
            class OrderService:
                pass
        """)
        assert result.nodes[0].language == "python"

    def test_private_class_skipped(self) -> None:
        result = _parse("""
            class _Internal:
                pass
        """)
        assert result.nodes == []

    def test_test_class_skipped(self) -> None:
        result = _parse("""
            class TestOrderService:
                pass
        """)
        assert result.nodes == []

    def test_methods_extracted(self) -> None:
        result = _parse("""
            class OrderService:
                def get_order(self): ...
                def create_order(self): ...
                def _private(self): ...
        """)
        methods = result.nodes[0].methods
        assert "get_order" in methods
        assert "create_order" in methods
        assert "_private" not in methods


# ── TestEdgeDetection ──────────────────────────────────────────────────────────


class TestEdgeDetection:
    def test_init_type_hint_creates_injects_edge(self) -> None:
        result = _parse("""
            class OrderService:
                def __init__(self, repo: OrderRepository):
                    self.repo = repo
        """)
        edges = [e for e in result.edges if e.kind == EDGE_INJECTS]
        assert len(edges) == 1
        assert edges[0].target == "OrderRepository"

    def test_multiple_init_params_create_multiple_edges(self) -> None:
        result = _parse("""
            class OrderService:
                def __init__(self, repo: OrderRepository, notifier: EmailService):
                    pass
        """)
        injects = [e for e in result.edges if e.kind == EDGE_INJECTS]
        targets = {e.target for e in injects}
        assert "OrderRepository" in targets
        assert "EmailService" in targets

    def test_stdlib_type_not_injected(self) -> None:
        result = _parse("""
            class OrderService:
                def __init__(self, name: str, count: int):
                    pass
        """)
        injects = [e for e in result.edges if e.kind == EDGE_INJECTS]
        assert injects == []

    def test_superclass_creates_extends_edge(self) -> None:
        result = _parse("""
            class SpecialService(BaseService):
                pass
        """)
        extends = [e for e in result.edges if e.kind == EDGE_EXTENDS]
        assert any(e.target == "BaseService" for e in extends)

    def test_base_model_extends_edge_created(self) -> None:
        result = _parse("""
            class Order(BaseModel):
                id: int
        """)
        extends = [e for e in result.edges if e.kind == EDGE_EXTENDS]
        assert any(e.target == "BaseModel" for e in extends)

    def test_untyped_init_param_ignored(self) -> None:
        result = _parse("""
            class OrderService:
                def __init__(self, repo):
                    self.repo = repo
        """)
        injects = [e for e in result.edges if e.kind == EDGE_INJECTS]
        assert injects == []


# ── TestPackageParsing ─────────────────────────────────────────────────────────


class TestPackageParsing:
    def test_package_derived_from_file_path(self, tmp_path) -> None:
        src_dir = tmp_path / "app" / "services"
        src_dir.mkdir(parents=True)
        f = src_dir / "order_service.py"
        f.write_text("class OrderService:\n    pass\n", encoding="utf-8")
        result = PythonParser().parse(f, tmp_path)
        assert result.nodes[0].package == "app.services.order_service"

    def test_node_id_contains_package(self, tmp_path) -> None:
        src_dir = tmp_path / "app"
        src_dir.mkdir()
        f = src_dir / "order.py"
        f.write_text("class OrderService:\n    pass\n", encoding="utf-8")
        result = PythonParser().parse(f, tmp_path)
        assert "." in result.nodes[0].id
        assert result.nodes[0].id.endswith("OrderService")

    def test_language_set_correctly(self, tmp_path) -> None:
        f = tmp_path / "foo.py"
        f.write_text("class FooService:\n    pass\n", encoding="utf-8")
        result = PythonParser().parse(f, tmp_path)
        assert result.language == "python"
