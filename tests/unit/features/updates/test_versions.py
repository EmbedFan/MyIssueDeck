"""FEAT-0014: release versions are compared as numbers."""

import pytest

from issuedeck.features.updates.versions import installer_names, is_newer, parse_version


@pytest.mark.parametrize("text, expected", [
    ("v0.14.2", (0, 14, 2)),
    ("0.14.2", (0, 14, 2)),
    ("  v1.0.0 ", (1, 0, 0)),
    ("v10.20.30", (10, 20, 30)),
])
def test_a_plain_release_version_is_parsed(text, expected):
    assert parse_version(text) == expected


@pytest.mark.parametrize("text", [
    "0.15.0-rc1", "0.15", "v0.15", "latest", "", "v", "0.14.2.1", "01.2.3", "v0.14.2+build",
    "va.b.c", "0.14.x", None, 14, ["0.14.2"],
])
def test_anything_else_is_not_a_release_version(text):
    assert parse_version(text) is None


def test_versions_are_compared_numerically_not_as_text():
    assert is_newer("v0.14.10", "0.14.9")
    assert is_newer("0.15.0", "0.14.99")
    assert is_newer("1.0.0", "0.99.99")
    assert not is_newer("0.14.9", "0.14.10")


def test_the_same_or_an_older_version_is_not_newer():
    assert not is_newer("0.14.2", "0.14.2")
    assert not is_newer("v0.14.2", "0.14.2")
    assert not is_newer("0.13.0", "0.14.2")


def test_a_candidate_that_is_not_a_release_is_never_newer():
    assert not is_newer("0.15.0-rc1", "0.14.2")
    assert not is_newer("latest", "0.14.2")
    assert not is_newer(None, "0.14.2")


def test_a_current_version_that_cannot_be_read_is_older_than_any_release():
    assert is_newer("0.1.0", "0.0.0.dev")
    assert is_newer("0.1.0", "unknown")


def test_the_two_release_assets_are_named_after_the_version():
    assert installer_names("v0.14.2") == (
        "myissuedeck-installer-0.14.2-win64.zip",
        "myissuedeck-installer-0.14.2-win64.zip.sha256",
    )
    with pytest.raises(ValueError):
        installer_names("latest")
