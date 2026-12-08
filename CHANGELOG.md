# Changelog

All notable changes to CodeMind are documented here.

## 0.8.0 — 2026-12-08

### Added
- **Two module suggestions in `codemind refactor`** (Java). A repository used from another
  module although its own module has a service for it: the calls each outside class makes, the
  service to ask instead, and "read" in the title when they only look data up. Two modules
  whose classes inject each other: the lighter direction to cut and each link in it. A module
  is a class's package without trailing layer folders (`service`, `repository`, ...); only
  container-managed classes count; a project laid out by layer only gets neither.
- **Live requests of a Java backend: `codemind trace` (for development).** Shows real
  requests of a Java backend running on your computer on the graph page: the endpoint and its
  status, the controller, service and repository methods that ran, in order, with their
  durations, the SQL statements, and where an exception was thrown, with the stack frames in
  your code as links to your editor. It records what ran, in what order, how long it took,
  which SQL ran and where it threw; no variable values, request or response bodies, or headers.
  The OpenTelemetry Java agent records: CodeMind writes its settings from the graph, listens on
  127.0.0.1 only, keeps the most recent 50 requests in memory, and serves the page with a Live
  list (newest first, failed requests marked, a filter by path, a clear button). A failed
  request with no recorded exception says so, with its status and how far it got. The command
  prints how to start the backend (jar, Maven, Gradle, an IDE; POSIX shells, PowerShell, cmd).
  `--get-agent` downloads the pinned agent release (2.34.0) when you ask, after checking its
  size and SHA-256; nothing is downloaded otherwise. `--package` limits what is recorded.
  `.codemind/trace-agent.properties` is per computer and added to `.codemind/.gitignore`.
  `codemind view` is unchanged.

### Fixed
- **A name in Java code is no longer linked to a TypeScript class of the same name.** A bare
  type name was linked to the only project class with that name in any language, so a Spring
  service holding `javax.sql.DataSource` got an "injects" link to a frontend model called
  `DataSource`. Names now resolve within one language family; frontend-to-backend HTTP links
  are unaffected. Run `codemind scan` to drop the wrong links from an existing graph.
- **An empty result no longer reads as a clean one.** `codemind issues` printed "No problems
  found" on projects where it had read no routes or no calls (plain-function routers and
  endpoints, API function modules and Vue files are not read yet); it now says its link checks
  did not run, on the command line, on the page and in `find_issues`. `codemind refactor` lists
  what it could not check. A fresh scan whose classes hold no dependencies is no longer called
  "built by an older CodeMind".
- **The README's stack table** claimed more than is tested; it now says what works, partly
  works or is not read yet on each stack.

## 0.7.0 — 2026-12-06

### Added
- **Open in editor from the graph page.** Every file path and `file:line` on the page (a
  component's file, the call and route behind a link, issue locations, refactoring evidence and
  the files named in fixes and steps) is a link that opens your editor at that line. Choose VS
  Code (the default), Cursor or IntelliJ IDEA under "Editor"; the choice is remembered in the
  browser. The copy buttons stay. For this the page holds the project's folder path on your
  computer; `codemind view --no-editor-links` writes a page without it, for sharing.
- **Mark a finding as known.** `codemind issues --ignore "<key>" --reason "why"` (and the same
  on `codemind refactor`) records a finding you have decided about in `.codemind/ignore.yml`, a
  plain YAML file to commit; `--unignore` removes it. Every finding now prints a stable key
  (its kind, its component and the path or target, never a line number or a position in the
  list). Ignored findings are hidden from both commands, which say how many; `--all` shows them
  marked, and `codemind refactor` gains `--all`. The `find_issues` tool leaves them out and
  says how many. On the graph page they are greyed under a toggle and left out of the counts,
  and each finding has a button that copies the command to mark it. A key that matches no
  finding is refused; entries that no longer match anything are pointed out; a file that cannot
  be read hides nothing and is reported.
- **`codemind path A B`: how two components are connected.** The shortest chain of links
  between them, followed in either direction, each hop with its kind, the way it really points
  and its evidence; `--json` for scripts. Imports are used only when nothing else connects the
  two. When there is no chain it says so, and that this is not proof they are unrelated. On the
  graph page: "Path to…" in a component's panel draws the chain and lists each hop.
- **Request flow on the graph page.** A third view, Flow, beside Overview and Component: what a
  request passes through around a component, in columns from UI components and frontend
  services, through the URLs, to controllers, services, repositories and entities. Reach it from
  the Flow button or "Request flow" in a component's panel. The flow is for the whole class, not
  one endpoint (the graph does not record which handler method uses which service), and the
  page says so. The chain follows injection, calls and implemented interfaces; a column with
  nothing in it says "none reached", which is not proof that nothing is there.
- `trace_request` results gain `flow`: the UI components above the callers of the path and the
  services, repositories and entities below its controller. No new tool.
- **`codemind issues --fail-on <severity>` for CI:** exits with status 1 when a finding of that
  severity or worse (`error`, `warning`, `info`) is not ignored. Works with `--json` too.

### Changed
- JSON from `codemind issues` and `codemind refactor` has new fields: `key`, `ignored` (and
  `ignore_reason`, `ignore_date` when ignored) on each finding, and `ignored_count`. No field
  was renamed or removed.
- `codemind issues --all` now also includes ignored findings.

### Fixed
- **The graph page says when the graph is from an older scan.** A graph scanned before 0.6.0 has
  no record of how dependencies are used and no call and route behind its frontend-to-backend
  links, so the page showed a short Refactor list and bare links, which read as "nothing to
  improve". It now shows a banner that says what is missing and the command to run
  (`codemind scan`), and the Refactor panel says the same instead of "nothing to suggest". The
  banner can be dismissed. The page data carries this as `stale`.
- **The legend no longer covers the graph.** It moved to a bar under the drawing, next to the
  hint. In the overview, a folder name that would overlap a bigger folder's name is hidden until
  you hover the circle, select it or zoom in, and the hint says how many are hidden.
- **Long names fit in the search box,** which grows with the name and shows it in full in its
  tooltip. A component's methods are a list, one per line, with a filter box when there are more
  than twelve; when a class has more methods than the page lists, it says how many.
- **The details panel no longer cuts text off.** A long component name in a "Depends on" or
  "Used by" row wraps inside the row instead of pushing the kind of link out of the panel. Lists
  the page shortens (routes served, endpoints called, components to check afterwards, long
  neighbour lists) now say how many are left out, and show more before they stop.

## 0.6.0 — 2026-12-06

### Added
- **A picture of your codebase: `codemind view`.** Opens an interactive page in the browser: an
  overview of folders and how they connect, and for any component everything connected to it,
  laid out from UI components on the left to entities on the right. One self-contained HTML file
  (`.codemind/graph.html`); it needs no internet connection and sends nothing anywhere. In Claude
  Code: `/codemind:view`, or ask to see the graph (new `view_graph` tool).
- **The graph page shows why each link exists.** Click a frontend-to-backend line to see the
  call (code, HTTP method, file and line) and the route it matched (method, file and line), with a
  warning when the HTTP methods differ. Hover or click anything to light up what it connects to
  and grey out the rest; double-click to explore from it; Back and Forward work. Click a line
  between two folders to list the connections behind it.
- Routes and calls in `graph.json` now record their line numbers and HTTP methods
  (`route_details`, `call_details`, and `evidence` on each frontend-to-backend link).

- **`codemind issues`: problems with a location and a suggested fix.** Frontend calls no backend
  route serves (with "did you mean"), HTTP method mismatches, two handlers for one route, circular
  injection between beans, controllers no frontend code calls. Findings
  that depend on code CodeMind could not read are marked "check" and say why. Also an Issues panel
  on the graph page with a "Copy fix request" button, and a `find_issues` tool for assistants.
- **`codemind refactor`: a refactoring plan for how components are connected.** Cycles with the
  lightest link to cut, injected dependencies never used, controllers using repositories (pointing
  at the service that should own the work), UI components making HTTP calls, and classes whose
  methods fall into separate groups, each with steps, evidence and what to check afterwards. Also
  a Refactor panel on the graph page with "Copy refactor request", and `find_issues(refactor=true)`.
  Controllers using repositories moved here from issues; injection cycles are issues only between
  Spring or Angular beans.
- **Injection written with Lombok or `inject()` is read.** `private final` fields (Lombok's
  `@RequiredArgsConstructor`) and Angular's `inject(X)` were not recorded, so on projects written
  that way most connections were missing from the graph, and from impact analysis. On one real
  project the recorded injections went from 10 to 156.
- **Template page links are not API calls:** `<a href="/terms">` was read as a request.
- **Better reading of real projects:** controllers that inherit their handlers from a generic parent
  or an interface (`RoleResource extends CrudResource<Role>`); Java classes that extend or implement
  generic types (`extends Base<T>` was recorded with no parent); `http.request('POST', url)`; query
  strings appended to a URL.

### Changed
- **Six tools are offered to AI assistants by default** instead of twelve: `get_connections`,
  `impact_analysis`, `trace_request`, `find_components`, `find_issues` and `view_graph`. Across three
  benchmarks Claude Code used only the first three, and every tool offered costs context on each
  turn. The others still work; `CODEMIND_ALL_TOOLS=1` offers them again. The plugin's
  file-indexing skill is removed with them.

### Fixed
- **Wrong frontend-to-backend links**, found by looking at the graph page:
  - A frontend service no longer inherits the calls of the services it imports (a service that
    imported an auth service only for its headers was linked to the login controller).
  - Route variables (`/set-quantity/{id}/{qty}`) no longer count as matching any two words.
  - A call links only to its best-matching route, not also to every controller whose base path
    is a prefix of it.
  - A vague reading of a call (`/search`) is dropped when the full one is known.
- **Missed links:**
  - Angular URLs built by getters (`get usersPath() { return base + '/users'; }`).
  - Spring routes written without a leading slash (`@GetMapping(path = "username/{name}")`).
    Only `value` and `path` count as paths, not `produces` or `consumes`.

## 0.5.1 — 2026-12-02

### Changed
- **Smaller tool definitions.** The 11 tool descriptions are sent to the model on every turn; they
  are about a third shorter now.

### Fixed
- **URLs passed through an Angular template** (`[searchUrl]="ROUTES.CATEGORY_SEARCH"`) link the
  component that owns the template to the backend controller, marked `via: "template_input"`.
- **Results say when a list of frontend callers may be incomplete.** If the project has classes
  that request a URL they are handed at run time, `get_connections` and `trace_request` name
  them in `frontend_callers_note`. A benchmark run showed an assistant trusting an incomplete
  list; it now gets told to check.

## 0.5.0 — 2026-12-01

### Added
- **Structured output from every MCP tool.** Each result now also arrives as JSON
  (`structuredContent`) with documented fields, an `ok` flag, and an error code and message when
  something is not found. See "Structured output" in the README.
- **`--json` on `codemind impact` and `codemind query`** prints the same JSON for scripts and CI.
- **`get_connections` shows cross-layer links**: the backend controllers a frontend service calls,
  and the frontend callers of a controller. The README said so already; the tool did not.
- **Impact results give the distance** of every dependent.
- **Homebrew** (macOS and Linux): `brew install onixsolutions/tap/codemind`. Installs the
  standalone program.

### Fixed
- **Frontend-to-backend links on projects that do not write `/api/...` literally.** Checked
  against six public Spring + Angular projects; on five of them no correct link was found
  before, and all six produce links now (one of them only partly):
  - Angular URLs built from any field or base variable are understood:
    `entityUrl = environment.REST_API_URL + 'owners'`, `` `${serverApiUrl}api/bank-accounts` ``,
    `getEndpointFor('api/users')`, and calls such as `this.http.get(this.entityUrl + '/' + id)`.
  - A URL kept in a local variable (`const url = ...; this.http.get(url)`), built from
    constants, including one-word constants imported from a neighbouring file.
  - Calls made through a project's own HTTP wrapper service
    (`this.apiRequest.get('api/orders')`) are read like `HttpClient` calls.
  - Spring controllers whose Javadoc contains the word "class" no longer lose their
    `@RequestMapping` prefix.
  - **OpenAPI / Swagger files are a route source.** Controllers that implement interfaces
    generated from a specification get their routes from it, matched by `operationId`.
  - A frontend path and a backend route now match when one has a base prefix the other lacks
    (a context path, or a base URL variable), if two literal segments agree.
  - The root route `/` and bare `/api` no longer link a service to every controller, and call
    paths that are only a variable are dropped.
- **Saving a file is faster in full-stack projects.** The cross-layer pass that runs after each
  save searched the whole project, `node_modules` included, every time. It now prunes excluded
  folders and remembers what it found.

### Changed
- **Results are no longer cut short.** `impact_analysis` listed only the first 10 indirect
  dependents, `get_connections` the first 10 methods, `find_for_task` 8 of its 15 matches,
  `get_pattern` 5 extra classes and `trace_request` 5 dependencies. All are complete now.
  `find_components` and `find_for_task` still return their best 20 and 15 matches, and now say how
  many matched in total. One bound remains: through MCP, `impact_analysis` lists at most the 100
  nearest dependents per group (counts stay exact); `codemind impact --json` lists all.
- Clients that prefer structured content (Claude Code does) now show the model the JSON form of
  each result where they showed the markdown before.
- Requires `mcp` 1.22 or newer (older 1.x releases no longer import with current `pydantic`).

## 0.4.1 — 2026-11-30

### Fixed
- **Graphs made on Windows use forward slashes in file paths**, for files indexed with
  `index_file` and `add_component`. A graph shared between Windows and macOS or Linux
  teammates no longer shows path differences.
- **npm on macOS:** the first `0.4.0` platform packages left out files the program needs;
  `codemind-sh` already installs corrected ones. From this release the platform packages
  carry the normal version number again.
- The Windows package on npm is `@onixsolutions/codemind-sh-win32-x64`. Nothing changes
  for users: `npx codemind-sh` picks it automatically.

## 0.4.0 — 2026-11-29

### Added
- **No Python needed.** CodeMind now ships as a standalone program for macOS (Apple
  Silicon and Intel), Linux (x64 and arm64) and Windows (x64), attached to each GitHub
  Release with SHA-256 checksums.
- **npm package `codemind-sh`.** `npx codemind-sh serve` or `npm install -g codemind-sh`
  installs the standalone program for your system.
- **Install script** for macOS and Linux: `curl -fsSL https://codemind.sh/install.sh | sh`.
- **The Claude Code plugin has no prerequisites.** On first start it downloads the
  program for your system and verifies it against a checksum shipped in the plugin.
  It works on Windows with or without Git Bash.

### Fixed
- **Crash on Windows consoles that are not UTF-8.** Printing a status symbol raised
  `UnicodeEncodeError` when output used a legacy code page.
- `codemind connect` writes a working launch command when run from the standalone program.

## 0.3.0 — 2026-11-29

### Added
- **Claude Code plugin, named `codemind`.** Install it from this repository's
  marketplace and CodeMind's tools are available in every project, with skills that
  tell Claude when to use the graph and four slash commands (`/codemind:impact`,
  `/codemind:trace`, `/codemind:scan`, `/codemind:status`).
- **`codemind serve` needs no `init` or `scan`.** Started on a project it has never
  seen, it sets up `.codemind/` silently and indexes in the background; tool results
  say so until the graph is ready. A folder with no supported source is left untouched.
- **Indexing a file from your own session.** A skill for adding files the parsers do
  not cover (Dart, Kotlin, Go, …) using the assistant you are already talking to. No
  API key.

### Changed
- **`init` asks before registering AI tools, and only writes inside the project.** It
  no longer rewrites Claude Desktop's global config; use
  `codemind connect --tool claude_desktop` for that. `--no-connect` skips registration.

## 0.2.1 — 2026-11-29

### Fixed
- **`codemind serve` crashed on fresh installs.** Version 2 of the MCP SDK removed
  the server API CodeMind uses, and the dependency allowed it. The SDK is now capped
  below 2.0.
- **Duplicate class names resolve to the right class.** When two classes shared a
  simple name (an Angular `AnalyticsService` and a Spring `AnalyticsService`, or two
  DTOs in different packages), edges pointed at whichever the scan met first, so
  Angular components appeared to call Java services directly. The target is now the
  class in the same language and nearest package.
- **Callers survive a class move.** Edges from other files no longer point at a node
  ID that has been removed; they re-attach when the class reappears, including in a
  different package.
- **The watcher now follows scan's rules.** Python files are live-updated (they were
  not), and `node_modules` and build output are ignored (they were re-parsed).
- **Parse failures are reported.** `scan` lists files it could not parse instead of
  dropping them silently.
- **`scan.exclude` in `config.yml` works.** It was never read. One exclude list is now
  used by scan, the watcher, the analyzers and file search.

### Changed
- **No server, no install key, no email prompt.** CodeMind makes no network calls of
  its own. The license layer is removed entirely; `config.yml` no longer carries a
  project id. The donation link is a plain link in `codemind support`.
- **AI enrichment is opt-in.** `scan` used to send the source of unconnected files to
  Anthropic whenever `ANTHROPIC_API_KEY` was set. It now does so only with
  `scan --ai` or `ai.enrich: true`.
- **`ai.model` and `ai.api_key_env` in `config.yml` are honoured** by every AI feature.

### Internal
- CI on every push and pull request (Linux, macOS; Windows informational).
- Tests for the MCP server and the watcher; tests fail on any network connection.

## 0.2.0 — Free & open source (2026-07-07)

The "free pivot": CodeMind is now free and open source (MIT), with no paywall,
no license enforcement, and no telemetry.

### Changed
- **Removed the paywall and license enforcement.** No project limits, no license
  keys required. `codemind/license/enforcer.py` removed; enforcement paths gone
  from the CLI.
- **Offline-safe init.** `codemind init` no longer depends on the license server
  and never blocks on network. Email is now optional.
- **Donation UX.** Gentle, non-blocking donation prompt; message and URL are
  configurable via the server's `/api/pricing` endpoint (with a safe hardcoded
  fallback).
- **License → MIT.** Replaced the Business Source License with MIT to match the
  free & open-source model.

### Fixed
- **BUG-1: cross-layer routing decay.** Incremental file rebuilds now regenerate
  cross-layer (frontend→backend) routing, so `cross_layer` edges no longer decay
  as files are saved during a watch session.
