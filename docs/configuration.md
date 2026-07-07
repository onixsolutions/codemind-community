# Configuration

CodeMind keeps everything on your machine. There are two locations:

- **Per-project:** `.codemind/` inside each project (config, graph, generated docs).
- **Per-user:** `~/.codemind/` (a small anonymous install identity — no project data).

---

## `.codemind/config.yml`

Created by `codemind init`, this is human-readable YAML. Example:

```yaml
project:
  name: KPI System
  description: Faculty KPI performance platform
  version: 1.0.0
  id: 3f2b8c1a-...           # auto-generated UUID identifying this project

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
  model: claude-sonnet-4-5-20250929
  api_key_env: CLAUDE_API_KEY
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

- **`project`** — name, description, version, and a stable `id` (UUID). The `id` is
  generated on first save; keep it — re-init preserves it.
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

A small user-level directory, independent of any project:

- `license.yml` — an **anonymous install identity** (an install key plus an optional
  email). CodeMind is free; nothing is gated on this. It exists only so an install can
  be recognized and, if you opted in with an email, recovered. It is created
  best-effort and works fully offline.
- `pricing.json` / `state.json` — cached donation/config info and one-time UI flags
  (e.g. so the donation note is shown only once, ever).

You can delete `~/.codemind/` at any time; it is re-created on the next run.

---

## AI — bring your own key (BYOK)

The AI commands (`review`, `brief`, `impact --ai`) call Claude with **your own**
Anthropic API key. CodeMind never charges for or proxies AI — you pay Anthropic
directly. Set the key in your environment:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

`ANTHROPIC_API_KEY` is the variable the CLI reads. (The `ai.api_key_env` field in
`config.yml` is informational; the AI commands look up `ANTHROPIC_API_KEY`.) Without a
key, everything else — `init`, `scan`, `query`, `scaffold`, `check`, MCP tools — works
normally.

---

## Privacy

- Everything stays on your machine. No cloud database, no telemetry.
- `graph.json` and `config.yml` are plain, git-diffable files you can commit or ignore.
- The only network call is a best-effort, non-blocking anonymous install ping (and the
  optional donation-config fetch) — both fail silently offline.
