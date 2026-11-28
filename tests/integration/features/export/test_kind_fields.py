"""FEAT-0015 phase 5: Test items and the new field settings survive export and import.

* snapshot (audit bundle) and GitHub export: the project file with ``textarea`` and ``kinds`` and
  the multi-line values come back unchanged, and a second export is byte-equal;
* Markdown front matter: a multi-line value is written so that YAML reads it back unchanged
  (a raw line break inside a double-quoted scalar is folded into a space);
* data imports (JSON, CSV): the fields are checked against the kind of every row;
* snapshots that know nothing of the new settings import as before.
"""

import io
import json
import zipfile

import frontmatter
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from issuedeck.core.config import (
    ConfigRegistry,
    ServerConfig,
    load_project_config,
)
from issuedeck.core.errors import InvalidCustomField
from issuedeck.features.export.md_bundle import export_audit_bundle, export_md_bundle
from issuedeck.features.export.snapshot_import import import_snapshot
from issuedeck.features.items.models import Base, Item
from issuedeck.features.items.repo import ItemRepo
from issuedeck.features.items.schemas import CreateItemRequest
from issuedeck.features.items.service import ItemService
from issuedeck.features.migrate.json_items import JsonItemMapping, import_json_items

from .test_roundtrip import _read
from .test_snapshot_import import _new_db, _target_registry

TOML = "\n".join([
    'key = "p"', 'name = "P"', "",
    "[kinds.feature]", 'label = "Feature"', 'prefix = "FEAT"', "",
    "[kinds.test]", 'label = "Test"', 'prefix = "TEST"', "",
    "[statuses.proposed]", 'label = "P"', "",
    "[custom_fields.description]", 'label = "Description"', 'type = "textarea"',
    'kinds = ["test"]', "",
    "[custom_fields.required_behavior]", 'label = "Required behaviour"', 'type = "textarea"',
    'kinds = ["test"]', "",
    "[custom_fields.result]", 'label = "Result"', 'type = "select"',
    'options = ["Not tested", "Successful", "Partly successful", "Failed"]',
    'default = "Not tested"', 'kinds = ["test"]', "",
    "[custom_fields.priority]", 'label = "Priority"', 'type = "text"', "",
])

DESCRIPTION = 'Open the page.\n\nEnter: the name # one "two" \'three\'.\n\tindented line'
BEHAVIOR = "The dashboard opens.\n- item a\n- item b"


@pytest.fixture
async def source(tmp_path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (projects / "p.toml").write_text(TOML, encoding="utf-8")
    registry = ConfigRegistry(
        server=ServerConfig(api_token="t", projects_dir=projects),
        projects={"p": load_project_config(projects / "p.toml")},
    )
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as session:
        svc = ItemService(ItemRepo(session), registry, session)
        await svc.create("p", CreateItemRequest(
            kind="test", title="Login works",
            custom_fields={"description": DESCRIPTION, "required_behavior": BEHAVIOR},
        ))
        await svc.create("p", CreateItemRequest(
            kind="feature", title="Plain", custom_fields={"priority": "p1"},
        ))
        yield session, registry
    await engine.dispose()


async def _bundle(session, registry, path):
    report = await export_audit_bundle(
        session=session, registry=registry, project_key="p", out_path=path)
    return report.bundle_path


async def _custom(session, local_id):
    item = (await session.execute(select(Item).where(Item.local_id == local_id))).scalar_one()
    return json.loads(item.custom_fields_json)


# ---------------------------------------------------------------- snapshot round trip


async def test_a_snapshot_round_trip_keeps_test_items_and_the_field_settings(tmp_path, source):
    session, registry = source
    bundle = await _bundle(session, registry, tmp_path / "one.zip")

    target = _target_registry(tmp_path, "target")
    engine, Session = await _new_db()
    async with Session() as other:
        report = await import_snapshot(
            session=other, registry=target, bundle_path=bundle, mode="create", apply=True,
        )
        assert report.items_created == 2
        assert await _custom(other, "TEST-0001") == {
            "description": DESCRIPTION, "required_behavior": BEHAVIOR,
            "result": "Not tested", "estimated_time": 0.5,
        }
        assert await _custom(other, "FEAT-0001") == {"priority": "p1", "estimated_time": 0.5}
        # the project file of the snapshot was written and loads with the new settings
        loaded = target.project("p").custom_fields
        assert loaded["description"].type == "textarea"
        assert loaded["description"].kinds == ["test"]
        assert loaded["result"].kinds == ["test"] and loaded["result"].default == "Not tested"
        assert loaded["priority"].kinds == []
        # a second export of the imported project is the same snapshot
        again = await _bundle(other, target, tmp_path / "two.zip")
        assert _read(again) == _read(bundle)
    await engine.dispose()


async def test_an_update_import_changes_a_test_item_with_the_overwrite_policy(tmp_path, source):
    session, registry = source
    bundle = await _bundle(session, registry, tmp_path / "one.zip")
    item = (await session.execute(select(Item).where(Item.local_id == "TEST-0001"))).scalar_one()
    item.custom_fields_json = json.dumps({"result": "Failed"})
    item.updated_at = "2000-01-01T00:00:00+00:00"
    await session.commit()

    report = await import_snapshot(
        session=session, registry=registry, bundle_path=bundle, mode="update",
        conflict="newer", apply=True,
    )
    assert report.items_updated == 1
    assert (await _custom(session, "TEST-0001"))["description"] == DESCRIPTION
    assert (await _custom(session, "TEST-0001"))["result"] == "Not tested"


async def test_the_snapshot_files_stay_free_of_unknown_new_keys(tmp_path, source):
    """The snapshot format did not change: only the project file and the item values did."""
    session, registry = source
    bundle = await _bundle(session, registry, tmp_path / "one.zip")
    with zipfile.ZipFile(bundle) as archive:
        names = set(archive.namelist())
        manifest = json.loads(archive.read("manifest.json"))
        project_toml = archive.read("project.toml").decode("utf-8")
    assert {"manifest.json", "project.json", "items.json", "project.toml"} <= names
    assert "kinds = [\"test\"]" in project_toml and 'type = "textarea"' in project_toml
    assert manifest["counts"]["items"] == 2


# ---------------------------------------------------------------- Markdown front matter


async def test_markdown_front_matter_keeps_multiline_values(tmp_path, source):
    session, registry = source
    await export_md_bundle(
        session=session, registry=registry, project_key="p", out_dir=tmp_path / "md",
    )
    text = (tmp_path / "md" / "items" / "TEST-0001.md").read_text(encoding="utf-8")
    post = frontmatter.load(io.StringIO(text))
    assert post["custom_fields"]["description"] == DESCRIPTION
    assert post["custom_fields"]["required_behavior"] == BEHAVIOR
    assert post["custom_fields"]["result"] == "Not tested"
    assert post["title"] == "Login works"


# ---------------------------------------------------------------- data imports


async def test_a_json_import_checks_the_fields_against_the_kind_of_every_row(tmp_path, source):
    session, registry = source
    source_file = tmp_path / "rows.json"
    source_file.write_text(json.dumps([
        {"title": "Imported test", "kind": "test", "desc": "Line 1\nLine 2", "res": "Failed",
         "beh": "Works"},
    ]), encoding="utf-8")
    mapping = JsonItemMapping.from_alias_options([
        "custom.description=desc", "custom.result=res", "custom.required_behavior=beh",
    ])
    report = await import_json_items(
        source_file, "p", registry, session, kind="test", mapping=mapping, dry_run=False,
    )
    assert report.items_written == 1
    values = await _custom(session, "TEST-0002")
    assert values["description"] == "Line 1\nLine 2" and values["result"] == "Failed"

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"title": "A feature with a result", "res": "Failed"}]),
                   encoding="utf-8")
    with pytest.raises(InvalidCustomField, match="not available for kind 'feature'"):
        await import_json_items(
            bad, "p", registry, session, kind="feature",
            mapping=JsonItemMapping.from_alias_options(["custom.result=res"]), dry_run=True,
        )
