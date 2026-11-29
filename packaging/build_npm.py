"""Assemble the npm packages from the standalone archives in ``dist/``.

    python packaging/build_npm.py            # writes dist/npm/<package>/ for each archive found

Creates one package per platform (``codemind-sh-<os>-<cpu>``, holding the program) and the main
``codemind-sh`` package: a small launcher that depends on them as optional dependencies, so npm
installs only the one matching the user's machine.
"""

from __future__ import annotations

import json
import shutil
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
OUT = DIST / "npm"
MAIN = "codemind-sh"
REPO = "https://github.com/onixsolutions/codemind-community"

# release target -> (npm os, npm cpu)
TARGETS = {
    "macos-arm64": ("darwin", "arm64"),
    "macos-x64": ("darwin", "x64"),
    "linux-arm64": ("linux", "arm64"),
    "linux-x64": ("linux", "x64"),
    "windows-x64": ("win32", "x64"),
}

# npm's spam filter refused the unscoped Windows name, so that one lives under our scope.
NAMES = {("win32", "x64"): "@onixsolutions/codemind-sh-win32-x64"}

# npm versions cannot be replaced. The first darwin packages for 0.4.0 were published without
# the files that are symbolic links in the archive (npm drops links), so they do not start.
# The corrected ones carry a revision; the main package pins these exact versions.
REVISIONS = {("0.4.0", "darwin"): "0.4.0-1"}


def platform_version(ver: str, os_name: str) -> str:
    return REVISIONS.get((ver, os_name), ver)


def replace_links(folder: Path) -> None:
    """npm leaves symbolic links out of a package: turn file links into copies, drop folder links."""
    links = [p for p in folder.rglob("*") if p.is_symlink()]
    for link in links:
        target = link.resolve()
        link.unlink()
        if target.is_file():
            shutil.copy2(target, link)
    left = [p for p in folder.rglob("*") if p.is_symlink()]
    if left:
        raise SystemExit(f"symbolic links left in {folder}: {left}")


def package_name(os_name: str, cpu: str) -> str:
    return NAMES.get((os_name, cpu), f"{MAIN}-{os_name}-{cpu}")


def version() -> str:
    sys.path.insert(0, str(ROOT))
    from codemind import __version__

    return __version__


def common(name: str, ver: str, description: str) -> dict:
    return {
        "name": name,
        "version": ver,
        "description": description,
        "license": "MIT",
        "homepage": "https://codemind.sh",
        "repository": {"type": "git", "url": f"git+{REPO}.git"},
        "bugs": {"url": f"{REPO}/issues"},
    }


def build(require_all: bool) -> list[Path]:
    ver = version()
    shutil.rmtree(OUT, ignore_errors=True)
    built: dict[str, str] = {}

    for target, (os_name, cpu) in TARGETS.items():
        archive = DIST / f"codemind-{ver}-{target}.tar.gz"
        if not archive.exists():
            if require_all:
                raise SystemExit(f"Missing {archive.name}")
            continue
        name = package_name(os_name, cpu)
        pkg_dir = OUT / f"{MAIN}-{os_name}-{cpu}"
        pkg_dir.mkdir(parents=True)
        with tarfile.open(archive) as tar:
            tar.extractall(pkg_dir, filter="tar") if hasattr(tarfile, "tar_filter") else tar.extractall(pkg_dir)
        replace_links(pkg_dir)
        meta = common(name, platform_version(ver, os_name), f"CodeMind prebuilt program for {os_name} {cpu}. Install codemind-sh instead.")
        meta.update({"os": [os_name], "cpu": [cpu], "files": ["codemind"]})
        (pkg_dir / "package.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        (pkg_dir / "README.md").write_text(
            f"Prebuilt CodeMind program for {os_name} {cpu}. Install `codemind-sh` instead.\n",
            encoding="utf-8",
        )
        built[name] = platform_version(ver, os_name)

    main_dir = OUT / MAIN
    shutil.copytree(ROOT / "npm" / MAIN, main_dir)
    meta = common(MAIN, ver, "A living knowledge graph of your codebase for AI coding tools (MCP). No Python needed.")
    meta.update({
        "keywords": ["mcp", "claude", "cursor", "knowledge-graph", "code-analysis", "ai"],
        "bin": {"codemind": "bin/codemind.js", "codemind-sh": "bin/codemind.js"},
        "files": ["bin"],
        "engines": {"node": ">=18"},
        "optionalDependencies": {package_name(o, c): platform_version(ver, o) for o, c in TARGETS.values()},
    })
    (main_dir / "package.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    print(f"npm packages for {ver} in {OUT}: {', '.join([*built, MAIN])}")
    return [OUT / f"{MAIN}-{o}-{c}" for o, c in TARGETS.values() if package_name(o, c) in built] + [main_dir]


if __name__ == "__main__":
    build(require_all="--require-all" in sys.argv)
