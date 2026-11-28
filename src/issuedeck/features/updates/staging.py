"""Downloading and verifying an update before anything is changed (FEAT-0014, phase 2).

The installer ZIP and its ``.sha256`` file of a release are downloaded into
``<install>/updates/<version>/`` **while the old version keeps running**. The SHA-256 of the
ZIP is computed from the bytes that were really downloaded and compared with the checksum
file. A download that fails or a hash that does not match is tried again; after the third
failed attempt the update is abandoned: every partial or wrong file is deleted and nothing else
was touched. A file is only ever kept as ``verified`` when its hash matched.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from issuedeck.features.github_sync.client import tls_context
from issuedeck.features.updates.releases import USER_AGENT

MAX_ATTEMPTS = 3
MAX_ZIP_BYTES = 300 * 1024 * 1024  # the installer is about 62 MB
MAX_CHECKSUM_BYTES = 4096
MAX_REDIRECTS = 5
KEEP_VERIFIED = 2
CHUNK = 256 * 1024
VERIFIED_FILE = "verified.json"
_ALLOWED_HOSTS = ("github.com",)
_ALLOWED_SUFFIXES = (".githubusercontent.com",)
_HASH_LINE = re.compile(r"^([0-9a-fA-F]{64})[ \t]+\*?(.+?)\s*$")
_VERSION_DIR = re.compile(r"^\d+\.\d+\.\d+$")

Progress = Callable[..., None] | None


class StageError(Exception):
    """kind: not_installed, unknown_version, not_newer, not_installable, busy, failed."""

    def __init__(self, kind: str, message: str, *, attempts: int = 0) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.attempts = attempts


class _Attempt(Exception):
    """One failed attempt (a download problem or a wrong hash); the next one may succeed."""


@dataclass(frozen=True)
class StagedUpdate:
    version: str
    zip_path: Path
    sha256: str
    size: int
    attempts: int
    verified_at: str


def host_allowed(url: str) -> bool:
    """A download may only come from GitHub over HTTPS (github.com and its asset hosts)."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (
        host in _ALLOWED_HOSTS or any(host.endswith(s) for s in _ALLOWED_SUFFIXES)
    )


def parse_checksum_file(text: str, expected_name: str) -> str:
    """The SHA-256 (lower case hex) the file declares for ``expected_name``."""
    for line in text.splitlines():
        match = _HASH_LINE.match(line.strip())
        if match and match.group(2) == expected_name:
            return match.group(1).lower()
    raise _Attempt(f"the checksum file has no SHA-256 for {expected_name}")


async def _download(
    client: httpx.AsyncClient, url: str, dest: Path, *, limit: int,
    expected_size: int | None = None, progress: Progress = None, label: str = "",
) -> tuple[str, int]:
    """Download ``url`` to ``dest`` and return (sha256 hex, size).

    Redirects are followed by hand and every target must be a GitHub host over HTTPS. The file
    is never larger than ``limit`` (nor than ``expected_size`` when it is known).
    """
    current = url
    for _hop in range(MAX_REDIRECTS + 1):
        if not host_allowed(current):
            raise _Attempt(f"the download address is not allowed: {urlsplit(current).hostname}")
        try:
            async with client.stream("GET", current) as response:
                if response.is_redirect:
                    location = response.headers.get("location", "")
                    current = urljoin(current, location)
                    continue
                if response.status_code != 200:
                    raise _Attempt(f"the download answered HTTP {response.status_code}")
                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > limit:
                    raise _Attempt("the file is larger than the allowed size")
                if expected_size is not None and declared and declared.isdigit() \
                        and int(declared) != expected_size:
                    raise _Attempt("the file size differs from the size of the release asset")
                digest = hashlib.sha256()
                size = 0
                reported = -1
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("wb") as out:
                    async for chunk in response.aiter_bytes(CHUNK):
                        size += len(chunk)
                        if size > limit or (expected_size is not None and size > expected_size):
                            raise _Attempt("the file is larger than expected")
                        digest.update(chunk)
                        out.write(chunk)
                        if progress is not None and expected_size:
                            percent = size * 100 // expected_size
                            if percent != reported and percent % 2 == 0:
                                reported = percent
                                progress("downloading", file=label, done=size,
                                         total=expected_size, percent=percent)
                if expected_size is not None and size != expected_size:
                    raise _Attempt("the file is shorter than the release asset")
                return digest.hexdigest(), size
        except httpx.HTTPError as exc:
            raise _Attempt(f"the download failed: {exc.__class__.__name__}") from exc
    raise _Attempt("too many redirects")


def _remove(path: Path) -> None:
    try:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
    except OSError:
        pass


def read_verified(folder: Path) -> dict[str, Any] | None:
    try:
        data = json.loads((folder / VERIFIED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def prune_staged(updates_dir: Path, *, keep: int = KEEP_VERIFIED) -> list[str]:
    """Keep the ``keep`` most recently verified versions; delete everything else in the
    updates folder that belongs to a version (partial downloads included)."""
    found: list[tuple[str, str]] = []
    for folder in updates_dir.iterdir() if updates_dir.is_dir() else []:
        if not (folder.is_dir() and _VERSION_DIR.fullmatch(folder.name)):
            continue
        verified = read_verified(folder)
        if verified and (folder / str(verified.get("zip", ""))).is_file():
            found.append((str(verified.get("verified_at", "")), folder.name))
        else:
            _remove(folder)
    removed: list[str] = []
    for _stamp, name in sorted(found, reverse=True)[keep:]:
        _remove(updates_dir / name)
        removed.append(name)
    return removed


async def stage_release(
    release: dict[str, Any], updates_dir: Path, *,
    transport: httpx.AsyncBaseTransport | None = None,
    progress: Progress = None,
    attempts: int = MAX_ATTEMPTS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    timeout: float = 60.0,
) -> StagedUpdate:
    """Download and verify the installer of ``release`` (a ``latest`` record of the update
    state). Returns the staged update, or raises ``StageError`` after the last attempt."""
    version = str(release["version"])
    installer, checksum = release["installer"], release["checksum"]
    folder = updates_dir / version
    last_problem = "the download failed"
    used = 0
    for number in range(1, attempts + 1):
        used = number
        _remove(folder)
        folder.mkdir(parents=True, exist_ok=True)
        part = folder / (installer["name"] + ".part")
        try:
            async with httpx.AsyncClient(
                transport=transport, timeout=httpx.Timeout(timeout), verify=tls_context(),
                follow_redirects=False, headers={"User-Agent": USER_AGENT},
            ) as client:
                if progress:
                    progress("connecting", attempt=number, of=attempts)
                sum_path = folder / checksum["name"]
                await _download(
                    client, checksum["url"], sum_path, limit=MAX_CHECKSUM_BYTES,
                    label=checksum["name"],
                )
                expected = parse_checksum_file(
                    sum_path.read_text(encoding="utf-8", errors="replace"), installer["name"],
                )
                actual, size = await _download(
                    client, installer["url"], part, limit=MAX_ZIP_BYTES,
                    expected_size=int(installer["size"]), progress=progress,
                    label=installer["name"],
                )
            if progress:
                progress("verifying", attempt=number)
            if actual != expected:
                raise _Attempt("the SHA-256 of the download does not match the checksum file")
            final = folder / installer["name"]
            part.replace(final)
            stamp = datetime.now(UTC).isoformat(timespec="seconds")
            (folder / VERIFIED_FILE).write_text(json.dumps({
                "version": version, "zip": installer["name"], "sha256": actual, "size": size,
                "verified_at": stamp, "attempts": number,
            }, indent=2), encoding="utf-8")
            prune_staged(updates_dir)
            if progress:
                progress("ready", attempts=number)
            return StagedUpdate(version, final, actual, size, number, stamp)
        except _Attempt as exc:
            last_problem = str(exc)
        except OSError as exc:
            last_problem = f"a file could not be written: {exc.strerror or exc.__class__.__name__}"
        _remove(folder)  # never keep a partial or a wrong file
        if progress:
            progress("failed_attempt", attempt=number, of=attempts, message=last_problem)
        if number < attempts:
            await sleep(min(2.0 * number, 10.0))
    _remove(folder)
    raise StageError(
        "failed",
        f"the update was abandoned after {used} attempts: {last_problem}",
        attempts=used,
    )
