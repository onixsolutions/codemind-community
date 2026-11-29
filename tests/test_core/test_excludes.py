"""One exclude list, applied the same way everywhere."""

from __future__ import annotations

from pathlib import Path

from codemind.core.excludes import DEFAULT_EXCLUDES, Excludes


def _touch(root: Path, rel: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")


class TestExcludes:
    def test_walk_prunes_excluded_directories(self, tmp_path: Path) -> None:
        for rel in ("src/A.java", "node_modules/pkg/index.ts", "target/classes/B.java",
                    ".git/config", "web/dist/main.js", "web/src/app.ts"):
            _touch(tmp_path, rel)
        found = {p.relative_to(tmp_path).as_posix() for p in DEFAULT_EXCLUDES.walk(tmp_path)}
        assert found == {"src/A.java", "web/src/app.ts"}

    def test_walk_skips_generated_files(self, tmp_path: Path) -> None:
        for rel in ("src/app.ts", "src/app.d.ts", "src/vendor.min.js", "src/app.js.map"):
            _touch(tmp_path, rel)
        assert [p.name for p in DEFAULT_EXCLUDES.walk(tmp_path)] == ["app.ts"]

    def test_walk_order_is_stable(self, tmp_path: Path) -> None:
        for rel in ("b/Z.java", "a/Y.java", "a/X.java"):
            _touch(tmp_path, rel)
        names = [p.relative_to(tmp_path).as_posix() for p in DEFAULT_EXCLUDES.walk(tmp_path)]
        assert names == ["a/X.java", "a/Y.java", "b/Z.java"]

    def test_user_patterns_in_every_form_people_write(self) -> None:
        ex = Excludes.with_extra(["generated/**", "legacy/", "tmp", "*.gen.ts", "  "])
        assert {"generated", "legacy", "tmp"} <= ex.dirs
        assert ex.skips_file("api.gen.ts")
        assert ex.skips(Path("src/generated/Foo.java"))
        assert not ex.skips(Path("src/main/Foo.java"))

    def test_defaults_survive_user_patterns(self) -> None:
        assert Excludes.with_extra(["x"]).skips_dir("node_modules")

    def test_skips_is_relative_to_root(self, tmp_path: Path) -> None:
        """A project that itself lives under a folder named 'build' is still scanned."""
        root = tmp_path / "build" / "myproject"
        assert not DEFAULT_EXCLUDES.skips(root / "src" / "A.java", root)
        assert DEFAULT_EXCLUDES.skips(root / "node_modules" / "a.ts", root)

    def test_a_file_named_like_an_excluded_dir_is_not_skipped(self) -> None:
        assert not DEFAULT_EXCLUDES.skips(Path("src/build"))
