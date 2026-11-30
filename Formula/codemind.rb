# Written by packaging/build_formula.py. Do not edit by hand.
class Codemind < Formula
  desc "Local knowledge graph of your codebase for AI coding tools (MCP)"
  homepage "https://codemind.sh"
  version "0.5.0"
  license "MIT"

  on_macos do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.5.0/codemind-0.5.0-macos-arm64.tar.gz"
      sha256 "c0ca0ea8ce35026b7d85c06cf897712b0c8b7792eec98b9c1f0a004ce97ada41"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.5.0/codemind-0.5.0-macos-x64.tar.gz"
      sha256 "7cfa2ec620c3249519003267b75c37fde2cbe141273fd00134e896a5a9d6c9d7"
    end
  end

  on_linux do
    on_arm do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.5.0/codemind-0.5.0-linux-arm64.tar.gz"
      sha256 "0d0ff0d2064f8003f8811a2facf8051fdedf36dbaed18a34ba588dc6851463b9"
    end
    on_intel do
      url "https://github.com/onixsolutions/codemind-community/releases/download/v0.5.0/codemind-0.5.0-linux-x64.tar.gz"
      sha256 "5d1919b05279d20d6ed582a213694b32ea9f95e621a31efca4443751786d3319"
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
