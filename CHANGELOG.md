# Changelog

All notable changes to CodeMind are documented here.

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
