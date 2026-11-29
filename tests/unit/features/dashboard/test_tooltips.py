"""IS-0017: tooltips. Every control that has no visible text has a title, and every entry of the
left menu has one. The templates are read as text (there is no browser here)."""

import re
from pathlib import Path

from issuedeck.features.dashboard import i18n, i18n_hu

TEMPLATES = (
    Path(__file__).resolve().parents[4]
    / "src" / "issuedeck" / "features" / "dashboard" / "templates"
)

_ELEMENT = re.compile(
    r"""<(button|a|summary)\b((?:[^>"']|"[^"]*"|'[^']*')*)>(.*?)</\1>""", re.S,
)
_TITLE = re.compile(r"(^|\s):?title\s*=")


def _visible_text(inner: str) -> str:
    inner = re.sub(r"<svg.*?</svg>", "", inner, flags=re.S)
    inner = re.sub(r"\{#.*?#\}", "", inner, flags=re.S)
    inner = re.sub(r"<!--.*?-->", "", inner, flags=re.S)
    inner = re.sub(r"<(?!img\b)[^>]+>", "", inner)
    inner = re.sub(r"\{%.*?%\}", "", inner, flags=re.S)
    return re.sub(r"\s+", " ", inner).strip()


def _controls(path: Path):
    source = path.read_text(encoding="utf-8")
    for match in _ELEMENT.finditer(source):
        name, attrs, inner = match.groups()
        if name == "a" and "href" not in attrs and "@click" not in attrs:
            continue
        line = source[: match.start()].count("\n") + 1
        yield name, attrs, inner, f"{path.relative_to(TEMPLATES)}:{line}"


def test_every_control_without_visible_text_has_a_title():
    missing = []
    for path in sorted(TEMPLATES.rglob("*.html")):
        for name, attrs, inner, where in _controls(path):
            has_text = bool(_visible_text(inner)) or "x-text" in attrs or "x-html" in attrs
            if "<img" in inner and not has_text:
                has_text = False  # an image alone is not a label
            if not has_text and not _TITLE.search(attrs):
                missing.append(f"{where} <{name}>")
    assert not missing, "controls without text and without a tooltip: " + ", ".join(missing)


def test_every_entry_of_the_left_menu_has_a_tooltip():
    missing = []
    for name in ("components/sidebar.html", "components/sidebar_settings_link.html"):
        for tag, attrs, _inner, where in _controls(TEMPLATES / name):
            if not _TITLE.search(attrs):
                missing.append(f"{where} <{tag}>")
    assert not missing, "left menu entries without a tooltip: " + ", ".join(missing)


def test_the_header_controls_have_a_tooltip():
    nav = (TEMPLATES / "components" / "nav.html").read_text(encoding="utf-8")
    for key in ("tip.toggle_sidebar", "tip.search_mobile", "tip.theme", "tip.switch_project"):
        assert f"t('{key}')" in nav, key


def test_the_version_box_and_the_project_name_have_a_tooltip():
    sidebar = (TEMPLATES / "components" / "sidebar.html").read_text(encoding="utf-8")
    assert re.search(r"data-app-version\s+title=\"\{\{ version_tip \}\}\"", sidebar)
    assert "data-project-tip" in sidebar and "data-counts-url" in sidebar
    assert "data-tip-template" in sidebar


def test_every_tooltip_text_exists_in_all_three_languages():
    used = set()
    for path in TEMPLATES.rglob("*.html"):
        used |= set(re.findall(r"t\('(tip\.[a-z_]+)'", path.read_text(encoding="utf-8")))
    used |= {"tip.project_counts", "tip.version_dev", "tip.version_never", "tip.version_ok",
             "tip.version_newer", "tip.version_error"}
    for key in sorted(used):
        assert key in i18n._MESSAGES["en"], key
        assert key in i18n._MESSAGES["zh-CN"], key
        assert key in i18n_hu.MESSAGES_HU, key
        catalogues = (i18n._MESSAGES["en"], i18n._MESSAGES["zh-CN"], i18n_hu.MESSAGES_HU)
        for catalogue in catalogues:
            assert catalogue[key].strip()
        placeholders = {
            tuple(sorted(re.findall(r"\{(\w+)\}", catalogue[key]))) for catalogue in catalogues
        }
        assert len(placeholders) == 1, f"{key}: the languages use different placeholders"
