"""License server HTTP client — graceful offline fallback.

CodeMind is free — the "license key" is just an anonymous install
identity used for optional key recovery. All network calls are
best-effort: any failure (no internet, server down, timeout) silently
falls back to local behaviour. The CLI must NEVER crash or block
because of a license-server outage.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from codemind.license.keygen import generate_trial_key
from codemind.license.license import (
    LicenseManager,
    LicenseState,
    FREE_FEATURES,
)

_TIMEOUT = 5   # seconds — fast enough for CLI startup, long enough to work on slow VPS

_DEFAULT_SERVER = "https://codemind.sh"


def _server_url() -> str:
    return os.environ.get("CODEMIND_LICENSE_SERVER", _DEFAULT_SERVER).rstrip("/")


def _post(path: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    """POST JSON to the license server. Returns parsed JSON or None on any error."""
    url = f"{_server_url()}{path}"
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "codemind-cli/0.1"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            return json.loads(resp.read().decode())
    except (urllib.error.URLError, urllib.error.HTTPError, OSError,
            json.JSONDecodeError, TimeoutError):
        return None


def _get(path: str) -> dict[str, Any] | None:
    url = f"{_server_url()}{path}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "codemind-cli/0.1"},
    )
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            return json.loads(resp.read().decode())
    except (urllib.error.URLError, OSError, json.JSONDecodeError, TimeoutError):
        return None


def _parse_state(data: dict[str, Any]) -> LicenseState:
    return LicenseManager()._from_dict(data)  # type: ignore[attr-defined]


def _local_free() -> LicenseState:
    """Create a locally-generated anonymous install identity.

    Used when the license server is unreachable — CodeMind is free and
    local-first, so this is a full-fledged identity, not a degraded mode.
    The server registers it on a best-effort basis when connectivity returns.
    """
    key = generate_trial_key()
    return LicenseState(
        license_key=key,
        features=list(FREE_FEATURES),
    )


class LicenseClient:
    """Talk to the license server — every call is best-effort."""

    def generate_trial(self, email: str = "") -> LicenseState:
        """Create the install identity, registering it with the server if possible.

        Never raises and never blocks: if the server is unreachable the
        identity is generated locally and the CLI continues offline.
        """
        payload: dict = {"email": email.strip().lower()} if email.strip() else {}
        result = _post("/api/licenses/trial", payload)
        if result:
            try:
                return _parse_state(result)
            except Exception:
                pass
        return _local_free()

    def validate(self, license_key: str, project_id: str) -> LicenseState | None:
        """Best-effort: register project on server, refresh features.

        Returns updated LicenseState or None if the server is unreachable.
        Never blocks the CLI.
        """
        result = _post(
            "/api/licenses/validate",
            {"license_key": license_key, "project_id": project_id},
        )
        if result:
            try:
                return _parse_state(result)
            except Exception:
                pass
        return None

    def register_email(self, license_key: str, email: str) -> bool:
        """Associate an email with a license key for recovery purposes.

        Silently returns False if the server is unreachable.
        """
        result = _post(
            "/api/licenses/register-email",
            {"license_key": license_key, "email": email},
        )
        return result is not None

    def refresh(self, license_key: str) -> LicenseState | None:
        """Pull latest features from server. None if offline."""
        result = _get(f"/api/licenses/{license_key}/status")
        if result:
            try:
                return _parse_state(result)
            except Exception:
                pass
        return None

    def get_pricing(self) -> dict[str, Any] | None:
        """Fetch the server-driven pricing/monetization config.

        GET /api/pricing — best-effort with a short timeout; returns the
        parsed JSON dict, or None on any failure (offline, timeout, bad JSON).
        """
        return _get("/api/pricing")
