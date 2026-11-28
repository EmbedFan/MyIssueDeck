"""IS-0015: the editor of a Test item (kind ``test``).

A Test item has no Content field (unless it already has a body: old data), and Description,
Required behaviour and Result come directly below the title. Result has no empty choice. Every
other kind keeps its form.
"""

import json

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from issuedeck.core.config import (
    BranchConfig,
    ConfigRegistry,
    CustomFieldConfig,
    KindConfig,
    ProjectConfig,
    ServerConfig,
    StatusConfig,
)
from issuedeck.core.errors import InvalidCustomField, install_error_handlers
from issuedeck.features.dashboard.routes import router as dashboard_router
from issuedeck.features.items.models import Base
from issuedeck.features.items.repo import ItemRepo
from issuedeck.features.items.schemas import CreateItemRequest, UpdateItemRequest
from issuedeck.features.items.service import ItemService

RESULTS = ["Not tested", "Successful", "Partly successful", "Failed"]


def _project(key, fields):
    return ProjectConfig(
        key=key, name=key,
        kinds={
            "feature": KindConfig(label="Feature", prefix="FEAT"),
            "test": KindConfig(label="Test", prefix="TEST"),
        },
        statuses={"proposed": StatusConfig(label="Proposed")},
        branches=[BranchConfig(key="main", label="Main")],
        custom_fields=fields,
    )


FULL = {
    # the Test fields are listed first and last on purpose: the layout must not depend on it
    "estimate": CustomFieldConfig(label="Estimate", type="number"),
    "result": CustomFieldConfig(
        label="Result", type="select", options=RESULTS, default="Not tested", required=True,
        kinds=["test"],
    ),
    "required_behavior": CustomFieldConfig(
        label="Required behaviour", type="textarea", kinds=["test"],
    ),
    "description": CustomFieldConfig(label="Description", type="textarea", kinds=["test"]),
    "priority": CustomFieldConfig(label="Priority", type="select", options=["low", "high"]),
}
LEAN = {"description": CustomFieldConfig(label="Description", type="textarea", kinds=["test"])}


@pytest.fixture
async def env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    registry = ConfigRegistry(
        server=ServerConfig(api_token="t"),
        projects={"full": _project("full", FULL), "lean": _project("lean", LEAN)},
    )
    app = FastAPI()
    app.state.registry = registry
    app.state.session_factory = Session
    install_error_handlers(app)
    app.include_router(dashboard_router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        yield client, Session, registry
    await engine.dispose()


async def _create(env, *, project="full", kind="test", title="T", body="", fields=None):
    _, Session, registry = env
    async with Session() as session:
        svc = ItemService(ItemRepo(session), registry, session)
        item = await svc.create(project, CreateItemRequest(
            kind=kind, title=title, body=body, custom_fields=fields or {},
        ))
        return item.local_id


async def _old_item(env, *, body, custom_fields):
    """A Test item as an earlier version saved it: no stored Result, maybe a body."""
    _, Session, _ = env
    async with Session() as session:
        await ItemRepo(session).insert_item(
            project_key="full", local_id="TEST-0099", kind="test", status="proposed",
            title="Old", body=body, tags=[], applies_to=["main"],
            custom_fields_json=json.dumps(custom_fields),
        )
        await session.commit()
    return "TEST-0099"


def _select(html, field):
    start = html.index(f'<select id="custom-field-{field}"')
    return html[start:html.index("</select>", start)]


def _x_data(html, name):
    return html.split(f"{name}:")[1].split(",")[0].strip()


# ---------------------------------------------------------------- the create form

async def test_the_create_form_puts_the_test_fields_below_the_title_before_the_content(env):
    client, *_ = env
    html = (await client.get("/dashboard/full/items-new")).text

    order = [html.index(marker) for marker in (
        'id="title"', "data-test-layout", 'id="custom-field-description"',
        'id="custom-field-required_behavior"', 'id="custom-field-result"',
        "data-content-block", 'id="body"',
    )]
    assert order == sorted(order), order
    # the three fields appear once: the "Custom fields" section does not repeat them
    for field in ("description", "required_behavior", "result"):
        assert html.count(f'id="custom-field-{field}"') == 1
    # the other fields stay in the Custom fields section, after the Content
    assert html.index('id="custom-field-estimate"') > html.index('id="body"')


async def test_the_create_form_hides_the_content_for_the_test_kind_only(env):
    client, *_ = env
    html = (await client.get("/dashboard/full/items-new")).text
    assert 'x-show="contentShown()"' in html and ':disabled="!contentShown()"' in html
    assert 'contentShown() { return !(this.kind === "test" && !this.hasBody); }' in html
    assert _x_data(html, "hasBody") == "false"
    assert 'x-show=\'kind === "test"\'' in html  # the Test layout follows the selected kind


async def test_result_has_no_empty_choice_but_other_selects_keep_theirs(env):
    client, *_ = env
    html = (await client.get("/dashboard/full/items-new")).text
    result = _select(html, "result")
    assert '<option value=""></option>' not in result
    assert [o.split(">")[1].split("<")[0] for o in result.split("<option")[1:]] == RESULTS
    assert '<option value=""></option>' in _select(html, "priority")  # unchanged


# ---------------------------------------------------------------- the edit form

async def test_a_test_item_without_a_body_is_edited_with_the_test_layout(env):
    client, *_ = env
    local_id = await _create(env, fields={"description": "Open the page."})
    html = (await client.get(f"/dashboard/full/items/{local_id}/edit")).text
    assert _x_data(html, "kind") == '"test"' and _x_data(html, "hasBody") == "false"
    assert "data-test-layout" in html
    assert html.index('id="custom-field-description"') < html.index("data-content-block")
    assert "Open the page." in html


async def test_an_old_test_item_with_a_body_keeps_the_content_and_drops_the_description(env):
    client, *_ = env
    local_id = await _old_item(env, body="The old text of the test.", custom_fields={})
    html = (await client.get(f"/dashboard/full/items/{local_id}/edit")).text
    assert _x_data(html, "hasBody") == "true"
    assert "The old text of the test." in html  # the Content field holds it
    assert 'id="custom-field-description"' not in html
    # the other two fields are still below the title
    assert html.index('id="custom-field-required_behavior"') < html.index("data-content-block")
    assert html.index('id="custom-field-result"') < html.index("data-content-block")
    # no stored Result: the select has no empty choice, so "Not tested" is the first option
    assert '<option value=""></option>' not in _select(html, "result")


async def test_an_old_test_item_with_a_body_and_a_description_shows_both(env):
    client, *_ = env
    local_id = await _old_item(
        env, body="Old body.", custom_fields={"description": "A description of the test."},
    )
    html = (await client.get(f"/dashboard/full/items/{local_id}/edit")).text
    assert 'id="custom-field-description"' in html and "A description of the test." in html
    assert "Old body." in html


async def test_a_feature_keeps_its_form(env):
    client, *_ = env
    local_id = await _create(env, kind="feature", title="F", body="Feature text.")
    html = (await client.get(f"/dashboard/full/items/{local_id}/edit")).text
    assert "data-test-layout" not in html
    assert _x_data(html, "kind") == '"feature"'
    assert "Feature text." in html and "data-content-block" in html
    assert '<option value=""></option>' in _select(html, "priority")


async def test_a_project_without_all_three_fields_just_shows_fewer(env):
    client, *_ = env
    create_form = await client.get("/dashboard/lean/items-new")
    assert create_form.status_code == 200
    html = create_form.text
    assert "data-test-layout" in html and html.count('id="custom-field-description"') == 1
    assert 'id="custom-field-result"' not in html


# ---------------------------------------------------------------- saving

async def test_a_new_test_item_is_created_from_the_form_without_a_body(env):
    client, Session, registry = env
    response = await client.post(
        "/dashboard/full/items-new",
        data={
            "kind": "test", "title": "Login works", "applies_to": "main",
            "custom_field__description": "Open the page.",
            "custom_field__required_behavior": "The dashboard opens.",
            "custom_field__result": "Failed",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    async with Session() as session:
        item = await ItemService(ItemRepo(session), registry, session).get("full", "TEST-0001")
    assert item.body == "" and item.custom_fields["result"] == "Failed"


async def test_saving_an_edit_that_sends_no_content_field_keeps_the_body(env):
    client, Session, registry = env
    local_id = await _create(env, body="Keep this body.", fields={"description": "D"})
    response = await client.post(
        f"/dashboard/full/items/{local_id}/edit",
        data={"title": "Renamed", "applies_to": "main", "status": "proposed",
              "custom_field__result": "Successful"},  # no `body` at all
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    async with Session() as session:
        item = await ItemService(ItemRepo(session), registry, session).get("full", local_id)
    assert item.title == "Renamed" and item.body == "Keep this body."
    assert item.custom_fields["result"] == "Successful"


async def test_an_empty_content_field_that_is_sent_still_clears_the_body(env):
    """As before: a Content field that is shown and emptied clears the body."""
    client, Session, registry = env
    local_id = await _create(env, kind="feature", title="F", body="Some text.")
    response = await client.post(
        f"/dashboard/full/items/{local_id}/edit",
        data={"title": "F", "body": "", "applies_to": "main", "status": "proposed"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    async with Session() as session:
        item = await ItemService(ItemRepo(session), registry, session).get("full", local_id)
    assert item.body == ""


async def test_the_api_refuses_an_empty_result_and_a_new_test_item_gets_the_default(env):
    _, Session, registry = env
    async with Session() as session:
        svc = ItemService(ItemRepo(session), registry, session)
        item = await svc.create("full", CreateItemRequest(kind="test", title="T"))
        assert item.custom_fields["result"] == "Not tested"
        with pytest.raises(InvalidCustomField, match="missing required.*result"):
            await svc.update("full", item.local_id, UpdateItemRequest(
                custom_fields={"result": ""},
            ))


# ---------------------------------------------------------------- the detail page

async def test_the_detail_page_of_a_test_item_without_a_body_has_no_content_card(env):
    client, *_ = env
    local_id = await _create(env, fields={"description": "Open the page."})
    html = (await client.get(f"/dashboard/full/items/{local_id}")).text
    assert "No content" not in html and 'id="md-rendered"' not in html
    assert "Open the page." in html  # the field is still shown


async def test_the_detail_page_keeps_the_content_card_when_there_is_a_body_or_another_kind(env):
    client, *_ = env
    with_body = await _create(env, body="Body text.")
    html = (await client.get(f"/dashboard/full/items/{with_body}")).text
    assert 'id="md-rendered"' in html
    feature = await _create(env, kind="feature", title="F")
    assert "No content" in (await client.get(f"/dashboard/full/items/{feature}")).text
