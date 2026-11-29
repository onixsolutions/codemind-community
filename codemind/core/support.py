"""Donation link and one-time notes.

CodeMind is free and open source, with no license, account or server. This
module holds the only "support the project" data there is: a donation link, the
repository link, and a tiny local state file used to show the donation note
exactly once per machine.

Nothing here touches the network.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# The single place to change the donation destination.
DONATION_URL = "https://paypal.me/alkahtam"

DONATION_MESSAGE = (
    "CodeMind is free and open source. "
    "If it saves you time, you can buy me a coffee."
)

GITHUB_REPO_URL = "https://github.com/onixsolutions/codemind-community"

STATE_FILE = Path.home() / ".codemind" / "state.json"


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
