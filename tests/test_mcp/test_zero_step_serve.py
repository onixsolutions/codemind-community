"""`serve` must work on a project nobody has run `init` or `scan` on."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from mcp import types

from codemind.cli import _project_for_serve
from codemind.core.graph import CodeGraph
from codemind.mcp.server import IndexingState, _index_in_background, create_server

SERVICE = """\
package com.x;
import org.springframework.stereotype.Service;
@Service
public class DeptService {
    private final DeptRepository repo;
    public DeptService(DeptRepository repo) { this.repo = repo; }
}
"""
REPOSITORY = """\
package com.x;
import org.springframework.stereotype.Repository;
@Repository
public interface DeptRepository {}
"""


@pytest.fixture
def fresh_project(tmp_path: Path) -> Path:
    root = tmp_path / "shop"
    src = root / "src" / "main" / "java" / "com" / "x"
    src.mkdir(parents=True)
    (src / "DeptService.java").write_text(SERVICE, encoding="utf-8")
    (src / "DeptRepository.java").write_text(REPOSITORY, encoding="utf-8")
    return root


def _tree(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


class TestSetup:
    def test_project_with_source_is_set_up_silently(self, fresh_project: Path) -> None:
        before = _tree(fresh_project)
        project = _project_for_serve(fresh_project)
        assert project.is_initialized
        added = _tree(fresh_project) - before
        assert added and all(p == ".codemind" or p.startswith(".codemind/") for p in added)

    def test_no_ai_tool_registration_anywhere(self, fresh_project: Path) -> None:
        home = Path.home()
        (home / ".claude").mkdir()
        (home / ".cursor").mkdir()
        _project_for_serve(fresh_project)
        assert not (fresh_project / ".mcp.json").exists()
        assert not (fresh_project / ".cursor").exists()
        assert not list(home.rglob("*.json"))

    def test_folder_without_source_is_left_untouched(self, tmp_path: Path) -> None:
        root = tmp_path / "notes"
        root.mkdir()
        (root / "README.md").write_text("# notes\n", encoding="utf-8")
        project = _project_for_serve(root)
        assert not project.is_initialized
        assert _tree(root) == {"README.md"}

    def test_existing_project_is_returned_as_is(self, initialized_project) -> None:
        config_before = initialized_project.config_path.read_text(encoding="utf-8")
        project = _project_for_serve(initialized_project.root)
        assert project.config_path.read_text(encoding="utf-8") == config_before


class TestBackgroundIndex:
    def test_first_index_fills_the_live_graph_and_saves_it(self, fresh_project: Path) -> None:
        project = _project_for_serve(fresh_project)
        graph = CodeGraph.empty("shop")
        state = IndexingState()
        done: list[bool] = []
        thread = _index_in_background(
            graph, fresh_project, project.codemind_dir, state, lambda: done.append(True)
        )
        thread.join(timeout=30)
        assert not state.active and not state.error and done == [True]
        assert graph.resolve("DeptService") is not None
        assert [e.target for e in graph.edges_from(graph.resolve("DeptService").id)] == [
            graph.resolve("DeptRepository").id
        ]
        assert project.graph_path.exists()

    def test_a_failed_index_is_reported_not_raised(self, tmp_path: Path, monkeypatch) -> None:
        import codemind.graph.builder as builder_mod

        def boom(self, *args, **kwargs):
            raise RuntimeError("disk on fire")

        monkeypatch.setattr(builder_mod.GraphBuilder, "build_with_routing", boom)
        state = IndexingState()
        thread = _index_in_background(CodeGraph.empty("p"), tmp_path, tmp_path / ".codemind", state)
        thread.join(timeout=10)
        assert not state.active
        assert "disk on fire" in state.error
        assert "could not index" in state.note()


class TestToolsWhileIndexing:
    @staticmethod
    def _call(server, name: str, arguments: dict) -> str:
        handler = server.request_handlers[types.CallToolRequest]
        request = types.CallToolRequest(
            method="tools/call",
            params=types.CallToolRequestParams(name=name, arguments=arguments),
        )
        return asyncio.run(handler(request)).root.content[0].text

    def test_results_say_indexing_is_in_progress(self, tmp_path: Path) -> None:
        state = IndexingState(active=True)
        server = create_server(CodeGraph.empty("p"), tmp_path, state)
        text = self._call(server, "find_components", {"query": "dept"})
        assert text.startswith("> **CodeMind is indexing")

    def test_no_note_once_indexing_is_done(self, tmp_path: Path) -> None:
        server = create_server(CodeGraph.empty("p"), tmp_path, IndexingState())
        assert "indexing" not in self._call(server, "find_components", {"query": "dept"}).lower()
