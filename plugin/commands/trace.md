---
description: Trace an API path from the frontend code that calls it to the backend code that serves it
argument-hint: </api/path>
---

Call the CodeMind `trace_request` tool with the path `$ARGUMENTS`.

Present the result as a chain from the frontend component, through its service and
the HTTP call, to the backend controller, and then use `get_connections` on that
controller to continue to the service and repository behind it. Give file paths so
each step can be opened. If nothing matches, say which side has no match (no
frontend caller, or no backend route).
