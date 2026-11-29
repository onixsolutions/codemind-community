"""AI settings — which model to call and where the API key comes from.

AI features are optional and bring-your-own-key. They run only when the user
asks for them (``codemind review``, ``codemind brief``, ``codemind impact --ai``,
``codemind scan --ai`` or ``ai.enrich: true`` in config.yml). Nothing here is
read unless one of those is used.

The values come from the ``ai`` section of ``.codemind/config.yml``::

    ai:
      model: claude-haiku-4-5
      api_key_env: ANTHROPIC_API_KEY
      enrich: false
"""

from __future__ import annotations

import os

DEFAULT_MODEL = "claude-haiku-4-5"
DEFAULT_API_KEY_ENV = "ANTHROPIC_API_KEY"

# Defaults written into config.yml by releases up to 0.2.0. They were never
# read, so treat them as "not set" rather than as a choice the user made.
_LEGACY_MODELS = {"claude-sonnet-4-5-20250929"}
_LEGACY_KEY_ENVS = {"CLAUDE_API_KEY"}

_model = DEFAULT_MODEL
_api_key_env = DEFAULT_API_KEY_ENV


def configure(model: str | None = None, api_key_env: str | None = None) -> None:
    """Apply the project's ``ai`` config for the rest of this process."""
    global _model, _api_key_env
    _model = model if model and model not in _LEGACY_MODELS else DEFAULT_MODEL
    _api_key_env = (
        api_key_env if api_key_env and api_key_env not in _LEGACY_KEY_ENVS
        else DEFAULT_API_KEY_ENV
    )


def model() -> str:
    """The model ID to send with every Anthropic request."""
    return _model


def api_key_env() -> str:
    """Name of the environment variable that holds the API key."""
    return _api_key_env


def api_key() -> str:
    """The user's API key, or an empty string if it is not set."""
    return os.environ.get(_api_key_env, "")
