---
description: Show everything that depends on a component and would be affected by changing it
argument-hint: <ComponentName>
---

Call the CodeMind `impact_analysis` tool for the component `$ARGUMENTS`.

Report, in this order: the components that depend on it directly, the ones affected
transitively, and any frontend or backend counterpart reached through an HTTP call.
Then say in one or two sentences how risky a change looks and what to check first.
If the component is not found, call `find_components` with the same text and offer
the closest matches.
