"""Tiny global CLI state — one-time flags in ~/.codemind/state.json.

Used for things that must happen exactly once per machine, ever:
the one-time donation note after ``init``, and the one-time optional
email prompt. Never required for anything to work — a missing or
corrupt file just means "no flags set".
"""

from __future__ import annotations

import json
from typing import Any

from codemind.license.license import LICENSE_DIR

STATE_FILE = LICENSE_DIR / "state.json"


def load_state() -> dict[str, Any]:
    """Read the global state file. Empty dict if missing or corrupt."""
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state: dict[str, Any]) -> None:
    """Atomically write the global state file. Silently no-ops on I/O errors."""
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        tmp.replace(STATE_FILE)
    except OSError:
        pass


def get_flag(name: str) -> bool:
    """True if a one-time flag has been set."""
    return bool(load_state().get(name))


def set_flag(name: str, value: bool = True) -> None:
    """Set a one-time flag."""
    state = load_state()
    state[name] = value
    save_state(state)
