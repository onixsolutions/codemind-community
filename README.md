# CodeMind

[![CI](https://github.com/onixsolutions/codemind-community/actions/workflows/ci.yml/badge.svg)](https://github.com/onixsolutions/codemind-community/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/codemind-sh)](https://pypi.org/project/codemind-sh/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**Your codebase finally knows what connects to what — and it never leaves your machine.**

CodeMind is a local-first knowledge graph for software projects. It lives inside your project as `.codemind/` (like `.git/`) and builds an always-current graph of every component and every typed connection: what injects, calls, extends and implements what, and which frontend code calls which backend endpoint. Java, TypeScript and Python are parsed natively.

With the graph you can:

- **See it:** `codemind view` opens an interactive map in your browser. Click any link to see the code that created it, with file and line, and click a location to open it in your editor.
- **Find what is broken:** `codemind issues` lists frontend calls no backend route serves, HTTP method mismatches, duplicate routes and circular injection, each with a suggested fix.
- **Follow a request:** the page's Flow view lays out what a request passes through, from the UI component to the entity, and `codemind path A B` shows the shortest chain of links between any two components, with the evidence for each.
- **Plan improvements:** `codemind refactor` gives an ordered refactoring plan: cycles to cut, unused dependencies, controllers that use repositories, classes doing several jobs.
- **Give your AI assistant structure:** six MCP tools let Claude Code, Cursor and other MCP clients ask *"what depends on X?"*, *"what breaks if I change Y?"* and *"which Angular service calls `/api/offers`?"* and get answers from the graph.

Everything runs on your machine. No account, no telemetry, no paid plan; MIT licensed.

![The CodeMind graph page on Apache StreamPipes](https://codemind.sh/graph-page.jpg)

## Claude Code plugin (easiest)

In Claude Code:

```
/plugin marketplace add onixsolutions/codemind-community
/plugin install codemind@onixsolutions
```

On Claude Code 2.1.275 or later, one step does both:

```
/plugin install codemind --marketplace onixsolutions/codemind-community
```

Open any project and ask a structural question — "what breaks if I change
`DeptService`?", "which component calls `/api/offers`?". There is no `init` or `scan`
to run: the project is indexed in the background the first time, and the graph stays
current as you save files. The plugin also adds `/codemind:impact`,
`/codemind:trace`, `/codemind:scan` and `/codemind:status`.

Nothing else needs to be installed. The first time it starts, the plugin downloads the
CodeMind program for your system (about 25 MB, macOS, Linux and Windows) from this
repository's GitHub Release and checks it against the SHA-256 checksum shipped inside the
plugin. If you already have a new-enough `codemind` on your PATH it uses that instead;
[`uv`](https://docs.astral.sh/uv/) and `pipx` are fallbacks. On an older machine the very
first start can take longer than Claude Code waits; if the tools are missing, run `/mcp`
and reconnect `codemind` once.

## Quick Start (CLI, any AI tool)

Pick one. Only the last needs Python.

```bash
npx codemind-sh --help                             # Node.js; or: npm install -g codemind-sh
curl -fsSL https://codemind.sh/install.sh | sh     # macOS and Linux, nothing else needed
pip install codemind-sh                            # Python 3.11+
```

With Homebrew (macOS and Linux):

```bash
brew install onixsolutions/tap/codemind
```

```bash

cd your-project/
codemind init
codemind scan
```

```
✓ graph.json built

  Graph summary
    Components (nodes): 428
    Connections (edges): 1,138
    Cross-layer (frontend→backend): 20
    Languages: java, typescript
    Types: 118 interface, 92 class, 69 service, 44 component,
           23 controller, 20 repository, 19 entity, 24 enum ...
```

That's it. Your project now has a living knowledge graph.

## Use With Claude Code, Cursor, or Claude Desktop (MCP)

`codemind init` automatically registers CodeMind with every AI coding tool it detects on your machine. No manual config editing required.

If you need to re-register later (e.g. after installing a new tool):

```bash
codemind connect              # auto-detect and register all installed AI tools
codemind connect --tool claude  # Claude Code only
codemind connect --global     # write to global config instead of project-level
```

This creates `.mcp.json` at your project root (the format Claude Code requires):

```json
{
  "mcpServers": {
    "codemind": {
      "command": "/path/to/codemind",
      "args": ["serve", "--path", "/absolute/path/to/your/project"]
    }
  }
}
```

`codemind serve` always includes the file watcher — graph.json is kept current on every save so the AI always answers with structural facts, never stale data.

## Finding problems: `codemind issues`

CodeMind checks the graph for problems and gives each one its location and a suggested fix:

- **Frontend calls that no backend route serves** (an endpoint that was removed, renamed or never
  built), with "did you mean" when a close route exists.
- **HTTP method mismatches** (the frontend sends DELETE, the route only takes GET), which fail with
  405.
- **Two handlers for the same route**, which Spring refuses at startup.
- **Circular injection** between Spring or Angular beans (both fail on it).
- **Controllers no frontend code calls** (shown with `--all`, since another client may use them).

```bash
codemind issues          # problems, with file:line and a fix for each
codemind issues --json   # the same for scripts
codemind issues --fail-on warning   # for CI: exit 1 if a warning or error is not marked as known
```

Decided about a finding (the endpoint is planned, another service serves it)? Mark it as known
and it stops coming up: `codemind issues --ignore "<key>" --reason "planned"`. Each finding
prints its key, which stays the same from scan to scan. The list lives in `.codemind/ignore.yml`,
a plain file to commit; `--all` shows what is hidden, and `codemind refactor` and the
`find_issues` tool respect the same file. See [docs/commands.md](docs/commands.md#issues).

CodeMind reads code without running it. A finding marked **check** depends on something it could
not read; the output says what, so a clean list is never mistaken for proof. In `codemind view`
the Issues button lists the same findings on the graph, each with a **Copy fix request** button:
paste it into Claude Code to make the change. Claude can also ask for them itself through the
`find_issues` tool.

## A refactoring plan: `codemind refactor`

Separate from issues (things that are broken), CodeMind suggests how to improve the way
components are connected, as an ordered plan. Each suggestion says why, lists the steps, shows
the evidence (file:line) and names the components to check afterwards:

1. **Cycles**, with the lightest link to cut and the exact calls it carries.
2. **Dependencies that are injected but never used.**
3. **Controllers that use repositories**, pointing at the service that should own the work
   (preferably one the controller already injects).
4. **A repository used from another module**, although its own module has a service for it:
   the calls each outside class makes, and the service to ask instead. Lookups only are marked
   as the mild form.
5. **Two modules that depend on each other**, with the lighter direction to cut and each link
   in it.
6. **UI components that make HTTP calls themselves**, pointing at the service that already calls
   that API.
7. **Classes doing several jobs:** when a class has many dependencies and its methods fall into
   groups that use different ones, CodeMind lists the groups and where each could move.

```bash
codemind refactor          # the plan, in the order to do it
codemind refactor --json
```

A module is a Java feature package: a class's package without trailing layer folders such as
`service` or `repository`, so `shop.orders.service` and `shop.orders.repository` are both
`shop.orders`. A project laid out by layer only is one module and gets neither module
suggestion. How a class uses its dependencies is read for Java and TypeScript; the plan ends
with a "Not checked" list of what it could not look at, so a short plan is not read as a clean
one.

Only what the graph shows is suggested; naming, method length and style are left to you. In
`codemind view` the Refactor button shows the plan on the graph with a **Copy refactor request**
button for each step, and assistants get it through `find_issues(refactor=true)`.

A graph scanned before 0.6.0 does not record how dependencies are used, so most of the plan
cannot be worked out. The command, the page (a banner) and the tool all say so and ask for
`codemind scan`, rather than showing a short list.

## Live requests of a Java backend: `codemind trace`

For development, not production. `codemind trace` shows real requests of a Java backend you run
on your computer, on the same graph page: the endpoint hit and its status, the controller,
service and repository methods that ran, in order, with their durations, the SQL statements,
and where an exception was thrown. That is all it claims: what ran, in what order, how long it
took, which SQL ran and where it threw. It does not record variable values, request or response
bodies, or headers, so it cannot say why a value is what it is.

Recording is done by the [OpenTelemetry Java agent](https://opentelemetry.io/docs/zero-code/java/agent/)
(one jar, attached with `-javaagent:`, no code change). CodeMind writes the agent's settings
from the graph (which controllers, services and repositories to record), listens on
`127.0.0.1` only, and serves the graph page with a **Live** list.

```bash
codemind trace --get-agent    # once, if you do not have the agent: downloads it (see below)
codemind trace                # writes the settings, prints how to start your backend, opens the page
```

`codemind trace` prints the start command for a jar, Maven (`spring-boot:run`), Gradle and an
IDE, quoted for your shell (`--shell posix|powershell|cmd` for another). Start the backend that
way, use the application, and choose **Live**: newest requests first, failed ones marked, a
filter by path. Click a request to see what it ran through, drawn on the request flow, with
each step's time, the SQL, and the stack frames in your code that open in your editor. A
component's panel lists the recorded requests that ran through it.

- **Getting the agent.** CodeMind downloads nothing on its own. `codemind trace --get-agent`
  downloads the agent release pinned in CodeMind (2.34.0, 26.6 MB) from the OpenTelemetry
  project's GitHub releases, checks its size and SHA-256, and keeps it in `~/.codemind/agents`;
  `codemind trace` then uses it. Or download `opentelemetry-javaagent.jar` yourself and pass
  `--agent-jar`.
- **What is kept.** The most recent 50 requests, in memory, gone when the command stops. No
  headers, bodies or variable values. Values in SQL are masked by the agent (`?`). Exception
  messages are kept as written, except that CodeMind masks the request values Spring and Jackson
  quote in these forms: `rejected value [..]`, `For input string: ".."`, `from String ".."`,
  `Text '..' could not be parsed` and `Unrecognized token '..'`. Other messages (your
  application's own, other libraries') may still quote a value from the request.
- **Failures.** The settings turn on the agent's controller telemetry (an experimental setting
  of the agent), so a request rejected while it is read (validation, malformed JSON, a path
  value of the wrong type) shows the exception on the controller call. When a request fails
  and no exception was recorded (a 404 the code returns, a filter that answers 401), the page
  says so, with the status and how far the request got, and that the reason is in the
  application log; it never guesses a cause.
- **Supported.** Java backends only (the agent's documentation lists Java 8 and later, Spring
  Web MVC 3.1 and later). Tried with the agent 2.34.0 on Java 17 with Spring Boot 4.2 (Spring
  PetClinic REST) and Spring Boot 2.7. Python, Node.js and other backends are not supported;
  the command says so when the graph has no Java code.
- **Cost.** Measured on Spring PetClinic REST (Java 17, one Mac, three runs or more each): the
  JVM was ready after 15 to 25 seconds without the agent and 28 to 29 seconds with the agent
  and CodeMind's settings (28 to 42 seconds with the agent alone), so the agent adds roughly 10
  to 15 seconds to startup. The median time of one `GET /owners/{id}` stayed between 6 and 10 ms
  with and without it. Longer method lists cost more: in three interleaved runs each, the JVM
  was ready after 24.5 to 26.8 s with PetClinic's own list (30 classes), 26.0 to 28.8 s with
  2,409 classes (13,089 methods) and 33.4 to 35.5 s with 20,000 classes (200,000 methods), the
  most CodeMind writes. Those classes did not exist in the sample, so this measured the agent
  reading and matching the list, not recording that many real classes. Use `--package` to
  record only some packages.
- **Limits.** Code generated at build time (MapStruct mappers, for example) is not in the graph:
  such steps are listed as "not in the graph" and not drawn. Spring Data repositories are
  recorded by interface. If most recorded classes are not in the graph, the page says the
  graph is probably stale and asks for `codemind scan`. `.codemind/trace-agent.properties` is
  written per computer and kept out of git.

## The MCP tools

Once connected, Claude Code (or any MCP-compatible tool) is offered six tools:

| Tool | What it answers |
|------|----------------|
| `get_connections(component)` | What it injects, calls, extends, implements — and what depends on it. Includes frontend→backend links. |
| `impact_analysis(component)` | Everything that breaks if this component changes, sorted by distance. |
| `trace_request(path)` | The frontend classes that call an HTTP path and the backend controller that serves it, with the chain around them: the UI components above the callers and the services, repositories and entities below the controller. |
| `find_components(query)` | Free-text search across names, packages and method names. |
| `find_issues(component?, refactor?)` | Problems with file:line and a suggested fix (see `codemind issues`); with `refactor`, the refactoring plan. Findings marked as known in `.codemind/ignore.yml` are left out, and the result says how many. |
| `view_graph(component?)` | Opens the interactive picture of the graph in the browser (see `codemind view`). |

Seven more tools exist but are not offered by default: `find_for_task`, `get_pattern`,
`record_decision`, `get_decisions`, `enrich_node`, `index_file` and `add_component`. Every
tool an assistant is offered costs context on every turn, and in our benchmarks Claude Code
never chose these. Start the server with `CODEMIND_ALL_TOOLS=1` to offer all thirteen.

### Structured output

Every tool returns its answer twice: as markdown, and as JSON in the MCP result's
`structuredContent`. Clients differ in which one they show the model (Claude Code shows the
JSON), so each stands on its own.

Every JSON result has `tool` and `ok`. When `ok` is `false` there is an `error` code
(`not_found`, `empty_graph`, `file_not_found`, `read_error`, `invalid_input`, `no_pattern`,
`unknown_tool`, `internal_error`; the command line adds `no_graph`) and a `message` saying what to do next. While a project is being indexed for
the first time, results also carry `indexing: {status, message}`.

A component is `{id, name, type, file}` wherever one is listed. The subject of a query (the
`component` field) also has `language`, `package`, `methods` and `annotations`, plus `ai_notes`,
`description`, `routes` and `api_calls` when the graph has them.

| Tool | Fields |
|------|--------|
| `get_connections` | `component`, `injects`, `calls` (each with `method`), `extends`, `implements`, `injected_by`, `called_by`, `calls_backend`, `called_by_frontend` |
| `impact_analysis` | `component`, `direct_count`, `indirect_count`, `direct`, `indirect` (each with `distance`, nearest first) |
| `find_components` | `query`, `total_matches`, `results` (best 20, each with `method_count`, `score`, `reason`), `unindexed_files` (each `{file, language, content}`) |
| `find_for_task` | `description`, `total_matches`, `relevant` (best 15, same entries as `results`), `gaps`, `suggested_insertions` |
| `get_pattern` | `domain`, `service`, `controller`, `entity`, `repository`, `extras` |
| `trace_request` | `path`, `matched_path`, `backend` (each with `route` and `depends_on`, a list of components), `frontend`, `cross_layer` (each `{frontend, backend}`, both components), `flow` (`layers`: up to 12 components each for `ui`, `fe`, `ctl`, `svc`, `other`, `repo`, `ent`; `totals`: how many each layer has; `notes`; `capped`) |
| `record_decision` | `file`, `summary`, `components` (each with `new`: true when it is not in the graph yet) |
| `get_decisions` | `decisions` (each `{file, content}`) |
| `enrich_node`, `add_component` | `component` |
| `index_file` | `file`, `language`, `content`, `message` (what to do with it) |

Frontend-to-backend links come from reading the source, so they can be incomplete. A frontend
caller that only passes the URL to a child component in its template has `via: "template_input"`.
When the project has classes that request a URL they are handed at run time, `get_connections`
(for a controller) and `trace_request` add `frontend_callers_note`, naming them: search the
frontend for the path if you need every caller.

Counts are always exact. Through MCP, the two `impact_analysis` lists hold at most the 100
nearest dependents each, so one call cannot flood an AI client's context; when that happens the
result has `truncated: true`. The command line has no such limit.

Fields may be added in later versions; existing ones are not renamed or removed without a major
version. The same JSON is available from the command line for scripts and CI:

```bash
codemind impact ThresholdEvaluator --json
codemind query "" --connections KpiCalculationService --json
```

### Example session (Claude Code with CodeMind connected)

```
You: "What would break if I change ThresholdEvaluator?"

Claude → impact_analysis("ThresholdEvaluator")
→ Direct dependents (distance 1): KpiCalculationService, KpiAlertService
→ Indirect dependents (distance 2): KpiController, ReportsService
→ 4 components affected — 2 controllers + 2 services

You: "Which Angular service calls /api/kpi-builder?"

Claude → trace_request("/api/kpi-builder")
→ Frontend: KpiService (service) — calls this endpoint
→ Backend: KpiBuilderController (controller) — route: /api/kpi-builder
→ Cross-layer connection: KpiService → KpiBuilderController
```

## What `.codemind/` Contains

```
your-project/
└── .codemind/
    ├── graph.json          ← The knowledge graph (auto-updated on every save)
    ├── ARCHITECTURE.md     ← System overview, module map (auto-generated)
    ├── modules/            ← Per-domain docs: auth.md, kpi.md, ...
    ├── decisions/          ← Why things were built this way
    │   └── 2026-02-15-add-kpi-alert.md
    ├── tasks/              ← Implementation checklists (from scaffold)
    └── config.yml          ← Project settings
```

Everything is human-readable. Git-friendly. Private.

## Scaffold — Generate Code From Your Graph

CodeMind learns your project's package structure, naming conventions, and injection patterns from the graph, then generates new code that matches:

```bash
codemind scaffold service KpiAlert     # KpiAlertService.java + test
codemind scaffold module Attendance    # Full stack: service + controller + entity + repository + test
codemind scaffold api ReportExport     # Controller + service + test
codemind scaffold component Dashboard  # Angular/TypeScript service

# Preview without writing:
codemind scaffold module Attendance --dry-run
```

Generated files use your real package (`com.app.kpi.business.kpialert`), your real API path (`/api/kpi-alert`), and your real table name (`kpi_alert`) — all derived from the graph.

## Health Checks

```bash
codemind check             # Full check: naming, layer violations, missing tests, orphans, domains
codemind check --quick     # Fast: naming + layer violations only
codemind check --pre-commit  # Git hook mode: exit 1 on errors
```

Five checks, all driven by the graph:
- **naming** — component names match their type (`KpiService` should end in `Service`)
- **layer_violation** — controllers injecting repositories directly (error)
- **missing_test** — services/controllers without a test class
- **orphan** — structural nodes with no connections (dead code?)
- **domain_incomplete** — domains missing key layers

Install as a git pre-commit hook:
```bash
codemind install-hook
```

## Decision Tracking

```bash
codemind decide "Add KPI threshold alert"   # Interactive — prompts for components + reason
codemind decisions                          # List recent decisions
codemind decisions show kpi-threshold       # Print full decision
```

At session start, Claude calls `get_decisions` automatically and knows what was built and why. No re-explaining.

## Team Reports (BYOK)

When you ask Claude about your codebase in a session, the answer disappears when the session ends.
These three commands generate **persistent markdown reports** that live in your repo — readable by
the whole team, committable, and shareable without anyone needing an active AI session.

```bash
codemind review                           # Architectural review → .codemind/REVIEW.md
codemind brief                            # Onboarding brief   → .codemind/BRIEF.md
codemind impact ThresholdEvaluator --ai   # Risk badge         → printed + committable
```

**`codemind review`** — compresses your entire graph (all components, health check results,
connection counts) into a structured architectural review: strengths, risks, recommendations,
key metrics. Commit `REVIEW.md` so every teammate sees the same picture.

**`codemind brief`** — generates an onboarding doc: what the system does, the 5 most important
components, the 3 domains to understand first, key patterns, and a glossary of domain terms
extracted from your component names. A new developer reads it before their first session —
onboarded before they open Claude Code.

**`codemind impact <component> --ai`** — runs a full BFS across the entire graph first (not
just what's in your current context), then asks Claude to assess risk level (🟢/🟡/🔴) with
specific high-risk callers named. Useful in CI: block a PR when blast radius is 🔴 HIGH.

All three require `ANTHROPIC_API_KEY` (set once in your shell). Results are cached in
`.codemind/ai-cache/` keyed by graph content — running them twice on the same graph costs
nothing. One `codemind review` (~$0.003) generates a report the whole team benefits from.

> **Any-language support needs no API key.** With `CODEMIND_ALL_TOOLS=1`, `index_file` +
> `add_component` index Dart, Kotlin, Swift, Go, C#, Ruby, Rust and other languages using your
> existing Claude Code session, not a separate key.

## CLI Reference

```bash
# Core
codemind init                   # Initialize .codemind/ (free, unlimited projects)
codemind scan                   # Parse codebase → graph.json + ARCHITECTURE.md + modules/
codemind status                 # Graph stats overview

# AI tool integration
codemind connect                # Auto-register MCP with Claude Code/Cursor/Claude Desktop
codemind connect --tool claude  # Claude Code only
codemind connect --global       # Global config (all projects)

# Keep graph live
codemind watch                  # File watcher only (CLI workflow)
codemind serve                  # MCP server + file watcher (AI tool integration)

# Live requests of a Java backend (development only)
codemind trace                  # listen on 127.0.0.1, print how to start the backend, open the page
codemind trace --get-agent      # download the OpenTelemetry Java agent (pinned, checksum verified)

# Query
codemind query "email on KPI drop"             # find_for_task
codemind query "" --connections KpiService     # get_connections
codemind query "" --impact ThresholdEvaluator  # impact_analysis
codemind query "" --pattern                    # get_pattern

# AI features (BYOK — requires ANTHROPIC_API_KEY)
codemind review                 # Architectural review
codemind brief                  # Onboarding brief
codemind impact <component> --ai  # Impact + AI risk assessment

# Scaffold
codemind scaffold service|module|api|component <name>
codemind scaffold module Attendance --dry-run   # Preview

# Health
codemind check
codemind check --quick
codemind install-hook            # Install as git pre-commit hook

# Decisions
codemind decide "What was built"
codemind decisions
codemind decisions show <slug>
```

## Supported Stacks

### What works on which stack

CodeMind is built and tested first on Spring Boot with Angular. Classes are read natively
(tree-sitter, offline, no API key) in Java, TypeScript and Python; how much of the rest works
depends on the stack. "Partly" and "not yet" are stated plainly so an empty result is not
mistaken for a clean one.

| Stack | Graph of classes and links | Frontend↔backend links and issues | Refactoring plan | Live requests |
|-------|---------------------------|-----------------------------------|------------------|---------------|
| Spring Boot + Angular | Yes | Yes (tested on real projects) | Yes | Yes (Java backends) |
| NestJS | Yes | Routes read; partly tested | Unused dependencies; layer rules partly | No |
| React components | Components | Calls made inside a component are read | Not yet | n/a |
| Python classes | Classes, inheritance, constructor dependencies | Not yet | Not yet | No |
| Plain functions: Express routers, FastAPI, Flask or Django endpoints, modules of API functions | Not yet (only classes become components) | Not yet | Not yet | No |
| Vue files | Not yet | Not yet | Not yet | n/a |

When CodeMind reads no routes or no calls in a project, `codemind issues` says its link checks
did not run instead of "No problems found".

### Any other language — via `index_file` + `add_component` — free, no API key

These two tools are offered only with `CODEMIND_ALL_TOOLS=1`. Then, when `find_components` finds nothing for a Dart / Kotlin / Swift / Go file, CodeMind automatically reads the file and returns it to your AI session with extraction instructions. Claude Code analyses it using your existing subscription and calls `add_component` to persist each class to `graph.json` permanently — available offline from that point forward.

| Language | Cost |
|----------|------|
| Dart / Flutter | $0 — uses your Claude Code session |
| Kotlin / Android | $0 — uses your Claude Code session |
| Swift / iOS | $0 — uses your Claude Code session |
| Go / Gin | $0 — uses your Claude Code session |
| C# / ASP.NET Core | $0 — uses your Claude Code session |
| Ruby / Rails | $0 — uses your Claude Code session |
| Rust, PHP, Elixir, … | $0 — uses your Claude Code session |

## Privacy

**Everything stays on your machine.** No cloud. No external database. No telemetry.

- `graph.json` — stays local
- `decisions/*.md` — stays local
- Your source code — never leaves your machine
- MCP tools run over local stdio — no network

CodeMind makes no network calls of its own — no telemetry, no account, no update check. `codemind trace` listens on `127.0.0.1` only and keeps what it receives in memory; `codemind trace --get-agent` downloads the OpenTelemetry Java agent only when you run it. The optional AI features use your own Anthropic key and run only when you ask: `review`, `brief` and `impact --ai` send a summary of the graph; `scan --ai` sends the source of files the parsers could not connect. A key in your environment does not, by itself, send anything. All other features — including any-language indexing via `index_file` — run entirely offline using your existing AI tool session.

## Community & Support

- **Bug reports / feature requests:** [github.com/onixsolutions/codemind-community](https://github.com/onixsolutions/codemind-community/issues)
- **Discussions & Q&A:** [github.com/onixsolutions/codemind-community/discussions](https://github.com/onixsolutions/codemind-community/discussions)
- **Email:** support@onixsolutions.net
- **Dashboard:** [codemind.sh/dashboard](https://codemind.sh/dashboard)

## Links

- **Website:** [codemind.sh](https://codemind.sh)
- **Docs:** [codemind.sh/docs](https://codemind.sh/docs)

## License

**Free & open source (MIT).** No paywall, no license keys, no telemetry. Use it on
unlimited projects. The optional AI features are BYOK — bring your own
`ANTHROPIC_API_KEY`; everything else runs entirely offline and free.

Built by [OnixSolutions](https://onixsolutions.net)
