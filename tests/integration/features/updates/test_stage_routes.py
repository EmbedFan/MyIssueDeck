"""FEAT-0014 phase 2: starting a download from the dashboard and following it.

The endpoints are admin only, answer at once with a job, and never install anything: a staged
update only waits for the administrator's decision.
"""

import asyncio

import pytest

from .conftest import NEWER
from .fake_releases import FakeUpdateServer


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


async def _checked(shell, **server_kwargs):
    """A scripted GitHub that offers NEWER, and a check that has found it."""
    scripted = FakeUpdateServer(NEWER, **server_kwargs)
    shell["install"](scripted=scripted)
    await shell["client"].post("/dashboard/updates/check", headers=_auth(shell["admin"]))
    return scripted


async def _follow(shell, job_id, *, seconds=5.0):
    """Poll the job until it has finished."""
    headers = _auth(shell["admin"])
    for _ in range(int(seconds / 0.02)):
        view = (await shell["client"].get(f"/dashboard/updates/stage/{job_id}",
                                          headers=headers)).json()
        if view["state"] != "running":
            return view
        await asyncio.sleep(0.02)
    raise AssertionError("the download did not finish")


async def _start(shell, version=NEWER, token=None):
    return await shell["client"].post(
        "/dashboard/updates/stage", data={"version": version},
        headers=_auth(token or shell["admin"]),
    )


# ---------------------------------------------------------------- who may use it

@pytest.mark.parametrize("method, path", [
    ("POST", "/dashboard/updates/stage"), ("GET", "/dashboard/updates/stage"),
    ("GET", "/dashboard/updates/stage/abc"),
])
async def test_only_an_administrator_may_stage_or_follow_a_download(shell, method, path):
    scripted = await _checked(shell)
    for token in ("read-secret", "agent-secret"):
        form = {"version": NEWER} if method == "POST" else None
        response = await shell["client"].request(
            method, path, headers=_auth(token), data=form,
        )
        assert response.status_code == 403, (token, path)
    assert scripted.zip_requests == 0  # nothing was downloaded


async def test_nothing_is_downloaded_until_it_is_asked_for(shell):
    scripted = await _checked(shell)
    headers = _auth(shell["admin"])
    await shell["client"].get("/dashboard/updates/state", headers=headers)
    await shell["client"].get("/dashboard/settings", headers=headers)
    await shell["client"].get("/dashboard/example", headers=headers)
    assert scripted.zip_requests == 0
    assert (await shell["client"].get("/dashboard/updates/stage", headers=headers)).json() == {
        "stage": None}


# ---------------------------------------------------------------- refusals

async def test_a_development_instance_cannot_stage(shell):
    scripted = FakeUpdateServer(NEWER)
    shell["install"](installed=False, scripted=scripted)
    await shell["client"].post("/dashboard/updates/check", headers=_auth(shell["admin"]))
    response = await _start(shell)
    assert response.status_code == 409 and response.json()["error"]["code"] == "not_installed"
    assert scripted.zip_requests == 0


@pytest.mark.parametrize("version, code", [
    ("", "unknown_version"), ("0.0.1", "unknown_version"), ("latest", "unknown_version"),
])
async def test_an_unknown_version_is_refused(shell, version, code):
    scripted = await _checked(shell)
    response = await _start(shell, version)
    assert response.status_code == 422 and response.json()["error"]["code"] == code
    assert scripted.zip_requests == 0


async def test_nothing_can_be_staged_before_a_check(shell):
    shell["install"](scripted=FakeUpdateServer(NEWER))
    response = await _start(shell)
    assert response.status_code == 422 and response.json()["error"]["code"] == "unknown_version"


async def test_an_unknown_job_is_not_found(shell):
    response = await shell["client"].get(
        "/dashboard/updates/stage/nope", headers=_auth(shell["admin"]))
    assert response.status_code == 404


# ---------------------------------------------------------------- a download from start to end

async def test_a_download_is_started_followed_and_ends_verified(shell):
    scripted = await _checked(shell)
    started = await _start(shell)
    assert started.status_code == 202
    job_id = started.json()["job"]

    view = await _follow(shell, job_id)

    assert view["state"] == "done" and view["error"] is None
    assert view["result"]["ok"] is True and view["result"]["version"] == NEWER
    assert view["result"]["sha256"] == scripted.sha and view["result"]["attempts"] == 1
    assert view["last"]["step"] == "ready"
    assert [s["step"] for s in view["steps"]][0] == "connecting"
    headers = _auth(shell["admin"])
    stage = (await shell["client"].get("/dashboard/updates/stage", headers=headers)).json()["stage"]
    assert stage["state"] == "ready" and stage["version"] == NEWER
    state = (await shell["client"].get("/dashboard/updates/state", headers=headers)).json()
    assert state["state"]["stage"]["state"] == "ready"
    # it is only downloaded: nothing was installed, nothing was stopped
    assert shell["app"].state.update_service.is_installed_copy() is True
    assert scripted.paths().count("/api/v1/updates/apply") == 0


async def test_the_dashboard_session_of_an_administrator_may_stage(shell):
    await _checked(shell)
    await shell["client"].post("/dashboard/login", data={"token": shell["admin"]})
    started = await shell["client"].post("/dashboard/updates/stage", data={"version": NEWER})
    assert started.status_code == 202


async def test_a_failing_download_ends_as_abandoned_not_as_a_server_error(shell):
    scripted = await _checked(shell, zip_modes=["wrong_hash"])
    started = await _start(shell)
    view = await _follow(shell, started.json()["job"])

    assert started.status_code == 202 and view["state"] == "done"
    assert view["result"]["ok"] is False and view["result"]["kind"] == "failed"
    assert view["result"]["attempts"] == 3 and "SHA-256" in view["result"]["message"]
    assert scripted.zip_requests == 3
    stage = (await shell["client"].get(
        "/dashboard/updates/stage", headers=_auth(shell["admin"]))).json()["stage"]
    assert stage["state"] == "failed" and stage["attempts"] == 3


async def test_a_second_start_while_a_download_runs_is_refused(shell):
    gate = asyncio.Event()
    scripted = await _checked(shell, gate=gate)
    first = await _start(shell)
    assert first.status_code == 202
    for _ in range(200):
        if scripted.zip_requests:
            break
        await asyncio.sleep(0.01)
    second = await _start(shell)
    assert second.status_code == 409 and second.json()["error"]["code"] == "busy"

    gate.set()
    view = await _follow(shell, first.json()["job"])
    assert view["result"]["ok"] is True and scripted.zip_requests == 1
