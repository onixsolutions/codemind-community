"""Write the Homebrew formula for the release the plugin points at.

    python packaging/build_formula.py

Reads the version from the plugin manifest and the checksums from ``plugin/bin/checksums.txt``
(both are updated together after each release) and writes ``Formula/codemind.rb``.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASES = "https://github.com/onixsolutions/codemind-community/releases/download"


def formula() -> str:
    version = json.loads((ROOT / "plugin" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    sums = {}
    for line in (ROOT / "plugin" / "bin" / "checksums.txt").read_text(encoding="utf-8").splitlines():
        digest, name = line.split()
        sums[name] = digest

    def source(target: str) -> str:
        name = f"codemind-{version}-{target}.tar.gz"
        return f'      url "{RELEASES}/v{version}/{name}"\n      sha256 "{sums[name]}"'

    return f'''# Written by packaging/build_formula.py. Do not edit by hand.
class Codemind < Formula
  desc "Local knowledge graph of your codebase for AI coding tools (MCP)"
  homepage "https://codemind.sh"
  version "{version}"
  license "MIT"

  on_macos do
    on_arm do
{source("macos-arm64")}
    end
    on_intel do
{source("macos-x64")}
    end
  end

  on_linux do
    on_arm do
{source("linux-arm64")}
    end
    on_intel do
{source("linux-x64")}
    end
  end

  def install
    # A self-contained program: the executable and its support folder must stay side by side.
    libexec.install "codemind", "_internal"
    bin.install_symlink libexec/"codemind"
  end

  test do
    assert_match version.to_s, shell_output("#{{bin}}/codemind --version")
  end
end
'''


if __name__ == "__main__":
    out = ROOT / "Formula" / "codemind.rb"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(formula().encode("utf-8"))
    print(out)
