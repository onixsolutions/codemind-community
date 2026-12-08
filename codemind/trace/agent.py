"""Getting the OpenTelemetry Java agent, only when the user asks (``codemind trace --get-agent``).

CodeMind never downloads anything on its own. With the option it downloads one pinned release
of the agent from the OpenTelemetry project on GitHub, checks its size and SHA-256 against the
values below, and keeps it in the user's CodeMind folder (``~/.codemind/agents/``), not in the
project.

To move to a newer agent release:

1. Pick the release on
   https://github.com/open-telemetry/opentelemetry-java-instrumentation/releases and set
   ``AGENT_VERSION``.
2. Download ``opentelemetry-javaagent.jar`` from that release yourself, then set ``AGENT_SIZE``
   to its size in bytes and ``AGENT_SHA256`` to the output of ``shasum -a 256`` (or
   ``sha256sum``; on Windows ``Get-FileHash``). Check the checksum against the one the release
   publishes, if it publishes one.
3. Try ``codemind trace`` with it on a sample backend: the settings CodeMind writes use
   property names of this agent, which can change between major versions.
"""

from __future__ import annotations

import hashlib
import os
import urllib.request
from collections.abc import Callable
from pathlib import Path

AGENT_VERSION = "2.34.0"
AGENT_URL = ("https://github.com/open-telemetry/opentelemetry-java-instrumentation/releases/download/"
             f"v{AGENT_VERSION}/opentelemetry-javaagent.jar")
AGENT_SIZE = 26_570_962
AGENT_SHA256 = "da44154cea128257779c8a782b9651fd7c0c6aa177cd3810f9a867ac8509555d"
CHUNK = 1 << 16


class AgentDownloadError(RuntimeError):
    """The download failed or the file is not the expected one. Nothing was kept."""


def agents_dir(home: Path | None = None) -> Path:
    """Where downloaded agents are kept: ``~/.codemind/agents``."""
    return (home or Path.home()) / ".codemind" / "agents"


def agent_path(home: Path | None = None, version: str = AGENT_VERSION) -> Path:
    return agents_dir(home) / f"opentelemetry-javaagent-{version}.jar"


def stored_agent(home: Path | None = None) -> Path | None:
    """The agent a previous ``--get-agent`` stored, if it is there."""
    path = agent_path(home)
    return path if path.is_file() else None


def download_agent(
    dest: Path,
    url: str | None = None,
    sha256: str | None = None,
    size: int | None = None,
    progress: Callable[[int], None] | None = None,
    timeout: float = 60,
) -> Path:
    """Download *url* to *dest*, keeping it only if it has exactly *size* bytes and the SHA-256
    *sha256* (by default the pinned release: ``AGENT_URL``, ``AGENT_SHA256``, ``AGENT_SIZE``).
    The file is written next to *dest* first and moved into place when it checks out.

    Raises:
        AgentDownloadError: the download failed, was larger or smaller than expected, or the
            checksum differs. A partial file is removed.
    """
    url, sha256, size = url or AGENT_URL, sha256 or AGENT_SHA256, size or AGENT_SIZE
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{os.getpid()}.part")
    digest, got = hashlib.sha256(), 0
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "codemind"})
        with urllib.request.urlopen(request, timeout=timeout) as response, tmp.open("wb") as out:
            while True:
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                got += len(chunk)
                if got > size:
                    raise AgentDownloadError(f"the file is larger than the expected {size:,} bytes")
                digest.update(chunk)
                out.write(chunk)
                if progress:
                    progress(got)
        if got != size:
            raise AgentDownloadError(f"got {got:,} bytes, expected {size:,}")
        if digest.hexdigest() != sha256:
            raise AgentDownloadError(f"the SHA-256 is {digest.hexdigest()}, expected {sha256}")
        tmp.replace(dest)
    except AgentDownloadError:
        tmp.unlink(missing_ok=True)
        raise
    except OSError as exc:              # network errors, HTTP errors, disk errors
        tmp.unlink(missing_ok=True)
        raise AgentDownloadError(str(exc)) from exc
    return dest
