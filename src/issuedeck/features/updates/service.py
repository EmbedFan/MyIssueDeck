"""Keeps the result of the release check and runs the check (FEAT-0014).

The state lives in ``<data_dir>/updates/state.json`` so a restart keeps the last result. A check
only reads from GitHub. Nothing here ever downloads or installs anything by itself: that is
started by an explicit request of an administrator (see the later phases).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

import issuedeck
from issuedeck.core.runtime_settings import RuntimeSettings
from issuedeck.features.updates.launch import base_python, launch_detached
from issuedeck.features.updates.releases import (
    ReleaseCheckError,
    ReleaseInfo,
    fetch_latest_release,
)
from issuedeck.features.updates.staging import (
    Progress,
    StagedUpdate,
    StageError,
    read_verified,
    sha256_of,
    stage_release,
)
from issuedeck.features.updates.versions import is_newer, parse_version

log = logging.getLogger(__name__)

STATE_FILE = "state.json"
PRODUCT = "myissuedeck"
HELPER_NAME = "apply_update.py"
FINAL_STATES = ("succeeded", "rolled_back", "failed")
RUNNING_STATES = ("starting", "running")
STALE_SECONDS = 30 * 60  # an update that has not finished after half an hour is not running


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, payload: Any) -> None:
    """Write a file in one piece, so a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(payload, out, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp)
        raise


def _release_to_dict(release: ReleaseInfo) -> dict[str, Any]:
    data = asdict(release)
    data["installable"] = release.installable
    return data


class UpdateService:
    def __init__(
        self,
        *,
        data_dir: Path,
        install_dir: Path,
        runtime: RuntimeSettings,
        version: str = issuedeck.__version__,
        transport: httpx.AsyncBaseTransport | None = None,
        environ: Mapping[str, str] | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        session_factory: Any = None,
        launcher: Callable[[list[str], Path], None] = launch_detached,
        python_finder: Callable[[Path], Path | None] = base_python,
    ) -> None:
        self._dir = Path(data_dir) / "updates"
        self._install_dir = Path(install_dir)
        self._runtime = runtime
        self.version = version
        self._transport = transport
        self._environ = environ
        self._clock = clock
        self._sleep = sleep  # the pause between download attempts (replaced in tests)
        self._session_factory = session_factory
        self._launcher = launcher  # starts the helper detached (replaced in tests)
        self._python_finder = python_finder
        self._lock = asyncio.Lock()
        self._stage_lock = asyncio.Lock()

    # ------------------------------------------------------------------ installed copy

    def install_info(self) -> dict[str, Any] | None:
        """The content of ``install.json`` of this installation, or ``None`` (a development
        instance, a Docker or a pip install has none)."""
        data = _read_json(self._install_dir / "install.json")
        return data if isinstance(data, dict) else None

    def is_installed_copy(self) -> bool:
        """True only for a copy that was put in place by the installer and is the version that
        is running now; every other kind of instance is never offered an update."""
        info = self.install_info()
        return bool(
            info and info.get("product") == PRODUCT and info.get("version") == self.version
        )

    # ------------------------------------------------------------------ state

    @property
    def state_path(self) -> Path:
        return self._dir / STATE_FILE

    def _stored(self) -> dict[str, Any]:
        data = _read_json(self.state_path)
        return data if isinstance(data, dict) else {}

    def state(self) -> dict[str, Any]:
        """The last result of a check, with ``newer`` worked out against the running version."""
        stored = self._stored()
        latest = stored.get("latest") if isinstance(stored.get("latest"), dict) else None
        error = stored.get("error") if isinstance(stored.get("error"), dict) else None
        return {
            "installed_copy": self.is_installed_copy(),
            "stage": self.stage_state(),
            "current": self.version,
            "repository": stored.get("repository"),
            "checked_at": stored.get("checked_at"),
            "latest": latest,
            "newer": bool(latest and is_newer(latest.get("version"), self.version)),
            "error": error,
        }

    def banner(self) -> dict[str, str] | None:
        """What the dashboard banner shows: only for an installed copy, only for a newer
        release that can really be installed (both assets are there)."""
        if not self.is_installed_copy():
            return None
        state = self.state()
        latest = state["latest"]
        if not (state["newer"] and latest and latest.get("installable")):
            return None
        return {"version": latest["version"], "url": latest.get("page_url", "")}

    def due(self) -> bool:
        """Whether an automatic check is due now."""
        settings = self._runtime.settings()["updates"]
        if not settings["auto_check"]:
            return False
        checked = self._stored().get("checked_at")
        if not isinstance(checked, str):
            return True
        try:
            last = datetime.fromisoformat(checked)
        except ValueError:
            return True
        age = (self._clock() - last).total_seconds()
        return age >= settings["check_hours"] * 3600

    # ------------------------------------------------------------------ staging (phase 2)

    @property
    def updates_dir(self) -> Path:
        """Where downloaded installers are kept: ``<install>/updates``."""
        return self._install_dir / "updates"

    def stage_state(self) -> dict[str, Any] | None:
        """The result of the last download: ``running``, ``ready`` (verified, waiting for the
        administrator's decision to install) or ``failed`` (abandoned, nothing was changed)."""
        data = _read_json(self.updates_dir / "stage.json")
        return data if isinstance(data, dict) else None

    def _write_stage(self, record: dict[str, Any]) -> None:
        try:
            _write_json(self.updates_dir / "stage.json", record)
        except OSError:
            log.warning("the state of the download could not be saved", exc_info=True)

    def _stageable(self, version: str) -> dict[str, Any]:
        """The release record to download for ``version``, or a ``StageError`` that says why
        not. Only the latest release that a check found, only a newer one, only one whose
        installer files are all there, only for an installed copy."""
        if not self.is_installed_copy():
            raise StageError("not_installed", "this is not an installed copy")
        parsed = parse_version(version)
        state = self.state()
        latest = state["latest"]
        if parsed is None or not latest or parse_version(latest.get("version")) != parsed:
            raise StageError(
                "unknown_version", "that version is not the latest release found by a check",
            )
        if not state["newer"]:
            raise StageError("not_newer", "that version is not newer than the running one")
        if not (latest.get("installable") and latest.get("installer") and latest.get("checksum")):
            raise StageError(
                "not_installable", latest.get("problem") or "the release has no installer files",
            )
        return latest

    async def stage(
        self, version: str, *, progress: Progress = None, actor: str = "dashboard",
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> StagedUpdate:
        """Download and verify the installer of ``version`` (3 attempts, then abandon).

        The old version keeps running; nothing outside ``<install>/updates`` is touched, and a
        failed download leaves no file behind. Raises ``StageError``.
        """
        release = self._stageable(version)
        if self._stage_lock.locked():
            raise StageError("busy", "a download is already running")
        async with self._stage_lock:
            plain = str(release["version"])
            started = self._clock().isoformat(timespec="seconds")
            self._write_stage({"version": plain, "state": "running", "started_at": started})
            try:
                staged = await stage_release(
                    release, self.updates_dir, transport=self._transport, progress=progress,
                    sleep=sleep or self._sleep,
                )
            except StageError as exc:
                self._write_stage({
                    "version": plain, "state": "failed", "message": exc.message,
                    "attempts": exc.attempts, "started_at": started,
                    "finished_at": self._clock().isoformat(timespec="seconds"),
                })
                self._record("update.stage", actor, {
                    "version": plain, "result": "failed", "attempts": exc.attempts,
                })
                raise
            except BaseException:
                self._write_stage({"version": plain, "state": "failed",
                                   "message": "the download was interrupted",
                                   "started_at": started})
                raise
            self._write_stage({
                "version": plain, "state": "ready", "sha256": staged.sha256,
                "size": staged.size, "attempts": staged.attempts, "zip": staged.zip_path.name,
                "started_at": started, "finished_at": staged.verified_at,
            })
            self._record("update.stage", actor, {
                "version": plain, "result": "verified", "attempts": staged.attempts,
                "sha256": staged.sha256,
            })
            return staged

    # ------------------------------------------------------------------ applying (phase 3)

    def status(self) -> dict[str, Any] | None:
        """The state of the update that was started: ``starting``, ``running``, ``succeeded``,
        ``rolled_back`` (it failed and the old version runs again) or ``failed``."""
        data = _read_json(self.updates_dir / "status.json")
        if not isinstance(data, dict) or "state" not in data:
            return None
        if data["state"] in RUNNING_STATES:
            try:
                age = (self._clock() - datetime.fromisoformat(str(data.get("started_at")))
                       ).total_seconds()
            except ValueError:
                age = STALE_SECONDS + 1
            if age > STALE_SECONDS:
                return {**data, "state": "failed",
                        "message": "the update did not finish; see updates\\apply.log"}
        return data

    def backups(self, limit: int = 10) -> list[dict[str, str]]:
        """The backups the installer made before updates, newest first: ``<stamp>-<version>``
        folders in ``<install>/backups``. They hold the data, the configuration and the scripts as
        they were, so that a way back exists (see the documentation: a downgrade is a manual
        step, because the database of a newer version may not be understood by an older one)."""
        folder = self._install_dir / "backups"
        found: list[dict[str, str]] = []
        for path in folder.iterdir() if folder.is_dir() else []:
            stamp, sep, version = path.name.partition("-")
            if not (path.is_dir() and sep and re.fullmatch(r"\d{8}T\d{6}", stamp)
                    and parse_version(version) is not None):
                continue
            moment = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]} {stamp[9:11]}:{stamp[11:13]}"
            found.append({"name": path.name, "version": version, "at": moment})
        found.sort(key=lambda entry: entry["name"], reverse=True)
        return found[:limit]

    def unseen_result(self) -> dict[str, Any] | None:
        """The outcome of the last update while the administrator has not yet seen it."""
        data = self.status()
        if data and data["state"] in FINAL_STATES and not data.get("seen"):
            return data
        return None

    def mark_seen(self) -> None:
        data = _read_json(self.updates_dir / "status.json")
        if isinstance(data, dict) and data.get("state") in FINAL_STATES:
            data["seen"] = True
            try:
                _write_json(self.updates_dir / "status.json", data)
            except OSError:
                log.warning("the update status could not be marked as seen", exc_info=True)

    async def active_sessions(self) -> list[dict[str, str]]:
        """Agent work sessions that are going on (an update restarts the server)."""
        if self._session_factory is None:
            return []
        from sqlalchemy import select

        from issuedeck.features.items.models import WorkSession

        async with self._session_factory() as session:
            rows = (await session.execute(
                select(
                    WorkSession.project_key, WorkSession.agent_name, WorkSession.goal,
                    WorkSession.status,
                )
                .where(WorkSession.status.in_(("active", "paused")))
                .order_by(WorkSession.id.desc()).limit(20),
            )).all()
        return [
            {"project": r[0], "agent": r[1], "goal": (r[2] or "")[:120], "status": r[3]}
            for r in rows
        ]

    async def preflight(self) -> dict[str, Any]:
        """What the administrator should know before installing: the work that is going on.
        (Everything is saved in the database on every write; open editors in other browser tabs
        cannot be seen from here, the dialog warns about them.)"""
        sessions = await self.active_sessions()
        return {"active_sessions": sessions, "count": len(sessions)}

    async def apply(
        self, version: str, *, acknowledge: bool = False, actor: str = "dashboard",
    ) -> dict[str, Any]:
        """Start the installation of the verified, staged update ``version``.

        Only a staged update whose file still has the verified hash; only an installed copy; only
        when no update is running; active agent work sessions need ``acknowledge``. The
        installation runs in a detached helper (the server is stopped and restarted by the
        installer); this call returns at once with the initial status. Raises ``StageError``.
        """
        if not self.is_installed_copy():
            raise StageError("not_installed", "this is not an installed copy")
        stage = self.stage_state()
        parsed = parse_version(version)
        if not (stage and stage.get("state") == "ready" and parsed is not None
                and parse_version(stage.get("version")) == parsed):
            raise StageError("not_staged", "download and verify that version first")
        plain = str(stage["version"])
        if not is_newer(plain, self.version):
            raise StageError("not_newer", "that version is not newer than the running one")
        verified = read_verified(self.updates_dir / plain)
        zip_path = self.updates_dir / plain / str((verified or {}).get("zip", ""))
        if not verified or not zip_path.is_file():
            raise StageError("not_staged", "the downloaded file is missing; download it again")
        digest = await asyncio.to_thread(sha256_of, zip_path)
        if digest != verified.get("sha256") or digest != stage.get("sha256"):
            raise StageError("not_staged", "the downloaded file changed; download it again")
        current = self.status()
        if current and current["state"] in RUNNING_STATES:
            raise StageError("busy", "an update is already running")
        sessions = await self.active_sessions()
        if sessions and not acknowledge:
            raise StageError(
                "active_sessions", f"{len(sessions)} agent work session(s) are active",
            )
        python = self._python_finder(self._install_dir)
        if python is None:
            raise StageError("no_python", "no Python outside the installation was found to run "
                                          "the installer")
        info = self.install_info() or {}
        port = info.get("port")
        if isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536:
            raise StageError("not_installed", "install.json has no valid port")
        settings = self._runtime.settings()["updates"]

        helper = self.updates_dir / HELPER_NAME
        helper.parent.mkdir(parents=True, exist_ok=True)
        helper.write_text(
            (Path(__file__).with_name(HELPER_NAME)).read_text(encoding="utf-8"), encoding="utf-8",
        )
        record = {
            "state": "starting", "step": "starting", "message": "", "old_version": self.version,
            "new_version": plain, "backup": "", "seen": False,
            "started_at": self._clock().isoformat(timespec="seconds"), "finished_at": None,
        }
        self._write_status(record)
        command = [
            str(python), "-I", str(helper), "--install", str(self._install_dir),
            "--zip", str(zip_path), "--sha256", digest, "--old-version", self.version,
            "--new-version", plain, "--port", str(port), "--online", settings["online"],
        ]
        for line in settings["installer_env"].splitlines():
            command += ["--env", line]
        try:
            self._launcher(command, self.updates_dir)
        except OSError as exc:
            record.update(
                state="failed", message=f"the update could not be started: {exc.strerror}",
                finished_at=self._clock().isoformat(timespec="seconds"),
            )
            self._write_status(record)
            raise StageError("no_python", record["message"]) from exc
        self._record("update.apply", actor, {
            "from": self.version, "to": plain, "sessions_acknowledged": len(sessions),
        })
        return record

    def _write_status(self, record: dict[str, Any]) -> None:
        _write_json(self.updates_dir / "status.json", record)

    def _record(self, action: str, actor: str, details: dict[str, Any]) -> None:
        try:
            self._runtime.record(action, actor, details)
        except OSError:
            log.warning("the audit entry %s could not be written", action, exc_info=True)

    # ------------------------------------------------------------------ the check

    def _token(self, settings: Mapping[str, Any]) -> str | None:
        name = settings.get("token_env")
        if not name:
            return None
        env = self._environ if self._environ is not None else os.environ
        return env.get(name, "").strip() or None

    async def check_now(self) -> dict[str, Any]:
        """Ask GitHub for the latest release and store the answer. Never raises: a failure is
        stored as the ``error`` of the state (the last good ``latest`` is kept)."""
        async with self._lock:
            settings = self._runtime.settings()["updates"]
            stored = self._stored()
            record: dict[str, Any] = {
                "repository": settings["repository"],
                "checked_at": self._clock().isoformat(timespec="seconds"),
                "latest": stored.get("latest"),
                "error": None,
            }
            try:
                release = await fetch_latest_release(
                    settings["repository"], token=self._token(settings),
                    transport=self._transport,
                )
                record["latest"] = _release_to_dict(release)
            except ReleaseCheckError as exc:
                record["error"] = {"kind": exc.kind, "message": exc.message}
            except Exception as exc:  # a bug must not take the dashboard down
                log.exception("the release check failed")
                record["error"] = {"kind": "invalid", "message": exc.__class__.__name__}
            if stored.get("repository") != settings["repository"] and record["error"]:
                record["latest"] = None  # an old result of another repository is meaningless
            try:
                _write_json(self.state_path, record)
            except OSError:
                log.warning("the result of the release check could not be saved", exc_info=True)
            return self.state()

    async def run_periodic(
        self, *, initial_delay: float = 60.0, poll_seconds: float = 900.0,
    ) -> None:
        """Check at start and then whenever the interval of the setting has passed. Only an
        installed copy ever asks GitHub on its own; a development instance never does."""
        await asyncio.sleep(initial_delay)
        while True:
            if self.is_installed_copy() and self.due():
                await self.check_now()
            await asyncio.sleep(poll_seconds)
