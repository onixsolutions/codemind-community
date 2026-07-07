# Getting Started

CodeMind gives your project a **living knowledge graph** — a precise, always-current
map of your components and how they connect (injects, calls, extends, implements,
frontend→backend). It lives inside your project as `.codemind/` (like `.git/`), stays
entirely on your machine, and exposes structural facts to AI coding tools (Claude Code,
Cursor) over MCP.

CodeMind is **free and open source (MIT)**. No account, no credit card, works offline.
AI-powered commands are **BYOK** — you bring your own `ANTHROPIC_API_KEY` and pay
Anthropic directly.

---

## 1. Install

```bash
pip install -U codemind-sh
```

The package is `codemind-sh`; the command is `codemind`.

```bash
codemind --version    # 0.2.0
```

---

## 2. Initialize — `codemind init`

Run this at the root of your project:

```bash
cd your-project
codemind init
```

What it does:
- Creates the `.codemind/` directory (config, knowledge files, templates).
- On first ever run, sets up a **free anonymous install identity**. This is
  best-effort and **offline-safe** — if the network is unavailable, init still
  succeeds and writes everything locally.
- **Email is optional.** You are asked once, with an easy skip (just press Enter).
  Email is only used to recover your install key; nothing is required.
- Auto-detects your tech stack and offers to record it.
- Auto-connects any detected AI tools (Claude Code, Cursor, Claude Desktop) via MCP.

Non-interactive (CI, scripts):

```bash
codemind init --yes          # accept all defaults, no prompts
codemind init --name MyApp   # set the project name explicitly
```

After init you will see a `.codemind/config.yml` and the next-step hints.

---

## 3. Build the graph — `codemind scan`

```bash
codemind scan
```

This parses your Java, TypeScript, and Python source, extracts components and their
typed connections, and writes:

- `.codemind/graph.json` — the living knowledge graph (source of truth)
- `.codemind/ARCHITECTURE.md` — system overview generated from the graph
- `.codemind/modules/*.md` — per-domain deep docs

For fullstack projects, `scan` also detects frontend→backend HTTP connections
(Angular `HttpClient` → Spring `@RequestMapping`) and records them as `cross_layer`
edges.

Check the result:

```bash
codemind status
```

---

## 4. Connect to Claude Code / Cursor — `codemind connect`

`codemind init` already auto-connects detected tools. To (re)register explicitly:

```bash
codemind connect                 # auto-detect and register all found tools
codemind connect --tool claude   # Claude Code only
codemind connect --tool cursor   # Cursor only
codemind connect --global        # write global config instead of project-level
```

Where the MCP registration is written:
- **Claude Code** → `.mcp.json` at the project root (or `~/.claude.json` with `--global`)
- **Cursor** → `.cursor/mcp.json` (or `~/.cursor/mcp.json` with `--global`)
- **Claude Desktop** → `claude_desktop_config.json`

The registered server keeps the graph live: it runs `codemind serve`, which starts the
MCP server **and** a file watcher, so every save patches `graph.json` and the AI never
sees stale data.

To run the server manually (usually your AI tool launches it for you):

```bash
codemind serve
```

---

## 5. First queries

Once connected, your AI tool can call CodeMind's MCP tools directly. You can also query
from the CLI:

```bash
# What does a task touch, and what's missing?
codemind query "send email when a KPI drops"

# Who/what connects to a component?
codemind query "" --connections KpiCalculationService

# What breaks if I change this?
codemind query "" --impact ThresholdEvaluator

# Show the best existing full-stack pattern to copy
codemind query "" --pattern
```

Read the generated docs:

```bash
codemind show architecture
codemind show kpi              # a module name from .codemind/modules/
```

---

## 6. Optional: AI commands (BYOK)

A few commands call Claude for extra insight. Set your own key first:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
codemind review        # architectural review → .codemind/REVIEW.md
codemind brief         # onboarding brief → .codemind/BRIEF.md
codemind impact ThresholdEvaluator --ai   # structural impact + AI risk read
```

You pay Anthropic directly; CodeMind never charges for or proxies AI.

---

## Enjoying CodeMind?

It's free and open source. If it saves you time, a small donation keeps it going:

```bash
codemind support
```

Or directly: https://paypal.me/alkahtam — and a GitHub star helps others find it.

See also: [commands.md](commands.md) · [configuration.md](configuration.md)
