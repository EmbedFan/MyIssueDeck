"""FEAT-0014 phase 2: when an update may be staged, what is written, what is recorded."""

import asyncio
import json

import pytest

from issuedeck.features.updates.staging import StageError

from .fake_releases import FakeUpdateServer, release_payload
from .test_service import RUNNING, _make

NEWER = "0.15.0"


async def _nosleep(seconds):
    return None


def _service(tmp_path, server, **kwargs):
    service, runtime, clock = _make(tmp_path, server, **kwargs)
    service._sleep = _nosleep
    return service, runtime, clock


# ---------------------------------------------------------------- what may be staged

async def test_a_development_instance_never_stages_and_never_touches_the_network(tmp_path):
    server = FakeUpdateServer(NEWER)
    service, *_ = _service(tmp_path, server, installed=False)
    await service.check_now()
    before = server.requests[:]
    with pytest.raises(StageError) as caught:
        await service.stage(NEWER)
    assert caught.value.kind == "not_installed"
    assert server.requests == before  # no download was attempted
    assert not (tmp_path / "install" / "updates").exists()


async def test_nothing_is_staged_before_a_check_has_found_a_release(tmp_path):
    server = FakeUpdateServer(NEWER)
    service, *_ = _service(tmp_path, server)
    with pytest.raises(StageError) as caught:
        await service.stage(NEWER)
    assert caught.value.kind == "unknown_version" and server.requests == []


@pytest.mark.parametrize("version", ["0.14.9", "v9.9.9", "latest", "", "0.15", "0.15.0-rc1"])
async def test_only_the_latest_release_found_by_a_check_can_be_staged(tmp_path, version):
    server = FakeUpdateServer(NEWER)
    service, *_ = _service(tmp_path, server)
    await service.check_now()
    calls = len(server.requests)
    with pytest.raises(StageError) as caught:
        await service.stage(version)
    assert caught.value.kind == "unknown_version"
    assert len(server.requests) == calls


async def test_the_running_or_an_older_version_is_never_staged(tmp_path):
    for version in (RUNNING, "0.13.0"):
        server = FakeUpdateServer(version)
        service, *_ = _service(tmp_path / version, server)
        await service.check_now()
        with pytest.raises(StageError) as caught:
            await service.stage(version)
        assert caught.value.kind == "not_newer"
        assert server.zip_requests == 0


async def test_a_release_without_its_checksum_file_is_never_staged(tmp_path):
    class NoChecksum(FakeUpdateServer):
        @property
        def payload(self):
            return release_payload(self.version, checksum=False, zip_size=len(self.zip_bytes))

    server = NoChecksum(NEWER)
    service, *_ = _service(tmp_path, server)
    await service.check_now()
    with pytest.raises(StageError) as caught:
        await service.stage(NEWER)
    assert caught.value.kind == "not_installable" and server.zip_requests == 0


# ---------------------------------------------------------------- a good download

async def test_a_staged_update_is_recorded_and_nothing_else_is_touched(tmp_path):
    server = FakeUpdateServer(NEWER)
    service, runtime, _ = _service(tmp_path, server)
    await service.check_now()
    install = tmp_path / "install"
    before = sorted(p.name for p in install.iterdir())
    steps = []

    staged = await service.stage(NEWER, progress=lambda step, /, **d: steps.append(step),
                                 actor="tester")

    assert staged.version == NEWER and staged.zip_path.is_file()
    assert sorted(p.name for p in install.iterdir()) == sorted([*before, "updates"])
    assert (install / "install.json").read_text("utf-8") == json.dumps(
        {"product": "myissuedeck", "version": RUNNING, "port": 8765})  # untouched
    stage = service.stage_state()
    assert stage["state"] == "ready" and stage["version"] == NEWER
    assert stage["sha256"] == server.sha and stage["attempts"] == 1
    assert service.state()["stage"] == stage
    assert steps[0] == "connecting" and steps[-1] == "ready"
    entry = [e for e in runtime.audit_log(20) if e["action"] == "update.stage"][0]
    assert entry["actor"] == "tester"
    assert entry["details"] == {
        "version": NEWER, "result": "verified", "attempts": 1, "sha256": server.sha,
    }


async def test_the_audit_log_never_holds_a_token(tmp_path):
    server = FakeUpdateServer(NEWER)
    service, runtime, _ = _service(tmp_path, server, environ={"UPD_TOKEN": "ghp_topsecret"})
    runtime.update_settings({"updates": {"token_env": "UPD_TOKEN"}})
    await service.check_now()
    await service.stage(NEWER)
    log_text = (tmp_path / "data" / "settings_audit.jsonl").read_text("utf-8")
    assert "ghp_topsecret" not in log_text
    assert not any(r.headers.get("authorization") for r in server.requests
                   if r.url.host != "api.github.com")  # no token goes to the download hosts


# ---------------------------------------------------------------- a download that fails

async def test_a_failed_download_is_abandoned_recorded_and_leaves_nothing(tmp_path):
    server = FakeUpdateServer(NEWER, zip_modes=["wrong_hash"])
    service, runtime, _ = _service(tmp_path, server)
    await service.check_now()

    with pytest.raises(StageError) as caught:
        await service.stage(NEWER)

    assert caught.value.attempts == 3 and server.zip_requests == 3
    stage = service.stage_state()
    assert stage["state"] == "failed" and stage["attempts"] == 3
    assert "SHA-256" in stage["message"]
    assert sorted(p.name for p in (tmp_path / "install" / "updates").iterdir()) == ["stage.json"]
    entry = [e for e in runtime.audit_log(20) if e["action"] == "update.stage"][0]
    assert entry["details"] == {"version": NEWER, "result": "failed", "attempts": 3}
    # the old version keeps running: the installed copy is exactly as it was
    assert service.is_installed_copy() is True


async def test_a_new_attempt_after_a_failure_can_succeed(tmp_path):
    server = FakeUpdateServer(NEWER, zip_modes=["http500", "http500", "http500", "ok"])
    service, *_ = _service(tmp_path, server)
    await service.check_now()
    with pytest.raises(StageError):
        await service.stage(NEWER)
    assert service.stage_state()["state"] == "failed"

    staged = await service.stage(NEWER)

    assert staged.attempts == 1 and service.stage_state()["state"] == "ready"


async def test_a_second_download_while_one_runs_is_refused(tmp_path):
    gate = asyncio.Event()
    server = FakeUpdateServer(NEWER, gate=gate)
    service, *_ = _service(tmp_path, server)
    await service.check_now()

    first = asyncio.create_task(service.stage(NEWER))
    for _ in range(100):  # wait until the first download is under way
        if server.zip_requests:
            break
        await asyncio.sleep(0.01)
    assert service.stage_state()["state"] == "running"
    with pytest.raises(StageError) as caught:
        await service.stage(NEWER)
    assert caught.value.kind == "busy"

    gate.set()
    assert (await first).version == NEWER
    assert server.zip_requests == 1  # the refused request did not start another download


async def test_an_interrupted_download_is_recorded_as_failed(tmp_path):
    gate = asyncio.Event()
    server = FakeUpdateServer(NEWER, gate=gate)
    service, *_ = _service(tmp_path, server)
    await service.check_now()
    task = asyncio.create_task(service.stage(NEWER))
    for _ in range(100):
        if server.zip_requests:
            break
        await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert service.stage_state()["state"] == "failed"
    assert "interrupted" in service.stage_state()["message"]
