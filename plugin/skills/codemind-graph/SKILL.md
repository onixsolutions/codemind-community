---
name: codemind-graph
description: Use the CodeMind knowledge graph for structural questions about this codebase — what depends on or calls a component, what breaks if it changes, which frontend code calls which backend endpoint. Use before editing, renaming, moving or deleting a class or service, and when tracing an HTTP request across frontend and backend.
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
| A URL, an endpoint, a failing API call | `trace_request(path)` | The frontend classes that call the path and the backend controller that serves it. |
| "Where is the thing about …?" | `find_components(query)` | Components matching free text. |
| The user asks how to improve or restructure the code | `find_issues(component, refactor=true)` | An ordered refactoring plan with evidence; suggestions, not errors. |
| Looking for bugs, or before a release | `find_issues(component)` | Calls to routes that do not exist, HTTP method mismatches, duplicate routes, circular injection — each with file:line and a suggested fix. Findings marked "check" depend on code CodeMind could not read; confirm before changing anything. |
| The user wants to see the structure | `view_graph(component)` | Opens an interactive picture in their browser. |

Pass simple class names (`DeptService`); the graph resolves them. When a plain text
search answers the question directly (one distinctive name), searching is fine.

## Reading the answers

- **A component is missing or has no connections.** The graph only knows what its
  parsers read (Java, TypeScript, Python). Search the files for anything else.
- **"CodeMind is indexing this project for the first time."** The first scan is still
  running. Wait a few seconds and call the tool again; do not fall back to guessing.
- **Empty impact.** Nothing in the project depends on the component. That is an answer,
  not an error — but confirm the name with `find_components` if it surprises you.
- **`frontend_callers_note`.** The list of frontend callers may be incomplete; search the
  frontend for the path before relying on it.
- The graph gives structure, not behaviour. Read the files it points to before editing.

## What not to do

- Do not call these tools for questions unrelated to code structure.
