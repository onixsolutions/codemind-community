# Starts the CodeMind MCP server on Windows. Same order of preference as the POSIX launcher
# next to this file: $env:CODEMIND_BIN, the program downloaded earlier, `codemind` on PATH,
# a one-time verified download, then uvx / pipx.
# stdout belongs to the MCP protocol, so every message here goes to stderr.
param([string]$ProjectDir = (Get-Location).Path)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$Version = "0.8.0"
$Package = "codemind-sh>=$Version"
$Releases = if ($env:CODEMIND_RELEASE_URL) { $env:CODEMIND_RELEASE_URL } else { "https://github.com/onixsolutions/codemind-community/releases/download" }
$Data = if ($env:CLAUDE_PLUGIN_DATA) { $env:CLAUDE_PLUGIN_DATA } else { Join-Path $HOME ".codemind\plugin" }
$Cached = Join-Path $Data "bin\$Version\codemind\codemind.exe"

function Say([string]$Message) { [Console]::Error.WriteLine("codemind-mcp: $Message") }

function Start-Server([string]$Exe, [string[]]$Prefix) {
    & $Exe @Prefix serve --path $ProjectDir
    exit $LASTEXITCODE
}

function Get-Binary {
    $name = "codemind-$Version-windows-x64.tar.gz"
    $sums = Join-Path $PSScriptRoot "checksums.txt"
    if (-not (Test-Path $sums)) { return $false }
    $line = Get-Content $sums | Where-Object { $_ -match "^[0-9a-f]{64}  $([regex]::Escape($name))$" } | Select-Object -First 1
    if (-not $line) { return $false }
    $want = $line.Substring(0, 64)
    # Use the tar that ships with Windows. A GNU tar earlier on PATH (Git Bash) reads "C:\..."
    # as a remote host name and fails.
    $tar = Join-Path $env:SystemRoot "System32\tar.exe"
    if (-not (Test-Path $tar)) { return $false }

    $tmp = Join-Path $Data ("bin\.download." + [guid]::NewGuid().ToString("N"))
    try {
        New-Item -ItemType Directory -Force -Path (Join-Path $tmp "out") | Out-Null
        Say "downloading CodeMind $Version for windows-x64 (one time)..."
        $archive = Join-Path $tmp $name
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -UseBasicParsing -Uri "$Releases/v$Version/$name" -OutFile $archive
        # .NET directly: Get-FileHash is unavailable when Windows PowerShell is started from
        # PowerShell 7, which hands it the wrong module path.
        $sha = [System.Security.Cryptography.SHA256]::Create()
        $stream = [System.IO.File]::OpenRead($archive)
        try { $got = ([System.BitConverter]::ToString($sha.ComputeHash($stream))).Replace("-", "").ToLower() }
        finally { $stream.Dispose(); $sha.Dispose() }
        if ($got -ne $want) {
            Say "checksum mismatch for $name; not using it."
            return $false
        }
        & $tar -xzf $archive -C (Join-Path $tmp "out") 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) { return $false }
        # Keep it only if it runs on this machine; otherwise fall through to uvx / pipx.
        & (Join-Path $tmp "out\codemind\codemind.exe") --version 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Say "the prebuilt program does not run on this system; trying other ways."
            return $false
        }
        $final = Join-Path $Data "bin\$Version"
        # Another session may have finished first; either copy is fine.
        if (-not (Test-Path $final)) {
            try { Move-Item (Join-Path $tmp "out") $final } catch { }
        }
        if (-not (Test-Path $Cached)) { return $false }
        Get-ChildItem (Join-Path $Data "bin") -Force | Where-Object { $_.Name -ne $Version -and $_.Name -notlike ".download.*" } |
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
        return $true
    } catch {
        Say "download failed: $($_.Exception.Message)"
        return $false
    } finally {
        Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    }
}

if ($env:CODEMIND_BIN) { Start-Server $env:CODEMIND_BIN @() }

if (Test-Path $Cached) { Start-Server $Cached @() }

if (Get-Command codemind -ErrorAction SilentlyContinue) {
    $installed = $null
    try {
        $text = (& codemind --version 2>$null | Out-String)
        if ($text -match "v(\d+(\.\d+)+)") { $installed = $Matches[1] }
    } catch { }
    if ($installed -and ([version]$installed -ge [version]$Version)) { Start-Server "codemind" @() }
    Say "found CodeMind $installed on PATH, need $Version or newer."
}

if (Get-Binary) { Start-Server $Cached @() }

if (Get-Command uvx -ErrorAction SilentlyContinue) { Start-Server "uvx" @("--from", $Package, "codemind") }
if (Get-Command pipx -ErrorAction SilentlyContinue) { Start-Server "pipx" @("run", "--spec", $Package, "codemind") }

Say "could not start CodeMind. Install it one of these ways, then restart Claude Code:"
Say "  npm install -g codemind-sh     (needs Node.js)"
Say "  pip install -U codemind-sh     (needs Python 3.11+)"
exit 1
