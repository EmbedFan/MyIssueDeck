"""IS-0019: what an export would change is kept ready and fresh in the background."""

import asyncio
from pathlib import Path

import pytest

from issuedeck.core.errors import GitHubError
from issuedeck.features.dashboard import github_routes
from issuedeck.features.github_sync import service
from issuedeck.features.github_sync.export_check import (
    QUIET_SECONDS,
    ExportCheckCache,
    ExportCheckConfig,
    export_check_config,
    local_fingerprint,
)
from issuedeck.features.items.repo import ItemRepo
from issuedeck.features.items.schemas import CreateItemRequest, UpdateItemRequest
from issuedeck.features.items.service import ItemService

from .fake_github import TOKEN
from .test_dashboard import _exported, env  # noqa: F401
from .test_jobs import _job
from .test_remote_cache import Clock, _settings


@pytest.fixture
def builds(monkeypatch):
    """The number of times the snapshot of a project was built (the expensive part)."""
    calls: list[int] = []
    real = service._snapshot_files

    async def counting(*args, **kwargs):
        calls.append(1)
        return await real(*args, **kwargs)

    monkeypatch.setattr(service, "_snapshot_files", counting)
    return calls


def _config(stack, minutes=60):
    _, fake, _, registry, Session, _, tmp_path = stack
    return ExportCheckConfig(
        settings=_settings(), refresh_minutes=minutes, environ={"GITHUB_PAT": TOKEN},
        transport=fake.transport, session_factory=Session, registry=registry,
        documents_dir=tmp_path / "documents", images_dir=tmp_path / "images",
    )


async def _check(cache, stack, **kwargs):
    config = _config(stack)
    return await cache.check(
        config.settings, "p", session_factory=config.session_factory, registry=config.registry,
        documents_dir=config.documents_dir, images_dir=config.images_dir,
        environ=config.environ, transport=config.transport, **kwargs,
    )


async def _edit_item(stack, title="Third card"):
    _, _, _, registry, Session, _, _ = stack
    async with Session() as session:
        service_ = ItemService(ItemRepo(session), registry, session)
        await service_.create("p", CreateItemRequest(kind="feature", title=title, body=""))


# ---------------------------------------------------------------------------
# the check
# ---------------------------------------------------------------------------

async def test_the_first_check_builds_the_snapshot_and_keeps_the_result(env, builds):  # noqa: F811
    cache = ExportCheckCache(Clock())
    assert cache.get(_settings(), "p") is None

    entry = await _check(cache, env)

    assert builds == [1]
    assert entry.report.dry_run and not entry.report.up_to_date and entry.report.items == 2
    assert entry.head == env[1].refs["main"] and cache.get(_settings(), "p") is entry


async def test_nothing_changed_costs_one_request_and_no_build(env, builds):  # noqa: F811
    fake, clock = env[1], Clock()
    cache = ExportCheckCache(clock)
    first = await _check(cache, env)
    requests = len(fake.requests)
    clock.advance(minutes=61)

    again = await _check(cache, env)

    assert again is first and again.checked_at > again.built_at
    assert builds == [1]  # no second snapshot
    assert len(fake.requests) == requests + 1  # only the commit of the branch


async def test_a_changed_repository_is_compared_again(env, builds):  # noqa: F811
    fake = env[1]
    cache = ExportCheckCache(Clock())
    first = await _check(cache, env)
    fake.commit_files({"elsewhere/readme.txt": b"somebody else"}, "another commit")

    second = await _check(cache, env)

    assert second is not first and builds == [1, 1] and second.head == fake.refs["main"]


async def test_a_changed_project_is_compared_again(env, builds):  # noqa: F811
    cache = ExportCheckCache(Clock())
    first = await _check(cache, env)
    await _edit_item(env)

    second = await _check(cache, env)

    assert second is not first and builds == [1, 1]
    assert second.report.items == 3 and second.local_fp != first.local_fp


async def test_force_builds_again_even_when_nothing_changed(env, builds):  # noqa: F811
    cache = ExportCheckCache(Clock())
    await _check(cache, env)
    await _check(cache, env, force=True)
    assert builds == [1, 1]


async def test_two_checks_at_once_build_once(env, builds):  # noqa: F811
    cache = ExportCheckCache(Clock())
    first, second = await asyncio.gather(_check(cache, env), _check(cache, env))
    assert first is second and builds == [1]


async def test_a_failure_keeps_the_old_result_and_backs_off(env, builds):  # noqa: F811
    fake, clock = env[1], Clock()
    cache = ExportCheckCache(clock)
    first = await _check(cache, env)
    fake.queue(500, body={"message": "boom"}, match="/git/")

    with pytest.raises(GitHubError):
        await _check(cache, env, force=True)

    assert cache.get(_settings(), "p") is first
    error, when = cache.error_for(_settings(), "p")
    assert error and when == clock() and TOKEN not in error
    assert cache.backing_off(_settings(), "p")
    clock.advance(seconds=61)
    assert not cache.backing_off(_settings(), "p")
    await _check(cache, env)  # a success clears the error
    assert cache.error_for(_settings(), "p") == (None, None)


async def test_a_public_repository_is_refused_and_remembered(env, builds):  # noqa: F811
    fake = env[1]
    fake.private = False
    cache = ExportCheckCache(Clock())
    with pytest.raises(Exception, match="public repository"):
        await _check(cache, env)
    assert builds == []  # refused before anything was built
    assert "public repository" in cache.error_for(_settings(), "p")[0]


# ---------------------------------------------------------------------------
# the loop
# ---------------------------------------------------------------------------

async def test_the_loop_checks_only_projects_that_were_looked_at(env, builds):  # noqa: F811
    clock = Clock()
    cache = ExportCheckCache(clock)
    config = _config(env)
    assert await cache.poll_once(config) == []  # nobody looked at an export section
    assert builds == [] and env[1].requests == []

    cache.mark_viewed("p")
    assert await cache.poll_once(config) == ["p"] and builds == [1]

    clock.advance(hours=25)  # not looked at for a day: left alone
    cache.invalidate("p")
    assert await cache.poll_once(config) == []


async def test_the_loop_waits_for_the_quiet_time_after_an_edit(env, builds):  # noqa: F811
    clock = Clock()
    cache = ExportCheckCache(clock)
    config = _config(env)
    cache.mark_viewed("p")
    await cache.poll_once(config)
    await _edit_item(env, "One")

    assert await cache.poll_once(config) == []  # seen, starts to wait
    clock.advance(seconds=QUIET_SECONDS - 5)
    await _edit_item(env, "Two")  # still changing: the wait starts again
    assert await cache.poll_once(config) == []
    clock.advance(seconds=QUIET_SECONDS - 5)
    assert await cache.poll_once(config) == []
    clock.advance(seconds=10)
    assert await cache.poll_once(config) == ["p"]  # quiet for long enough: one check
    assert builds == [1, 1] and cache.get(_settings(), "p").report.items == 4


async def test_an_unchanged_project_is_checked_again_only_when_the_interval_has_passed(env, builds):  # noqa: F811
    fake, clock = env[1], Clock()
    cache = ExportCheckCache(clock)
    config = _config(env, minutes=60)
    cache.mark_viewed("p")
    await cache.poll_once(config)
    clock.advance(minutes=59)
    assert await cache.poll_once(config) == []
    requests = len(fake.requests)
    clock.advance(minutes=2)
    assert await cache.poll_once(config) == ["p"]
    assert builds == [1] and len(fake.requests) == requests + 1  # one request, no build


async def test_the_safety_net_builds_again_after_six_intervals(env, builds):  # noqa: F811
    clock = Clock()
    cache = ExportCheckCache(clock)
    config = _config(env, minutes=60)
    cache.mark_viewed("p")
    await cache.poll_once(config)
    clock.advance(minutes=6 * 60 + 1)
    assert await cache.poll_once(config) == ["p"]
    assert builds == [1, 1]


async def test_the_loop_is_off_with_interval_zero_or_without_a_token(env, builds):  # noqa: F811
    cache = ExportCheckCache(Clock())
    cache.mark_viewed("p")
    assert await cache.poll_once(_config(env, minutes=0)) == []
    assert builds == [] and env[1].requests == []
    app = env[5]
    assert export_check_config(app) is not None
    app.state.github_environ = {}
    assert export_check_config(app) is None


async def test_the_loop_never_writes_to_github(env, builds):  # noqa: F811
    fake, clock = env[1], Clock()
    cache = ExportCheckCache(clock)
    cache.mark_viewed("p")
    await cache.poll_once(_config(env))
    await _edit_item(env)
    await cache.poll_once(_config(env))
    clock.advance(seconds=QUIET_SECONDS + 1)
    await cache.poll_once(_config(env))
    clock.advance(hours=7)
    await cache.poll_once(_config(env))
    assert fake.requests, "the loop did talk to GitHub"
    assert {r["method"] for r in fake.requests} == {"GET"}
    assert len(fake.history()) == 1  # no commit was made


async def test_a_failing_project_does_not_stop_the_loop_and_is_retried_later(env, builds):  # noqa: F811
    fake, clock = env[1], Clock()
    cache = ExportCheckCache(clock)
    cache.mark_viewed("p")
    fake.queue(500, body={"message": "boom"}, match="/git/")
    assert await cache.poll_once(_config(env)) == []
    assert cache.error_for(_settings(), "p")[0]
    assert await cache.poll_once(_config(env)) == []  # still backing off
    clock.advance(seconds=61)
    assert await cache.poll_once(_config(env)) == ["p"]


# ---------------------------------------------------------------------------
# the fingerprint
# ---------------------------------------------------------------------------

async def _fp(stack):
    _, _, _, registry, Session, _, tmp_path = stack
    async with Session() as session:
        return await local_fingerprint(
            session, registry, "p",
            documents_dir=tmp_path / "documents", images_dir=tmp_path / "images",
        )


async def test_the_fingerprint_is_stable_and_follows_every_source_of_the_snapshot(env):  # noqa: F811
    _, _, _, registry, Session, _, tmp_path = env
    base = await _fp(env)
    assert await _fp(env) == base  # nothing changed: the same value

    seen = {base}

    async def changed(what):
        value = await _fp(env)
        assert value not in seen, f"the fingerprint did not notice: {what}"
        seen.add(value)

    await _edit_item(env)
    await changed("a new item")
    async with Session() as session:
        service_ = ItemService(ItemRepo(session), registry, session)
        await service_.update("p", "FEAT-0001", UpdateItemRequest(title="Renamed"))
    await changed("an edited item (its event and its time)")
    (tmp_path / "documents" / "p").mkdir(parents=True)
    (tmp_path / "documents" / "p" / "DOC-0001.json").write_text("{}", encoding="utf-8")
    await changed("a document file")
    (tmp_path / "images" / "p").mkdir(parents=True)
    (tmp_path / "images" / "p" / "IMG-0001.svg").write_text("<svg/>", encoding="utf-8")
    await changed("an image file")
    (tmp_path / "data" / "searches").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "searches" / "p.json").write_text("{}", encoding="utf-8")
    await changed("a saved search")
    toml = tmp_path / "projects" / "p.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    await changed("the project configuration")


async def test_another_project_does_not_change_the_fingerprint(env):  # noqa: F811
    _, _, _, registry, Session, _, tmp_path = env
    (tmp_path / "documents" / "other").mkdir(parents=True)
    base = await _fp(env)
    (tmp_path / "documents" / "other" / "DOC-0001.json").write_text("{}", encoding="utf-8")
    assert await _fp(env) == base


def test_the_fingerprint_covers_every_kind_of_file_in_a_snapshot():
    """If the snapshot gains a kind of file, this fails until the fingerprint is reviewed."""
    assert service.SNAPSHOT_FILES == (*service.REQUIRED_FILES, "project.toml")
    assert service.REQUIRED_FILES, "the fixed files are built from the database tables"
    covered = {"image", "document", "searches"}  # the folders and the file the fingerprint reads
    kinds = {
        "image": service.is_snapshot_image_name, "document": service.is_snapshot_document_name,
        "searches": service.is_snapshot_searches_name,
    }
    assert set(kinds) == covered
    # the helper that says "this is an optional file" accepts nothing outside those three
    assert not service._optional_file("something-new.bin")


# ---------------------------------------------------------------------------
# the page
# ---------------------------------------------------------------------------

async def test_the_page_starts_the_check_itself_when_nothing_is_stored(env, builds):  # noqa: F811
    client, fake, *_ = env
    page = await client.get("/dashboard/github")
    html = page.text
    assert "data-github-export-check" in html and "data-github-export-select" in html
    assert 'name="action" value="status"' in html
    assert "data-github-export-check" in html and "data-github-autostart>" in html
    assert fake.requests == [] and builds == []  # opening the page asked GitHub nothing
    assert "Check what would change" in html


async def test_after_the_check_the_page_shows_the_result_at_once(env, builds):  # noqa: F811
    client, fake, *_ = env
    done = await _job(client, "/dashboard/github/export", {"project": "p", "action": "status"})
    assert done["state"] == "done" and "data-github-export-age" in done["html"]
    requests = len(fake.requests)

    page = await client.get("/dashboard/github")

    assert "data-github-export-result" in page.text and "data-github-export-age" in page.text
    assert "UTC" in page.text and "Check again now" in page.text
    assert "data-github-export-stale" not in page.text
    assert "data-github-export-check data-github-target=\"#github-export-result\">" in page.text
    assert len(fake.requests) == requests  # fresh enough: nothing was asked
    assert builds == [1]


async def test_the_page_says_when_the_project_changed_since_the_check(env, builds):  # noqa: F811
    client, fake, *_ = env
    await _job(client, "/dashboard/github/export", {"project": "p", "action": "status"})
    await _edit_item(env)

    page = await client.get("/dashboard/github")

    assert "data-github-export-stale" in page.text
    # the page itself waits for nothing: it shows the old result and checks in the background
    await asyncio.gather(*env[5].state.github_background_tasks)
    assert builds == [1, 1]
    after = await client.get("/dashboard/github")
    assert "data-github-export-stale" not in after.text


async def test_a_status_job_is_cheap_and_a_preview_job_always_builds(env, builds):  # noqa: F811
    client, fake, *_ = env
    await _job(client, "/dashboard/github/export", {"project": "p", "action": "status"})
    await _job(client, "/dashboard/github/export", {"project": "p", "action": "status"})
    assert builds == [1]
    done = await _job(client, "/dashboard/github/export", {"project": "p", "action": "preview"})
    assert builds == [1, 1] and done["state"] == "done"


async def test_a_real_export_makes_the_stored_result_out_of_date(env, builds):  # noqa: F811
    client, fake, _, _, _, app, _ = env
    await _job(client, "/dashboard/github/export", {"project": "p", "action": "status"})
    cache = app.state.github_export_check
    assert cache.get(_settings(), "p").head is not None

    await _exported(env)

    assert cache.get(_settings(), "p").head is None  # compared again at the next check
    # the next check sees the repository as it is now: nothing more to export
    await _job(client, "/dashboard/github/export", {"project": "p", "action": "status"})
    assert cache.get(_settings(), "p").report.up_to_date


async def test_a_preview_does_not_change_the_repository_or_the_stored_head(env, builds):  # noqa: F811
    client, fake, _, _, _, app, _ = env
    await client.post("/dashboard/github/export", data={"project": "p", "action": "preview"})
    assert len(fake.history()) == 1
    assert app.state.github_export_check.get(_settings(), "p").head is not None


async def test_a_failed_check_is_shown_next_to_the_old_result(env, builds):  # noqa: F811
    client, fake, _, _, _, app, _ = env
    await _job(client, "/dashboard/github/export", {"project": "p", "action": "status"})
    app.state.github_export_check._failed(
        app.state.github_export_check.key_for(_settings(), "p"), GitHubError("the network is down"),
    )

    page = await client.get("/dashboard/github")

    assert "data-github-export-error" in page.text and "the network is down" in page.text
    assert "data-github-export-result" in page.text and TOKEN not in page.text


async def test_no_automatic_check_without_a_token(env, builds):  # noqa: F811
    client, fake, _, _, _, app, _ = env
    app.state.github_environ = {}
    page = await client.get("/dashboard/github")
    assert "data-github-export-check" in page.text
    assert "data-github-autostart>" not in page.text.split("data-github-export-check")[1].split(
        "</form>")[0]
    assert fake.requests == [] and builds == []


async def test_the_page_does_not_check_in_the_background_when_the_interval_is_off(env, builds):  # noqa: F811
    client, fake, runtime, _, _, app, _ = env
    await _job(client, "/dashboard/github/export", {"project": "p", "action": "status"})
    await _edit_item(env)
    runtime.update_settings({"github": {"refresh_minutes": 0}})
    requests = len(fake.requests)

    page = await client.get("/dashboard/github")

    assert "data-github-export-stale" in page.text  # it still says so
    assert not getattr(app.state, "github_background_tasks", set())
    assert len(fake.requests) == requests and builds == [1]


async def test_the_script_has_the_hooks_for_the_selector_and_the_autostart(env):  # noqa: F811
    client, *_ = env
    script = (Path(github_routes.__file__).parent / "static" / "js" / "github.js").read_text(
        encoding="utf-8",
    )
    assert "data-github-export-select" in script and "data-github-export-check" in script
    assert "data-github-rerun" in script and "data-github-autostart" in script
    assert (await client.get("/dashboard/github")).text.count("data-github-export-select") == 1


async def test_two_projects_have_their_own_results(env, builds):  # noqa: F811
    cache = ExportCheckCache(Clock())
    first = await _check(cache, env)
    assert cache.get(_settings(), "p") is first
    assert cache.get(_settings(), "other") is None
    assert cache.get(_settings(repository="octo/else"), "p") is None
