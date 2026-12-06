# CLAUDE.md — CodeMind

CodeMind is a local-first CLI that builds a knowledge graph of a codebase (`.codemind/graph.json`)
and serves it to AI coding tools through 12 MCP tools. Free and open source (MIT).

## Principles (do not break these)

1. **Local-first.** Nothing leaves the user's machine unless they explicitly ask for an AI feature
   with their own key. No telemetry, no accounts, no server.
2. **`graph.json` is the source of truth.** Human-readable and git-diffable.
3. **Zero infrastructure.** No Docker, no database process, no service to run.
4. **Works offline.** The Claude API is optional; graph build and MCP tools need no network.
5. **Tool-agnostic.** Anything that speaks MCP can use it.
6. **Facts, not heuristics.** If the graph knows `A injects B`, report that. Do not score or guess.

## Layout

| Path | Purpose |
|------|---------|
| `codemind/cli.py` | All Typer commands |
| `codemind/core/` | `CodeGraph`, `GraphNode`, `GraphEdge`, project and config |
| `codemind/parser/` | tree-sitter parsers (Java, TypeScript, Python) producing nodes and typed edges |
| `codemind/router/` | Frontend HTTP call to backend route matching (`cross_layer` edges) |
| `codemind/graph/` | Build, incremental rebuild, atomic store, queries |
| `codemind/watcher/` | File watcher that patches the graph on save |
| `codemind/mcp/` | MCP stdio server, the 13 tools (6 listed by default), tool registration for AI clients |
| `codemind/scaffold/`, `knowledge/`, `health/`, `ai/` | Code generation, generated docs, checks, optional AI features |
| `tests/` | One test package per module |
| `plugin/` | The Claude Code plugin `codemind`: manifest, skills, commands, and `bin/` launchers that fetch the standalone program |
| `packaging/` | Standalone program build (PyInstaller), npm package assembly, Homebrew formula generator, end-to-end tests |
| `npm/`, `Formula/`, `scripts/install.sh` | npm launcher package, Homebrew formula (generated), install script |

## Working here

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[all]" pytest pytest-cov ruff
pytest -q                 # must stay green
ruff check codemind tests # must stay clean
bash scripts/check-no-internal-details.sh
```

- Python 3.11+, type hints everywhere, Google-style docstrings, line length 100.
- `pathlib.Path` for paths; explicit UTF-8 for file I/O; atomic writes (temp file, then `replace()`).
- Never write outside `.codemind/` without the user asking.
- Tests never make real network or API calls.
- User-facing output goes through Rich; `serve` must keep stdout clean for the MCP protocol.
- Tests must pass on Linux, macOS and Windows. Paths stored in the graph always use forward slashes.
- Files in `plugin/bin/` are what users run: keep the POSIX launcher, the `.cmd` and the `.ps1`
  in step, and keep `.gitattributes` to rules the plugin directory accepts (`eol=lf`, or `-text`).

## Releasing

A tag `vX.Y.Z` on `main` runs `.github/workflows/publish.yml`: tests, the five standalone programs,
then PyPI, the GitHub Release and npm (trusted publishing, no stored tokens). The plugin and the
Homebrew formula point at a published release, so they move afterwards:
`python packaging/after_release.py X.Y.Z`, then let "Plugin against the release" and
"Homebrew formula" pass before merging. `Formula/codemind.rb` is generated; do not edit it by hand.

## Adding things

- **MCP tool:** implement in `mcp/tools.py`, register in `_TOOLS` and `call_tool()` in
  `mcp/server.py`, add tests in `tests/test_mcp/`, document in the README.
- **Language:** parser in `parser/`, extension in `parser/registry.py` and the watcher's
  `_WATCH_EXTS`, router support if it is a web stack, tests.
