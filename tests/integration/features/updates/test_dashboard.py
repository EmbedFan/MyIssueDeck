"""FEAT-0014 phase 1: the update banner, the Settings card and the admin-only endpoints.

The tests run the real application (``create_app``) with its real authentication; only GitHub
is replaced by a local stand-in.
"""


import pytest

from issuedeck import __version__
from issuedeck.features.updates.service import UpdateService

from .fake_releases import FakeReleases, release_payload

NEWER = "99.0.0"


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------- the application wiring

async def test_the_application_has_an_update_service_and_cancels_its_task_on_shutdown(shell):
    assert isinstance(shell["app"].state.update_service, UpdateService)
    # leaving the fixture runs the shutdown: the periodic task is cancelled without an error


# ---------------------------------------------------------------- who may use the endpoints

@pytest.mark.parametrize("method, path", [
    ("GET", "/dashboard/updates/state"), ("POST", "/dashboard/updates/check"),
])
async def test_only_an_administrator_may_use_the_update_endpoints(shell, method, path):
    client = shell["client"]
    shell["install"]()
    for token in ("read-secret", "agent-secret"):
        denied = await client.request(method, path, headers=_auth(token))
        assert denied.status_code == 403, (token, denied.text)
    assert (await client.request(method, path, headers=_auth("wrong"))).status_code in (401, 303)
    assert (await client.request(method, path)).status_code in (401, 303)  # no credential at all
    ok = await client.request(method, path, headers=_auth(shell["admin"]))
    assert ok.status_code == 200


async def test_the_dashboard_session_of_an_administrator_may_check(shell):
    client = shell["client"]
    shell["install"]()
    await client.post("/dashboard/login", data={"token": shell["admin"]})
    response = await client.post("/dashboard/updates/check")
    assert response.status_code == 200 and response.json()["state"]["newer"] is True


async def test_nothing_under_api_can_start_a_check(shell):
    """The check is not offered on the /api paths, where read and agent tokens are admitted."""
    shell["install"]()
    for path in ("/api/v1/updates", "/api/v1/updates/check"):
        for method in ("GET", "POST"):
            response = await shell["client"].request(method, path, headers=_auth("agent-secret"))
            assert response.status_code in (404, 405)


# ---------------------------------------------------------------- state and check

async def test_state_shows_the_last_result_and_asks_github_for_nothing(shell):
    fake = shell["install"]()
    response = await shell["client"].get("/dashboard/updates/state", headers=_auth(shell["admin"]))
    body = response.json()
    assert body["state"]["latest"] is None and body["state"]["installed_copy"] is True
    assert body["banner"] is None and fake.calls == 0


async def test_a_check_returns_the_state_and_the_banner(shell):
    fake = shell["install"]()
    response = await shell["client"].post("/dashboard/updates/check", headers=_auth(shell["admin"]))
    body = response.json()
    assert fake.calls == 1
    assert body["state"]["newer"] is True and body["state"]["latest"]["version"] == NEWER
    assert body["banner"]["version"] == NEWER


async def test_a_failed_check_is_part_of_the_answer_not_an_error_status(shell):
    shell["install"]()
    shell["app"].state.update_service._transport = FakeReleases(status=503).transport
    response = await shell["client"].post("/dashboard/updates/check", headers=_auth(shell["admin"]))
    assert response.status_code == 200
    assert response.json()["state"]["error"]["kind"] == "http"


# ---------------------------------------------------------------- the banner

async def test_the_banner_appears_on_dashboard_pages_for_an_installed_copy(shell):
    shell["install"]()
    headers = _auth(shell["admin"])
    await shell["client"].post("/dashboard/updates/check", headers=headers)

    page = await shell["client"].get("/dashboard/example", headers=headers)

    assert 'data-update-banner data-version="99.0.0"' in page.text
    assert "Version 99.0.0 of MyIssueDeck is available." in page.text
    assert "https://github.com/EmbedFan/MyIssueDeck/releases/tag/v99.0.0" in page.text
    assert "data-update-dismiss" in page.text and "/dashboard/static/js/updates.js" in page.text


async def test_the_banner_follows_the_language(shell):
    shell["install"]()
    headers = _auth(shell["admin"])
    await shell["client"].post("/dashboard/updates/check", headers=headers)
    page = await shell["client"].get(
        "/dashboard/example", headers={**headers, "Cookie": "issuedeck_lang=hu"})
    assert "A MyIssueDeck 99.0.0 verziója elérhető." in page.text


async def test_no_banner_for_a_development_instance_or_without_a_newer_release(shell):
    headers = _auth(shell["admin"])
    shell["install"](installed=False)
    await shell["client"].post("/dashboard/updates/check", headers=headers)
    assert "data-update-banner" not in (
        await shell["client"].get("/dashboard/example", headers=headers)).text

    shell["install"](payload=release_payload(__version__))
    await shell["client"].post("/dashboard/updates/check", headers=headers)
    assert "data-update-banner" not in (
        await shell["client"].get("/dashboard/example", headers=headers)).text

    shell["install"](payload=release_payload(NEWER, checksum=False))
    await shell["client"].post("/dashboard/updates/check", headers=headers)
    assert "data-update-banner" not in (
        await shell["client"].get("/dashboard/example", headers=headers)).text


async def test_the_script_starts_a_download_or_an_install_only_from_the_confirmed_dialog(shell):
    """The update buttons only open the dialog; each step is reached from the one before."""
    script = (await shell["client"].get(
        "/dashboard/static/js/updates.js", headers=_auth(shell["admin"]))).text
    assert script.count("'/dashboard/updates/stage'") == 1  # the POST that starts a download
    assert script.count("'/dashboard/updates/stage/'") == 1  # following the job
    assert script.count("'/dashboard/updates/apply'") == 1
    # the download is started by start(), which only the confirm button calls
    assert script.count("function start()") == 1
    assert "[texts.start, 'primary', start]" in script and script.count("start();") == 0
    # the install request is made by install(), which only a finished, verified download calls
    assert script.count("install();") == 1 and "job.result.ok" in script
    # the Update buttons open the confirmation, nothing else
    assert "openConfirm();" in script and script.count("openConfirm()") == 2  # def + click
    # nothing is started when the page loads or a check finishes
    assert "DOMContentLoaded" not in script


# ---------------------------------------------------------------- the Settings card

async def test_the_settings_page_shows_the_state_and_the_form(shell):
    headers = _auth(shell["admin"])
    shell["install"]()
    await shell["client"].post("/dashboard/updates/check", headers=headers)
    html = (await shell["client"].get("/dashboard/settings", headers=headers)).text

    assert "data-settings-updates" in html and "Nothing is downloaded or installed" in html
    assert 'value="EmbedFan/MyIssueDeck"' in html and 'name="check_hours"' in html
    assert "Version 99.0.0 is available." in html and "data-update-check" in html
    assert "data-update-not-installed" not in html
    assert "Release notes" in html


async def test_the_settings_page_explains_that_a_development_instance_is_never_updated(shell):
    shell["install"](installed=False)
    html = (await shell["client"].get("/dashboard/settings", headers=_auth(shell["admin"]))).text
    assert "data-update-not-installed" in html and "never offered an update" in html


async def test_the_settings_page_shows_a_failed_check(shell):
    headers = _auth(shell["admin"])
    shell["install"]()
    shell["app"].state.update_service._transport = FakeReleases(status=404).transport
    await shell["client"].post("/dashboard/updates/check", headers=headers)
    html = (await shell["client"].get("/dashboard/settings", headers=headers)).text
    assert "data-update-error" in html and "has no published release" in html


async def test_the_update_settings_can_be_saved_and_reset(shell):
    headers = _auth(shell["admin"])
    client = shell["client"]
    saved = await client.post(
        "/dashboard/settings/updates", headers=headers, follow_redirects=False,
        data={"repository": "someone/else", "check_hours": "6", "token_env": "MY_TOKEN"},
    )  # auto_check box not sent: off
    assert saved.status_code == 303
    group = shell["app"].state.runtime_settings.settings()["updates"]
    assert group == {
        "repository": "someone/else", "auto_check": False, "check_hours": 6,
        "token_env": "MY_TOKEN", "online": "auto", "installer_env": "",
    }

    await client.post("/dashboard/settings/updates/reset", headers=headers)
    group = shell["app"].state.runtime_settings.settings()["updates"]
    assert group["repository"] == "EmbedFan/MyIssueDeck" and group["auto_check"] is True


@pytest.mark.parametrize("form", [
    {"repository": "not a repository", "check_hours": "24"},
    {"repository": "a/b", "check_hours": "0"},
    {"repository": "a/b", "check_hours": "169"},
    {"repository": "a/b", "check_hours": "often"},
    {"repository": "a/b", "check_hours": "24", "token_env": "bad name!"},
])
async def test_invalid_update_settings_are_refused(shell, form):
    headers = _auth(shell["admin"])
    before = dict(shell["app"].state.runtime_settings.settings()["updates"])
    response = await shell["client"].post("/dashboard/settings/updates", headers=headers, data=form)
    assert response.status_code == 422 and 'role="alert"' in response.text
    assert shell["app"].state.runtime_settings.settings()["updates"] == before
