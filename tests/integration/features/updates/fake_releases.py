"""A scripted stand-in for the GitHub releases API (FEAT-0014).

It is an ``httpx.MockTransport``, so no test needs a network. The handler records every request
so that a test can say what was asked, with which headers, and how often.
"""

from __future__ import annotations

from typing import Any

import httpx

OWNER, REPO = "EmbedFan", "MyIssueDeck"


def release_payload(
    version: str = "0.15.0", *, owner: str = OWNER, repo: str = REPO, assets: bool = True,
    checksum: bool = True, draft: bool = False, prerelease: bool = False,
    body: str = "Release notes", tag: str | None = None, asset_url: str | None = None,
    html_url: str | None = None, zip_size: int = 62_000_000,
) -> dict[str, Any]:
    tag = tag or f"v{version}"
    base = asset_url or f"https://github.com/{owner}/{repo}/releases/download/{tag}"
    zip_name = f"myissuedeck-installer-{version}-win64.zip"
    items = []
    if assets:
        items.append({"name": zip_name, "size": zip_size,
                      "browser_download_url": f"{base}/{zip_name}"})
        if checksum:
            items.append({"name": f"{zip_name}.sha256", "size": 100,
                          "browser_download_url": f"{base}/{zip_name}.sha256"})
        items.append({"name": "SHA256SUMS.txt", "size": 300,
                      "browser_download_url": f"{base}/SHA256SUMS.txt"})
    return {
        "tag_name": tag, "name": f"MyIssueDeck {version}", "body": body, "draft": draft,
        "prerelease": prerelease, "published_at": "2026-11-28T12:00:00Z",
        "html_url": html_url or f"https://github.com/{owner}/{repo}/releases/tag/{tag}",
        "assets": items,
    }


class FakeReleases:
    def __init__(
        self, payload: Any = None, *, status: int = 200,
        headers: dict[str, str] | None = None, raises: Exception | None = None,
        text: str | None = None,
    ) -> None:
        self.payload = release_payload() if payload is None else payload
        self.status = status
        self.headers = headers or {}
        self.raises = raises
        self.text = text
        self.requests: list[httpx.Request] = []

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.raises is not None:
            raise self.raises
        if self.text is not None:
            return httpx.Response(self.status, text=self.text, headers=self.headers)
        return httpx.Response(self.status, json=self.payload, headers=self.headers)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    @property
    def calls(self) -> int:
        return len(self.requests)


class FakeUpdateServer:
    """GitHub's releases API and the download of the two assets, scripted.

    ``zip_modes`` is what the next downloads of the ZIP do, one entry per request (the last one
    repeats): ``ok``, ``wrong_hash``, ``http500``, ``short``, ``long``, ``network``,
    ``short_chunked``, ``long_chunked``, ``evil_redirect``, ``http_redirect``, ``loop``. The
    checksum file is always right for the real ZIP unless ``checksum_text`` is given.
    """

    def __init__(
        self, version: str = "0.15.0", *, zip_bytes: bytes | None = None,
        zip_modes: list[str] | None = None, checksum_text: str | None = None,
        checksum_mode: str = "ok", gate=None,
    ) -> None:
        import hashlib

        self.version = version
        self.zip_bytes = zip_bytes if zip_bytes is not None else (b"PK-installer-" + b"x" * 5000)
        self.zip_name = f"myissuedeck-installer-{version}-win64.zip"
        self.sha = hashlib.sha256(self.zip_bytes).hexdigest()
        self.checksum_text = (
            checksum_text if checksum_text is not None else f"{self.sha}  {self.zip_name}\r\n"
        )
        self.checksum_mode = checksum_mode
        self.zip_modes = zip_modes or ["ok"]
        self.requests: list[httpx.Request] = []
        self.zip_requests = 0
        self.gate = gate  # an asyncio.Event the ZIP download waits for (to test "busy")

    @property
    def payload(self) -> dict[str, Any]:
        return release_payload(self.version, zip_size=len(self.zip_bytes))

    def hosts(self) -> list[str]:
        return [request.url.host for request in self.requests]

    def paths(self) -> list[str]:
        return [request.url.path for request in self.requests]

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host, path = request.url.host, request.url.path
        if host == "api.github.com":
            return httpx.Response(200, json=self.payload)
        base = f"/{OWNER}/{REPO}/releases/download/v{self.version}/"
        if host == "github.com" and path == base + self.zip_name + ".sha256":
            if self.checksum_mode == "http404":
                return httpx.Response(404)
            return httpx.Response(200, text=self.checksum_text)
        if host == "github.com" and path == base + self.zip_name:
            self.zip_requests += 1
            mode = self.zip_modes[min(self.zip_requests - 1, len(self.zip_modes) - 1)]
            if mode == "evil_redirect":
                return httpx.Response(302, headers={"location": "https://evil.example/x.zip"})
            if mode == "http_redirect":
                return httpx.Response(
                    302, headers={"location": "http://objects.githubusercontent.com/x"},
                )
            if mode == "loop":
                return httpx.Response(302, headers={"location": request.url.path})
            return httpx.Response(302, headers={
                "location": "https://objects.githubusercontent.com/asset/" + self.zip_name,
                "x-fake-mode": mode,
            })
        if host == "objects.githubusercontent.com":
            mode = self.zip_modes[min(self.zip_requests - 1, len(self.zip_modes) - 1)]
            if self.gate is not None:
                await self.gate.wait()
            if mode == "http500":
                return httpx.Response(500)
            if mode == "network":
                raise httpx.ConnectError("connection reset")
            body = self.zip_bytes
            if mode == "wrong_hash":
                body = bytes(reversed(body))  # same size, other content
            elif mode == "short":
                body = body[: len(body) // 2]
            elif mode == "long":
                body = body + b"extra bytes"
            elif mode == "short_chunked":  # no Content-Length: only the byte count can tell
                body = body[: len(body) // 2]
            elif mode == "long_chunked":
                body = body + b"extra bytes"
            if mode.endswith("_chunked"):
                async def chunks(data=body):
                    for start in range(0, len(data), 1000):
                        yield data[start:start + 1000]
                return httpx.Response(200, content=chunks(), headers={"x-sha256": self.sha})
            return httpx.Response(200, content=body, headers={"x-sha256": self.sha})
        return httpx.Response(404)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)
