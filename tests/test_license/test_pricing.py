"""Tests for the server-driven pricing config + global one-time state flags."""

from __future__ import annotations

import json

from codemind.license import pricing, state
from codemind.license.pricing import (
    DEFAULT_DONATION_URL,
    bundled_default,
    donation_info,
    get_pricing,
    refresh_pricing_cache,
    save_cache,
)
from codemind.license.state import get_flag, load_state, set_flag


class TestPricingFallback:
    """Live → cache → bundled default resolution (offline-safe)."""

    def test_default_when_no_cache_and_offline(self) -> None:
        """No cache file + unreachable server → bundled default."""
        cfg = get_pricing()
        assert cfg["mode"] == "donation"
        assert cfg["donation"]["url"] == DEFAULT_DONATION_URL
        assert "buy me a coffee" in cfg["donation"]["message"]

    def test_refresh_offline_returns_none_and_writes_nothing(self) -> None:
        """Unreachable server: refresh is a silent no-op."""
        assert refresh_pricing_cache() is None
        assert not pricing.PRICING_CACHE_FILE.exists()

    def test_cache_preferred_over_default(self) -> None:
        """A previously fetched config wins over the bundled default."""
        save_cache(
            {
                "mode": "donation",
                "donation": {
                    "enabled": True,
                    "url": "https://paypal.me/from-server",
                    "message": "Server says thanks!",
                },
                "config_version": 7,
            }
        )
        cfg = get_pricing()
        assert cfg["config_version"] == 7
        url, msg = donation_info(cfg)
        assert url == "https://paypal.me/from-server"
        assert msg == "Server says thanks!"

    def test_corrupt_cache_falls_back_to_default(self) -> None:
        pricing.PRICING_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        pricing.PRICING_CACHE_FILE.write_text("{not json", encoding="utf-8")
        cfg = get_pricing()
        assert cfg == bundled_default()

    def test_donation_info_fills_missing_fields(self) -> None:
        """Partial config still yields usable url + message."""
        url, msg = donation_info({"mode": "donation", "donation": {"enabled": True}})
        assert url == DEFAULT_DONATION_URL
        assert msg

    def test_save_cache_is_valid_json(self) -> None:
        save_cache(bundled_default())
        raw = json.loads(pricing.PRICING_CACHE_FILE.read_text(encoding="utf-8"))
        assert raw["mode"] == "donation"


class TestGlobalStateFlags:
    """~/.codemind/state.json one-time flag helpers."""

    def test_missing_file_means_no_flags(self) -> None:
        assert load_state() == {}
        assert get_flag("donation_note_shown") is False

    def test_set_and_get_flag(self) -> None:
        set_flag("donation_note_shown")
        assert get_flag("donation_note_shown") is True
        # another flag stays unset
        assert get_flag("email_prompted") is False

    def test_flags_are_independent(self) -> None:
        set_flag("email_prompted")
        set_flag("donation_note_shown")
        assert get_flag("email_prompted") and get_flag("donation_note_shown")

    def test_corrupt_state_file_is_empty_state(self) -> None:
        state.STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        state.STATE_FILE.write_text("][", encoding="utf-8")
        assert load_state() == {}
        set_flag("x")  # recovers by rewriting
        assert get_flag("x") is True
