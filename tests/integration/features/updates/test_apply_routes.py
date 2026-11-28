"""FEAT-0014 phase 3: installing from the dashboard, the dialog markup and the outcome notice.

The helper is never started (the launcher records the command); the real helper, installer and
browser are exercised by the end-to-end run on a throw-away installed copy.
"""

import json
import re
from datetime import UTC, datetime

import pytest

from issuedeck import __version__
from issuedeck.features.items.models import WorkSession

from .conftest import NEWER
from .fake_releases import FakeUpdateServer
from .test_stage_routes import _auth, _checked, _follow, _start

JS = "/dashboard/static/js/updates.js"


async def _staged(shell):
    scripted = await _checked(shell)
    started = await _start(shell)
    view = await _follow(shell, started.json()["job"])
    assert view["result"]["ok"] is True
    return scripted


async def _apply(shell, version=NEWER, token=None, **form):
    return await shell["client"].post(
        "/dashboard/updates/apply", data={"version": version, **form},
        headers=_auth(token or shell["admin"]),
    )


def _write_status(shell, **fields):
    updates = shell["folder"] / "updates"
    updates.mkdir(parents=True, exist_ok=True)
    record = {"state": "succeeded", "step": "finished", "message": "", "old_version": __version__,
              "new_version": NEWER, "backup": "", "seen": False, **fields}
    (updates / "status.json").write_text(json.dumps(record), encoding="utf-8")


# ---------------------------------------------------------------- who may install

@pytest.mark.parametrize("method, path", [
    ("POST", "/dashboard/updates/apply"), ("GET", "/dashboard/updates/preflight"),
    ("GET", "/dashboard/updates/status"), ("POST", "/dashboard/updates/status/seen"),
])
async def test_only_an_administrator_may_install_or_read_the_status(shell, method, path):
    await _staged(shell)
    for token in ("read-secret", "agent-secret"):
        form = {"version": NEWER} if path.endswith("apply") else None
        response = await shell["client"].request(
            method, path, headers=_auth(token), data=form,
        )
        assert response.status_code == 403, (token, path)
    assert shell["launched"] == []  # nothing was started


# ---------------------------------------------------------------- refusals

async def test_nothing_is_installed_before_a_verified_download(shell):
    await _checked(shell)
    response = await _apply(shell)
    assert response.status_code == 409 and response.json()["error"]["code"] == "not_staged"
    assert shell["launched"] == []


async def test_a_development_instance_cannot_install(shell):
    shell["install"](installed=False, scripted=FakeUpdateServer(NEWER))
    response = await _apply(shell)
    assert response.status_code == 409 and response.json()["error"]["code"] == "not_installed"
    assert shell["launched"] == []


async def test_without_a_python_outside_the_installation_nothing_is_started(shell):
    await _staged(shell)
    shell["app"].state.update_service._python_finder = lambda install_dir: None
    response = await _apply(shell)
    assert response.status_code == 409 and response.json()["error"]["code"] == "no_python"
    assert shell["launched"] == []


# ---------------------------------------------------------------- the install

async def test_the_install_is_started_in_the_background_and_answers_at_once(shell):
    scripted = await _staged(shell)
    headers = _auth(shell["admin"])
    preflight = (await shell["client"].get("/dashboard/updates/preflight", headers=headers)).json()
    assert preflight == {"active_sessions": [], "count": 0}

    response = await _apply(shell)

    assert response.status_code == 202
    assert response.json()["status"]["state"] == "starting"
    (command, cwd), = shell["launched"]
    assert "--zip" in command and scripted.sha in command and NEWER in command
    status = (await shell["client"].get("/dashboard/updates/status", headers=headers)).json()
    assert status["status"]["state"] == "starting" and status["status"]["new_version"] == NEWER


async def test_a_second_install_while_one_runs_is_refused(shell):
    await _staged(shell)
    assert (await _apply(shell)).status_code == 202
    second = await _apply(shell)
    assert second.status_code == 409 and second.json()["error"]["code"] == "busy"
    assert len(shell["launched"]) == 1


async def test_active_agent_sessions_must_be_acknowledged(shell):
    await _staged(shell)
    async with shell["app"].state.session_factory() as db:
        db.add(WorkSession(
            project_key="example", agent_name="claude-code", status="active", goal="A long task",
            summary="", started_at="2026-11-28T10:00:00+00:00",
            updated_at="2026-11-28T10:00:00+00:00",
        ))
        await db.commit()
    headers = _auth(shell["admin"])
    preflight = (await shell["client"].get("/dashboard/updates/preflight", headers=headers)).json()
    assert preflight["count"] == 1 and preflight["active_sessions"][0]["agent"] == "claude-code"

    refused = await _apply(shell)
    assert refused.status_code == 409
    body = refused.json()["error"]
    assert body["code"] == "active_sessions" and body["details"]["count"] == 1
    assert shell["launched"] == []

    accepted = await _apply(shell, acknowledge="1")
    assert accepted.status_code == 202 and len(shell["launched"]) == 1


# ---------------------------------------------------------------- the outcome notice

@pytest.mark.parametrize("state, text", [
    ("succeeded", f"MyIssueDeck was updated to version {NEWER}."),
    ("rolled_back", f"The update to version {NEWER} failed; the old version was restored. Why."),
    ("failed", f"The update to version {NEWER} failed. Why."),
])
async def test_an_unseen_outcome_is_shown_once(shell, state, text):
    shell["install"](scripted=FakeUpdateServer(NEWER))
    headers = _auth(shell["admin"])
    _write_status(shell, state=state, message="Why.")

    page = (await shell["client"].get("/dashboard/example", headers=headers)).text
    assert f'data-update-result data-state="{state}"' in page and text in page

    await shell["client"].post("/dashboard/updates/status/seen", headers=headers)
    page = (await shell["client"].get("/dashboard/example", headers=headers)).text
    assert "data-update-result" not in page


async def test_no_notice_while_the_update_is_still_running(shell):
    shell["install"](scripted=FakeUpdateServer(NEWER))
    _write_status(shell, state="running", started_at=datetime.now(UTC).isoformat())
    page = (await shell["client"].get("/dashboard/example", headers=_auth(shell["admin"]))).text
    assert "data-update-result" not in page


async def test_the_message_of_the_outcome_is_escaped(shell):
    shell["install"](scripted=FakeUpdateServer(NEWER))
    _write_status(shell, state="failed", message="<script>alert(1)</script>")
    page = (await shell["client"].get("/dashboard/example", headers=_auth(shell["admin"]))).text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)" in page


# ---------------------------------------------------------------- the dialog and the buttons

async def _with_banner(shell):
    shell["install"](scripted=FakeUpdateServer(NEWER))
    headers = _auth(shell["admin"])
    await shell["client"].post("/dashboard/updates/check", headers=headers)
    return headers


async def test_the_dialog_the_buttons_and_the_script_are_on_the_page_once(shell):
    headers = await _with_banner(shell)
    page = (await shell["client"].get("/dashboard/example", headers=headers)).text

    assert page.count("data-update-dialog") == 1 and 'role="dialog"' in page
    assert 'aria-modal="true"' in page and "hidden" in page.split("data-update-dialog")[0][-120:]
    assert page.count(JS) == 1
    assert 'data-update-open data-version="99.0.0"' in page  # the banner's Update button
    dialog = page.split("data-update-dialog")[1].split("</div>\n</div>")[0]
    assert not re.search(r"<input", dialog)  # the dialog holds no input field


async def test_the_dialog_texts_are_valid_json_in_the_language_of_the_page(shell):
    headers = await _with_banner(shell)
    for cookie, title in (
        ("", "Update to version 99.0.0?"),
        ("issuedeck_lang=hu", "Frissítés a(z) 99.0.0 verzióra?"),
        ("issuedeck_lang=zh-CN", "更新到 99.0.0 版本？"),
    ):
        page = (await shell["client"].get(
            "/dashboard/example", headers={**headers, "Cookie": cookie})).text
        raw = re.search(r"data-texts='([^']*)'", page).group(1)
        texts = json.loads(raw.replace("&#34;", '"').replace("&amp;", "&"))
        assert texts["confirm_title"] == title
        for key in ("confirm_text", "warn_sessions", "warn_editors", "start", "cancel",
                    "installing_title", "installing_text", "success_title", "failed_title",
                    "rolled_back_title", "lost_title", "step_installing"):
            assert texts[key], key
        assert "{count}" in texts["warn_sessions"] and "{message}" in texts["failed_download"]
        assert "{version}" in texts["success_title"]


async def test_no_dialog_and_no_buttons_for_a_development_instance(shell):
    headers = _auth(shell["admin"])
    shell["install"](installed=False, scripted=FakeUpdateServer(NEWER))
    await shell["client"].post("/dashboard/updates/check", headers=headers)
    for path in ("/dashboard/example", "/dashboard/settings"):
        page = (await shell["client"].get(path, headers=headers)).text
        assert "data-update-dialog" not in page and "data-update-open" not in page
        assert page.count(JS) == 1  # the script is always there (Check now, the notice)


async def test_the_settings_page_has_the_update_button_only_when_there_is_something_to_install(
        shell):
    headers = await _with_banner(shell)
    page = (await shell["client"].get("/dashboard/settings", headers=headers)).text
    assert "Update now" in page and page.count("data-update-open") == 2  # banner + card
    assert page.count(JS) == 1 and page.count("data-update-dialog") == 1

    shell["install"](scripted=FakeUpdateServer(__version__))  # nothing newer
    await shell["client"].post("/dashboard/updates/check", headers=headers)
    page = (await shell["client"].get("/dashboard/settings", headers=headers)).text
    assert "Update now" not in page and "data-update-open" not in page


# ---------------------------------------------------------------- the new settings

async def test_the_installer_settings_are_saved_shown_and_validated(shell):
    headers = _auth(shell["admin"])
    client = shell["client"]
    saved = await client.post(
        "/dashboard/settings/updates", headers=headers, follow_redirects=False,
        data={"repository": "EmbedFan/MyIssueDeck", "check_hours": "24", "auto_check": "1",
              "online": "always",
              "installer_env": "PIP_NO_BINARY=sqlalchemy\r\n\r\nDISABLE_SQLALCHEMY_CEXT=1\r\n"},
    )
    assert saved.status_code == 303
    group = shell["app"].state.runtime_settings.settings()["updates"]
    assert group["online"] == "always"
    assert group["installer_env"] == "PIP_NO_BINARY=sqlalchemy\nDISABLE_SQLALCHEMY_CEXT=1"

    html = (await client.get("/dashboard/settings", headers=headers)).text
    assert '<option value="always" selected>' in html
    assert "PIP_NO_BINARY=sqlalchemy\nDISABLE_SQLALCHEMY_CEXT=1</textarea>" in html
    assert "Libraries of the installer" in html


@pytest.mark.parametrize("form", [
    {"online": "sometimes"},
    {"installer_env": "PATH=c:\\evil"},
    {"installer_env": "PYTHONPATH=c:\\evil"},
    {"installer_env": "NOT_AN_ASSIGNMENT"},
    {"installer_env": "\n".join(f"PIP_X{i}=1" for i in range(21))},
])
async def test_invalid_installer_settings_are_refused(shell, form):
    headers = _auth(shell["admin"])
    before = dict(shell["app"].state.runtime_settings.settings()["updates"])
    data = {"repository": "EmbedFan/MyIssueDeck", "check_hours": "24", "online": "auto",
            "installer_env": "", **form}
    response = await shell["client"].post("/dashboard/settings/updates", headers=headers, data=data)
    assert response.status_code == 422 and 'role="alert"' in response.text
    assert shell["app"].state.runtime_settings.settings()["updates"] == before


# ---------------------------------------------------------------- the backups on the Settings page

async def test_the_settings_page_lists_the_backups_made_before_updates(shell):
    headers = _auth(shell["admin"])
    shell["install"](scripted=FakeUpdateServer(NEWER))
    page = (await shell["client"].get("/dashboard/settings", headers=headers)).text
    assert "data-update-backups" not in page  # none made yet

    for name in ("20261127T101500-0.13.0", "20261128T090000-0.14.1"):
        (shell["folder"] / "backups" / name).mkdir(parents=True)
    page = (await shell["client"].get("/dashboard/settings", headers=headers)).text

    assert "data-update-backups" in page and "Backups made before updates" in page
    assert "backups\\20261128T090000-0.14.1" in page
    assert "version 0.14.1 as it was on 2026-11-28 09:00" in page
    assert page.index("20261128T090000-0.14.1") < page.index("20261127T101500-0.13.0")
    assert "manual step" in page
