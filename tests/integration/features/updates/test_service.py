"""FEAT-0014: the release check, its stored state, the banner and the periodic check."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest

from issuedeck.core.runtime_settings import RuntimeSettings
from issuedeck.features.updates.service import UpdateService

from .fake_releases import FakeReleases, release_payload

RUNNING = "0.14.2"
T0 = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


def _install_json(folder, *, version=RUNNING, product="myissuedeck"):
    (folder / "install.json").write_text(
        json.dumps({"product": product, "version": version, "port": 8765}), encoding="utf-8",
    )


def _make(tmp_path, fake, *, installed=True, environ=None, clock=None):
    data = tmp_path / "data"
    install = tmp_path / "install"
    install.mkdir(parents=True, exist_ok=True)
    if installed:
        _install_json(install)
    clock = clock or Clock()
    runtime = RuntimeSettings(data)
    service = UpdateService(
        data_dir=data, install_dir=install, runtime=runtime, version=RUNNING,
        transport=fake.transport, environ=environ, clock=clock,
    )
    return service, runtime, clock


# ---------------------------------------------------------------- is this an installed copy?

def test_only_a_copy_the_installer_put_in_place_is_an_installed_copy(tmp_path):
    fake = FakeReleases()
    assert _make(tmp_path / "a", fake, installed=False)[0].is_installed_copy() is False

    service, *_ = _make(tmp_path / "b", fake)
    assert service.is_installed_copy() is True

    _install_json(tmp_path / "b" / "install", version="0.13.0")  # another version is running
    assert service.is_installed_copy() is False
    _install_json(tmp_path / "b" / "install", product="other")
    assert service.is_installed_copy() is False
    (tmp_path / "b" / "install" / "install.json").write_text("{ not json", encoding="utf-8")
    assert service.is_installed_copy() is False


# ---------------------------------------------------------------- the check and its state

async def test_a_check_stores_the_newer_release(tmp_path):
    fake = FakeReleases(release_payload("0.15.0"))
    service, *_ = _make(tmp_path, fake)

    state = await service.check_now()

    assert state["newer"] is True and state["latest"]["version"] == "0.15.0"
    assert state["latest"]["installable"] is True and state["error"] is None
    assert state["checked_at"] == T0.isoformat(timespec="seconds")
    assert state["repository"] == "EmbedFan/MyIssueDeck" and state["current"] == RUNNING
    stored = json.loads((tmp_path / "data" / "updates" / "state.json").read_text("utf-8"))
    assert stored["latest"]["tag"] == "v0.15.0"


async def test_the_same_or_an_older_release_is_not_newer(tmp_path):
    for version in ("0.14.2", "0.13.0"):
        service, *_ = _make(tmp_path / version, FakeReleases(release_payload(version)))
        state = await service.check_now()
        assert state["newer"] is False and state["latest"]["version"] == version
        assert service.banner() is None


async def test_the_state_survives_a_restart_and_is_judged_against_the_running_version(tmp_path):
    fake = FakeReleases(release_payload("0.15.0"))
    service, runtime, clock = _make(tmp_path, fake)
    await service.check_now()

    again = UpdateService(
        data_dir=tmp_path / "data", install_dir=tmp_path / "install", runtime=runtime,
        version=RUNNING, transport=fake.transport, clock=clock,
    )
    assert again.state()["newer"] is True
    # after the update the running version is 0.15.0: the stored release is no longer newer
    updated = UpdateService(
        data_dir=tmp_path / "data", install_dir=tmp_path / "install", runtime=runtime,
        version="0.15.0", transport=fake.transport, clock=clock,
    )
    assert updated.state()["newer"] is False


async def test_a_failed_check_keeps_the_last_good_result_and_reports_the_error(tmp_path):
    service, *_ = _make(tmp_path, FakeReleases(release_payload("0.15.0")))
    await service.check_now()

    service._transport = FakeReleases(status=500).transport
    state = await service.check_now()

    assert state["error"]["kind"] == "http"
    assert state["latest"]["version"] == "0.15.0" and state["newer"] is True


async def test_an_old_result_of_another_repository_is_dropped_when_the_check_fails(tmp_path):
    service, runtime, _ = _make(tmp_path, FakeReleases(release_payload("0.15.0")))
    await service.check_now()
    runtime.update_settings({"updates": {"repository": "someone/else"}})

    service._transport = FakeReleases(status=404).transport
    state = await service.check_now()

    assert state["latest"] is None and state["newer"] is False
    assert state["error"]["kind"] == "not_found" and state["repository"] == "someone/else"


async def test_a_check_never_raises_even_when_something_unexpected_breaks(tmp_path):
    class Boom:
        def __init__(self):
            self.calls = 0

        async def handle_async_request(self, request):
            self.calls += 1
            raise RuntimeError("bug in the transport")

    service, *_ = _make(tmp_path, FakeReleases())
    service._transport = Boom()
    state = await service.check_now()
    assert state["error"]["kind"] == "invalid" and state["latest"] is None


async def test_the_token_comes_from_the_configured_environment_variable(tmp_path):
    fake = FakeReleases()
    service, runtime, _ = _make(tmp_path, fake, environ={"MY_UPDATE_TOKEN": " ghp_abc "})
    runtime.update_settings({"updates": {"token_env": "MY_UPDATE_TOKEN"}})
    await service.check_now()
    assert fake.requests[0].headers["authorization"] == "Bearer ghp_abc"

    runtime.update_settings({"updates": {"token_env": "UNSET_VARIABLE"}})
    await service.check_now()
    assert "authorization" not in fake.requests[1].headers


# ---------------------------------------------------------------- the banner

async def test_the_banner_shows_a_newer_installable_release_of_an_installed_copy(tmp_path):
    service, *_ = _make(tmp_path, FakeReleases(release_payload("0.15.0")))
    assert service.banner() is None  # nothing checked yet
    await service.check_now()
    assert service.banner() == {
        "version": "0.15.0",
        "url": "https://github.com/EmbedFan/MyIssueDeck/releases/tag/v0.15.0",
    }


async def test_no_banner_for_a_development_instance(tmp_path):
    service, *_ = _make(tmp_path, FakeReleases(release_payload("0.15.0")), installed=False)
    state = await service.check_now()
    assert state["newer"] is True and state["installed_copy"] is False
    assert service.banner() is None


async def test_no_banner_for_a_release_without_its_installer_files(tmp_path):
    for payload in (release_payload("0.15.0", assets=False),
                    release_payload("0.15.0", checksum=False)):
        service, *_ = _make(tmp_path / str(id(payload)), FakeReleases(payload))
        state = await service.check_now()
        assert state["newer"] is True and state["latest"]["installable"] is False
        assert service.banner() is None


# ---------------------------------------------------------------- when a check is due

async def test_a_check_is_due_when_none_was_made_and_again_after_the_interval(tmp_path):
    service, runtime, clock = _make(tmp_path, FakeReleases())
    assert service.due() is True
    await service.check_now()
    assert service.due() is False
    clock.advance(hours=23, minutes=59)
    assert service.due() is False
    clock.advance(minutes=2)
    assert service.due() is True

    runtime.update_settings({"updates": {"check_hours": 1}})
    await service.check_now()
    clock.advance(minutes=61)
    assert service.due() is True


async def test_no_check_is_due_when_the_automatic_check_is_off(tmp_path):
    service, runtime, _ = _make(tmp_path, FakeReleases())
    runtime.update_settings({"updates": {"auto_check": False}})
    assert service.due() is False


# ---------------------------------------------------------------- the periodic check

async def test_a_development_instance_never_asks_github_on_its_own(tmp_path):
    fake = FakeReleases()
    service, *_ = _make(tmp_path, fake, installed=False)
    task = asyncio.create_task(service.run_periodic(initial_delay=0, poll_seconds=0.01))
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert fake.calls == 0


async def test_an_installed_copy_checks_once_when_due_and_not_again_until_due(tmp_path):
    fake = FakeReleases(release_payload("0.15.0"))
    service, *_ = _make(tmp_path, fake)
    task = asyncio.create_task(service.run_periodic(initial_delay=0, poll_seconds=0.01))
    await asyncio.sleep(0.15)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert fake.calls == 1  # polled many times, but the check was due only once
    assert service.banner()["version"] == "0.15.0"


async def test_the_periodic_task_is_cancelled_cleanly_while_waiting(tmp_path):
    service, *_ = _make(tmp_path, FakeReleases())
    task = asyncio.create_task(service.run_periodic(initial_delay=60))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert task.cancelled()
