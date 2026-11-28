"""FEAT-0014 phase 2: downloading and verifying an update (a local stand-in for GitHub).

An update is downloaded and checked while the old version keeps running. A failure is tried
again, at most 3 attempts in all, and then abandoned without leaving a file behind.
"""

import json

import pytest

from issuedeck.features.updates import staging
from issuedeck.features.updates.releases import parse_release
from issuedeck.features.updates.service import _release_to_dict
from issuedeck.features.updates.staging import (
    StageError,
    host_allowed,
    parse_checksum_file,
    prune_staged,
    sha256_of,
    stage_release,
)

from .fake_releases import FakeUpdateServer

REPO = "EmbedFan/MyIssueDeck"


class Sleeps:
    """Replaces the back-off sleep: records it and does not wait."""

    def __init__(self):
        self.calls = []

    async def __call__(self, seconds):
        self.calls.append(seconds)


def _record(server: FakeUpdateServer) -> dict:
    return _release_to_dict(parse_release(server.payload, REPO))


async def _stage(server, tmp_path, **kwargs):
    steps = []
    sleeps = Sleeps()
    kwargs.setdefault("sleep", sleeps)

    def progress(step, /, **details):
        steps.append((step, details))

    try:
        staged = await stage_release(
            _record(server), tmp_path / "updates", transport=server.transport,
            progress=progress, **kwargs,
        )
        return staged, None, steps, sleeps
    except StageError as exc:
        return None, exc, steps, sleeps


# ---------------------------------------------------------------- the good case

async def test_an_update_is_downloaded_verified_and_kept(tmp_path):
    server = FakeUpdateServer("0.15.0")
    staged, error, steps, _ = await _stage(server, tmp_path)

    assert error is None and staged.attempts == 1
    folder = tmp_path / "updates" / "0.15.0"
    assert staged.zip_path == folder / server.zip_name
    assert staged.zip_path.read_bytes() == server.zip_bytes
    assert staged.sha256 == server.sha == sha256_of(staged.zip_path)
    assert (folder / (server.zip_name + ".sha256")).is_file()
    assert not list(folder.glob("*.part"))  # no partial file is left
    verified = json.loads((folder / "verified.json").read_text("utf-8"))
    assert verified["sha256"] == server.sha and verified["attempts"] == 1
    assert verified["zip"] == server.zip_name and verified["size"] == len(server.zip_bytes)
    names = [name for name, _ in steps]
    assert names[0] == "connecting" and "downloading" in names
    assert names[-2:] == ["verifying", "ready"]


async def test_the_download_follows_the_redirect_to_github_s_asset_host(tmp_path):
    server = FakeUpdateServer("0.15.0")
    await _stage(server, tmp_path)
    assert server.hosts() == [
        "github.com", "github.com", "objects.githubusercontent.com",
    ]  # checksum file, ZIP address, the asset host it redirects to
    assert not any(r.headers.get("authorization") for r in server.requests)  # no token is sent


async def test_the_hash_is_computed_from_the_downloaded_bytes_not_trusted_from_a_header(tmp_path):
    server = FakeUpdateServer("0.15.0", zip_modes=["wrong_hash"])  # sends x-sha256 = the right one
    staged, error, _, _ = await _stage(server, tmp_path)
    assert staged is None and "does not match" in error.message


# ---------------------------------------------------------------- failures and attempts

@pytest.mark.parametrize("mode, text", [
    ("wrong_hash", "SHA-256"), ("http500", "HTTP 500"), ("network", "ConnectError"),
    ("short", "differs"), ("long", "differs"),  # the declared size is wrong
    ("short_chunked", "shorter"), ("long_chunked", "larger than expected"),  # counted bytes
])
async def test_every_kind_of_failure_is_tried_three_times_then_abandoned(tmp_path, mode, text):
    server = FakeUpdateServer("0.15.0", zip_modes=[mode])
    staged, error, steps, sleeps = await _stage(server, tmp_path)

    assert staged is None and error.kind == "failed" and error.attempts == 3
    assert text in error.message and "abandoned after 3 attempts" in error.message
    assert server.zip_requests == 3  # three attempts, no fourth
    assert len(sleeps.calls) == 2  # a pause between the attempts, none after the last
    assert [name for name, _ in steps].count("failed_attempt") == 3
    assert not (tmp_path / "updates" / "0.15.0").exists()  # nothing is left behind
    assert not any((tmp_path / "updates").rglob("*")), "the updates folder must be empty"


@pytest.mark.parametrize("modes, attempts", [
    (["http500", "ok"], 2), (["network", "ok"], 2), (["wrong_hash", "ok"], 2),
    (["wrong_hash", "short_chunked", "ok"], 3),
])
async def test_a_later_attempt_may_succeed(tmp_path, modes, attempts):
    server = FakeUpdateServer("0.15.0", zip_modes=modes)
    staged, error, _, _ = await _stage(server, tmp_path)
    assert error is None and staged.attempts == attempts
    assert staged.zip_path.read_bytes() == server.zip_bytes


async def test_a_wrong_file_is_never_kept_as_verified(tmp_path):
    server = FakeUpdateServer("0.15.0", zip_modes=["wrong_hash", "wrong_hash", "ok"])
    staged, _, _, _ = await _stage(server, tmp_path, attempts=3)
    assert staged.sha256 == server.sha  # the third, right download is the one that is kept


async def test_only_the_given_number_of_attempts_is_made(tmp_path):
    server = FakeUpdateServer("0.15.0", zip_modes=["http500"])
    _, error, _, _ = await _stage(server, tmp_path, attempts=1)
    assert error.attempts == 1 and server.zip_requests == 1


# ---------------------------------------------------------------- the checksum file

@pytest.mark.parametrize("make", [
    lambda sha, name: f"{sha}  {name}\r\n",              # sha256sum on Windows (the real file)
    lambda sha, name: f"{sha}  {name}\n",
    lambda sha, name: f"{sha} *{name}\n",                # binary mode marker
    lambda sha, name: f"{sha.upper()}  {name}\n",        # upper case
    lambda sha, name: f"# note\n\n{sha}  {name}\n",
    lambda sha, name: f"{'0' * 64}  other-file.zip\n{sha}  {name}\n",
])
async def test_the_usual_forms_of_the_checksum_file_are_read(tmp_path, make):
    probe = FakeUpdateServer("0.15.0")
    server = FakeUpdateServer("0.15.0", checksum_text=make(probe.sha, probe.zip_name))
    staged, error, _, _ = await _stage(server, tmp_path)
    assert error is None and staged.attempts == 1


@pytest.mark.parametrize("text", [
    "", "not a checksum", "abc  myissuedeck-installer-0.15.0-win64.zip\n",
    "{sha}  another-name.zip\n", "{sha}\n",
])
async def test_a_checksum_file_that_does_not_name_the_zip_fails(tmp_path, text):
    probe = FakeUpdateServer("0.15.0")
    server = FakeUpdateServer("0.15.0", checksum_text=text.replace("{sha}", probe.sha))
    staged, error, _, _ = await _stage(server, tmp_path)
    assert staged is None and "checksum file" in error.message and error.attempts == 3


async def test_a_missing_checksum_file_fails_before_the_zip_is_downloaded(tmp_path):
    server = FakeUpdateServer("0.15.0", checksum_mode="http404")
    staged, error, _, _ = await _stage(server, tmp_path)
    assert staged is None and "HTTP 404" in error.message
    assert server.zip_requests == 0  # the big file is not downloaded without its checksum


def test_parse_checksum_file_returns_lower_case_hex():
    sha = "A" * 64
    assert parse_checksum_file(f"{sha}  x.zip\r\n", "x.zip") == "a" * 64
    with pytest.raises(Exception, match="no SHA-256 for y.zip"):
        parse_checksum_file(f"{sha}  x.zip\n", "y.zip")


# ---------------------------------------------------------------- where a download may come from

@pytest.mark.parametrize("url, allowed", [
    ("https://github.com/EmbedFan/MyIssueDeck/releases/download/v1.0.0/x.zip", True),
    ("https://objects.githubusercontent.com/asset/x.zip", True),
    ("https://release-assets.githubusercontent.com/x", True),
    ("http://github.com/x", False),
    ("http://objects.githubusercontent.com/x", False),
    ("https://evil.example/x.zip", False),
    ("https://github.com.evil.example/x", False),
    ("https://evilgithubusercontent.com/x", False),
    ("https://githubusercontent.com.evil.example/x", False),
    ("ftp://github.com/x", False),
    ("file:///c:/windows/x", False),
    ("", False),
])
def test_only_github_over_https_is_an_allowed_source(url, allowed):
    assert host_allowed(url) is allowed


@pytest.mark.parametrize("mode", ["evil_redirect", "http_redirect"])
async def test_a_redirect_to_another_host_or_to_http_is_refused_and_never_followed(tmp_path, mode):
    server = FakeUpdateServer("0.15.0", zip_modes=[mode])
    staged, error, _, _ = await _stage(server, tmp_path)
    assert staged is None and "not allowed" in error.message
    assert "evil.example" not in server.hosts()  # the forbidden address was never contacted
    assert "http" not in {r.url.scheme for r in server.requests}


async def test_a_redirect_loop_is_cut(tmp_path):
    server = FakeUpdateServer("0.15.0", zip_modes=["loop"])
    staged, error, _, _ = await _stage(server, tmp_path)
    assert staged is None and "too many redirects" in error.message


# ---------------------------------------------------------------- size limits

async def test_a_file_larger_than_the_allowed_size_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(staging, "MAX_ZIP_BYTES", 1000)
    server = FakeUpdateServer("0.15.0")  # the ZIP has about 5000 bytes
    staged, error, _, _ = await _stage(server, tmp_path)
    assert staged is None and "larger than" in error.message


async def test_the_size_must_match_the_release_asset(tmp_path):
    server = FakeUpdateServer("0.15.0")
    record = _record(server)
    record["installer"]["size"] = len(server.zip_bytes) + 10  # the release says it is bigger
    with pytest.raises(StageError) as caught:
        await stage_release(record, tmp_path / "updates", transport=server.transport,
                            sleep=Sleeps(), attempts=1)
    assert "shorter" in caught.value.message or "differs" in caught.value.message


# ---------------------------------------------------------------- keeping the last two

async def _staged_versions(tmp_path, versions):
    for version in versions:
        server = FakeUpdateServer(version)
        staged, error, _, _ = await _stage(server, tmp_path)
        assert error is None


async def test_only_the_last_two_verified_downloads_are_kept(tmp_path):
    await _staged_versions(tmp_path, ["0.15.0", "0.15.1", "0.15.2"])
    folders = sorted(p.name for p in (tmp_path / "updates").iterdir())
    assert folders == ["0.15.1", "0.15.2"]


def test_prune_removes_partial_and_unverified_folders_and_leaves_other_files(tmp_path):
    updates = tmp_path / "updates"
    (updates / "0.15.0").mkdir(parents=True)
    (updates / "0.15.0" / "x.zip.part").write_bytes(b"half")  # no verified.json: a leftover
    (updates / "notes.txt").parent.mkdir(exist_ok=True)
    (updates / "notes.txt").write_text("keep me", encoding="utf-8")
    (updates / "stage.json").write_text("{}", encoding="utf-8")
    removed = prune_staged(updates)
    assert not (updates / "0.15.0").exists() and removed == []
    assert (updates / "notes.txt").is_file() and (updates / "stage.json").is_file()


async def test_a_failed_download_leaves_the_earlier_verified_one_alone(tmp_path):
    await _staged_versions(tmp_path, ["0.15.0"])
    bad = FakeUpdateServer("0.15.1", zip_modes=["wrong_hash"])
    _, error, _, _ = await _stage(bad, tmp_path)
    assert error is not None
    assert (tmp_path / "updates" / "0.15.0" / "verified.json").is_file()
    assert not (tmp_path / "updates" / "0.15.1").exists()
