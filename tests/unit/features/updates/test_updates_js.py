"""FEAT-0014: the update dialog script and the texts it gets from the template."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

DASHBOARD = Path(__file__).resolve().parents[4] / "src" / "issuedeck" / "features" / "dashboard"
SCRIPT = DASHBOARD / "static" / "js" / "updates.js"
DIALOG = DASHBOARD / "templates" / "components" / "update_dialog.html"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_script_is_valid_javascript():
    result = subprocess.run(
        ["node", "--check", str(SCRIPT)], capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr


def _template_keys() -> set[str]:
    return set(re.findall(r'^\s*"([a-z_]+)": t\(', DIALOG.read_text(encoding="utf-8"), re.M))


def test_every_text_the_script_uses_is_given_by_the_template():
    script = SCRIPT.read_text(encoding="utf-8")
    used = set(re.findall(r"texts\.([a-z_]+)", script))
    used |= {f"step_{step}" for step in ("starting", "verifying", "unpacking", "installing",
                                         "waiting_for_the_server")}
    used |= {"failed_title", "failed_download", "failed_start", "failed_install"}
    missing = sorted(used - _template_keys())
    assert missing == [], f"texts used by updates.js but not given by update_dialog.html: {missing}"


def test_every_text_of_the_template_is_translated_in_all_languages():
    from issuedeck.features.dashboard import i18n, i18n_hu

    keys = set(re.findall(r't\("(updates\.dialog\.[a-z_.]+)"', DIALOG.read_text(encoding="utf-8")))
    assert len(keys) > 20
    for catalogue in (i18n._MESSAGES["en"], i18n._MESSAGES["zh-CN"], i18n_hu.MESSAGES_HU):
        assert sorted(key for key in keys if key not in catalogue) == []


def test_the_script_never_calls_the_server_on_its_own_when_it_loads():
    """Everything that changes something is behind a click or a confirmed step."""
    script = SCRIPT.read_text(encoding="utf-8")
    body = script.split("/* the Update buttons")[0]
    top_level_posts = [
        line for line in body.splitlines()
        if "api('POST'" in line and not line.startswith("    ")
        and not line.strip().startswith("function ")  # a definition is not a call
    ]
    assert top_level_posts == []  # every POST is inside a function or an event handler
