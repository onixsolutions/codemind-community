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
| `view` | Open the interactive graph page |
| `path` | How two components are connected: the shortest chain of links |
| `trace` | Live requests of a running Java backend on the graph page (development only) |
| `issues` | Problems in the graph, each with a suggested fix |
| `refactor` | An ordered refactoring plan |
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

## `view`

Open an interactive picture of the graph in your browser. Writes one self-contained HTML
file (default `.codemind/graph.html`) that needs no internet connection and sends nothing
anywhere. Click a link to see the code that created it; the Issues and Refactor buttons show
those findings on the graph.

If the graph was scanned by a CodeMind older than 0.6.0, the page shows a banner saying what
the graph does not record and that an empty list means "could not tell"; run `codemind scan`
and open the page again.

```bash
codemind view
codemind view CsvDatasetImportService      # start at one component
codemind view --no-open -o graph.html
codemind view --no-open --no-editor-links -o docs/architecture.html   # a page to share
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--output, -o` | Where to write the page |
| `--no-open` | Write the page without opening it |
| `--no-editor-links` | Leave this computer's folder path out of the page (for a page you will share) |

File paths and `file:line` locations on the page are links that open your editor at that line
(VS Code, Cursor or IntelliJ IDEA, chosen under "Editor" and remembered in the browser). The
links use the editors' URL schemes (`vscode://file/…`, `cursor://file/…`, `idea://open?file=…`),
so the page holds the project's absolute folder path. The page is written on your computer and
sent nowhere; use `--no-editor-links` when you attach it to a ticket or commit it.

The page has three views. **Overview** shows folders and how they connect. **Component** shows
everything around one component, in columns from UI components to entities. **Flow** shows what
a request passes through around a component: up to whatever calls it (frontend services, then
the UI components that use them) and down to what it uses (services, repositories, entities),
with the URLs between frontend and backend as their own column. Open it with the Flow button
or with "Request flow" in a controller's, frontend service's or UI component's panel. The graph
records which class uses which, not which handler method does, so the flow is for the whole
class rather than one endpoint. The chain follows injection, calls and implemented interfaces
(a controller that injects `ClinicService` leads to `ClinicServiceImpl`), with one extra step
inside the service layer. A column with nothing in it says "none reached": no such link leads
there, which is not proof that nothing is there. Entities used only as types, for example, have
no link in the graph.

"Path to…" in a component's panel draws the shortest chain of links to another component (see
`path` below). Every view has its own address, so Back and Forward work.

## `path`

How two components are connected: the shortest chain of links between them. Links are followed
in either direction, and each hop shows its kind (injects, calls, cross-layer, extends,
implements), which way it really points and the evidence for it (file, called method, or the
call and route with their lines). Imports are used only when nothing else connects the two.

```bash
codemind path OrderListComponent OrderRepository
codemind path OrderController AuditService --json
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--json` | Print the path as JSON: `found`, `from`, `to`, `length`, `hops` (each with `from`, `to` and `links`), `used_imports`, `notes` |

When no chain joins the two, the command says so and exits with status 0: CodeMind reads code
without running it, so a connection made at run time is not in the graph, and "no path" is not
proof that they are unrelated. A name the graph does not have exits with status 1. When several
components share a name, the output says which one was used and how to pick another.

## `trace`

For development, not production. Shows real requests of a Java backend you run on your
computer on the graph page: what ran, in what order, how long it took, which SQL ran and where
it threw. No variable values, request or response bodies, or headers are recorded.

The OpenTelemetry Java agent records; CodeMind writes its settings to
`.codemind/trace-agent.properties` (per computer, added to `.codemind/.gitignore`), listens on
`127.0.0.1` for what the agent sends, and serves the graph page with a **Live** list at
`http://127.0.0.1:<port>/`. Requests are kept in memory (the most recent 50) and are gone when
the command stops. Stop it with Ctrl+C. Exception messages are kept as written, except that
the request values Spring and Jackson quote in these forms are masked: `rejected value [..]`,
`For input string: ".."`, `from String ".."`, `Text '..' could not be parsed`,
`Unrecognized token '..'`. Other messages may still quote a value from the request.

```bash
codemind trace --get-agent                              # once: download and verify the agent
codemind trace                                          # then start the backend as printed
codemind trace --agent-jar ~/tools/opentelemetry-javaagent.jar --port 4320
codemind trace --package com.shop.orders --package com.shop.billing
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--port` | Port to listen on, on 127.0.0.1 (default 4318, the usual OTLP port; 0 picks a free one) |
| `--agent-jar` | Your `opentelemetry-javaagent.jar`, so the printed commands are ready to run |
| `--get-agent` | Download the pinned agent release (2.34.0, 26.6 MB) from the OpenTelemetry project's GitHub releases, check its size and SHA-256, keep it in `~/.codemind/agents`, and exit. Nothing is downloaded without this option |
| `--package` | Record only classes in this Java package and below (repeat for more) |
| `--shell` | Print the start commands for `posix`, `powershell` or `cmd` (default: this computer's) |
| `--no-open` | Do not open the page in the browser |

**What the agent is told to record.** HTTP requests and SQL statements (recorded by the agent
itself; values in SQL are masked, and the setting is written out so it stays on), the methods
of the project's controllers, services and repositories (from the graph: controllers first,
then services, then repositories, up to 20,000 classes; what is left out is printed and shown
on the page), and the framework's call of each controller method (the agent's controller
telemetry, an experimental setting of the agent), so a request rejected while it is read shows
where. Traces go to CodeMind only; metrics and logs are not exported.

**Starting the backend.** The command prints the two JVM options and the start line for a jar,
Maven (`spring-boot:run` with `-Dspring-boot.run.jvmArguments=...`), Gradle (run the jar from
`bootJar`, or the `bootRun { jvmArgs(...) }` lines for `build.gradle` or `build.gradle.kts`)
and an IDE, with paths quoted for the shell, so paths with spaces work.

**On the page.** Live lists requests newest first with status, duration and time; failed ones
(status 400 or more, or an error) are marked, and the list can be filtered by path, limited to
failures, and cleared. A request shows its steps in order with their durations, the SQL, the
exception (with the stack frames that are in classes the graph knows, as links that open your
editor), and the request drawn on the Flow layout, numbered in order. The frontend services and
screens shown on the left are read from the code: the browser is not recorded. When a request
failed and no exception was recorded, the page says so, with the status and how far it got,
and that the reason was not recorded. A component's panel lists the recorded requests that ran
through it. If most of the project classes the agent recorded are not in the graph, the page
says the graph is probably stale and asks for `codemind scan`.

**Supported.** Java backends only. The agent's documentation lists Java 8 and later and Spring
Web MVC 3.1 and later. Tried with agent 2.34.0 on Java 17 with Spring Boot 4.2 and 2.7. When
the graph has no Java code the command says that only Java backends are supported.

**Cost.** Measured on Spring PetClinic REST (Java 17, one Mac): ready after 15 to 25 seconds
without the agent, 28 to 29 seconds with it and CodeMind's settings, so roughly 10 to 15 seconds
more; the median time of one simple request stayed between 6 and 10 ms either way. A list of
2,409 classes added about 1.5 seconds and one of 20,000 classes about 9 seconds over
PetClinic's own 30 (classes that did not exist in the sample: the cost of reading and matching
the list).

## `issues`

Problems in the graph, each with file:line and a suggested fix: frontend calls no backend
route serves, HTTP method mismatches, two handlers for one route, circular injection, and
(with `--all`) controllers no frontend code calls. A finding marked **check** depends on
something CodeMind could not read.

```bash
codemind issues
codemind issues --all --json
codemind issues --ignore "unmatched_call:web/orders/OrderService:/api/orders/export" --reason "planned"
codemind issues --fail-on warning        # for CI
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--json` | Print the findings as JSON; each has its `key` and an `ignored` flag |
| `--all` | Include informational and ignored findings (ignored ones are marked) |
| `--ignore KEY` | Mark a finding as known, by its key (repeatable) |
| `--unignore KEY` | Show a finding again (repeatable) |
| `--reason TEXT` | With `--ignore`: why, recorded in the file |
| `--fail-on SEVERITY` | Exit with status 1 if a finding of this severity or worse (`error`, `warning`, `info`) is not ignored |

### Marking a finding as known

When you have decided about a finding (an endpoint that is planned but not built, a route
another service serves), mark it as known so the list keeps showing only what still needs a
decision. Every finding prints its **key** under it. The key names the finding by its kind, its
component and the path or target, so it stays the same when lines move or other findings come
and go:

```
key: unmatched_call:web/orders/OrderService:/api/orders/export
```

`codemind issues --ignore "<key>" --reason "why"` records it in `.codemind/ignore.yml`, a
plain YAML file meant to be committed:

```yaml
ignored:
- key: unmatched_call:web/orders/OrderService:/api/orders/export
  reason: planned
  date: '2026-12-06'
```

From then on the finding is hidden from `codemind issues`, `codemind refactor`, the
`find_issues` tool and the counts on the graph page; each says how many are hidden, and `--all`
shows them marked. On the graph page ignored findings are greyed under a "Show marked as known"
button, and every finding has a button that copies the command to mark it (the page cannot
write files). Put the key in quotes: keys can hold characters such as `{*}` that a shell would
otherwise expand. A key that matches no current finding is refused, and entries that no longer
match anything (the problem was fixed, or the class moved) are pointed out so the file can be
tidied. If the file cannot be read, nothing is hidden and the output says so.

`--fail-on warning` makes the command exit with status 1 when a warning or error is not
ignored, so a CI job can fail on new findings while accepted ones stay in the ignore file.

## `refactor`

An ordered plan for improving how components are connected: cycles, unused injected
dependencies, controllers that use repositories, a repository used from another module, two
modules that depend on each other (modules are Java feature packages), UI components making
HTTP calls, classes doing several jobs. It ends with what it could not check. Each step has why, what to do, evidence and what to check afterwards.
Graphs from before 0.6.0 need one `codemind scan` first.

```bash
codemind refactor
codemind refactor --json
codemind refactor --ignore "split_class:com.shop.orders.OrderService" --reason "accepted"
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--json` | Print the plan as JSON; each suggestion has its `key` and an `ignored` flag |
| `--all` | Include ignored suggestions (marked) |
| `--ignore KEY`, `--unignore KEY`, `--reason TEXT` | As for `issues`; both commands share `.codemind/ignore.yml` |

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
codemind impact ThresholdEvaluator --json
```

| Option | Description |
|--------|-------------|
| `--path, -p` | Project directory |
| `--ai` | Add AI risk assessment (requires `ANTHROPIC_API_KEY`) |
| `--json` | Print the structural result as JSON |

## `support`

Show how to support CodeMind. It's free and open source; donations are optional and
gentle — never a paywall.

```bash
codemind support
```

---

## MCP tools

When connected via `codemind serve`, AI tools are offered six tools: `get_connections`,
`impact_analysis`, `trace_request`, `find_components`, `find_issues` and `view_graph`.
Seven more (`find_for_task`, `get_pattern`, `record_decision`, `get_decisions`,
`enrich_node`, `index_file`, `add_component`) are offered when the server starts with
`CODEMIND_ALL_TOOLS=1`. See the project README for details.
