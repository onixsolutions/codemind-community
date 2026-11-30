# Written by packaging/build_formula.py. Do not edit by hand.
class Codemind < Formula
  desc "Local knowledge graph of your codebase for AI coding tools (MCP)"
  homepage "https://codemind.sh"
  version "0.4.1"
  license "MIT"

  on_macos do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.4.1/codemind-0.4.1-macos-arm64.tar.gz"
      sha256 "f3c22fc2c8dd70b237bd3777631c840835ec86b4e25518ef4f7eae329d889693"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.4.1/codemind-0.4.1-macos-x64.tar.gz"
      sha256 "cdc1ac0d8b30c70ec518c3b1e57b7b75441067eb070d8efa4d01ad4d886b94bb"
    end
  end

  on_linux do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.4.1/codemind-0.4.1-linux-arm64.tar.gz"
      sha256 "3ce029fa06f944cdda61c128d7fc9b6116703e3c21d100dc9d3ac22ca51dbc09"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.4.1/codemind-0.4.1-linux-x64.tar.gz"
      sha256 "4bb20e750e41d485facb35407292cda9d2417d91f4db19dd0e642db26ae33d1c"
    end
  end

  def install
    # A self-contained program: the executable and its support folder must stay side by side.
    libexec.install "codemind", "_internal"
    bin.install_symlink libexec/"codemind"
  end

  test do
    assert_match version.to_s, shell_output("#{bin}/codemind --version")
  end
end
