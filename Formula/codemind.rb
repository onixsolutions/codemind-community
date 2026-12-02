# Written by packaging/build_formula.py. Do not edit by hand.
class Codemind < Formula
  desc "Local knowledge graph of your codebase for AI coding tools (MCP)"
  homepage "https://codemind.sh"
  version "0.5.1"
  license "MIT"

  on_macos do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.5.1/codemind-0.5.1-macos-arm64.tar.gz"
      sha256 "5e593e00f755143e33e1b4af3152b0d261d7a997673abb652372f9ff037eb99c"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.5.1/codemind-0.5.1-macos-x64.tar.gz"
      sha256 "abc49c211ec326dfa51432ec604dc5e5e36f36cb9bb3c96345d457ac72287053"
    end
  end

  on_linux do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.5.1/codemind-0.5.1-linux-arm64.tar.gz"
      sha256 "b96cf329aaec38b32742dd4b81b6e4a164adee60dc72d2cce8af4f7814487875"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.5.1/codemind-0.5.1-linux-x64.tar.gz"
      sha256 "7e388e6563f6bd20e3a95fb4d7620d6140820eb54aadc3b4bde3b63527ea630c"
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
