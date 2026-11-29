# Configuration

CodeMind keeps everything on your machine. There are two locations:

- **Per-project:** `.codemind/` inside each project (config, graph, generated docs).
- **Per-user:** `~/.codemind/state.json` (one flag, so the donation note shows only once).

---

## `.codemind/config.yml`

Created by `codemind init`, this is human-readable YAML. Example:

```yaml
project:
  name: KPI System
  description: Faculty KPI performance platform
  version: 1.0.0

tech_stack:
  backend:
    language: java
    framework: Spring Boot
    version: "3.2"
    build_tool: maven
  frontend:
    language: typescript
    framework: Angular
    version: "18"
  database:
    type: oracle
    version: "19c"
  auth:
    provider: keycloak

conventions:
  api_prefix: /api/v1
  package_base: net.onixsolutions.kpi
  test_suffix: Test
  i18n_languages: [en]

ai:
  provider: anthropic
  model: claude-haiku-4-5          # model used by every AI feature
  api_key_env: ANTHROPIC_API_KEY   # environment variable that holds your key
  enrich: false                    # true = `scan` also runs AI enrichment (see below)
  max_tokens_per_analysis: 4096
  context_token_budget: 8000

scan:
  include:
    - "src/**"
    - "*.xml"
    - "*.yml"
    - "*.json"
  exclude:
    - "node_modules/**"
    - "target/**"
    - "dist/**"
    - ".git/**"
    - "__pycache__/**"
    - ".venv/**"
    - "*.min.js"
    - "*.min.css"

mcp:
  enabled: true
  port: 3333
  host: 127.0.0.1

# Only written for fullstack monorepos:
structure:
  project_type: fullstack       # "single" | "fullstack"
  frontend_path: frontend/
  backend_path: backend/
```

### Sections

- **`project`** — name, description and version.
- **`tech_stack`** — auto-detected at `init`; used by scaffold templates and docs.
- **`conventions`** — naming and API conventions the scaffold engine follows.
- **`ai`** — model settings for the optional AI commands (see BYOK below).
- **`scan`** — which paths to include/exclude when building the graph.
- **`mcp`** — local MCP server settings (localhost only).
- **`structure`** — present only for fullstack monorepos with separate frontend/backend
  folders; drives cross-layer routing.

### Include / exclude lists

`scan.include` and `scan.exclude` are glob patterns. Edit `exclude` to skip generated
or vendored code (the defaults already cover `node_modules`, `target`, `dist`,
`__pycache__`, `.venv`, and minified assets). The file watcher additionally ignores
`.d.ts` TypeScript declaration files (compiler output).

---

## `~/.codemind/` (per-user)

One file, `state.json`, holding a single flag so the one-time donation note after your
first `init` is never shown again. No account, no key, no identifier. You can delete
it at any time.

---

## AI — bring your own key (BYOK)

The AI commands (`review`, `brief`, `impact --ai`) call Claude with **your own**
Anthropic API key. CodeMind never charges for or proxies AI — you pay Anthropic
directly. Set the key in your environment:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

The variable name and the model come from the `ai` section of `config.yml`
(`ai.api_key_env`, `ai.model`). Without a key, everything else — `init`, `scan`,
`query`, `scaffold`, `check`, MCP tools — works normally.

### What AI features send, and when

Nothing is sent unless you run one of these:

| You run | What goes to Anthropic |
|---------|------------------------|
| `codemind review`, `codemind brief`, `codemind impact X --ai` | A summary of the graph (component names, types, connections). No source code. |
| `codemind scan --ai`, or `scan` with `ai.enrich: true` | The source of files the parsers found no connections for, and samples of files in languages without a parser, truncated. |

Having `ANTHROPIC_API_KEY` set does not, by itself, send anything. Inside Claude Code
or Cursor you do not need a key at all: the assistant you are already using can read
an unconnected file and record what it finds with the `index_file`, `add_component`
and `enrich_node` tools.

---

## Privacy

- Everything stays on your machine. No cloud database, no telemetry.
- `graph.json` and `config.yml` are plain, git-diffable files you can commit or ignore.
- CodeMind makes no network calls of its own: no telemetry, no update check, no
  account. The only traffic is to Anthropic, with your key, when you run an AI
  feature listed above.
