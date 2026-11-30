"""Find the few project-wide files the router reads, without walking the project on every save.

The router runs after each file save (the watcher calls it through ``rebuild_file``). It needs
the Angular environment files and any OpenAPI specifications. Searching for them means walking
the project, and ``node_modules`` alone can hold a hundred thousand files, so the walk prunes
excluded folders and its result is remembered for a few seconds.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from codemind.core.excludes import DEFAULT_EXCLUDES

_ENV_FILE_NAMES = ("environment.ts", "environment.prod.ts")
_SPEC_PREFIXES = ("openapi", "swagger", "api-docs", "api")
_SPEC_SUFFIXES = (".yml", ".yaml", ".json")
_SPEC_MAX_BYTES = 5_000_000   # a specification larger than this is not read
_CACHE_SECONDS = 15.0


@dataclass
class ProjectFiles:
    """Paths of the project-wide files the router cares about."""

    env_files: list[Path] = field(default_factory=list)    # environment.ts before environment.prod.ts
    spec_files: list[Path] = field(default_factory=list)


_cache: dict[str, tuple[float, ProjectFiles]] = {}


def find_project_files(project_root: Path) -> ProjectFiles:
    """Environment and specification files under *project_root* (cached briefly)."""
    key = str(project_root)
    cached = _cache.get(key)
    now = time.monotonic()
    if cached and now - cached[0] < _CACHE_SECONDS:
        return cached[1]

    found = ProjectFiles()
    for folder, dirs, files in os.walk(project_root):
        dirs[:] = sorted(
            d for d in dirs if not d.startswith(".") and not DEFAULT_EXCLUDES.skips_dir(d)
        )
        in_environments = os.path.basename(folder) == "environments"
        for name in sorted(files):
            lower = name.lower()
            if in_environments and name in _ENV_FILE_NAMES:
                found.env_files.append(Path(folder) / name)
            elif lower.endswith(_SPEC_SUFFIXES) and lower.startswith(_SPEC_PREFIXES):
                path = Path(folder) / name
                try:
                    if path.stat().st_size <= _SPEC_MAX_BYTES:
                        found.spec_files.append(path)
                except OSError:
                    continue
    found.env_files.sort(key=lambda p: (p.name != "environment.ts", str(p)))
    _cache[key] = (now, found)
    return found


def clear_cache() -> None:
    """Forget remembered searches (tests create and change projects within the cache window)."""
    _cache.clear()
    _parsed.clear()


_parsed: dict[tuple[str, str], tuple[int, object]] = {}


def parsed_once(kind: str, path: Path, parse):  # noqa: ANN001, ANN201
    """``parse(path)``, remembered until the file's modification time changes."""
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return parse(path)
    key = (kind, str(path))
    hit = _parsed.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    value = parse(path)
    _parsed[key] = (stamp, value)
    return value
