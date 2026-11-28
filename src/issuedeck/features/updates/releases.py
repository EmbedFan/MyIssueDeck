"""Asking GitHub for the latest release of the repository (FEAT-0014).

Only the releases API is used (``GET /repos/<owner>/<name>/releases/latest``), read only, over
TLS that is verified against the certificate store of the operating system. Everything that goes
wrong is reported as a :class:`ReleaseCheckError` with a ``kind``; nothing is raised into the
dashboard.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from issuedeck.core.github_settings import parse_repository
from issuedeck.features.github_sync.client import tls_context
from issuedeck.features.updates.versions import installer_names, parse_version

API_URL = "https://api.github.com"
MAX_NOTES_CHARS = 4000
USER_AGENT = "MyIssueDeck-update-check"


class ReleaseCheckError(Exception):
    """kind: not_found, rate_limit, http, network, invalid."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


@dataclass(frozen=True)
class ReleaseAsset:
    name: str
    size: int
    url: str


@dataclass(frozen=True)
class ReleaseInfo:
    tag: str
    version: str  # "0.14.2", without the leading v
    name: str
    notes: str
    page_url: str
    published_at: str
    installer: ReleaseAsset | None
    checksum: ReleaseAsset | None
    problem: str  # why the release cannot be installed from here; empty when it can

    @property
    def installable(self) -> bool:
        return self.installer is not None and self.checksum is not None and not self.problem


def _asset_prefix(owner: str, name: str, tag: str) -> str:
    return f"https://github.com/{owner}/{name}/releases/download/{tag}/"


def _find_asset(
    assets: list[dict[str, Any]], wanted: str, prefix: str,
) -> ReleaseAsset | None:
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("name") != wanted:
            continue
        url = asset.get("browser_download_url")
        size = asset.get("size")
        # the file must be an asset of this very release of this repository
        if not isinstance(url, str) or url != prefix + wanted:
            return None
        if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
            return None
        return ReleaseAsset(name=wanted, size=size, url=url)
    return None


def parse_release(payload: Any, repository: str) -> ReleaseInfo:
    """A ``ReleaseInfo`` from the JSON of the releases API; ``invalid`` when it is not a release."""
    owner, name = parse_repository(repository)
    if not isinstance(payload, dict):
        raise ReleaseCheckError("invalid", "the answer of GitHub is not a release")
    tag = payload.get("tag_name")
    parsed = parse_version(tag)
    if parsed is None or not isinstance(tag, str):
        raise ReleaseCheckError("invalid", f"the latest release tag {tag!r} is not a version")
    if payload.get("draft") or payload.get("prerelease"):
        raise ReleaseCheckError("not_found", "the latest release is a draft or a pre-release")
    version = ".".join(str(part) for part in parsed)
    tag = tag.strip()
    notes = payload.get("body")
    notes = notes.strip()[:MAX_NOTES_CHARS] if isinstance(notes, str) else ""
    page = payload.get("html_url")
    default_page = f"https://github.com/{owner}/{name}/releases/tag/{tag}"
    if not isinstance(page, str) or not page.startswith(f"https://github.com/{owner}/{name}/"):
        page = default_page
    assets = payload.get("assets")
    assets = assets if isinstance(assets, list) else []
    zip_name, sha_name = installer_names(version)
    prefix = _asset_prefix(owner, name, tag)
    installer = _find_asset(assets, zip_name, prefix)
    checksum = _find_asset(assets, sha_name, prefix)
    missing = [n for n, found in ((zip_name, installer), (sha_name, checksum)) if found is None]
    return ReleaseInfo(
        tag=tag,
        version=version,
        name=str(payload.get("name") or tag)[:200],
        notes=notes,
        page_url=page,
        published_at=str(payload.get("published_at") or ""),
        installer=installer,
        checksum=checksum,
        problem=("the release has no usable asset: " + ", ".join(missing)) if missing else "",
    )


async def fetch_latest_release(
    repository: str,
    *,
    token: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: float = 15.0,
    api_url: str = API_URL,
) -> ReleaseInfo:
    """The latest published release of ``repository`` (``owner/name``)."""
    owner, name = parse_repository(repository)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": USER_AGENT,
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with httpx.AsyncClient(
            base_url=api_url.rstrip("/"), headers=headers, transport=transport,
            timeout=httpx.Timeout(timeout), verify=tls_context(), follow_redirects=False,
        ) as client:
            response = await client.get(f"/repos/{owner}/{name}/releases/latest")
    except httpx.HTTPError as exc:
        raise ReleaseCheckError(
            "network", f"GitHub could not be reached: {exc.__class__.__name__}",
        ) from exc

    status = response.status_code
    if status == 404:
        raise ReleaseCheckError("not_found", f"{owner}/{name} has no published release")
    if status in (403, 429):
        limited = response.headers.get("x-ratelimit-remaining") == "0" or status == 429
        if limited:
            raise ReleaseCheckError(
                "rate_limit", "GitHub's rate limit for unauthenticated requests is used up",
            )
        raise ReleaseCheckError("http", f"GitHub refused the request (HTTP {status})")
    if status != 200:
        raise ReleaseCheckError("http", f"GitHub answered HTTP {status}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ReleaseCheckError("invalid", "the answer of GitHub is not valid JSON") from exc
    return parse_release(payload, repository)
