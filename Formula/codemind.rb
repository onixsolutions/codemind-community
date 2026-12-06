# Written by packaging/build_formula.py. Do not edit by hand.
class Codemind < Formula
  desc "Local knowledge graph of your codebase for AI coding tools (MCP)"
  homepage "https://codemind.sh"
  version "0.6.0"
  license "MIT"

  on_macos do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.6.0/codemind-0.6.0-macos-arm64.tar.gz"
      sha256 "cd5033e433e1dea19578c4841bd106cec2eae7b3f3c62be9b30b34547635bf00"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.6.0/codemind-0.6.0-macos-x64.tar.gz"
      sha256 "6163343ee5a1b924be6469ad46d0c439d1ed8fc6370863eacbc6230c801afc7f"
    end
  end

  on_linux do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.6.0/codemind-0.6.0-linux-arm64.tar.gz"
      sha256 "20a3ac8e25fb9c08d01df42ebc038a261c6da61f744cbe1837584ff0476ccee7"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.6.0/codemind-0.6.0-linux-x64.tar.gz"
      sha256 "0271577e3a1766aecd74bc987f47a59802919631ddb6ce5fa6c47a7afbf1eeff"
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
