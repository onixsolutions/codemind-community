"""Tests for codemind/license — keygen, license state, manager, client.

Free model (free pivot, Jul 2026):
  CodeMind is free — the license key is an anonymous install identity.
  Local file stores only: license_key, email (optional), features.
  There is NO enforcement anywhere: no project limits, no tiers, no expiry.
  All server calls are best-effort; offline is a first-class citizen.
"""

from __future__ import annotations

from unittest.mock import patch

import yaml

from codemind.license.keygen import generate_trial_key, is_valid_key, key_payload
from codemind.license.license import (
    LicenseManager,
    LicenseState,
    FEATURE_AI_ENRICHMENT_BYOK,
    FREE_FEATURES,
)
from codemind.license.client import LicenseClient, _local_free


# ═══════════════════════════════════════════════════════════════
# Keygen tests
# ═══════════════════════════════════════════════════════════════


class TestKeygen:
    def test_generate_returns_cm_prefix(self):
        key = generate_trial_key()
        assert key.startswith("CM-")

    def test_generate_correct_format(self):
        key = generate_trial_key()
        parts = key[3:].split("-")  # strip CM-
        assert len(parts) == 4
        assert all(len(p) == 4 for p in parts)

    def test_generated_key_is_valid(self):
        key = generate_trial_key()
        assert is_valid_key(key)

    def test_tampered_key_invalid(self):
        key = generate_trial_key()
        tampered = key[:-4] + "XXXX"
        assert not is_valid_key(tampered)

    def test_wrong_prefix_invalid(self):
        assert not is_valid_key("XX-AAAA-BBBB-CCCC-DDDD")

    def test_empty_key_invalid(self):
        assert not is_valid_key("")

    def test_key_payload_extraction(self):
        key = generate_trial_key()
        payload = key_payload(key)
        assert len(payload) == 12  # 3 × 4 chars, no dashes

    def test_two_keys_are_different(self):
        assert generate_trial_key() != generate_trial_key()


# ═══════════════════════════════════════════════════════════════
# LicenseManager tests
# ═══════════════════════════════════════════════════════════════


class TestLicenseManager:
    def test_load_missing_file_returns_empty_state(self, tmp_path):
        mgr = LicenseManager(tmp_path / "no-such.yml")
        state = mgr.load()
        assert state.license_key == ""

    def test_email_saved_and_loaded(self, tmp_path):
        mgr = LicenseManager(tmp_path / "license.yml")
        state = LicenseState(license_key="CM-AAAA-BBBB-CCCC-DDDD", email="user@test.com")
        mgr.save(state)
        loaded = mgr.load()
        assert loaded.email == "user@test.com"

    def test_empty_email_is_valid(self, tmp_path):
        """Email is optional — empty email round-trips without error."""
        mgr = LicenseManager(tmp_path / "license.yml")
        mgr.save(LicenseState(license_key="CM-AAAA-BBBB-CCCC-DDDD", email=""))
        loaded = mgr.load()
        assert loaded.email == ""
        assert loaded.license_key == "CM-AAAA-BBBB-CCCC-DDDD"

    def test_save_then_load_round_trips(self, tmp_path):
        mgr = LicenseManager(tmp_path / "license.yml")
        state = LicenseState(
            license_key="CM-AAAA-BBBB-CCCC-DDDD",
            features=list(FREE_FEATURES),
        )
        mgr.save(state)
        loaded = mgr.load()
        assert loaded.license_key == "CM-AAAA-BBBB-CCCC-DDDD"
        assert FEATURE_AI_ENRICHMENT_BYOK in loaded.features

    def test_saved_file_has_correct_fields(self, tmp_path):
        """The local file contains exactly the 3 identity fields."""
        mgr = LicenseManager(tmp_path / "license.yml")
        mgr.save(LicenseState(license_key="CM-TEST-KEY-0000-0000", features=list(FREE_FEATURES)))
        raw = yaml.safe_load((tmp_path / "license.yml").read_text())
        assert set(raw.keys()) == {"license_key", "email", "features"}

    def test_load_old_verbose_file_migrates_silently(self, tmp_path):
        """Old license.yml files with tier/limits/activated_projects load without error."""
        old_format = {
            "license_key": "CM-OLD-FILE-0000-0000",
            "tier": "free",
            "expires_at": None,
            "features": list(FREE_FEATURES),
            "project_limit": 1,
            "grace_days": 7,
            "validated_at": "2026-01-01",
            "activated_projects": ["proj-legacy"],
            "email": "test@example.com",
        }
        f = tmp_path / "license.yml"
        f.write_text(yaml.dump(old_format), encoding="utf-8")
        mgr = LicenseManager(f)
        state = mgr.load()
        # Old enforcement fields silently ignored; identity fields come through
        assert state.license_key == "CM-OLD-FILE-0000-0000"
        assert FEATURE_AI_ENRICHMENT_BYOK in state.features
        assert state.email == "test@example.com"

    def test_corrupt_file_returns_empty_state(self, tmp_path):
        f = tmp_path / "license.yml"
        f.write_text("{{ not: valid: yaml: {{", encoding="utf-8")
        mgr = LicenseManager(f)
        state = mgr.load()
        assert state.license_key == ""

    def test_atomic_write_uses_tmp_file(self, tmp_path):
        mgr = LicenseManager(tmp_path / "license.yml")
        mgr.save(LicenseState())
        assert not (tmp_path / "license.yml.tmp").exists()
        assert (tmp_path / "license.yml").exists()


# ═══════════════════════════════════════════════════════════════
# LicenseClient tests
# ═══════════════════════════════════════════════════════════════


class TestLicenseClient:
    def test_generate_trial_offline_falls_back_locally(self):
        """When server is unreachable, generate_trial returns a local identity (BLOCK-1)."""
        client = LicenseClient()
        with patch("codemind.license.client._post", return_value=None):
            state = client.generate_trial()
        assert is_valid_key(state.license_key)
        assert FEATURE_AI_ENRICHMENT_BYOK in state.features

    def test_generate_trial_offline_never_raises(self):
        """Offline init must never raise — a free local-first tool never blocks."""
        client = LicenseClient()
        with patch("codemind.license.client._post", side_effect=None, return_value=None):
            state = client.generate_trial(email="user@example.com")
        assert state.license_key.startswith("CM-")

    def test_generate_trial_uses_server_response(self):
        server_response = {
            "license_key": "CM-SERV-ERKE-Y000-TEST",
            "tier": "free",
            "email": "user@example.com",
            "expires_at": None,
            "features": [FEATURE_AI_ENRICHMENT_BYOK],
            "project_limit": 1,
            "grace_days": 7,
            "validated_at": "2026-02-26",
            "activated_projects": [],
        }
        client = LicenseClient()
        with patch("codemind.license.client._post", return_value=server_response) as mock_post:
            state = client.generate_trial(email="user@example.com")
        assert state.license_key == "CM-SERV-ERKE-Y000-TEST"
        assert FEATURE_AI_ENRICHMENT_BYOK in state.features
        # email must be passed to the server
        mock_post.assert_called_once_with(
            "/api/licenses/trial", {"email": "user@example.com"}
        )

    def test_generate_trial_no_email_sends_empty_payload(self):
        server_response = {
            "license_key": "CM-SERV-ERKE-Y000-TEST",
            "features": [FEATURE_AI_ENRICHMENT_BYOK],
        }
        client = LicenseClient()
        with patch("codemind.license.client._post", return_value=server_response) as mock_post:
            client.generate_trial()
        mock_post.assert_called_once_with("/api/licenses/trial", {})

    def test_validate_returns_none_when_offline(self):
        client = LicenseClient()
        with patch("codemind.license.client._post", return_value=None):
            result = client.validate("CM-XXXX-YYYY-ZZZZ-AAAA", "proj-id")
        assert result is None

    def test_local_free_has_byok_feature(self):
        state = _local_free()
        assert FEATURE_AI_ENRICHMENT_BYOK in state.features

    def test_local_free_has_valid_key(self):
        state = _local_free()
        assert is_valid_key(state.license_key)
