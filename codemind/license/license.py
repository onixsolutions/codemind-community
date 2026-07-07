"""License state model and manager for ~/.codemind/license.yml.

CodeMind is free — there is nothing to enforce. The local file stores an
anonymous install identity plus an optional email, used only for key
recovery and (best-effort) server registration:

  license_key — anonymous install ID (CM-XXXX-XXXX-XXXX-XXXX)
  email       — optional; only for license-key recovery
  features    — informational cache from server (AI is BYOK regardless)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# ── Paths ─────────────────────────────────────────────────────────────────────

LICENSE_DIR = Path.home() / ".codemind"
LICENSE_FILE = LICENSE_DIR / "license.yml"

# ── Feature constants (informational only — nothing is gated on these) ────────

FEATURE_AI_ENRICHMENT_BYOK = "ai_enrichment_byok"   # AI with the user's own key
FEATURE_STACK_DISCOVERY_BYOK = "stack_discovery_byok"

FREE_FEATURES: list[str] = [FEATURE_AI_ENRICHMENT_BYOK, FEATURE_STACK_DISCOVERY_BYOK]


@dataclass
class LicenseState:
    """In-memory representation of ~/.codemind/license.yml.

    Minimal by design — an anonymous install identity and an optional email.
    """

    license_key: str = ""
    email: str = ""
    features: list[str] = field(default_factory=list)


class LicenseManager:
    """Read/write ~/.codemind/license.yml atomically."""

    def __init__(self, license_file: Path = LICENSE_FILE) -> None:
        self._path = license_file

    def exists(self) -> bool:
        return self._path.exists()

    def load(self) -> LicenseState:
        """Load license state. Returns empty (no key) if file missing or corrupt."""
        if not self._path.exists():
            return LicenseState()
        try:
            raw = yaml.safe_load(self._path.read_text(encoding="utf-8")) or {}
            return self._from_dict(raw)
        except Exception:
            return LicenseState()

    def save(self, state: LicenseState) -> None:
        """Atomically write license state to disk."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".yml.tmp")
        tmp.write_text(
            yaml.dump(self._to_dict(state), default_flow_style=False,
                      allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        tmp.replace(self._path)

    # ── Private ───────────────────────────────────────────────────────────────

    def _from_dict(self, data: dict[str, Any]) -> LicenseState:
        """Parse any dict (server response or local file) into LicenseState.

        Extra fields from old license.yml files (tier, project_limit, expires_at,
        grace_days, validated_at, activated_projects) are silently ignored —
        migration is automatic the next time save() is called.
        """
        return LicenseState(
            license_key=data.get("license_key", ""),
            email=data.get("email") or "",
            features=list(data.get("features") or []),
        )

    def _to_dict(self, state: LicenseState) -> dict[str, Any]:
        """Write the 3 essential fields — nothing else is stored locally."""
        return {
            "license_key": state.license_key,
            "email": state.email,
            "features": state.features,
        }
