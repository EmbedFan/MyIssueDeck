"""FEAT-0014: asking GitHub for the latest release (a local stand-in, no network)."""

import httpx
import pytest

from issuedeck.features.updates.releases import (
    MAX_NOTES_CHARS,
    ReleaseCheckError,
    fetch_latest_release,
    parse_release,
)

from .fake_releases import FakeReleases, release_payload

REPO = "EmbedFan/MyIssueDeck"


# ---------------------------------------------------------------- reading a release

def test_a_release_with_both_assets_is_installable():
    release = parse_release(release_payload("0.15.0"), REPO)

    assert release.tag == "v0.15.0" and release.version == "0.15.0"
    assert release.installable and release.problem == ""
    assert release.installer.name == "myissuedeck-installer-0.15.0-win64.zip"
    assert release.installer.size == 62_000_000
    assert release.checksum.name == "myissuedeck-installer-0.15.0-win64.zip.sha256"
    assert release.page_url == "https://github.com/EmbedFan/MyIssueDeck/releases/tag/v0.15.0"
    assert release.notes == "Release notes"


def test_a_release_without_the_checksum_file_is_not_installable():
    release = parse_release(release_payload("0.15.0", checksum=False), REPO)
    assert not release.installable
    assert "zip.sha256" in release.problem and release.checksum is None


def test_a_release_without_any_asset_is_not_installable():
    release = parse_release(release_payload("0.15.0", assets=False), REPO)
    assert not release.installable and "installer-0.15.0-win64.zip" in release.problem


def test_an_asset_of_another_repository_or_release_is_not_trusted():
    elsewhere = release_payload("0.15.0", asset_url="https://evil.example/EmbedFan/x/releases")
    assert not parse_release(elsewhere, REPO).installable
    other_repo = release_payload("0.15.0", owner="someone", repo="else")
    other_repo["html_url"] = "https://github.com/someone/else/releases/tag/v0.15.0"
    assert not parse_release(other_repo, REPO).installable
    other_tag = release_payload("0.15.0", asset_url=(
        "https://github.com/EmbedFan/MyIssueDeck/releases/download/v0.1.0"))
    assert not parse_release(other_tag, REPO).installable


def test_an_asset_with_a_bad_size_is_not_trusted():
    payload = release_payload("0.15.0")
    payload["assets"][0]["size"] = 0
    assert not parse_release(payload, REPO).installable
    payload["assets"][0]["size"] = "big"
    assert not parse_release(payload, REPO).installable


def test_a_draft_or_a_pre_release_is_not_a_release():
    for flag in ({"draft": True}, {"prerelease": True}):
        with pytest.raises(ReleaseCheckError) as caught:
            parse_release(release_payload("0.15.0", **flag), REPO)
        assert caught.value.kind == "not_found"


@pytest.mark.parametrize("tag", ["latest", "v0.15", "0.15.0-rc1", "", None])
def test_a_tag_that_is_not_a_version_is_refused(tag):
    payload = release_payload("0.15.0")
    payload["tag_name"] = tag
    with pytest.raises(ReleaseCheckError) as caught:
        parse_release(payload, REPO)
    assert caught.value.kind == "invalid"


def test_an_answer_that_is_not_an_object_is_refused():
    with pytest.raises(ReleaseCheckError) as caught:
        parse_release(["not", "a", "release"], REPO)
    assert caught.value.kind == "invalid"


def test_long_notes_are_cut_and_a_foreign_page_link_is_replaced():
    payload = release_payload("0.15.0", body="x" * (MAX_NOTES_CHARS + 500),
                              html_url="https://evil.example/phish")
    release = parse_release(payload, REPO)
    assert len(release.notes) == MAX_NOTES_CHARS
    assert release.page_url == "https://github.com/EmbedFan/MyIssueDeck/releases/tag/v0.15.0"


# ---------------------------------------------------------------- asking GitHub

async def test_the_latest_release_is_read_from_the_releases_api():
    fake = FakeReleases()
    release = await fetch_latest_release(REPO, transport=fake.transport)

    assert release.version == "0.15.0" and release.installable
    request = fake.requests[0]
    assert request.method == "GET"
    assert request.url.path == "/repos/EmbedFan/MyIssueDeck/releases/latest"
    assert request.headers["accept"] == "application/vnd.github+json"
    assert "authorization" not in request.headers  # a public repository needs no token
    assert fake.calls == 1


async def test_a_token_is_sent_only_when_one_is_given():
    fake = FakeReleases()
    await fetch_latest_release(REPO, token="ghp_secret", transport=fake.transport)
    assert fake.requests[0].headers["authorization"] == "Bearer ghp_secret"


async def test_the_repository_may_be_given_as_a_github_url():
    fake = FakeReleases()
    await fetch_latest_release("https://github.com/EmbedFan/MyIssueDeck.git",
                               transport=fake.transport)
    assert fake.requests[0].url.path == "/repos/EmbedFan/MyIssueDeck/releases/latest"


@pytest.mark.parametrize("status, headers, kind", [
    (404, {}, "not_found"),
    (403, {"x-ratelimit-remaining": "0"}, "rate_limit"),
    (429, {}, "rate_limit"),
    (403, {"x-ratelimit-remaining": "55"}, "http"),
    (500, {}, "http"),
    (301, {}, "http"),
])
async def test_http_problems_are_typed_errors(status, headers, kind):
    fake = FakeReleases(status=status, headers=headers)
    with pytest.raises(ReleaseCheckError) as caught:
        await fetch_latest_release(REPO, transport=fake.transport)
    assert caught.value.kind == kind


async def test_a_network_failure_is_a_typed_error():
    fake = FakeReleases(raises=httpx.ConnectError("no route"))
    with pytest.raises(ReleaseCheckError) as caught:
        await fetch_latest_release(REPO, transport=fake.transport)
    assert caught.value.kind == "network" and "ConnectError" in caught.value.message


async def test_an_answer_that_is_not_json_is_a_typed_error():
    fake = FakeReleases(text="<html>proxy login</html>")
    with pytest.raises(ReleaseCheckError) as caught:
        await fetch_latest_release(REPO, transport=fake.transport)
    assert caught.value.kind == "invalid"
