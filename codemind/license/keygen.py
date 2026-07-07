"""License key generation and offline verification.

Key format: ``CM-XXXX-XXXX-XXXX-HHHH``
  - ``CM-``          static prefix
  - ``XXXX-XXXX-XXXX`` 12 random alphanumeric chars (uppercase) — a unique,
    anonymous install id
  - ``HHHH``         4-char HMAC-SHA256 checksum of the 12-char payload

Under the free model the client enforces nothing: an offline key is just a
well-formed anonymous install id, so the source ships **no** secret literal.
The checksum keeps keys well-formed and tamper-evident; a keyed checksum is
only used when the license *server* sets ``CODEMIND_LICENSE_SECRET`` (that
secret lives in the server's own environment, never in this source).
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import string

_ALPHABET = string.ascii_uppercase + string.digits
_SECRET_ENV = "CODEMIND_LICENSE_SECRET"


def _secret() -> bytes:
    """Checksum key: the server env secret if set, otherwise none (no literal)."""
    return os.environ.get(_SECRET_ENV, "").encode()


def generate_trial_key() -> str:
    """Generate a unique offline install key (no baked-in secret).

    Returns a key of the form ``CM-XXXX-XXXX-XXXX-HHHH`` — a well-formed,
    anonymous install id. It validates offline with :func:`is_valid_key`;
    the server will not find it in its database until a successful online
    activation.
    """
    parts = ["".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(3)]
    payload = "-".join(parts)
    checksum = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()[:4].upper()
    return f"CM-{payload}-{checksum}"


def is_valid_key(key: str) -> bool:
    """Verify the HMAC checksum of a license key (offline, O(1))."""
    if not isinstance(key, str) or not key.startswith("CM-"):
        return False
    inner = key[3:]   # strip "CM-"
    parts = inner.split("-")
    if len(parts) != 4:
        return False
    payload = "-".join(parts[:3])
    expected = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()[:4].upper()
    return hmac.compare_digest(parts[3], expected)


def key_payload(key: str) -> str:
    """Return the random payload portion (first 12 chars, no prefix or checksum)."""
    if not key.startswith("CM-"):
        return ""
    parts = key[3:].split("-")
    return "".join(parts[:3])
