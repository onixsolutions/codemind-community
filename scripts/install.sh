#!/bin/sh
# Installs the prebuilt CodeMind program. No Python needed.
#
#   curl -fsSL https://codemind.sh/install.sh | sh
#
# Environment:
#   CODEMIND_VERSION   version to install (default: the latest release)
#   CODEMIND_HOME      where versions are kept (default: ~/.codemind)
#   CODEMIND_BIN_DIR   where the `codemind` command is linked (default: ~/.local/bin)
set -eu

REPO="onixsolutions/codemind-community"
HOME_DIR="${CODEMIND_HOME:-$HOME/.codemind}"
BIN_DIR="${CODEMIND_BIN_DIR:-$HOME/.local/bin}"

fail() { echo "install: $*" >&2; exit 1; }

case "$(uname -s)" in
    Darwin) os="macos" ;;
    Linux) os="linux" ;;
    *) fail "unsupported system $(uname -s). On Windows use: npm install -g codemind-sh" ;;
esac
case "$(uname -m)" in
    x86_64|amd64) arch="x64" ;;
    arm64|aarch64) arch="arm64" ;;
    *) fail "unsupported processor $(uname -m). Try: pip install codemind-sh" ;;
esac
if [ "$os" = "linux" ] && ! (ldd --version 2>&1 | grep -qi -E 'glibc|gnu libc'); then
    fail "this Linux does not use glibc (Alpine?). Use: pip install codemind-sh"
fi

if command -v curl >/dev/null 2>&1; then
    fetch() { curl -fsSL "$1" -o "$2"; }
    latest_tag() { curl -fsSLI -o /dev/null -w '%{url_effective}' "$1" | sed -n 's|.*/tag/v||p'; }
elif command -v wget >/dev/null 2>&1; then
    fetch() { wget -q "$1" -O "$2"; }
    latest_tag() { wget -q -S --spider "$1" 2>&1 | sed -n 's|.*[Ll]ocation:.*/tag/v||p' | tr -d '\r' | tail -n 1; }
else
    fail "need curl or wget"
fi

version="${CODEMIND_VERSION:-}"
if [ -z "$version" ]; then
    # The "latest" page redirects to the newest tag; no API call, so no rate limit.
    version="$(latest_tag "https://github.com/$REPO/releases/latest")"
    [ -n "$version" ] || fail "could not find the latest release; set CODEMIND_VERSION"
fi

name="codemind-$version-$os-$arch.tar.gz"
url="https://github.com/$REPO/releases/download/v$version/$name"
dest="$HOME_DIR/versions/$version"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

echo "Downloading CodeMind $version for $os $arch..."
fetch "$url" "$tmp/$name" || fail "download failed: $url"
fetch "$url.sha256" "$tmp/$name.sha256" || fail "download failed: $url.sha256"

want="$(cut -d' ' -f1 "$tmp/$name.sha256")"
if command -v sha256sum >/dev/null 2>&1; then
    got="$(sha256sum "$tmp/$name" | cut -d' ' -f1)"
else
    got="$(shasum -a 256 "$tmp/$name" | cut -d' ' -f1)"
fi
[ "$want" = "$got" ] || fail "checksum mismatch for $name"

rm -rf "$dest"
mkdir -p "$dest" "$BIN_DIR"
tar -xzf "$tmp/$name" -C "$dest"
ln -sf "$dest/codemind/codemind" "$BIN_DIR/codemind"

echo "Preparing (the first start can take a little while)..."
"$BIN_DIR/codemind" --version

case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) echo "Add this to your shell profile:  export PATH=\"$BIN_DIR:\$PATH\"" ;;
esac
echo "Installed. Run 'codemind --help' to get started."
