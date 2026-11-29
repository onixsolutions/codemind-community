---
description: Show what the CodeMind graph currently knows about this project
---

Summarise the state of the CodeMind graph for this project using two calls:
`get_pattern` for the languages, frameworks and the most complete domain, and
`get_decisions` with limit 5 for recent recorded decisions.

Report those three things briefly. If `get_pattern` finds nothing, say that the graph
is empty and why that usually is: the first index is still running, or the project
has no Java, TypeScript or Python source.
