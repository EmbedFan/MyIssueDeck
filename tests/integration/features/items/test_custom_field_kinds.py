"""FEAT-0015 phases 1-2: the custom field type ``textarea`` and the ``kinds`` setting.

A field that names kinds belongs to items of those kinds only; a field without ``kinds`` behaves
exactly as before. The Test item type is the first user: Description, Required behaviour and
Result exist for ``test`` items only.
"""

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from issuedeck.core.config import (
    BranchConfig,
    ConfigRegistry,
    CustomFieldConfig,
    KindConfig,
    ProjectConfig,
    ServerConfig,
    StatusConfig,
    load_project_config,
)
from issuedeck.core.errors import InvalidCustomField
from issuedeck.features.items.models import Base
from issuedeck.features.items.repo import ItemRepo
from issuedeck.features.items.schemas import (
    BulkUpdateItemsRequest,
    CreateItemRequest,
    UpdateItemRequest,
)
from issuedeck.features.items.service import ItemService

RESULTS = ["Not tested", "Successful", "Partly successful", "Failed"]


def _fields(**over) -> dict[str, CustomFieldConfig]:
    fields = {
        "description": CustomFieldConfig(label="Description", type="textarea", kinds=["test"]),
        "required_behavior": CustomFieldConfig(
            label="Required behaviour", type="textarea", kinds=["test"],
        ),
        "result": CustomFieldConfig(
            label="Result", type="select", options=RESULTS, default="Not tested",
            kinds=["test"],
        ),
        "estimate": CustomFieldConfig(label="Estimate", type="number"),
    }
    fields.update(over)
    return fields


def _project(fields=None) -> ProjectConfig:
    return ProjectConfig(
        key="p", name="P",
        kinds={
            "feature": KindConfig(label="Feature", prefix="FEAT"),
            "bug": KindConfig(label="Bug", prefix="BUG"),
            "test": KindConfig(label="Test", prefix="TEST"),
        },
        statuses={
            "proposed": StatusConfig(label="Proposed"),
            "done": StatusConfig(label="Done", terminal=True, requires_ship=True),
        },
        branches=[BranchConfig(key="main", label="Main")],
        custom_fields=fields if fields is not None else _fields(),
    )


@pytest.fixture
async def service():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    registry = ConfigRegistry(server=ServerConfig(api_token="t"), projects={"p": _project()})
    async with Session() as s:
        yield ItemService(ItemRepo(s), registry, s), ItemRepo(s)
    await engine.dispose()


# ---------------------------------------------------------------------------
# configuration
# ---------------------------------------------------------------------------

def test_a_field_without_kinds_applies_to_every_kind():
    cfg = CustomFieldConfig(label="Estimate", type="number")
    assert cfg.kinds == []
    assert cfg.applies_to_kind("bug") and cfg.applies_to_kind("test") and cfg.applies_to_kind(None)


def test_a_field_with_kinds_applies_only_to_those_kinds():
    cfg = CustomFieldConfig(label="Result", type="text", kinds=["test"])
    assert cfg.applies_to_kind("test") is True
    assert cfg.applies_to_kind("bug") is False
    assert cfg.applies_to_kind(None) is True  # kind not known: treated as before


def test_the_textarea_type_is_accepted_with_a_text_default():
    cfg = CustomFieldConfig(label="Notes", type="textarea", default="line 1\nline 2")
    assert cfg.default == "line 1\nline 2"
    with pytest.raises(ValidationError):
        CustomFieldConfig(label="Notes", type="textarea", default=3)
    with pytest.raises(ValidationError):
        CustomFieldConfig(label="Notes", type="textarea", options=["a"])


def test_duplicate_kinds_in_a_field_are_refused():
    with pytest.raises(ValidationError):
        CustomFieldConfig(label="Result", kinds=["test", "test"])


def test_a_field_cannot_name_a_kind_the_project_does_not_have():
    fields = _fields(result=CustomFieldConfig(label="Result", kinds=["nope"]))
    with pytest.raises(ValidationError, match="unknown kind 'nope'"):
        _project(fields)


def test_project_files_load_with_and_without_the_new_settings(tmp_path):
    old = tmp_path / "old.toml"
    old.write_text(
        'key = "old"\nname = "Old"\n[kinds.feature]\nlabel = "Feature"\nprefix = "FEAT"\n'
        '[statuses.proposed]\nlabel = "P"\n'
        '[custom_fields.priority]\nlabel = "Priority"\ntype = "select"\noptions = ["a", "b"]\n',
        encoding="utf-8",
    )
    project = load_project_config(old)
    assert project.custom_fields["priority"].kinds == []

    new = tmp_path / "new.toml"
    new.write_text(
        'key = "n"\nname = "N"\n[kinds.feature]\nlabel = "Feature"\nprefix = "FEAT"\n'
        '[kinds.test]\nlabel = "Test"\nprefix = "TEST"\n[statuses.proposed]\nlabel = "P"\n'
        '[custom_fields.description]\nlabel = "Description"\ntype = "textarea"\n'
        'kinds = ["test"]\n',
        encoding="utf-8",
    )
    project = load_project_config(new)
    assert project.custom_fields["description"].type == "textarea"
    assert project.custom_fields["description"].kinds == ["test"]


# ---------------------------------------------------------------------------
# service: create
# ---------------------------------------------------------------------------

async def test_a_test_item_gets_the_default_result_and_keeps_multiline_text(service):
    svc, _ = service
    item = await svc.create("p", CreateItemRequest(
        kind="test", title="Login",
        custom_fields={
            "description": "Open the page.\n\nEnter the user name.",
            "required_behavior": "The dashboard opens.",
        },
    ))
    assert item.custom_fields["result"] == "Not tested"
    assert item.custom_fields["description"] == "Open the page.\n\nEnter the user name."
    assert item.custom_fields["required_behavior"] == "The dashboard opens."


async def test_a_bug_gets_none_of_the_test_fields(service):
    svc, _ = service
    item = await svc.create("p", CreateItemRequest(kind="bug", title="Crash"))
    assert set(item.custom_fields) <= {"estimated_time"}
    assert "result" not in item.custom_fields


async def test_a_value_for_a_test_field_on_another_kind_is_refused(service):
    svc, _ = service
    with pytest.raises(InvalidCustomField, match="not available for kind 'bug': result"):
        await svc.create("p", CreateItemRequest(
            kind="bug", title="Crash", custom_fields={"result": "Failed"},
        ))


async def test_an_empty_value_for_a_test_field_on_another_kind_is_harmless(service):
    svc, _ = service
    item = await svc.create("p", CreateItemRequest(
        kind="bug", title="Crash", custom_fields={"result": "", "description": None},
    ))
    assert "result" not in item.custom_fields


async def test_an_invalid_result_is_refused(service):
    svc, _ = service
    with pytest.raises(InvalidCustomField, match="must be one of"):
        await svc.create("p", CreateItemRequest(
            kind="test", title="T", custom_fields={"result": "Maybe"},
        ))


async def test_a_required_field_is_required_only_for_its_kinds():
    fields = _fields(
        required_behavior=CustomFieldConfig(
            label="Required behaviour", type="textarea", required=True, kinds=["test"],
        ),
    )
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    registry = ConfigRegistry(
        server=ServerConfig(api_token="t"), projects={"p": _project(fields)},
    )
    async with Session() as s:
        svc = ItemService(ItemRepo(s), registry, s)
        await svc.create("p", CreateItemRequest(kind="bug", title="No behaviour needed"))
        with pytest.raises(InvalidCustomField, match="missing required.*required_behavior"):
            await svc.create("p", CreateItemRequest(kind="test", title="Needs it"))
        ok = await svc.create("p", CreateItemRequest(
            kind="test", title="Has it", custom_fields={"required_behavior": "Works."},
        ))
        assert ok.custom_fields["required_behavior"] == "Works."
    await engine.dispose()


# ---------------------------------------------------------------------------
# service: update and bulk update
# ---------------------------------------------------------------------------

async def test_the_result_of_a_test_item_can_be_updated(service):
    svc, _ = service
    await svc.create("p", CreateItemRequest(kind="test", title="T"))
    item = await svc.update("p", "TEST-0001", UpdateItemRequest(
        custom_fields={"result": "Partly successful"},
    ))
    assert item.custom_fields["result"] == "Partly successful"


async def test_a_bug_cannot_get_a_result_by_update(service):
    svc, _ = service
    await svc.create("p", CreateItemRequest(kind="bug", title="B"))
    with pytest.raises(InvalidCustomField, match="not available for kind 'bug'"):
        await svc.update("p", "BUG-0001", UpdateItemRequest(custom_fields={"result": "Failed"}))


async def test_an_old_test_item_without_a_result_is_not_given_one(service):
    """Data saved before the feature: updating another field must not invent a result."""
    svc, repo = service
    await repo.insert_item(
        project_key="p", local_id="TEST-0001", kind="test", status="proposed", title="Old",
        body="", tags=[], applies_to=["main"], custom_fields_json="{}",
    )
    item = await svc.update("p", "TEST-0001", UpdateItemRequest(custom_fields={"estimate": 2}))
    assert item.custom_fields == {"estimate": 2}


async def test_values_of_a_field_that_does_not_apply_are_kept(service):
    """A stored value is never dropped because the kind changed."""
    svc, repo = service
    await repo.insert_item(
        project_key="p", local_id="BUG-0001", kind="bug", status="proposed", title="Was a test",
        body="", tags=[], applies_to=["main"], custom_fields_json='{"result": "Failed"}',
    )
    item = await svc.update("p", "BUG-0001", UpdateItemRequest(custom_fields={"estimate": 1}))
    assert item.custom_fields == {"estimate": 1, "result": "Failed"}


async def test_bulk_update_checks_the_kind_of_each_item(service):
    svc, _ = service
    await svc.create("p", CreateItemRequest(kind="test", title="T1"))
    await svc.create("p", CreateItemRequest(kind="test", title="T2"))
    await svc.create("p", CreateItemRequest(kind="bug", title="B1"))

    done = await svc.bulk_update("p", BulkUpdateItemsRequest(
        local_ids=["TEST-0001", "TEST-0002"], custom_fields={"result": "Successful"},
    ))
    assert [i.custom_fields["result"] for i in done.items] == ["Successful", "Successful"]

    with pytest.raises(InvalidCustomField, match="not available for kind 'bug'"):
        await svc.bulk_update("p", BulkUpdateItemsRequest(
            local_ids=["BUG-0001"], custom_fields={"result": "Failed"},
        ))


async def test_bulk_update_uses_the_new_kind_when_it_is_changed_at_the_same_time(service):
    svc, _ = service
    await svc.create("p", CreateItemRequest(kind="bug", title="B1"))
    moved = await svc.bulk_update("p", BulkUpdateItemsRequest(
        local_ids=["BUG-0001"], kind="test", custom_fields={"result": "Failed"},
    ))
    assert moved.items[0].kind == "test"
    assert moved.items[0].custom_fields["result"] == "Failed"
