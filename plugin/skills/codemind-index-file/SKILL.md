---
name: codemind-index-file
description: Add a source file to the CodeMind graph when the graph has no entry or no connections for it — files in languages CodeMind has no parser for (Dart, Kotlin, Swift, Go, C#, Ruby, Rust, PHP and others), or a component a CodeMind tool reported as not found or unconnected. Use for the files you are working on now, not for the whole project.
---

# Adding a file the graph does not know

CodeMind parses Java, TypeScript and Python itself. Anything else, and the occasional
file its parsers could not connect, can be added by you: you read the file and record
what is in it. This uses the current session; it needs no API key and sends nothing
anywhere new.

## Steps

1. Call `index_file(path)` with the path relative to the project root. It returns the
   file's content and the fields to extract.
2. For each class, service, widget, provider, repository or other named unit in the
   file, call `add_component(name, node_type, file, language, description, methods)`.
   Use the type that matches its role (`service`, `controller`, `repository`, `entity`,
   `component`, or `class` when unsure). List its public methods.
3. If you learned something a later session should know about a component (what it is
   for, a non-obvious dependency, a pitfall), call `enrich_node(component, notes)`.
4. Ask the original question again with `get_connections` or `impact_analysis`.

## Limits

- Do this for files relevant to the task in front of you. Indexing a whole codebase
  this way would spend the session on reading files nobody asked about.
- Record only what the file shows. Do not infer components or connections that are
  not in the code.
- Components added this way are not refreshed automatically when the file changes.
  If you edit such a file substantially, index it again.
