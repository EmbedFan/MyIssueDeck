"""BUG-0001: GitHub export, then import into an existing project, must bring the changes in.

Scenario (bug0001-sync-test): "other machine" exports S1, then adds an item and changes a
status, then exports S2. "My copy" holds S1 and imports from GitHub in update mode.
"""

import pytest
from sqlalchemy import select

from issuedeck.features.github_sync.service import import_project
from issuedeck.features.items.models import Item

from ..export.test_audit_bundle import session_and_registry  # noqa: F401
from .fake_github import FakeGitHub
from .test_service import ENV, FULL_TOML, _export, _new_target, _settings


@pytest.fixture
async def source(session_and_registry):  # noqa: F811
    session, registry = session_and_registry
    (registry.server.projects_dir / "p.toml").write_text(FULL_TOML, encoding="utf-8")
    return session, registry


async def _state(session):
    rows = (await session.execute(select(Item))).scalars().all()
    return {i.local_id: (i.status, i.title) for i in rows}


async def _scenario(source, tmp_path):
    session, _ = source
    fake = FakeGitHub()
    await _export(source, fake)  # S1
    s1 = fake.refs["main"]

    # step 3: a new item and a changed old item on the other machine
    old = (await session.execute(select(Item).where(Item.local_id == "FEAT-0001"))).scalar_one()
    new = Item(
        project_key="p", local_id="FEAT-0003", kind="feature", status="proposed",
        title="Added later", body="", custom_fields_json="{}",
        created_at="2031-01-01T00:00:00+00:00", updated_at="2031-01-01T00:00:00+00:00",
    )
    session.add(new)
    old.title = "First, changed on the other machine"
    old.updated_at = "2031-01-02T00:00:00+00:00"
    await session.commit()
    await _export(source, fake)  # S2 (step 4)

    engine, Session, registry = await _new_target(tmp_path)
    session_b = Session()
    # my copy = S1 (steps 5-6)
    await import_project(
        session=session_b, registry=registry, project_key="p", settings=_settings(fake),
        mode="create", revision=s1, apply=True, environ=ENV, transport=fake.transport,
    )
    await session_b.commit()
    return fake, engine, session_b, registry


async def _update(fake, session_b, registry, **kw):
    report, _ = await import_project(
        session=session_b, registry=registry, project_key="p", settings=_settings(fake),
        mode="update", apply=True, environ=ENV, transport=fake.transport, **kw,
    )
    await session_b.commit()
    return report


CHANGED = "First, changed on the other machine"


async def test_the_default_policy_takes_the_changes_from_github(source, tmp_path):
    fake, engine, session_b, registry = await _scenario(source, tmp_path)
    report = await _update(fake, session_b, registry)  # no conflict argument: the default
    after = await _state(session_b)
    assert after["FEAT-0003"] == ("proposed", "Added later")
    assert after["FEAT-0001"][1] == CHANGED
    assert (report.items_created, report.items_updated, report.items_newer_kept) == (1, 1, 0)
    assert report.warnings == []
    await session_b.close()
    await engine.dispose()


@pytest.mark.parametrize("conflict", ["newer", "overwrite"])
async def test_newer_and_overwrite_take_the_changes(source, tmp_path, conflict):
    fake, engine, session_b, registry = await _scenario(source, tmp_path)
    await _update(fake, session_b, registry, conflict=conflict)
    after = await _state(session_b)
    assert "FEAT-0003" in after and after["FEAT-0001"][1] == CHANGED
    await session_b.close()
    await engine.dispose()


async def test_keep_leaves_the_item_but_warns_that_the_snapshot_is_newer(source, tmp_path):
    fake, engine, session_b, registry = await _scenario(source, tmp_path)
    report = await _update(fake, session_b, registry, conflict="keep")
    after = await _state(session_b)
    assert "FEAT-0003" in after and after["FEAT-0001"][1] == "First"
    assert (report.items_created, report.items_updated, report.items_unchanged) == (1, 0, 2)
    assert report.items_newer_kept == 1
    assert len(report.warnings) == 1
    assert "FEAT-0001" in report.warnings[0] and "newer" in report.warnings[0]
    assert "FEAT-0002" not in report.warnings[0]
    await session_b.close()
    await engine.dispose()


async def test_keep_without_newer_items_gives_no_warning(source, tmp_path):
    fake, engine, session_b, registry = await _scenario(source, tmp_path)
    await _update(fake, session_b, registry, conflict="overwrite")  # my copy is now S2
    report = await _update(fake, session_b, registry, conflict="keep")
    assert report.items_newer_kept == 0 and report.warnings == []
    await session_b.close()
    await engine.dispose()
