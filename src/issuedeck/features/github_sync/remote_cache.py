"""The project list of the GitHub repository, kept ready (IS-0018).

The import page used to be empty until somebody pressed "Load projects from the repository",
and every press read the tree and one manifest per project. This cache keeps the last list of the
configured repository, branch and folder in memory, so that the page can show it at once, and a
background loop keeps it fresh:

* every ``refresh_minutes`` (setting, default 60, 0 = off) it asks GitHub for the commit the
  branch points at (one request); only when that commit is not the one the list was read from
  does it read the tree and the manifests again;
* an export of this instance marks the list as out of date, so the next check reads it again;
* a failure keeps the old list, is remembered (the page shows it) and delays the next try
  (1, 2, 4 ... minutes, at most an hour), so that an offline PC or a rate limit does not turn
  into a tight loop.

The cache only holds what is read from GitHub. It never writes project data. Nothing runs when
the feature is not set up (no token in the environment, a repository that is not valid).
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from issuedeck.core.errors import IssueDeckError
from issuedeck.features.github_sync.service import (
    GitHubSettings,
    RemoteProject,
    current_head,
    list_projects,
)

log = logging.getLogger(__name__)

INITIAL_DELAY_SECONDS = 20.0
POLL_SECONDS = 60.0
#: A page that is opened while the list was last checked longer ago than this asks for a check
#: in the background (the page itself shows the cached list at once).
STALE_ON_OPEN_SECONDS = 300
MAX_BACKOFF_SECONDS = 3600
FIRST_BACKOFF_SECONDS = 60

Key = tuple[str, str, str]  # (repository, branch, folder)


@dataclass
class RemoteListEntry:
    key: Key
    projects: list[RemoteProject]
    head: str | None  # the commit the list was read from; None: out of date (an export ran)
    fetched_at: datetime  # when the files were read
    checked_at: datetime  # when it was last found to be current


@dataclass(frozen=True)
class RemoteListConfig:
    settings: GitHubSettings
    refresh_minutes: int
    environ: Mapping[str, str] | None
    transport: httpx.AsyncBaseTransport | None


def _key(settings: GitHubSettings) -> Key:
    return (settings.repository, settings.branch, settings.folder)


def remote_list_config(app: Any) -> RemoteListConfig | None:
    """What the background refresh needs, or None when the feature is not set up."""
    runtime = getattr(app.state, "runtime_settings", None)
    if runtime is None:
        return None
    group = runtime.settings()["github"]
    try:
        settings = GitHubSettings.from_group(group)
    except IssueDeckError:
        return None
    environ = getattr(app.state, "github_environ", None)
    if not (environ if environ is not None else os.environ).get(settings.token_env, "").strip():
        return None
    return RemoteListConfig(
        settings=settings, refresh_minutes=int(group.get("refresh_minutes", 60)),
        environ=environ, transport=getattr(app.state, "github_transport", None),
    )


class RemoteListCache:
    def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._entry: RemoteListEntry | None = None
        self._lock = asyncio.Lock()
        self._failures = 0
        self._next_try: datetime | None = None
        self.error: str | None = None
        self.error_at: datetime | None = None

    # ------------------------------------------------------------------ reading

    def get(self, settings: GitHubSettings) -> RemoteListEntry | None:
        """The cached list for these settings, or None (nothing read yet, or the repository,
        branch or folder was changed since)."""
        entry = self._entry
        return entry if entry is not None and entry.key == _key(settings) else None

    def is_stale_on_open(self, settings: GitHubSettings) -> bool:
        entry = self.get(settings)
        if entry is None:
            return True
        return self._clock() - entry.checked_at > timedelta(seconds=STALE_ON_OPEN_SECONDS)

    def should_check_on_open(self, settings: GitHubSettings) -> bool:
        """A page is being opened: is the list old enough to look at the repository again, and
        is a failed try not too recent? (The page shows the cached list either way.)"""
        if self._next_try is not None and self._clock() < self._next_try:
            return False
        return self.is_stale_on_open(settings)

    def due(self, settings: GitHubSettings, refresh_minutes: int) -> bool:
        """Whether the background loop should check now."""
        if refresh_minutes <= 0:
            return False
        now = self._clock()
        if self._next_try is not None and now < self._next_try:
            return False
        entry = self.get(settings)
        if entry is None or entry.head is None:
            return True
        return now - entry.checked_at >= timedelta(minutes=refresh_minutes)

    def invalidate(self) -> None:
        """The repository was changed by this instance: read the list again at the next check
        (the old list stays on show until then)."""
        if self._entry is not None:
            self._entry.head = None
        self._next_try = None

    # ------------------------------------------------------------------ refreshing

    async def refresh(
        self, settings: GitHubSettings, *, environ: Mapping[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None, force: bool = False,
        progress: Callable[..., None] | None = None,
    ) -> RemoteListEntry:
        """Bring the list up to date: one request when the repository is unchanged, otherwise
        (or with ``force``) read the tree and the manifests. Errors are remembered and raised."""
        async with self._lock:
            try:
                head = await current_head(settings, environ=environ, transport=transport)
                entry = self.get(settings)
                now = self._clock()
                if entry is not None and not force and entry.head == head:
                    entry.checked_at = now
                    self._succeeded()
                    return entry
                projects = await list_projects(
                    settings, environ=environ, transport=transport, progress=progress,
                )
            except Exception as exc:
                self._failed(exc)
                raise
            now = self._clock()
            fresh = RemoteListEntry(
                key=_key(settings), projects=projects, head=head, fetched_at=now, checked_at=now,
            )
            self._entry = fresh
            self._succeeded()
            return fresh

    def _succeeded(self) -> None:
        if self.error is not None:
            log.info("github project list: refreshed again after an error")
        self.error = self.error_at = self._next_try = None
        self._failures = 0

    def _failed(self, exc: Exception) -> None:
        message = exc.message if isinstance(exc, IssueDeckError) else str(exc) or type(exc).__name__
        if message != self.error:  # one log line per change, not one per try
            log.warning("github project list: refresh failed: %s", message)
        now = self._clock()
        self.error, self.error_at = message, now
        self._failures += 1
        delay = min(MAX_BACKOFF_SECONDS, FIRST_BACKOFF_SECONDS * 2 ** (self._failures - 1))
        self._next_try = now + timedelta(seconds=delay)

    # ------------------------------------------------------------------ the loop

    async def run_periodic(
        self, load_config: Callable[[], RemoteListConfig | None], *,
        initial_delay: float = INITIAL_DELAY_SECONDS, poll_seconds: float = POLL_SECONDS,
    ) -> None:
        """Keep the list fresh until cancelled. The settings are read again on every round, so a
        change in Settings takes effect without a restart."""
        await asyncio.sleep(initial_delay)
        while True:
            try:
                config = load_config()
                if config is not None and self.due(config.settings, config.refresh_minutes):
                    await self.refresh(
                        config.settings, environ=config.environ, transport=config.transport,
                    )
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - remembered by refresh(); the loop must go on
                log.debug("github project list: background refresh failed", exc_info=True)
            await asyncio.sleep(poll_seconds)
