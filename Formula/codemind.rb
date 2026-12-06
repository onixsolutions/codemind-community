# Written by packaging/build_formula.py. Do not edit by hand.
class Codemind < Formula
  desc "Local knowledge graph of your codebase for AI coding tools (MCP)"
  homepage "https://codemind.sh"
  version "0.7.0"
  license "MIT"

  on_macos do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.7.0/codemind-0.7.0-macos-arm64.tar.gz"
      sha256 "e5897c75bf2d79d25a8301bd4d3b887af328980b5a04d02834dcc0a5fe1663a0"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.7.0/codemind-0.7.0-macos-x64.tar.gz"
      sha256 "ab3bdd97f33797b1a9c5c5bd75e526a50988084b08d9ed4a87c758d8ff881b05"
    end
  end

  on_linux do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.7.0/codemind-0.7.0-linux-arm64.tar.gz"
      sha256 "b60bea9de08386bcfc3d9b922203ee0d189d4aa517d034faf1ef586dfebe5ecc"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.7.0/codemind-0.7.0-linux-x64.tar.gz"
      sha256 "df5183b727a07c31c860357f08350ab9ec1a5e33ccfff349fecac24784e6e919"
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
