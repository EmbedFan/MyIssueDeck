"""FEAT-0014 phase 3: when an update may be installed, and what is handed to the helper.

The helper itself is not started here (the launcher is replaced by a recorder); what it does is
tested in ``tests/unit/features/updates/test_apply_update.py``.
"""

import json
import sys
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from issuedeck.features.items.models import Base, WorkSession
from issuedeck.features.updates import apply_update as helper_module
from issuedeck.features.updates.staging import StageError

from .fake_releases import FakeUpdateServer
from .test_service import RUNNING, _make

NEWER = "0.15.0"


async def _nosleep(seconds):
    return None


class Launched:
    def __init__(self):
        self.calls = []

    def __call__(self, command, cwd):
        self.calls.append((command, cwd))


async def _staged(tmp_path, *, server=None, **kwargs):
    server = server or FakeUpdateServer(NEWER)
    service, runtime, clock = _make(tmp_path, server, **kwargs)
    service._sleep = _nosleep
    launched = Launched()
    service._launcher = launched
    service._python_finder = lambda install_dir: Path(sys.executable)
    await service.check_now()
    await service.stage(NEWER)
    return service, runtime, clock, launched, server


# ---------------------------------------------------------------- what may be installed

async def test_a_development_instance_cannot_apply(tmp_path):
    service, _, _, launched, _ = await _staged(tmp_path / "a")
    other, _, _ = _make(tmp_path / "b", FakeUpdateServer(NEWER), installed=False)
    other._launcher = launched
    with pytest.raises(StageError) as caught:
        await other.apply(NEWER)
    assert caught.value.kind == "not_installed" and launched.calls == []


async def test_nothing_can_be_applied_before_a_verified_download(tmp_path):
    server = FakeUpdateServer(NEWER)
    service, *_ = _make(tmp_path, server)
    launched = Launched()
    service._launcher = launched
    service._python_finder = lambda install_dir: Path(sys.executable)
    with pytest.raises(StageError) as caught:
        await service.apply(NEWER)
    assert caught.value.kind == "not_staged"
    await service.check_now()  # found, but still not downloaded
    with pytest.raises(StageError) as caught:
        await service.apply(NEWER)
    assert caught.value.kind == "not_staged" and launched.calls == []


@pytest.mark.parametrize("version", ["0.15.1", "", "latest", "0.14.0"])
async def test_only_the_staged_version_can_be_applied(tmp_path, version):
    service, _, _, launched, _ = await _staged(tmp_path)
    with pytest.raises(StageError) as caught:
        await service.apply(version)
    assert caught.value.kind == "not_staged" and launched.calls == []


async def test_a_download_that_changed_after_it_was_verified_is_not_applied(tmp_path):
    service, _, _, launched, server = await _staged(tmp_path)
    zip_path = tmp_path / "install" / "updates" / NEWER / server.zip_name
    zip_path.write_bytes(zip_path.read_bytes() + b"x")
    with pytest.raises(StageError) as caught:
        await service.apply(NEWER)
    assert caught.value.kind == "not_staged" and "changed" in caught.value.message
    assert launched.calls == []


async def test_a_deleted_download_is_not_applied(tmp_path):
    service, _, _, launched, server = await _staged(tmp_path)
    (tmp_path / "install" / "updates" / NEWER / server.zip_name).unlink()
    with pytest.raises(StageError) as caught:
        await service.apply(NEWER)
    assert caught.value.kind == "not_staged" and launched.calls == []


async def test_without_a_python_outside_the_installation_nothing_is_started(tmp_path):
    service, _, _, launched, _ = await _staged(tmp_path)
    service._python_finder = lambda install_dir: None
    with pytest.raises(StageError) as caught:
        await service.apply(NEWER)
    assert caught.value.kind == "no_python" and launched.calls == []
    assert service.status() is None  # no status was written: nothing began


async def test_a_launcher_that_fails_leaves_a_failed_status_and_an_error(tmp_path):
    service, *_ = await _staged(tmp_path)

    def broken(command, cwd):
        raise OSError(2, "The system cannot find the file specified")

    service._launcher = broken
    with pytest.raises(StageError) as caught:
        await service.apply(NEWER)
    assert caught.value.kind == "no_python"
    status = service.status()
    assert status["state"] == "failed" and "could not be started" in status["message"]


# ---------------------------------------------------------------- what is handed to the helper

async def test_the_helper_gets_exactly_the_verified_file_and_the_facts_it_needs(tmp_path):
    service, runtime, _, launched, server = await _staged(tmp_path)
    install = tmp_path / "install"
    info_before = (install / "install.json").read_text("utf-8")

    record = await service.apply(NEWER, actor="tester")

    (command, cwd), = launched.calls
    assert cwd == install / "updates"
    assert command[0] == sys.executable and command[1] == "-I"
    helper_path = install / "updates" / "apply_update.py"
    assert command[2] == str(helper_path)
    pairs = dict(zip(command[3::2], command[4::2], strict=True))
    assert pairs == {
        "--install": str(install),
        "--zip": str(install / "updates" / NEWER / server.zip_name),
        "--sha256": server.sha, "--old-version": RUNNING, "--new-version": NEWER,
        "--port": "8765", "--online": "auto",
    }
    # the helper is the one of this version of the package
    assert helper_path.read_text("utf-8") == Path(helper_module.__file__).read_text("utf-8")
    assert record["state"] == "starting" and record["old_version"] == RUNNING
    assert service.status()["state"] == "starting" and service.status()["new_version"] == NEWER
    assert (install / "install.json").read_text("utf-8") == info_before  # nothing else changed
    entry = [e for e in runtime.audit_log(20) if e["action"] == "update.apply"][0]
    assert entry["actor"] == "tester"
    assert entry["details"] == {"from": RUNNING, "to": NEWER, "sessions_acknowledged": 0}


async def test_the_installer_settings_are_passed_on(tmp_path):
    service, runtime, _, launched, _ = await _staged(tmp_path)
    runtime.update_settings({"updates": {
        "online": "always",
        "installer_env": "PIP_NO_BINARY=sqlalchemy\nDISABLE_SQLALCHEMY_CEXT=1",
    }})
    await service.apply(NEWER)
    command = launched.calls[0][0]
    assert command[command.index("--online") + 1] == "always"
    envs = [command[i + 1] for i, part in enumerate(command) if part == "--env"]
    assert envs == ["PIP_NO_BINARY=sqlalchemy", "DISABLE_SQLALCHEMY_CEXT=1"]


# ---------------------------------------------------------------- one update at a time

async def test_a_second_apply_while_one_runs_is_refused(tmp_path):
    service, _, clock, launched, _ = await _staged(tmp_path)
    await service.apply(NEWER)
    with pytest.raises(StageError) as caught:
        await service.apply(NEWER)
    assert caught.value.kind == "busy" and len(launched.calls) == 1


async def test_an_update_that_never_finished_does_not_block_for_ever(tmp_path):
    service, _, clock, launched, _ = await _staged(tmp_path)
    await service.apply(NEWER)
    clock.advance(minutes=31)
    status = service.status()
    assert status["state"] == "failed" and "did not finish" in status["message"]
    await service.apply(NEWER)  # a new attempt is allowed
    assert len(launched.calls) == 2


async def test_a_finished_update_does_not_block_a_new_one(tmp_path):
    service, *_, launched, _ = await _staged(tmp_path)
    await service.apply(NEWER)
    status = json.loads((tmp_path / "install" / "updates" / "status.json").read_text("utf-8"))
    status.update(state="failed", step="finished", message="x")
    (tmp_path / "install" / "updates" / "status.json").write_text(json.dumps(status), "utf-8")
    await service.apply(NEWER)
    assert len(launched.calls) == 2


# ---------------------------------------------------------------- work that is going on

@pytest.fixture
async def sessions(tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


async def _session(factory, status, goal="work", agent="claude-code", project="demo"):
    async with factory() as db:
        db.add(WorkSession(
            project_key=project, agent_name=agent, status=status, goal=goal, summary="",
            started_at="2026-11-28T10:00:00+00:00", updated_at="2026-11-28T10:00:00+00:00",
        ))
        await db.commit()


async def test_active_agent_work_sessions_need_an_acknowledgement(tmp_path, sessions):
    service, _, _, launched, _ = await _staged(tmp_path)
    service._session_factory = sessions
    await _session(sessions, "active", goal="Fix the import")
    await _session(sessions, "completed")
    await _session(sessions, "canceled")

    preflight = await service.preflight()
    assert preflight["count"] == 1
    assert preflight["active_sessions"][0] == {
        "project": "demo", "agent": "claude-code", "goal": "Fix the import", "status": "active",
    }
    with pytest.raises(StageError) as caught:
        await service.apply(NEWER)
    assert caught.value.kind == "active_sessions" and launched.calls == []

    await service.apply(NEWER, acknowledge=True)
    assert len(launched.calls) == 1
    entry = service._runtime.audit_log(20)[0]
    assert entry["details"]["sessions_acknowledged"] == 1


async def test_paused_sessions_count_and_finished_ones_do_not(tmp_path, sessions):
    service, *_ = await _staged(tmp_path)
    service._session_factory = sessions
    for status in ("completed", "canceled"):
        await _session(sessions, status)
    assert (await service.preflight())["count"] == 0
    await _session(sessions, "paused")
    assert (await service.preflight())["count"] == 1


async def test_without_a_database_there_is_nothing_to_warn_about(tmp_path):
    service, *_ = await _staged(tmp_path)
    service._session_factory = None
    assert await service.preflight() == {"active_sessions": [], "count": 0}


# ---------------------------------------------------------------- the outcome notice

async def test_the_outcome_is_shown_until_the_administrator_has_seen_it(tmp_path):
    service, *_ = await _staged(tmp_path)
    updates = tmp_path / "install" / "updates"
    assert service.unseen_result() is None
    base = {"old_version": RUNNING, "new_version": NEWER, "message": "m", "seen": False}

    running = {**base, "state": "running", "started_at": service._clock().isoformat()}
    (updates / "status.json").write_text(json.dumps(running), "utf-8")
    assert service.unseen_result() is None  # still running: no outcome yet

    for state in ("succeeded", "rolled_back", "failed"):
        (updates / "status.json").write_text(json.dumps({**base, "state": state}), "utf-8")
        assert service.unseen_result()["state"] == state
        service.mark_seen()
        assert service.unseen_result() is None
        assert service.status()["seen"] is True and service.status()["state"] == state
    service.mark_seen()  # harmless when there is nothing to mark


async def test_a_status_file_that_is_not_valid_is_ignored(tmp_path):
    service, *_ = await _staged(tmp_path)
    updates = tmp_path / "install" / "updates"
    for text in ("{ not json", "[]", '{"no_state": 1}'):
        (updates / "status.json").write_text(text, "utf-8")
        assert service.status() is None and service.unseen_result() is None


# ---------------------------------------------------------------- the backups of the installer

async def test_the_backups_the_installer_made_are_listed_newest_first(tmp_path):
    service, *_ = _make(tmp_path, FakeUpdateServer(NEWER))
    backups = tmp_path / "install" / "backups"
    for name in ("20261127T101500-0.13.0", "20261128T090000-0.14.1", "notes",
                 "20261128-no-time", "20261128T090000-latest", "backup-2026"):
        (backups / name).mkdir(parents=True)
    (backups / "20261128T120000-0.14.2").write_text("a file, not a folder", encoding="utf-8")

    listed = service.backups()

    names = [entry["name"] for entry in listed]
    assert names == ["20261128T090000-0.14.1", "20261127T101500-0.13.0"]
    assert listed[0] == {
        "name": "20261128T090000-0.14.1", "version": "0.14.1", "at": "2026-11-28 09:00",
    }
    assert len(service.backups(limit=1)) == 1


async def test_without_a_backup_folder_the_list_is_empty(tmp_path):
    service, *_ = _make(tmp_path, FakeUpdateServer(NEWER))
    assert service.backups() == []
