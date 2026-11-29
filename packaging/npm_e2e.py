"""Install the npm packages the way a user would, from packed files, and run the program.

    python packaging/npm_e2e.py

Needs the archive for this platform in dist/. Packs the platform package and the main package
with `npm pack` (so anything npm leaves out is really missing), installs both into a fresh
folder, runs the launcher, then runs the smoke test against the installed program.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging"))
import build_npm  # noqa: E402


def run(cmd: list[str], cwd: Path) -> str:
    exe = shutil.which(cmd[0]) or cmd[0]
    out = subprocess.run([exe, *cmd[1:]], cwd=cwd, capture_output=True, encoding="utf-8", errors="replace")
    if out.returncode != 0:
        raise SystemExit(f"FAIL: {' '.join(cmd)}\n{out.stdout}\n{out.stderr}")
    return out.stdout


def main() -> None:
    folders = build_npm.build(require_all=False)
    platform = [f for f in folders if f.name != build_npm.MAIN]
    if len(platform) != 1:
        raise SystemExit(f"expected the archive for exactly one platform in dist/, found {[f.name for f in platform]}")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve() / "npm test"  # a space on purpose
        work.mkdir()
        packed = [work / run(["npm", "pack", str(f)], work).strip().splitlines()[-1] for f in [*platform, folders[-1]]]
        (work / "package.json").write_text('{"name": "t", "version": "1.0.0", "private": true}\n', encoding="utf-8")
        run(["npm", "install", *map(str, packed)], work)
        name = json.loads((platform[0] / "package.json").read_text(encoding="utf-8"))["name"]
        exe = work / "node_modules" / name / "codemind" / ("codemind.exe" if os.name == "nt" else "codemind")
        if not exe.exists():
            raise SystemExit(f"FAIL: {exe} was not installed")
        shim = work / "node_modules" / build_npm.MAIN / "bin" / "codemind.js"
        version = run(["node", str(shim), "--version"], work).strip()
        print(f"launcher: {version}")
        if build_npm.version() not in version:
            raise SystemExit(f"FAIL: launcher printed {version!r}")
        smoke = subprocess.run([sys.executable, str(ROOT / "packaging" / "smoke_test.py"), str(exe)])
        if smoke.returncode != 0:
            raise SystemExit("FAIL: smoke test on the npm-installed program")
    print("NPM END TO END PASSED")


if __name__ == "__main__":
    main()
