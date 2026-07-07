"""Server-driven pricing/monetization config — cached, offline-safe.

CodeMind is free. The server exposes ``GET /api/pricing`` describing how the
project is (optionally) supported — today ``mode: donation``, someday maybe
``mode: freemium``. The CLI renders whatever the config says, so a business
model change never requires a CLI release.

Resolution order: live server → last cached copy (~/.codemind/pricing.json)
→ bundled default. Everything works fully offline.
"""

from __future__ import annotations

import json
from typing import Any

from codemind.license.license import LICENSE_DIR

# ── The single place to change the donation destination ──────────────────────
DEFAULT_DONATION_URL = "https://paypal.me/alkahtam"

DEFAULT_DONATION_MESSAGE = (
    "CodeMind is free and open source. "
    "If it saves you time, you can buy me a coffee."
)

GITHUB_REPO_URL = "https://github.com/onixsolutions/codemind-community"

PRICING_CACHE_FILE = LICENSE_DIR / "pricing.json"


def bundled_default() -> dict[str, Any]:
    """The hardcoded fallback config — used when both server and cache miss."""
    return {
        "mode": "donation",
        "donation": {
            "enabled": True,
            "url": DEFAULT_DONATION_URL,
            "message": DEFAULT_DONATION_MESSAGE,
        },
        "free": {"project_limit": None, "features": []},
        "paid": {"enabled": False},
        "config_version": 0,
    }


def _valid(cfg: Any) -> bool:
    """A config is usable if it's a dict with a string mode."""
    return isinstance(cfg, dict) and isinstance(cfg.get("mode"), str)


def load_cached() -> dict[str, Any] | None:
    """Read the last successfully fetched config. None if missing/corrupt."""
    try:
        cfg = json.loads(PRICING_CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    return cfg if _valid(cfg) else None


def save_cache(cfg: dict[str, Any]) -> None:
    """Atomically persist a fetched config next to license.yml."""
    try:
        PRICING_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PRICING_CACHE_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        tmp.replace(PRICING_CACHE_FILE)
    except OSError:
        pass  # cache is a nicety — never fail over it


def refresh_pricing_cache() -> dict[str, Any] | None:
    """Best-effort live fetch of GET /api/pricing; caches on success.

    Never raises and never blocks beyond the client's short timeout.
    Returns the fresh config, or None if the server was unreachable.
    """
    try:
        from codemind.license.client import LicenseClient

        cfg = LicenseClient().get_pricing()
    except Exception:
        return None
    if _valid(cfg):
        save_cache(cfg)
        return cfg
    return None


def get_pricing() -> dict[str, Any]:
    """Return the effective pricing config: cache → bundled default.

    Never touches the network — safe for ``support``/``status`` offline.
    """
    return load_cached() or bundled_default()


def donation_info(cfg: dict[str, Any]) -> tuple[str, str]:
    """Extract (url, message) from a config, falling back to the defaults."""
    donation = cfg.get("donation") or {}
    url = donation.get("url") or DEFAULT_DONATION_URL
    message = donation.get("message") or DEFAULT_DONATION_MESSAGE
    return url, message
