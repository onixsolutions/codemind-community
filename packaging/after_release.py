"""Point the plugin and the Homebrew formula at a published release.

    python packaging/after_release.py 0.4.2

Run after the release workflow for that tag has finished. Downloads the release's
``checksums.txt``, sets the version in the plugin manifest and both launchers, and rewrites
the Homebrew formula. Commit the result on a branch: the "Plugin against the release" and
"Homebrew formula" workflows then prove it on every platform before it is merged.

Once merged, copy ``Formula/codemind.rb`` to the tap repository
(github.com/onixsolutions/homebrew-tap, same path) and push: that is the copy
``brew install onixsolutions/tap/codemind`` reads.
"""
from __future__ import annotations

import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging"))
import build_formula  # noqa: E402

TARGETS = ("linux-arm64", "linux-x64", "macos-arm64", "macos-x64", "windows-x64")
EDITS = (
    ("plugin/.claude-plugin/plugin.json", r'("version": ")[\d.]+(")'),
    ("plugin/bin/codemind-mcp", r'(?m)^(VERSION=")[\d.]+(")'),
    ("plugin/bin/codemind-mcp.ps1", r'(?m)^(\$Version = ")[\d.]+(")'),
)


def main(version: str) -> None:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"not a version: {version}")
    url = f"{build_formula.RELEASES}/v{version}/checksums.txt"
    sums = urllib.request.urlopen(url).read().decode("utf-8").replace("\r", "")
    lines = sorted((line for line in sums.splitlines() if line.strip()), key=lambda line: line.split()[-1])
    expected = {f"codemind-{version}-{t}.tar.gz" for t in TARGETS}
    found = {line.split()[1] for line in lines if re.fullmatch(r"[0-9a-f]{64}  \S+", line)}
    if found != expected:
        raise SystemExit(f"{url} lists {sorted(found)}, expected {sorted(expected)}")
    (ROOT / "plugin" / "bin" / "checksums.txt").write_bytes(("\n".join(lines) + "\n").encode())

    for rel, pattern in EDITS:
        path = ROOT / rel
        raw = path.read_bytes().decode("utf-8")  # bytes: keep each file's own line endings
        new, count = re.subn(pattern, rf"\g<1>{version}\g<2>", raw, count=1)
        if count != 1:
            raise SystemExit(f"could not set the version in {rel}")
        path.write_bytes(new.encode("utf-8"))

    (ROOT / "Formula" / "codemind.rb").write_bytes(build_formula.formula().encode("utf-8"))
    print(f"plugin and formula now point at {version}")


if __name__ == "__main__":
    main(sys.argv[1])
