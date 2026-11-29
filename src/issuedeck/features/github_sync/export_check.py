"""What an export would change, kept ready and fresh (IS-0019).

The export section of the GitHub page was empty until somebody picked a project and pressed
"Check what would change". The check (a dry run of the export) builds the whole snapshot of the
project, which takes about 0.3 s for 1,000 items (measured) and about 30 to 55 ms for the real
projects of this server, and it asks GitHub for the repository, the branch and the file tree.
This cache keeps the last result per repository, branch, folder and project, and a background
loop keeps it fresh without repeating work that cannot have changed anything:

* A check first takes a cheap *fingerprint* of the project (a few counts and "largest id" values
  of the tables the snapshot is built from, plus the size and time of the document, image,
  saved-search and project files; about 5 ms) and asks GitHub for the commit the branch points
  at (one request). When both equal the ones of the stored result, nothing is built and nothing
  else is read; only the time of the check moves.
* A changed commit (somebody pushed), a changed fingerprint (the project was edited, after 30
  quiet seconds, so a burst of edits makes one check), a result that an export marked as out of
  date, or a result older than the safety limit makes a real dry run.
* Only the dry run is ever done here. Nothing is written to GitHub and nothing is exported.
* The loop looks only at projects whose export section was opened in the last 24 hours, one at
  a time, so a server whose browser is closed does not talk to GitHub for the export check.
* A failure keeps the old result, is remembered (the page shows it, the token never appears in
  it) and delays the next try 1, 2, 4 ... minutes, at most an hour.

The cache holds the small report of the last check, never the snapshot. It writes nothing to
the database or the project data. It does not subscribe to the event bus: that would keep the
live-update watcher polling the database all the time.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, select

from issuedeck.core.config import ConfigRegistry
from issuedeck.core.errors import IssueDeckError
from issuedeck.features.github_sync.service import (
    ExportReport,
    GitHubSettings,
    current_head,
    export_project,
)
from issuedeck.features.items.models import (
    Item,
    ItemDocument,
    ItemEvent,
    ItemImage,
    ItemRelationship,
    ShipRecord,
    WorkSession,
    WorkSessionUpdate,
)

log = logging.getLogger(__name__)

INITIAL_DELAY_SECONDS = 25.0
POLL_SECONDS = 30.0
#: A changed project is checked when its fingerprint has stayed the same for this long.
QUIET_SECONDS = 30
#: A page that is opened while the last check is older than this checks again in the background.
STALE_ON_OPEN_SECONDS = 300
#: Projects whose export section was not opened for this long are left alone by the loop.
VIEWED_WINDOW = timedelta(hours=24)
#: A real dry run at least this many intervals apart, even when nothing seems to have changed.
SAFETY_INTERVALS = 6
MIN_SAFETY_MINUTES = 360
MAX_BACKOFF_SECONDS = 3600
FIRST_BACKOFF_SECONDS = 60

Key = tuple[str, str, str, str]  # (repository, branch, folder, project key)


# ---------------------------------------------------------------------------------------------
# the local fingerprint
# ---------------------------------------------------------------------------------------------

def _files_state(path: Path) -> tuple[Any, ...]:
    """Name, size and time of the files under ``path`` (two levels), or ``()`` when missing."""
    if not path.exists():
        return ()
    if path.is_file():
        stat = path.stat()
        return ((path.name, stat.st_size, stat.st_mtime_ns),)
    found: list[tuple[str, int, int]] = []
    for root, _dirs, names in os.walk(path):
        depth = len(Path(root).relative_to(path).parts)
        if depth > 2:
            continue
        for name in names:
            stat = (Path(root) / name).stat()
            found.append((str(Path(root).relative_to(path) / name), stat.st_size, stat.st_mtime_ns))
    return tuple(sorted(found))


async def local_fingerprint(
    session, registry: ConfigRegistry, project_key: str, *,
    documents_dir: Path | None = None, images_dir: Path | None = None,
) -> str:
    """A short value that changes whenever something the project's snapshot is built from
    changes. It need not be perfect: a change it misses is found by the safety-net check."""
    in_project = select(Item.pk).where(Item.project_key == project_key)
    sessions_of_project = select(WorkSession.id).where(WorkSession.project_key == project_key)
    queries = (
        select(func.count(), func.coalesce(func.max(Item.updated_at), ""))
        .where(Item.project_key == project_key),
        select(func.count(), func.coalesce(func.max(ItemEvent.id), 0))
        .where(ItemEvent.item_pk.in_(in_project)),
        select(func.count(), func.coalesce(func.max(ItemRelationship.id), 0))
        .where(ItemRelationship.from_item_pk.in_(in_project)),
        select(func.count(), func.coalesce(func.max(ShipRecord.id), 0))
        .where(ShipRecord.item_pk.in_(in_project)),
        select(func.count(), func.coalesce(func.max(WorkSession.updated_at), ""))
        .where(WorkSession.project_key == project_key),
        select(func.count(), func.coalesce(func.max(WorkSessionUpdate.id), 0))
        .where(WorkSessionUpdate.session_id.in_(sessions_of_project)),
        select(func.count(), func.coalesce(func.max(ItemDocument.created_at), ""))
        .where(ItemDocument.item_pk.in_(in_project)),
        select(func.count(), func.coalesce(func.max(ItemImage.created_at), ""))
        .where(ItemImage.item_pk.in_(in_project)),
    )
    parts: list[Any] = []
    for query in queries:
        parts.append(tuple((await session.execute(query)).one()))
    server = registry.server
    parts.append(_files_state(Path(server.projects_dir) / f"{project_key}.toml"))
    parts.append(_files_state(Path(server.data_dir) / "searches" / f"{project_key}.json"))
    for folder in (documents_dir, images_dir):
        parts.append(_files_state(Path(folder) / project_key) if folder is not None else ())
    return hashlib.sha256(repr(parts).encode("utf-8")).hexdigest()[:32]


# ---------------------------------------------------------------------------------------------
# the cache
# ---------------------------------------------------------------------------------------------

@dataclass
class ExportCheckEntry:
    key: Key
    report: ExportReport
    head: str | None  # the commit it was compared with; None: an export made it out of date
    local_fp: str  # the fingerprint taken before the dry run
    built_at: datetime  # when the dry run was made
    checked_at: datetime  # when it was last found to be current
    pending_fp: str | None = None  # a newer fingerprint that is waiting for the quiet time
    pending_since: datetime | None = None


@dataclass
class _Backoff:
    failures: int = 0
    next_try: datetime | None = None
    error: str | None = None
    error_at: datetime | None = None


@dataclass(frozen=True)
class ExportCheckConfig:
    settings: GitHubSettings
    refresh_minutes: int
    environ: Mapping[str, str] | None
    transport: httpx.AsyncBaseTransport | None
    session_factory: Any
    registry: ConfigRegistry
    documents_dir: Path | None
    images_dir: Path | None


def export_check_config(app: Any) -> ExportCheckConfig | None:
    """What the loop needs, or None when the feature is not set up (no token, bad repository,
    no settings)."""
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
    return ExportCheckConfig(
        settings=settings, refresh_minutes=int(group.get("refresh_minutes", 60)),
        environ=environ, transport=getattr(app.state, "github_transport", None),
        session_factory=app.state.session_factory, registry=app.state.registry,
        documents_dir=getattr(app.state, "documents_dir", None),
        images_dir=getattr(app.state, "images_dir", None),
    )


class ExportCheckCache:
    def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._entries: dict[Key, ExportCheckEntry] = {}
        self._locks: dict[Key, asyncio.Lock] = {}
        self._backoff: dict[Key, _Backoff] = {}
        self._viewed: dict[str, datetime] = {}

    # ------------------------------------------------------------------ reading

    @staticmethod
    def key_for(settings: GitHubSettings, project_key: str) -> Key:
        return (settings.repository, settings.branch, settings.folder, project_key)

    def get(self, settings: GitHubSettings, project_key: str) -> ExportCheckEntry | None:
        return self._entries.get(self.key_for(settings, project_key))

    def error_for(
        self, settings: GitHubSettings, project_key: str,
    ) -> tuple[str | None, datetime | None]:
        state = self._backoff.get(self.key_for(settings, project_key))
        return (state.error, state.error_at) if state else (None, None)

    def mark_viewed(self, project_key: str) -> None:
        """The export section of this project is being looked at: the loop keeps it fresh."""
        self._viewed[project_key] = self._clock()

    def backing_off(self, settings: GitHubSettings, project_key: str) -> bool:
        state = self._backoff.get(self.key_for(settings, project_key))
        return bool(state and state.next_try and self._clock() < state.next_try)

    def should_check_on_open(
        self, settings: GitHubSettings, project_key: str, fingerprint: str | None,
    ) -> bool:
        """A page is being opened: is the stored result old, out of date or about an older state
        of the project? (The page shows the stored result either way.)"""
        if self.backing_off(settings, project_key):
            return False
        entry = self.get(settings, project_key)
        if entry is None:
            return True
        if entry.head is None or (fingerprint is not None and fingerprint != entry.local_fp):
            return True
        return self._clock() - entry.checked_at > timedelta(seconds=STALE_ON_OPEN_SECONDS)

    # ------------------------------------------------------------------ changing

    def invalidate(self, project_key: str | None = None) -> None:
        """An export changed the repository: compare again at the next check. The old result
        stays on show until then."""
        for key, entry in self._entries.items():
            if project_key is None or key[3] == project_key:
                entry.head = None
                self._backoff.pop(key, None)

    # ------------------------------------------------------------------ checking

    async def check(
        self, settings: GitHubSettings, project_key: str, *, session_factory: Any,
        registry: ConfigRegistry, documents_dir: Path | None = None,
        images_dir: Path | None = None, environ: Mapping[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None, force: bool = False,
        progress: Callable[..., None] | None = None,
    ) -> ExportCheckEntry:
        """Bring the result up to date: only the fingerprint and one GitHub request when nothing
        changed, otherwise (or with ``force``) a dry run of the export. Errors are remembered
        and raised."""
        key = self.key_for(settings, project_key)
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            try:
                async with session_factory() as session:
                    fingerprint = await local_fingerprint(
                        session, registry, project_key,
                        documents_dir=documents_dir, images_dir=images_dir,
                    )
                head = await current_head(settings, environ=environ, transport=transport)
                entry = self._entries.get(key)
                now = self._clock()
                if entry is not None and not force and entry.head == head \
                        and entry.local_fp == fingerprint:
                    entry.checked_at = now
                    entry.pending_fp = entry.pending_since = None
                    self._succeeded(key)
                    return entry
                async with session_factory() as session:
                    report = await export_project(
                        session=session, registry=registry, project_key=project_key,
                        settings=settings, environ=environ, transport=transport,
                        dry_run=True, runtime=None, progress=progress,
                    )
            except Exception as exc:
                self._failed(key, exc)
                raise
            now = self._clock()
            fresh = ExportCheckEntry(
                key=key, report=report, head=head, local_fp=fingerprint, built_at=now,
                checked_at=now,
            )
            self._entries[key] = fresh
            self._succeeded(key)
            return fresh

    def _succeeded(self, key: Key) -> None:
        state = self._backoff.pop(key, None)
        if state is not None and state.error is not None:
            log.info("github export check (%s): checked again after an error", key[3])

    def _failed(self, key: Key, exc: Exception) -> None:
        state = self._backoff.setdefault(key, _Backoff())
        message = exc.message if isinstance(exc, IssueDeckError) else str(exc) or type(exc).__name__
        if message != state.error:  # one log line per change, not one per try
            log.warning("github export check (%s) failed: %s", key[3], message)
        now = self._clock()
        state.error, state.error_at = message, now
        state.failures += 1
        delay = min(MAX_BACKOFF_SECONDS, FIRST_BACKOFF_SECONDS * 2 ** (state.failures - 1))
        state.next_try = now + timedelta(seconds=delay)

    # ------------------------------------------------------------------ the loop

    async def _action(self, config: ExportCheckConfig, project_key: str) -> str | None:
        """What to do for one project now: ``"check"``, ``"force"`` or nothing."""
        settings = config.settings
        if self.backing_off(settings, project_key):
            return None
        entry = self.get(settings, project_key)
        if entry is None:
            return "check"
        async with config.session_factory() as session:
            fingerprint = await local_fingerprint(
                session, config.registry, project_key,
                documents_dir=config.documents_dir, images_dir=config.images_dir,
            )
        now = self._clock()
        if fingerprint != entry.local_fp:
            if entry.pending_fp != fingerprint:  # still changing: wait for the quiet time
                entry.pending_fp, entry.pending_since = fingerprint, now
                return None
            if entry.pending_since is not None \
                    and now - entry.pending_since >= timedelta(seconds=QUIET_SECONDS):
                return "check"
            return None
        entry.pending_fp = entry.pending_since = None
        if entry.head is None:
            return "check"
        interval = timedelta(minutes=config.refresh_minutes)
        if now - entry.checked_at >= interval:
            safety = timedelta(minutes=max(config.refresh_minutes * SAFETY_INTERVALS,
                                           MIN_SAFETY_MINUTES))
            return "force" if now - entry.built_at >= safety else "check"
        return None

    async def poll_once(self, config: ExportCheckConfig) -> list[str]:
        """One round of the loop: the recently viewed projects, one at a time. Returns the
        projects that were checked (for tests)."""
        if config.refresh_minutes <= 0:
            return []
        now = self._clock()
        recent = [p for p, seen in self._viewed.items() if now - seen <= VIEWED_WINDOW]
        known = {p.key for p in config.registry.all_projects()}
        checked: list[str] = []
        for project_key in sorted(recent):
            if project_key not in known:
                continue
            try:
                action = await self._action(config, project_key)
                if action is None:
                    continue
                await self.check(
                    config.settings, project_key, session_factory=config.session_factory,
                    registry=config.registry, documents_dir=config.documents_dir,
                    images_dir=config.images_dir, environ=config.environ,
                    transport=config.transport, force=action == "force",
                )
                checked.append(project_key)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - remembered by check(); go on with the others
                log.debug("github export check: background check failed", exc_info=True)
        return checked

    async def run_periodic(
        self, load_config: Callable[[], ExportCheckConfig | None], *,
        initial_delay: float = INITIAL_DELAY_SECONDS, poll_seconds: float = POLL_SECONDS,
    ) -> None:
        """Keep the results fresh until cancelled. The settings are read again on every round."""
        await asyncio.sleep(initial_delay)
        while True:
            try:
                config = load_config()
                if config is not None:
                    await self.poll_once(config)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - the loop must go on
                log.debug("github export check: round failed", exc_info=True)
            await asyncio.sleep(poll_seconds)
