"""FEAT-0016: the pure text functions of the editor toolbar (static/js/doc_editor.js), run with
node. Skipped where node is not installed (the page tests do not need it)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = (Path(__file__).resolve().parents[2] / "src" / "issuedeck" / "features" / "dashboard"
          / "static" / "js" / "doc_editor.js")

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _run(name, text, start, end):
    code = ("const c = require(process.argv[1]).commands;"
            "console.log(JSON.stringify(c[process.argv[2]](process.argv[3], +process.argv[4],"
            " +process.argv[5])))")
    out = subprocess.run(["node", "-e", code, str(SCRIPT), name, text, str(start), str(end)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


@pytest.mark.parametrize("name, text, start, end, expected", [
    ("bold", "hello world", 0, 5, "**hello** world"),
    ("bold", "**hello** w", 2, 7, "hello w"),          # a second click takes the mark off
    ("bold", "hello", 5, 5, "hello****"),
    ("italic", "a b", 0, 1, "*a* b"),
    ("strike", "a", 0, 1, "~~a~~"),
    ("code", "a", 0, 1, "`a`"),
    ("bullet", "a\nb", 0, 3, "- a\n- b"),
    ("bullet", "- a\n- b", 0, 7, "a\nb"),
    ("number", "a\nb", 0, 3, "1. a\n2. b"),
    ("quote", "a", 0, 1, "> a"),
    ("h2", "text", 1, 1, "## text"),
    ("h1", "## text", 0, 0, "# text"),
    ("p", "### t", 0, 0, "t"),
    ("codeblock", "abc", 0, 3, "```\nabc\n```"),
    ("link", "go here", 0, 2, "[go](url) here"),
    ("rule", "abc", 3, 3, "abc\n\n---\n\n"),
])
def test_toolbar_commands(name, text, start, end, expected):
    assert _run(name, text, start, end)["text"] == expected


def test_the_link_selects_the_url_part():
    out = _run("link", "go here", 0, 2)
    assert out["text"][out["start"]:out["end"]] == "url"
