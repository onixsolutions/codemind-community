"""Findings a developer has decided about: `.codemind/ignore.yml`.

An endpoint that is planned but not built, a cycle the team accepts: once someone has decided,
the finding should stop coming up, or the list stops being read. Each finding has a stable key
(its kind, its component and the path or target; never a position in a list or a line number),
and the file holds the keys with an optional reason and date. It is plain YAML, meant to be
committed and reviewed like code.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date as _date
from pathlib import Path

import yaml

IGNORE_FILE = "ignore.yml"

_HEADER = (
    "# Findings you have decided about. `codemind issues` and `codemind refactor` hide these;\n"
    "# `--all` shows them, marked. Commit this file so the whole team sees the same list.\n"
    "#   add:    codemind issues --ignore \"<key>\" --reason \"why\"\n"
    "#   remove: codemind issues --unignore \"<key>\"\n"
)


class IgnoreFileError(ValueError):
    """The ignore file exists but cannot be understood. Nothing is hidden in that case."""


@dataclass
class IgnoreEntry:
    key: str
    reason: str = ""
    date: str = ""


def members_key(ids: list[str]) -> str:
    """One name for a group of components (a cycle), whatever order they are listed in."""
    members = sorted(set(ids))
    if len(members) <= 3:
        return "+".join(members)
    digest = hashlib.sha1("\n".join(members).encode("utf-8")).hexdigest()[:8]
    return f"{members[0]}+{len(members) - 1}more-{digest}"


def load_ignored(codemind_dir: Path) -> dict[str, IgnoreEntry]:
    """Entries by key. A missing file is an empty list.

    Raises:
        IgnoreFileError: the file is not valid YAML or not in the expected shape.
    """
    path = codemind_dir / IGNORE_FILE
    if not path.exists():
        return {}
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
        raise IgnoreFileError(f"{path.name} could not be read: {str(exc).splitlines()[0]}") from exc
    if raw is None:
        return {}
    rows = raw.get("ignored") if isinstance(raw, dict) else None
    if rows is None and isinstance(raw, dict) and not raw:
        return {}
    if not isinstance(rows, list):
        raise IgnoreFileError(f"{path.name} must hold a list under `ignored:`")
    entries: dict[str, IgnoreEntry] = {}
    for n, row in enumerate(rows, 1):
        if isinstance(row, str):
            row = {"key": row}
        if not isinstance(row, dict) or not isinstance(row.get("key"), str) or not row["key"].strip():
            raise IgnoreFileError(f"{path.name}: entry {n} has no `key`")
        key = row["key"].strip()
        entries[key] = IgnoreEntry(
            key=key,
            reason=str(row.get("reason") or "").strip(),
            date=str(row.get("date") or "").strip(),
        )
    return entries


def read_ignored(codemind_dir: Path | None) -> tuple[dict[str, IgnoreEntry], str]:
    """Like :func:`load_ignored`, for showing: (entries, error). On an error nothing is ignored."""
    if codemind_dir is None:
        return {}, ""
    try:
        return load_ignored(codemind_dir), ""
    except IgnoreFileError as exc:
        return {}, str(exc)


def save_ignored(codemind_dir: Path, entries: dict[str, IgnoreEntry]) -> Path:
    """Write the file atomically, sorted by key so diffs stay small."""
    path = codemind_dir / IGNORE_FILE
    rows = []
    for key in sorted(entries):
        e = entries[key]
        row = {"key": e.key}
        if e.reason:
            row["reason"] = e.reason
        if e.date:
            row["date"] = e.date
        rows.append(row)
    body = yaml.safe_dump({"ignored": rows}, sort_keys=False, allow_unicode=True, default_flow_style=False,
                          width=1000)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(_HEADER + body, encoding="utf-8")
    tmp.replace(path)
    return path


def add_ignored(codemind_dir: Path, keys: list[str], reason: str = "", today: str | None = None) -> Path:
    """Record *keys* as known. An entry that exists keeps its date and takes the new reason, if any."""
    entries = load_ignored(codemind_dir)
    stamp = today or _date.today().isoformat()
    for key in keys:
        old = entries.get(key)
        entries[key] = IgnoreEntry(key=key, reason=reason or (old.reason if old else ""),
                                   date=old.date if old and old.date else stamp)
    return save_ignored(codemind_dir, entries)


def remove_ignored(codemind_dir: Path, keys: list[str]) -> list[str]:
    """Forget *keys*. Returns the ones that were in the file."""
    entries = load_ignored(codemind_dir)
    removed = [k for k in keys if entries.pop(k, None) is not None]
    if removed:
        save_ignored(codemind_dir, entries)
    return removed


def shell_quote(text: str) -> str:
    """Quote *text* for a command line someone will paste.

    Double quotes are understood by sh, zsh, PowerShell and cmd; single quotes are used only
    when the text holds a character double quotes would still expand.
    """
    if not any(c in text for c in '$`"\\!'):
        return f'"{text}"'
    return "'" + text.replace("'", "'\\''") + "'"


def ignore_command(command: str, key: str, undo: bool = False) -> str:
    """The command that marks a finding as known (or, with *undo*, shows it again)."""
    return f"codemind {command} {'--unignore' if undo else '--ignore'} {shell_quote(key)}"


def mark(found: list, ignored: dict[str, IgnoreEntry]) -> tuple[list, list]:
    """Split findings (anything with a ``key``) into (shown, ignored), keeping their order."""
    shown = [f for f in found if f.key not in ignored]
    hidden = [f for f in found if f.key in ignored]
    return shown, hidden


def finding_dict(finding, ignored: dict[str, IgnoreEntry]) -> dict:
    """A finding as JSON, with whether it is ignored and why."""
    data = finding.to_dict()
    entry = ignored.get(finding.key)
    data["ignored"] = entry is not None
    if entry is not None:
        data["ignore_reason"] = entry.reason
        data["ignore_date"] = entry.date
    return data
