"""Tests for GraphStore — save and load graph.json."""

import json
from pathlib import Path

import pytest

from codemind.core.graph import (
    EDGE_INJECTS,
    NODE_ENTITY,
    NODE_SERVICE,
    CodeGraph,
    GraphEdge,
    GraphNode,
)
from codemind.graph.store import GraphStore, is_graph_stale


@pytest.fixture
def store() -> GraphStore:
    return GraphStore()


@pytest.fixture
def graph() -> CodeGraph:
    g = CodeGraph.empty("TestProject")
    g.languages = ["java"]
    g.frameworks = ["Spring Boot"]
    svc = GraphNode(
        id="com.app.FooService",
        name="FooService",
        type=NODE_SERVICE,
        language="java",
        package="com.app",
        file="src/FooService.java",
        methods=["doWork"],
        annotations=["Service"],
        superclass="",
        interfaces=["FooInterface"],
        line=10,
    )
    entity = GraphNode(
        id="com.app.FooEntity",
        name="FooEntity",
        type=NODE_ENTITY,
        language="java",
        package="com.app",
        file="src/FooEntity.java",
        line=1,
    )
    g.add_node(svc)
    g.add_node(entity)
    g.add_edge(GraphEdge(
        source="com.app.FooService",
        target="com.app.FooEntity",
        kind=EDGE_INJECTS,
        meta={"via": "constructor"},
    ))
    return g


class TestGraphStore:
    def test_save_creates_graph_json(self, store: GraphStore, graph: CodeGraph, tmp_path: Path) -> None:
        store.save(graph, tmp_path)
        assert (tmp_path / "graph.json").exists()

    def test_save_is_valid_json(self, store: GraphStore, graph: CodeGraph, tmp_path: Path) -> None:
        store.save(graph, tmp_path)
        data = json.loads((tmp_path / "graph.json").read_text(encoding="utf-8"))
        assert "nodes" in data
        assert "edges" in data

    def test_save_load_roundtrip_nodes(self, store: GraphStore, graph: CodeGraph, tmp_path: Path) -> None:
        store.save(graph, tmp_path)
        loaded = store.load(tmp_path)
        assert loaded is not None
        assert "com.app.FooService" in loaded.nodes
        assert loaded.nodes["com.app.FooService"].name == "FooService"
        assert loaded.nodes["com.app.FooService"].type == NODE_SERVICE

    def test_save_load_roundtrip_edges(self, store: GraphStore, graph: CodeGraph, tmp_path: Path) -> None:
        store.save(graph, tmp_path)
        loaded = store.load(tmp_path)
        assert loaded is not None
        assert len(loaded.edges) == 1
        edge = loaded.edges[0]
        assert edge.source == "com.app.FooService"
        assert edge.target == "com.app.FooEntity"
        assert edge.kind == EDGE_INJECTS
        assert edge.meta == {"via": "constructor"}

    def test_save_load_preserves_metadata(self, store: GraphStore, graph: CodeGraph, tmp_path: Path) -> None:
        store.save(graph, tmp_path)
        loaded = store.load(tmp_path)
        assert loaded is not None
        assert loaded.project == "TestProject"
        assert "java" in loaded.languages
        assert "Spring Boot" in loaded.frameworks

    def test_load_preserves_node_fields(self, store: GraphStore, graph: CodeGraph, tmp_path: Path) -> None:
        store.save(graph, tmp_path)
        loaded = store.load(tmp_path)
        assert loaded is not None
        svc = loaded.nodes["com.app.FooService"]
        assert svc.methods == ["doWork"]
        assert svc.annotations == ["Service"]
        assert svc.interfaces == ["FooInterface"]
        assert svc.line == 10

    def test_load_rebuilds_edge_indices(self, store: GraphStore, graph: CodeGraph, tmp_path: Path) -> None:
        store.save(graph, tmp_path)
        loaded = store.load(tmp_path)
        assert loaded is not None
        from_svc = loaded.edges_from("com.app.FooService")
        assert len(from_svc) == 1

    def test_load_returns_none_when_missing(self, store: GraphStore, tmp_path: Path) -> None:
        assert store.load(tmp_path) is None

    def test_load_returns_none_on_corrupt_json(self, store: GraphStore, tmp_path: Path) -> None:
        (tmp_path / "graph.json").write_text("not json", encoding="utf-8")
        assert store.load(tmp_path) is None

    def test_save_is_atomic(self, store: GraphStore, graph: CodeGraph, tmp_path: Path) -> None:
        """No .tmp file left behind after a successful save."""
        store.save(graph, tmp_path)
        tmp_files = list(tmp_path.glob("*.tmp"))
        assert len(tmp_files) == 0


class TestIsGraphStale:
    """Tests for is_graph_stale() — mtime comparison of graph.json vs source files."""

    def _codemind_dir(self, root: Path) -> Path:
        d = root / ".codemind"
        d.mkdir()
        return d

    def test_no_graph_returns_false(self, tmp_path: Path) -> None:
        """Missing graph.json is not stale — it just doesn't exist yet."""
        cm = self._codemind_dir(tmp_path)
        assert not is_graph_stale(tmp_path, cm)

    def test_fresh_graph_not_stale(self, tmp_path: Path) -> None:
        """Source file older than graph.json → not stale."""
        cm = self._codemind_dir(tmp_path)
        src = tmp_path / "Foo.java"
        src.write_text("class Foo {}", encoding="utf-8")
        graph = cm / "graph.json"
        graph.write_text("{}", encoding="utf-8")
        # Bump graph mtime to be strictly newer than src
        import os
        import time
        time.sleep(0.01)
        os.utime(graph, None)
        assert not is_graph_stale(tmp_path, cm)

    def test_modified_source_is_stale(self, tmp_path: Path) -> None:
        """Source file newer than graph.json → stale."""
        cm = self._codemind_dir(tmp_path)
        graph = cm / "graph.json"
        graph.write_text("{}", encoding="utf-8")
        import time
        time.sleep(0.01)
        src = tmp_path / "Bar.java"
        src.write_text("class Bar {}", encoding="utf-8")
        assert is_graph_stale(tmp_path, cm)

    def test_ts_file_triggers_stale(self, tmp_path: Path) -> None:
        """TypeScript files also trigger staleness."""
        cm = self._codemind_dir(tmp_path)
        graph = cm / "graph.json"
        graph.write_text("{}", encoding="utf-8")
        import time
        time.sleep(0.01)
        (tmp_path / "app.service.ts").write_text("export class Svc {}", encoding="utf-8")
        assert is_graph_stale(tmp_path, cm)

    def test_dts_file_ignored(self, tmp_path: Path) -> None:
        """.d.ts compiler output must NOT trigger staleness."""
        cm = self._codemind_dir(tmp_path)
        graph = cm / "graph.json"
        graph.write_text("{}", encoding="utf-8")
        import time
        time.sleep(0.01)
        (tmp_path / "app.d.ts").write_text("export declare class Svc {}", encoding="utf-8")
        assert not is_graph_stale(tmp_path, cm)

    def test_file_inside_codemind_ignored(self, tmp_path: Path) -> None:
        """Files inside .codemind/ itself must not trigger staleness."""
        cm = self._codemind_dir(tmp_path)
        graph = cm / "graph.json"
        graph.write_text("{}", encoding="utf-8")
        import time
        time.sleep(0.01)
        (cm / "generated.py").write_text("# generated", encoding="utf-8")
        assert not is_graph_stale(tmp_path, cm)

    def test_no_source_files_not_stale(self, tmp_path: Path) -> None:
        """Project with no tracked source files is never stale."""
        cm = self._codemind_dir(tmp_path)
        (cm / "graph.json").write_text("{}", encoding="utf-8")
        (tmp_path / "README.md").write_text("# hello", encoding="utf-8")
        assert not is_graph_stale(tmp_path, cm)


class TestParseFailuresAreReported:
    """A file the parser chokes on must be reported, not silently dropped."""

    def test_build_records_the_file_and_error(self, tmp_path, monkeypatch) -> None:
        from codemind.graph.builder import GraphBuilder

        root = tmp_path / "proj"
        (root / "src").mkdir(parents=True)
        (root / "src" / "Good.java").write_text("public class Good {}\n", encoding="utf-8")
        (root / "src" / "Bad.java").write_text("public class Bad {}\n", encoding="utf-8")
        (root / ".codemind").mkdir()

        builder = GraphBuilder()
        real_parse = builder._registry.parse

        def flaky(path, project_root):
            if path.name == "Bad.java":
                raise ValueError("boom")
            return real_parse(path, project_root)

        monkeypatch.setattr(builder._registry, "parse", flaky)
        graph = builder.build(root, root / ".codemind")

        assert graph.resolve("Good") is not None
        assert builder.parse_failures == [("src/Bad.java", "ValueError: boom")]
