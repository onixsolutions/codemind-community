"""The one list of paths CodeMind never reads, and the helpers that apply it.

Every walk over a project (scan, AI discovery, analyzers, file search, the
watcher) goes through this module, so a directory is either excluded everywhere
or nowhere. Users add their own patterns under ``scan.exclude`` in config.yml.
"""

from __future__ import annotations

import fnmatch
import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

# Directory names skipped wherever they appear in a path.
DEFAULT_EXCLUDE_DIRS: frozenset[str] = frozenset({
    # version control, tooling, CodeMind itself
    ".git", ".codemind", ".idea", ".vscode",
    # dependencies
    "node_modules", "vendor", "Pods", ".pub-cache",
    # build output
    "target", "build", "dist", ".angular", ".next", ".gradle", ".dart_tool",
    # Python environments and caches
    "__pycache__", ".venv", "venv", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    # test and coverage output
    "coverage", ".nyc_output", "test-output",
})

# File-name globs skipped everywhere.
DEFAULT_EXCLUDE_FILES: tuple[str, ...] = ("*.min.js", "*.min.css", "*.map", "*.d.ts")


@dataclass(frozen=True)
class Excludes:
    """A compiled exclusion set: directory names plus file-name globs."""

    dirs: frozenset[str] = DEFAULT_EXCLUDE_DIRS
    files: tuple[str, ...] = DEFAULT_EXCLUDE_FILES

    @classmethod
    def with_extra(cls, patterns: Iterable[str] | None) -> Excludes:
        """Defaults plus user patterns.

        Accepts the forms people write in config.yml: ``generated``,
        ``generated/``, ``generated/**`` (directory names) and ``*.gen.ts``
        (file-name globs).
        """
        dirs = set(DEFAULT_EXCLUDE_DIRS)
        files = list(DEFAULT_EXCLUDE_FILES)
        for raw in patterns or ():
            pattern = raw.strip().replace("\\", "/")
            for suffix in ("/**/*", "/**", "/*", "/"):
                if pattern.endswith(suffix):
                    pattern = pattern[: -len(suffix)]
                    break
            if not pattern:
                continue
            if any(ch in pattern for ch in "*?["):
                if pattern not in files:
                    files.append(pattern)
            else:
                dirs.add(pattern.rsplit("/", 1)[-1])
        return cls(frozenset(dirs), tuple(files))

    def skips_dir(self, name: str) -> bool:
        """True if a directory with this name is never entered."""
        return name in self.dirs

    def skips_file(self, name: str) -> bool:
        """True if a file with this name is never read."""
        return any(fnmatch.fnmatch(name, pat) for pat in self.files)

    def skips(self, path: Path, root: Path | None = None) -> bool:
        """True if *path* lies under an excluded directory or is an excluded file."""
        if root is not None:
            try:
                path = path.relative_to(root)
            except ValueError:
                pass
        parts = path.parts
        return any(part in self.dirs for part in parts[:-1]) or self.skips_file(path.name)

    def walk(self, root: Path) -> Iterator[Path]:
        """Yield every non-excluded file under *root*, in a stable order.

        Excluded directories are pruned, never entered, so a large
        ``node_modules`` costs nothing.
        """
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in self.dirs)
            for name in sorted(filenames):
                if not self.skips_file(name):
                    yield Path(dirpath) / name


DEFAULT_EXCLUDES = Excludes()
