"""The watcher patches the graph for exactly the files a scan would parse."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from codemind.core.graph import CodeGraph
from codemind.graph.builder import GraphBuilder
from codemind.graph.store import GraphStore
from codemind.watcher.handler import GraphChangeHandler

SERVICE = """\
package com.example;

import org.springframework.stereotype.Service;

@Service
public class {name} {{
    public String hello() {{ return "hi"; }}
}}
"""


@pytest.fixture
def project(tmp_path: Path) -> SimpleNamespace:
    root = tmp_path / "proj"
    codemind_dir = root / ".codemind"
    codemind_dir.mkdir(parents=True)
    graph = CodeGraph.empty("proj")
    handler = GraphChangeHandler(graph, root, codemind_dir, builder=GraphBuilder())
    return SimpleNamespace(root=root, codemind_dir=codemind_dir, graph=graph, handler=handler)


def _write(root: Path, rel: str, content: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _event(src: Path, dest: Path | None = None, is_directory: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        src_path=str(src), dest_path=str(dest) if dest else "", is_directory=is_directory
    )


class TestWhatIsWatched:
    def test_every_parsed_language_is_watched(self, project) -> None:
        for name in ("A.java", "a.ts", "a.tsx", "a.py"):
            assert project.handler._watches(project.root / "src" / name), name

    def test_other_files_are_ignored(self, project) -> None:
        for name in ("README.md", "pom.xml", "types.d.ts", "app.min.js"):
            assert not project.handler._watches(project.root / "src" / name), name

    def test_dependency_and_build_folders_are_ignored(self, project) -> None:
        for rel in ("node_modules/x/index.ts", "target/classes/A.java", ".venv/lib/a.py"):
            assert not project.handler._watches(project.root / rel), rel

    def test_user_excludes_from_config_are_honoured(self, tmp_path: Path) -> None:
        root = tmp_path / "proj"
        codemind_dir = root / ".codemind"
        codemind_dir.mkdir(parents=True)
        (codemind_dir / "config.yml").write_text(
            "scan:\n  exclude:\n    - generated/**\n", encoding="utf-8"
        )
        handler = GraphChangeHandler(CodeGraph.empty("p"), root, codemind_dir)
        assert not handler._watches(root / "src" / "generated" / "A.java")
        assert handler._watches(root / "src" / "main" / "A.java")

    def test_ignored_files_are_never_scheduled(self, project) -> None:
        project.handler.on_modified(_event(project.root / "node_modules" / "a.ts"))
        project.handler.on_modified(_event(project.root / "src", is_directory=True))
        assert project.handler._timers == {}


class TestGraphPatching:
    def test_saving_a_file_adds_its_node_and_persists(self, project) -> None:
        path = _write(project.root, "src/DeptService.java", SERVICE.format(name="DeptService"))
        project.handler._process(path)
        assert project.graph.resolve("DeptService") is not None
        saved = GraphStore().load(project.codemind_dir)
        assert saved is not None and saved.resolve("DeptService") is not None

    def test_on_update_callback_fires(self, project) -> None:
        calls: list[Path] = []
        project.handler.on_update = lambda path, graph: calls.append(path)
        path = _write(project.root, "src/A.java", SERVICE.format(name="A"))
        project.handler._process(path)
        assert calls == [path]

    def test_deleting_a_file_removes_its_node(self, project) -> None:
        path = _write(project.root, "src/Gone.java", SERVICE.format(name="Gone"))
        project.handler._process(path)
        path.unlink()
        project.handler.on_deleted(_event(path))
        assert project.graph.resolve("Gone") is None
        assert GraphStore().load(project.codemind_dir).resolve("Gone") is None

    def test_renaming_a_file_moves_its_node(self, project) -> None:
        old = _write(project.root, "src/Old.java", SERVICE.format(name="Old"))
        project.handler._process(old)
        new = _write(project.root, "src/New.java", SERVICE.format(name="New"))
        old.unlink()
        project.handler.on_moved(_event(old, new))
        assert project.graph.resolve("Old") is None
        # The new path is debounced; run it now instead of waiting for the timer.
        for timer in list(project.handler._timers.values()):
            timer.cancel()
        project.handler._process(new)
        assert project.graph.resolve("New") is not None

    def test_a_broken_file_does_not_crash_the_watcher(self, project) -> None:
        path = _write(project.root, "src/Broken.java", "public class {{{ nope")
        project.handler._process(path)  # must not raise

    def test_rapid_saves_are_debounced_into_one_timer(self, project) -> None:
        path = _write(project.root, "src/A.java", SERVICE.format(name="A"))
        project.handler.on_modified(_event(path))
        project.handler.on_created(_event(path))
        assert len(project.handler._timers) == 1
        for timer in project.handler._timers.values():
            timer.cancel()
