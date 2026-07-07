# Contributing to CodeMind

Thanks for your interest in CodeMind! It's free and open source (MIT), and
contributions of all kinds are welcome — bug reports, feature ideas, docs, and code.

## Ways to contribute

| What | Where |
|------|-------|
| Bug report | [Open a bug issue](https://github.com/onixsolutions/codemind-community/issues/new?template=bug_report.md) |
| Feature request | [Open a feature issue](https://github.com/onixsolutions/codemind-community/issues/new?template=feature_request.md) |
| Questions & ideas | [GitHub Discussions](https://github.com/onixsolutions/codemind-community/discussions) |

When filing a bug, please include your `codemind --version`, OS, Python version,
and the steps to reproduce. The issue template walks you through it.

## Development setup

CodeMind targets **Python 3.11+**.

```bash
# Clone
git clone https://github.com/onixsolutions/codemind-community.git
cd codemind-community

# Option A — pip (editable install)
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[all]"

# Option B — Poetry
poetry install --all-extras
poetry shell
```

The `[all]` / `--all-extras` pulls in the optional `anthropic` and `mcp` extras so
you can work on every part of the codebase.

## Running the tests

```bash
pytest -q
```

Every module has a matching test under `tests/`. Please add or update tests for any
change, and keep the suite green. Tests must never make real network or API calls.

## Code style

- Type hints everywhere; Google-style docstrings.
- Max line length 100.
- Use `pathlib.Path` for paths and explicit UTF-8 for file I/O.
- We use `ruff` for linting and `mypy` for type checks:

  ```bash
  ruff check .
  mypy codemind
  ```

## AI features are BYOK

The AI-powered features (enrichment, review, brief, `impact --ai`) are optional and
**bring-your-own-key**: set `ANTHROPIC_API_KEY` in your environment to use them. Core
functionality — graph build, scan, query, scaffold, decisions, and all MCP query
tools — works fully offline with no key.

## License & DCO

CodeMind is licensed under the [MIT License](LICENSE). By submitting a contribution,
you agree that your work is licensed under the same terms. We follow the
[Developer Certificate of Origin](https://developercertificate.org/): sign off your
commits with `git commit -s` to certify you have the right to submit the code.

Welcome aboard, and thank you for helping make CodeMind better!
