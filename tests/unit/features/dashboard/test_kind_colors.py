"""FEAT-0015 phase 4: the kinds Issue (blue) and Test (yellow) have their own colours.

The stylesheet is precompiled (``npm run build:css``), so every class of the colour map must
exist in it; the test fails until the CSS is rebuilt after a change of the map.
"""

import re
from pathlib import Path

from issuedeck.features.dashboard.helpers import KIND_COLORS, kind_color

CSS = (
    Path(__file__).resolve().parents[4]
    / "src" / "issuedeck" / "features" / "dashboard" / "static" / "css" / "dashboard.css"
).read_text(encoding="utf-8")


def _selector(name: str) -> str:
    return "." + re.sub(r"([^A-Za-z0-9_-])", r"\\\1", name)


def _all_classes(entry: dict[str, str]) -> list[str]:
    return [name for value in entry.values() for name in value.split()]


def test_issue_is_blue_and_test_is_yellow_in_light_and_dark_mode():
    for kind, hue in (("issue", "blue"), ("test", "yellow")):
        entry = KIND_COLORS[kind]
        assert set(entry) == {"bg", "text", "border"}
        for part, value in entry.items():
            light = [c for c in value.split() if not c.startswith("dark:")]
            dark = [c for c in value.split() if c.startswith("dark:")]
            assert light and dark, f"{kind}.{part} needs a light and a dark class"
            assert all(f"-{hue}-" in c for c in light + dark), f"{kind}.{part} is not {hue}"


def test_every_class_of_the_colour_map_exists_in_the_compiled_css():
    missing = sorted({
        name
        for entry in KIND_COLORS.values()
        for name in _all_classes(entry)
        if _selector(name) not in CSS
    })
    assert missing == [], "run `npm run build:css`: " + ", ".join(missing)


def test_the_existing_kinds_keep_their_colours():
    assert KIND_COLORS["feature"]["text"] == "text-primary-700 dark:text-primary-200"
    assert KIND_COLORS["bug"]["bg"] == "bg-red-50 dark:bg-red-950/40"
    assert KIND_COLORS["improvement"]["border"] == "border-green-600 dark:border-green-400"
    assert KIND_COLORS["note"]["bg"] == "bg-sky-50 dark:bg-sky-950/30"
    assert {"feature", "bug", "improvement", "research", "breaking", "infra", "note"} <= set(
        KIND_COLORS
    )


def test_a_kind_without_an_entry_still_gets_the_grey_default():
    assert kind_color("task") == kind_color("something-else")
    assert kind_color("task")["bg"].startswith("bg-gray-100")
    assert kind_color("issue") != kind_color("task")
    assert kind_color("test") != kind_color("task")
