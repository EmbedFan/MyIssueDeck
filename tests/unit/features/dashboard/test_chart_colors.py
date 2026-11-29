"""IS-0017: the colors of the "Kind distribution" chart."""

from issuedeck.features.dashboard.routes import (
    _CHART_KIND_COLORS,
    _CHART_KIND_FALLBACK,
    _chart_color,
    _chart_kind_colors,
)


def _luminance(color: str) -> float:
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_every_known_kind_has_its_own_color():
    colors = list(_CHART_KIND_COLORS.values())
    assert len(colors) == len(set(colors))
    assert {"feature", "bug", "improvement", "research", "breaking", "infra", "note", "issue",
            "test"} <= set(_CHART_KIND_COLORS)


def test_the_kinds_of_this_project_are_all_different():
    kinds = ["task", "issue", "bug", "feature", "test", "improvement", "research"]
    colors = _chart_kind_colors(kinds)
    assert len(colors) == len(set(colors))
    assert colors[1] == _CHART_KIND_COLORS["issue"] and colors[4] == _CHART_KIND_COLORS["test"]


def test_unknown_kinds_get_stable_distinct_colors_in_the_order_of_the_project():
    kinds = ["alpha", "beta", "gamma"]
    assert _chart_kind_colors(kinds) == list(_CHART_KIND_FALLBACK[:3])
    assert _chart_kind_colors(kinds) == _chart_kind_colors(kinds)
    assert _chart_color("alpha", "kind") == _CHART_KIND_FALLBACK[0]


def test_more_unknown_kinds_than_colors_still_get_a_color():
    kinds = [f"k{i}" for i in range(len(_CHART_KIND_FALLBACK) + 3)]
    colors = _chart_kind_colors(kinds)
    assert len(colors) == len(kinds) and all(c.startswith("#") for c in colors)


def test_every_color_is_readable_on_the_light_and_the_dark_panel():
    for color in [*_CHART_KIND_COLORS.values(), *_CHART_KIND_FALLBACK]:
        assert _contrast(color, "#ffffff") >= 3.0, color
        assert _contrast(color, "#111827") >= 3.0, color
