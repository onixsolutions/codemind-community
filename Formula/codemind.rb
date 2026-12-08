# Written by packaging/build_formula.py. Do not edit by hand.
class Codemind < Formula
  desc "Local knowledge graph of your codebase for AI coding tools (MCP)"
  homepage "https://codemind.sh"
  version "0.8.0"
  license "MIT"

  on_macos do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.8.0/codemind-0.8.0-macos-arm64.tar.gz"
      sha256 "22735668610cee8f4ffde3b8dab5ca268e9d53320d68524f46adec6653330eef"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.8.0/codemind-0.8.0-macos-x64.tar.gz"
      sha256 "967bc5d38c3349ea13fc318bb29d6d54db5874d4c5d18205bcf7e383753a40c5"
    end
  end

  on_linux do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.8.0/codemind-0.8.0-linux-arm64.tar.gz"
      sha256 "3c1e6924d2a9364633ede2b90fd3ac2fa4c708138456ca032c96c652ff2b07d9"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.8.0/codemind-0.8.0-linux-x64.tar.gz"
      sha256 "ab48c2d7fdf5803360ad29d38d229a041945499cfe4971276971ff80c6985ab7"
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
