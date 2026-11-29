# Changelog

All notable changes to CodeMind are documented here.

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
