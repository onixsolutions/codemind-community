---
name: codemind-graph
description: Use the CodeMind knowledge graph for structural questions about this codebase — what depends on or calls a component, what breaks if it changes, what already exists for a feature, which frontend code calls which backend endpoint, or which existing module to copy as a pattern. Use before editing, renaming, moving or deleting a class or service, before adding a feature, and when tracing an HTTP request across frontend and backend.
---

# Using the CodeMind graph

This project has a CodeMind knowledge graph: every component (controller, service,
repository, entity, Angular component and service, Python class) and the typed
connections between them (`injects`, `calls`, `extends`, `implements`, `imports`, and
`cross_layer` for a frontend HTTP call that reaches a backend route). The graph is
built by parsing the code and is kept current as files are saved, so its answers are
facts about the code as it is now. Prefer it to searching text when the question is
about structure.

## Which tool for which moment

| Moment | Tool | What you get |
|--------|------|--------------|
| Before changing, renaming, moving or deleting a component | `impact_analysis(component)` | Everything that depends on it, directly and transitively. Read these before editing; update or test the direct dependents. |
| "What does X use?" / "Who uses X?" | `get_connections(component)` | Its dependencies, its dependents, and any frontend or backend counterpart. |
| Starting a feature or a bug fix | `find_for_task(description)` | The components already relevant to the task and the layers that are missing. Reuse what exists before creating anything. |
| Creating a new module, service or endpoint | `get_pattern()` | The most complete existing domain to copy for package layout, naming and layering. |
| "Where is the thing about …?" | `find_components(query)` | Components matching free text. |
| A URL, an endpoint, a failing API call | `trace_request(path)` | The path from the frontend component through its service and the HTTP call to the backend controller. |
| Start of a session, or before a design choice | `get_decisions(limit)` | Earlier decisions recorded for this project and the reasons behind them. |
| After finishing a task that changed structure | `record_decision(summary, components, reason)` | Saves what was built and why, for future sessions. |

Pass simple class names (`DeptService`); the graph resolves them.

## Reading the answers

- **A component is missing or has no connections.** The graph only knows what its
  parsers read (Java, TypeScript, Python). For a file in another language, or one that
  was not picked up, use the `codemind-index-file` skill to add it, then ask again.
- **"CodeMind is indexing this project for the first time."** The first scan is still
  running. Wait a few seconds and call the tool again; do not fall back to guessing.
- **Empty impact.** Nothing in the project depends on the component. That is an answer,
  not an error — but confirm the name with `find_components` if it surprises you.
- The graph gives structure, not behaviour. Read the files it points to before editing.

## What not to do

- Do not call these tools for questions unrelated to code structure.
- Do not record a decision for trivial edits; record one when components were added,
  removed or re-wired, or when a design choice was made that a later session should know.
