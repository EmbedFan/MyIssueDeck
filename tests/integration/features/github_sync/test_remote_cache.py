"""IS-0018: the project list of the repository is kept ready and fresh in the background."""

import asyncio
import json
import re
from datetime import UTC, datetime, timedelta

import pytest

from issuedeck.core.errors import GitHubError
from issuedeck.core.runtime_settings import SETTINGS_FILE
from issuedeck.features.github_sync.remote_cache import (
    RemoteListCache,
    RemoteListConfig,
    remote_list_config,
)
from issuedeck.features.github_sync.service import GitHubSettings

from .fake_github import TOKEN, FakeGitHub
from .test_dashboard import _exported, _form, env  # noqa: F401
from .test_jobs import _job


def _import_autostarts(html: str) -> bool:
    """Whether the form of the import section starts itself (the export section has its own)."""
    pattern = r'data-github-clears="#github-import-result"[^>]*data-github-autostart'
    return bool(re.search(pattern, html))


class Clock:
    def __init__(self):
        self.now = datetime(2026, 11, 29, 8, 0, tzinfo=UTC)

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


def _settings(**changes):
    group = {
        "repository": "octo/exports", "branch": "main", "folder": "", "token_env": "GITHUB_PAT",
        "allow_public": False, "author_name": "x", "author_email": "x@example.com",
    }
    return GitHubSettings.from_group({**group, **changes})


def _seed(fake: FakeGitHub, key="alpha", items=3):
    manifest = {"counts": {"items": items}, "generated_at": "2026-11-28T10:00:00+00:00"}
    fake.commit_files({f"{key}/manifest.json": json.dumps(manifest).encode()}, f"add {key}")


def _reads(fake: FakeGitHub) -> int:
    """How many requests read the tree or a file (the expensive part of a listing)."""
    return len(fake.calls("GET", "/git/trees")) + len(fake.calls("GET", "/git/blobs"))


async def _refresh(cache, fake, **kwargs):
    return await cache.refresh(
        _settings(), environ={"GITHUB_PAT": TOKEN}, transport=fake.transport, **kwargs,
    )


# ---------------------------------------------------------------------------
# the cache
# ---------------------------------------------------------------------------

async def test_the_first_refresh_reads_the_list_and_keeps_it():
    fake, clock = FakeGitHub(), Clock()
    _seed(fake)
    cache = RemoteListCache(clock)
    assert cache.get(_settings()) is None

    entry = await _refresh(cache, fake)

    assert [p.key for p in entry.projects] == ["alpha"] and entry.projects[0].items == 3
    assert cache.get(_settings()) is entry and entry.head == fake.refs["main"]
    assert _reads(fake) >= 2


async def test_an_unchanged_repository_costs_one_request_and_no_reading():
    fake, clock = FakeGitHub(), Clock()
    _seed(fake)
    cache = RemoteListCache(clock)
    first = await _refresh(cache, fake)
    reads, requests = _reads(fake), len(fake.requests)
    clock.advance(minutes=61)

    again = await _refresh(cache, fake)

    assert again is first  # the same list, only checked again
    assert again.checked_at > again.fetched_at
    assert len(fake.requests) == requests + 1 and _reads(fake) == reads


async def test_a_changed_repository_is_read_again():
    fake, clock = FakeGitHub(), Clock()
    _seed(fake)
    cache = RemoteListCache(clock)
    first = await _refresh(cache, fake)
    _seed(fake, "beta", items=7)  # somebody else pushes a project
    clock.advance(minutes=61)

    second = await _refresh(cache, fake)

    assert second is not first and second.head == fake.refs["main"]
    assert [p.key for p in second.projects] == ["alpha", "beta"]
    assert cache.get(_settings()) is second


async def test_force_reads_again_even_when_nothing_changed():
    fake, clock = FakeGitHub(), Clock()
    _seed(fake)
    cache = RemoteListCache(clock)
    await _refresh(cache, fake)
    reads = _reads(fake)

    await _refresh(cache, fake, force=True)

    assert _reads(fake) > reads


async def test_invalidate_keeps_the_list_but_reads_it_again_at_the_next_check():
    fake, clock = FakeGitHub(), Clock()
    _seed(fake)
    cache = RemoteListCache(clock)
    first = await _refresh(cache, fake)
    cache.invalidate()
    assert cache.get(_settings()) is first and first.head is None  # still on show
    assert cache.due(_settings(), 60)  # and due at once, not after an hour
    reads = _reads(fake)

    await _refresh(cache, fake)

    assert _reads(fake) > reads


async def test_another_repository_or_folder_does_not_use_the_cache():
    fake, clock = FakeGitHub(), Clock()
    _seed(fake)
    cache = RemoteListCache(clock)
    await _refresh(cache, fake)
    assert cache.get(_settings(repository="octo/other")) is None
    assert cache.get(_settings(folder="team")) is None
    assert cache.get(_settings(branch="dev")) is None


def test_nothing_read_yet_is_due_unless_the_refresh_is_off():
    cache = RemoteListCache(Clock())
    assert cache.due(_settings(), 60)
    assert not cache.due(_settings(), 0)


async def test_due_follows_the_interval_and_off_means_off():
    fake, clock = FakeGitHub(), Clock()
    _seed(fake)
    cache = RemoteListCache(clock)
    await _refresh(cache, fake)
    assert not cache.due(_settings(), 60)
    clock.advance(minutes=59)
    assert not cache.due(_settings(), 60)
    clock.advance(minutes=2)
    assert cache.due(_settings(), 60)
    assert not cache.due(_settings(), 0)  # 0 = the automatic refresh is off
    assert cache.due(_settings(), 5)


async def test_a_failure_keeps_the_old_list_and_delays_the_next_try():
    fake, clock = FakeGitHub(), Clock()
    _seed(fake)
    cache = RemoteListCache(clock)
    first = await _refresh(cache, fake)
    clock.advance(minutes=61)
    fake.queue(500, body={"message": "boom"})

    with pytest.raises(GitHubError):
        await _refresh(cache, fake)

    assert cache.get(_settings()) is first  # the old list stays
    assert cache.error and cache.error_at == clock()
    assert not cache.due(_settings(), 60)  # backing off: 1 minute
    clock.advance(seconds=61)
    assert cache.due(_settings(), 60)
    # a second failure waits longer (2 minutes), and a success clears the error
    fake.queue(500, body={"message": "boom"})
    with pytest.raises(GitHubError):
        await _refresh(cache, fake)
    clock.advance(seconds=61)
    assert not cache.due(_settings(), 60)
    clock.advance(seconds=61)
    assert cache.due(_settings(), 60)
    await _refresh(cache, fake)
    assert cache.error is None and cache.get(_settings()).head == fake.refs["main"]


async def test_the_error_text_never_contains_the_token():
    fake, clock = FakeGitHub(), Clock()
    cache = RemoteListCache(clock)
    with pytest.raises(GitHubError):
        await cache.refresh(
            _settings(), environ={"GITHUB_PAT": "ghp_wrong"}, transport=fake.transport,
        )
    assert cache.error and "ghp_wrong" not in cache.error


async def test_the_loop_reads_the_list_by_itself_and_stops_when_cancelled():
    fake = FakeGitHub()
    _seed(fake)
    cache = RemoteListCache()
    config = RemoteListConfig(
        settings=_settings(), refresh_minutes=60, environ={"GITHUB_PAT": TOKEN},
        transport=fake.transport,
    )
    task = asyncio.create_task(
        cache.run_periodic(lambda: config, initial_delay=0, poll_seconds=0.01),
    )
    for _ in range(100):
        if cache.get(_settings()) is not None:
            break
        await asyncio.sleep(0.02)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert [p.key for p in cache.get(_settings()).projects] == ["alpha"]


async def test_the_loop_does_nothing_when_off_or_not_set_up():
    fake = FakeGitHub()
    cache = RemoteListCache()
    off = RemoteListConfig(
        settings=_settings(), refresh_minutes=0, environ={"GITHUB_PAT": TOKEN},
        transport=fake.transport,
    )
    for config in (off, None):
        task = asyncio.create_task(
            cache.run_periodic(lambda config=config: config, initial_delay=0, poll_seconds=0.01),
        )
        await asyncio.sleep(0.1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert fake.requests == [] and cache.get(_settings()) is None


async def test_a_loop_error_does_not_end_the_loop():
    fake, calls = FakeGitHub(), []
    cache = RemoteListCache()

    def config():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("settings could not be read")
        return None

    task = asyncio.create_task(cache.run_periodic(config, initial_delay=0, poll_seconds=0.01))
    await asyncio.sleep(0.15)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(calls) > 2 and fake.requests == []


# ---------------------------------------------------------------------------
# the settings
# ---------------------------------------------------------------------------

async def test_the_default_interval_is_60_minutes(env):  # noqa: F811
    _, _, runtime, *_ = env
    assert runtime.settings()["github"]["refresh_minutes"] == 60


async def test_the_interval_is_saved_validated_and_shown(env):  # noqa: F811
    client, _, runtime, *_ = env
    page = await client.get("/dashboard/settings")
    assert 'name="refresh_minutes"' in page.text and 'value="60"' in page.text
    saved = await client.post(
        "/dashboard/settings/github", data=_form(refresh_minutes="15"), follow_redirects=False,
    )
    assert saved.status_code == 303 and runtime.settings()["github"]["refresh_minutes"] == 15
    off = await client.post(
        "/dashboard/settings/github", data=_form(refresh_minutes="0"), follow_redirects=False,
    )
    assert off.status_code == 303 and runtime.settings()["github"]["refresh_minutes"] == 0
    kept = await client.post(
        "/dashboard/settings/github", data=_form(refresh_minutes=""), follow_redirects=False,
    )
    assert kept.status_code == 303 and runtime.settings()["github"]["refresh_minutes"] == 0
    for bad in ("4", "1441", "-1", "abc", "2.5"):
        refused = await client.post(
            "/dashboard/settings/github", data=_form(refresh_minutes=bad), follow_redirects=False,
        )
        assert refused.status_code == 422, bad
        assert runtime.settings()["github"]["refresh_minutes"] == 0
    reset = await client.post("/dashboard/settings/github/reset", follow_redirects=False)
    assert reset.status_code == 303 and runtime.settings()["github"]["refresh_minutes"] == 60


async def test_a_settings_file_without_the_new_key_loads_with_the_default(env):  # noqa: F811
    _, _, runtime, _, _, _, tmp_path = env
    path = tmp_path / "data" / SETTINGS_FILE
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert "github" in stored  # the fixture saved a repository
    stored["github"].pop("refresh_minutes", None)
    path.write_text(json.dumps(stored), encoding="utf-8")
    assert runtime.settings()["github"]["refresh_minutes"] == 60
    assert runtime.settings()["github"]["repository"] == "octo/exports"


async def test_the_config_for_the_loop_needs_a_token(env):  # noqa: F811
    _, fake, runtime, _, _, app, _ = env
    config = remote_list_config(app)
    assert config is not None and config.refresh_minutes == 60
    assert config.settings.repository == "octo/exports"
    app.state.github_environ = {}
    assert remote_list_config(app) is None


# ---------------------------------------------------------------------------
# the page
# ---------------------------------------------------------------------------

async def test_the_page_starts_the_listing_by_itself_when_nothing_is_cached(env):  # noqa: F811
    client, fake, *_ = env
    page = await client.get("/dashboard/github")
    assert _import_autostarts(page.text)
    assert "data-github-import-form" not in page.text
    assert fake.requests == []  # opening the page asks GitHub nothing; the script starts the job


async def test_no_autostart_without_a_token(env):  # noqa: F811
    client, _, _, _, _, app, _ = env
    app.state.github_environ = {}
    page = await client.get("/dashboard/github")
    assert not _import_autostarts(page.text)


async def test_after_the_listing_the_page_shows_the_list_at_once(env):  # noqa: F811
    await _exported(env)
    client, fake, *_ = env
    done = await _job(client, "/dashboard/github/list", {"revision": ""})
    assert done["state"] == "done" and "data-github-list-age" in done["html"]
    requests = len(fake.requests)

    page = await client.get("/dashboard/github")

    assert "data-github-import-form" in page.text and "p —" in page.text
    assert "data-github-list-age" in page.text and "UTC" in page.text
    assert not _import_autostarts(page.text)
    assert "Refresh the list now" in page.text
    assert len(fake.requests) == requests  # fresh enough: nothing was asked


async def test_an_old_list_is_shown_and_checked_in_the_background(env):  # noqa: F811
    await _exported(env)
    client, fake, _, _, _, app, _ = env
    await _job(client, "/dashboard/github/list", {"revision": ""})
    cache = app.state.github_remote_cache
    entry = next(iter([cache._entry]))
    entry.checked_at -= timedelta(hours=2)
    reads, requests = _reads(fake), len(fake.requests)

    page = await client.get("/dashboard/github")

    assert "data-github-import-form" in page.text  # the cached list, at once
    await asyncio.gather(*app.state.github_background_tasks)
    assert len(fake.requests) == requests + 1 and _reads(fake) == reads  # one request, no reading
    assert entry.checked_at > datetime.now(UTC) - timedelta(minutes=1)


async def test_no_background_check_when_the_refresh_is_off(env):  # noqa: F811
    await _exported(env)
    client, fake, runtime, _, _, app, _ = env
    await _job(client, "/dashboard/github/list", {"revision": ""})
    runtime.update_settings({"github": {"refresh_minutes": 0}})
    app.state.github_remote_cache._entry.checked_at -= timedelta(hours=2)
    requests = len(fake.requests)

    page = await client.get("/dashboard/github")

    assert "data-github-import-form" in page.text
    assert "The automatic refresh is off" in page.text or "data-github-list-age" in page.text
    assert not getattr(app.state, "github_background_tasks", set())
    assert len(fake.requests) == requests


async def test_a_failed_check_is_shown_next_to_the_old_list(env):  # noqa: F811
    await _exported(env)
    client, fake, _, _, _, app, _ = env
    await _job(client, "/dashboard/github/list", {"revision": ""})
    cache = app.state.github_remote_cache
    cache._failed(GitHubError("the network is down"))

    page = await client.get("/dashboard/github")

    assert "data-github-list-error" in page.text and "the network is down" in page.text
    assert "data-github-import-form" in page.text  # the old list is still there
    assert TOKEN not in page.text


async def test_an_export_marks_the_list_as_out_of_date(env):  # noqa: F811
    await _exported(env)
    client, fake, _, _, _, app, _ = env
    await _job(client, "/dashboard/github/list", {"revision": ""})
    cache = app.state.github_remote_cache
    assert cache._entry.head is not None

    await client.post("/dashboard/github/export", data={"project": "p", "action": "preview"})
    assert cache._entry.head is not None  # a preview changes nothing

    await client.post("/dashboard/github/export", data={"project": "p", "action": "export"})
    assert cache._entry.head is None
    assert cache.due(_settings(), 60)  # it will be read again at the next check


async def test_another_revision_is_not_taken_from_or_put_into_the_cache(env):  # noqa: F811
    await _exported(env)
    client, fake, _, _, _, app, _ = env
    page = await client.get("/dashboard/github?load=1&revision=main")
    assert page.status_code == 200 and "data-github-import-form" in page.text
    assert "data-github-list-age" not in page.text  # no age line for a revision
    assert app.state.github_remote_cache.get(_settings()) is None


async def test_load_still_reads_the_list_now_and_keeps_it(env):  # noqa: F811
    await _exported(env)
    client, fake, _, _, _, app, _ = env
    page = await client.get("/dashboard/github?load=1")
    assert "p —" in page.text and "data-github-list-age" in page.text
    assert app.state.github_remote_cache.get(_settings()) is not None
