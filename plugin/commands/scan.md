---
description: Rebuild the CodeMind graph for this project from scratch
---

Run `codemind scan` in the project root with the shell and report the summary it
prints: how many components and connections were found, how many frontend-to-backend
connections were mapped, and any files it could not parse.

The graph normally updates itself as files are saved, so this is only needed after a
large change made outside the editor (a branch switch, a big merge, a pull). If the
`codemind` command is not on PATH, say so and suggest `pip install -U codemind-sh`.
