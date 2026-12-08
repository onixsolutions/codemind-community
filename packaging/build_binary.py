"""Build the standalone CodeMind program for the current platform.

Produces ``dist/codemind-<version>-<os>-<arch>.tar.gz`` (a ``codemind/`` folder holding the
``codemind`` executable and its ``_internal`` support files) plus a ``.sha256`` file.

A one-folder build is used on purpose: a one-file build unpacks itself on every start, which
costs seconds each time an MCP client launches the server.

Run from the repository root, in an environment with CodeMind and PyInstaller installed:

    pip install ".[all]" pyinstaller
    python packaging/build_binary.py
"""

from __future__ import annotations

import hashlib
import platform
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
WORK = ROOT / "build" / "pyinstaller"

GRAMMARS = ("tree_sitter_java", "tree_sitter_python", "tree_sitter_typescript")


def platform_tag() -> str:
    """Return ``<os>-<arch>`` as used in release file names, e.g. ``macos-arm64``."""
    systems = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}
    machines = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}
    try:
        return f"{systems[platform.system()]}-{machines[platform.machine().lower()]}"
    except KeyError as exc:
        raise SystemExit(f"Unsupported platform: {platform.system()} {platform.machine()}") from exc


def version() -> str:
    sys.path.insert(0, str(ROOT))
    from codemind import __version__

    return __version__


def build() -> Path:
    name = f"codemind-{version()}-{platform_tag()}"
    out_dir = WORK / "dist"
    shutil.rmtree(WORK, ignore_errors=True)

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onedir", "--name", "codemind", "--noconfirm", "--clean", "--log-level", "WARN",
        "--collect-data", "codemind",
        # Commands import their modules inside the command (for a fast start); collect every
        # submodule so none, such as codemind.trace, is left out of the program.
        "--collect-submodules", "codemind",
        "--copy-metadata", "mcp",
        "--copy-metadata", "codemind-sh",
        "--distpath", str(out_dir),
        "--workpath", str(WORK / "work"),
        "--specpath", str(WORK),
    ]
    for grammar in GRAMMARS:
        cmd += ["--collect-all", grammar]
    cmd.append(str(ROOT / "packaging" / "entry.py"))
    subprocess.run(cmd, check=True, cwd=ROOT)

    DIST.mkdir(exist_ok=True)
    archive = DIST / f"{name}.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(out_dir / "codemind", arcname="codemind")

    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (DIST / f"{name}.tar.gz.sha256").write_bytes(f"{digest}  {archive.name}\n".encode())
    print(f"{archive}  ({archive.stat().st_size / 1e6:.1f} MB)  sha256={digest}")
    return archive


if __name__ == "__main__":
    build()
