# Commands

Every current `codemind` command. CodeMind is free and open source — there are no
paid, Pro, or Team commands. The AI-powered commands (`review`, `brief`,
`impact --ai`) are **BYOK**: set `ANTHROPIC_API_KEY` and you pay Anthropic directly.

Most commands accept a project path. Where it is a positional argument it defaults to
the current directory; where it is an option it is `--path/-p`.

| Command | Purpose |
|---------|---------|
| `init` | Initialize `.codemind/` in a project |
| `scan` | Parse the codebase → `graph.json` + docs |
| `status` | Project overview + graph stats |
| `watch` | File watcher only — keep the graph live |
| `serve` | MCP server + file watcher (for AI tools) |
| `connect` | Register CodeMind as an MCP server with AI tools |
| `query` | Query the graph (task / connections / impact / pattern) |
| `context` | Assemble a context bundle for an AI prompt |
| `show` | Print a generated knowledge file |
| `scaffold` | Generate code from the graph's best pattern |
| `decide` | Record a decision |
| `decisions` | List / show decision records |
| `note` | Append a quick note to `DECISIONS.md` |
| `check` | Health checks on the graph |
| `install-hook` | Install/remove the git pre-commit hook |
| `review` | AI architectural review (BYOK) |
| `brief` | AI onboarding brief (BYOK) |
| `impact` | Impact analysis (structural; `--ai` for risk read) |
| `support` | How to support the project (donation) |

---

## `init`

Initialize CodeMind in a project directory. No account, key or network needed.

```bash
codemind init [PATH]
```

| Option | Description |
|--------|-------------|
| `--name, -n` | Project name |
| `--yes, -y` | Skip prompts, use defaults (non-interactive) |
| `--connect / --no-connect` | Register CodeMind with Claude Code and Cursor for this project (asks first; default yes). Never touches Claude Desktop. |

## `scan`

Analyze the codebase and build/refresh `graph.json`, `ARCHITECTURE.md`, and
`modules/*.md`.

```bash
codemind scan [PATH]
```

| Option | Description |
|--------|-------------|
| `--ai` | Also send the source of unconnected files to Claude, with your own API key, to find missing connections. Off by default. |

Files that fail to parse are listed at the end of the scan.
Extra exclude patterns go under `scan.exclude` in `config.yml`.

## `status`

Show project status and graph statistics.

```bash
codemind status [PATH]
```

## `watch`

Watch for file changes and keep `graph.json` current (no MCP server). Monitors
`.java`, `.ts`, `.tsx`, and `.py` files.

```bash
codemind watch [--path/-p PATH]
```

## `serve`

Start the MCP server for AI tool integration (Claude Code, Cursor, etc.). Always
includes the file watcher, so the graph stays current on every save.

```bash
codemind serve [--path/-p PATH]
```

## `connect`

Register CodeMind as an MCP server with your AI coding tools (auto-detects Claude
Code, Cursor, Claude Desktop).

```bash
codemind connect [--path/-p PATH]
```

| Option | Description |
|--------|-------------|
| `--global, -g` | Register globally instead of at the project level |
| `--tool, -t` | Target one tool: `claude`, `cursor`, `claude_desktop` (default: all detected) |

## `query`

Query the knowledge graph — the CLI equivalent of the MCP tools.

```bash
codemind query "DESCRIPTION" [--path/-p PATH]
```

| Option | Description |
|--------|-------------|
| `--connections, -c` | Show connections for a specific component |
| `--impact, -i` | Show impact analysis for a specific component |
| `--pattern` | Show the best existing module pattern |

```bash
codemind query "send email on KPI drop"          # find components + gaps for a task
codemind query "" --connections KpiCalculationService
codemind query "" --impact ThresholdEvaluator
codemind query "" --pattern
```

## `context`

Assemble a context bundle for an AI coding tool from the graph.

```bash
codemind context "add user authentication"
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--clipboard, -c` | Copy the result to the clipboard |
| `--tokens, -t` | Max token budget (default 8000) |

## `show`

Print a generated knowledge file.

```bash
codemind show architecture      # ARCHITECTURE.md
codemind show <module-name>     # .codemind/modules/<name>.md
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |

## `scaffold`

Generate code that matches your project's existing pattern (learned from the graph).

```bash
codemind scaffold WHAT NAME
```

`WHAT` is one of: `module`, `service`, `api`, `component`.

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--dry-run, -d` | Preview without writing files |
| `--force, -f` | Overwrite existing files |

```bash
codemind scaffold service KpiAlert
codemind scaffold module Attendance          # full-stack: service+controller+entity+repository+test
codemind scaffold api ReportExport
codemind scaffold component UserProfile       # Angular service (.ts)
codemind scaffold service KpiAlert --dry-run
```

A task checklist is written to `.codemind/tasks/<name>.tasks.md`.

## `decide`

Record a decision. Interactive if you omit the arguments.

```bash
codemind decide "Add KPI alert email"
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--components, -c` | Comma-separated component names, e.g. `KpiAlertService,EmailService` |

## `decisions`

List or show decision records from `.codemind/decisions/`.

```bash
codemind decisions
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--limit, -n` | Number of decisions to list (default 5) |
| `--show, -s` | Show full content of a decision by filename or slug (partial match ok) |

## `note`

Append a quick annotation to `DECISIONS.md`.

```bash
codemind note "Switched email provider to SES"
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |

## `check`

Run health checks on the knowledge graph (naming, layering, patterns).

```bash
codemind check [--path/-p PATH]
```

| Option | Description |
|--------|-------------|
| `--quick` | Fast checks only (naming + layer violations) |
| `--pre-commit` | Git hook mode: exit 1 on errors |

## `install-hook`

Install (or remove) CodeMind as a git pre-commit hook. The hook runs
`codemind check --pre-commit` before every commit and blocks on health errors.

```bash
codemind install-hook
codemind install-hook --uninstall
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--uninstall` | Remove the pre-commit hook |

## `review` (BYOK)

AI architectural review — strengths, risks, recommendations, metrics — written to
`.codemind/REVIEW.md` and cached. Requires `ANTHROPIC_API_KEY`.

```bash
export ANTHROPIC_API_KEY=sk-ant-...
codemind review [--path/-p PATH] [--force/-f]
```

## `brief` (BYOK)

AI onboarding brief for new developers, generated from the graph → `.codemind/BRIEF.md`
(cached). Requires `ANTHROPIC_API_KEY`.

```bash
codemind brief [--path/-p PATH] [--force/-f]
```

## `impact`

Impact analysis — what breaks if a component changes. Structural BFS by default (no
API key needed); `--ai` adds a Claude risk assessment (BYOK).

```bash
codemind impact ThresholdEvaluator
codemind impact ThresholdEvaluator --ai
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--ai` | Add AI risk assessment (requires `ANTHROPIC_API_KEY`) |

## `support`

Show how to support CodeMind. It's free and open source; donations are optional and
gentle — never a paywall.

```bash
codemind support
```

---

## MCP tools

When connected via `codemind serve`, AI tools get eleven structural query tools:
`get_connections`, `impact_analysis`, `find_components`, `find_for_task`,
`get_pattern`, `record_decision`, `get_decisions`, `trace_request`, `enrich_node`,
`index_file`, `add_component`. See the project README for details.
