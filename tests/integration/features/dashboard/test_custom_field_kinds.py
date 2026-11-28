"""FEAT-0015 phase 3: the dashboard forms and pages for fields that belong to some kinds only."""

import re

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
from issuedeck.core.errors import install_error_handlers
from issuedeck.features.dashboard.routes import router as dashboard_router
from issuedeck.features.items.models import Base
from issuedeck.features.items.repo import ItemRepo
from issuedeck.features.items.service import ItemService

RESULTS = ["Not tested", "Successful", "Partly successful", "Failed"]


@pytest.fixture
async def dashboard_client():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    registry = ConfigRegistry(
        server=ServerConfig(api_token="t"),
        projects={"test": ProjectConfig(
            key="test",
            name="Test",
            kinds={
                "feature": KindConfig(label="Feature", prefix="FEAT"),
                "test": KindConfig(label="Test", prefix="TEST"),
            },
            statuses={"proposed": StatusConfig(label="Proposed")},
            branches=[BranchConfig(key="main", label="Main")],
            custom_fields={
                "description": CustomFieldConfig(
                    label="Description", type="textarea", kinds=["test"],
                ),
                "required_behavior": CustomFieldConfig(
                    label="Required behaviour", type="textarea", required=True, kinds=["test"],
                ),
                "result": CustomFieldConfig(
                    label="Result", type="select", options=RESULTS, default="Not tested",
                    kinds=["test"],
                ),
                "estimate": CustomFieldConfig(label="Estimate", type="number"),
            },
        )},
    )

    app = FastAPI()
    app.state.registry = registry
    app.state.session_factory = Session
    install_error_handlers(app)
    app.include_router(dashboard_router)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        yield client, Session, registry
    await engine.dispose()


def _block(html: str, field: str) -> str:
    """The HTML of the wrapper (fieldset or div) around the custom field ``field``."""
    start = html.index(f'id="custom-field-{field}"')
    begin = max(html.rfind("<fieldset", 0, start), html.rfind("<div", 0, start))
    return html[begin:start]


async def test_the_create_form_shows_the_test_fields_only_for_the_test_kind(dashboard_client):
    client, *_ = dashboard_client
    html = (await client.get("/dashboard/test/items-new")).text

    # the kind selector drives the fields
    assert 'x-model="kind"' in html
    assert re.search(r'kind: "feature"', html)  # the first kind is the start value

    for field in ("description", "required_behavior", "result"):
        wrapper = _block(html, field)
        assert wrapper.startswith("<fieldset"), field
        assert 'data-kinds="test"' in wrapper
        assert "kindApplies([&#34;test&#34;])" in wrapper or 'kindApplies(["test"])' in wrapper
        assert ":disabled=" in wrapper
    assert not _block(html, "estimate").startswith("<fieldset")  # a field for all kinds


async def test_a_textarea_field_is_rendered_as_a_text_area(dashboard_client):
    client, *_ = dashboard_client
    html = (await client.get("/dashboard/test/items-new")).text
    tag = html[html.index('<textarea id="custom-field-description"'):]
    tag = tag[:tag.index(">") + 1]
    assert 'name="custom_field__description"' in tag and 'rows="5"' in tag
    required = html[html.index('<textarea id="custom-field-required_behavior"'):]
    assert "required" in required[:required.index(">")]


async def test_a_test_item_is_created_from_the_form_with_multiline_text(dashboard_client):
    client, Session, registry = dashboard_client
    response = await client.post(
        "/dashboard/test/items-new",
        data={
            "kind": "test", "title": "Login works", "applies_to": "main",
            "custom_field__description": "Open the page.\r\nEnter the name.",
            "custom_field__required_behavior": "The dashboard opens.",
            "custom_field__result": "",
            "custom_field__estimate": "",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    async with Session() as session:
        item = await ItemService(ItemRepo(session), registry, session).get("test", "TEST-0001")
    assert item.custom_fields["description"] == "Open the page.\nEnter the name."
    assert item.custom_fields["required_behavior"] == "The dashboard opens."
    assert item.custom_fields["result"] == "Not tested"


async def test_a_feature_is_created_without_the_test_fields(dashboard_client):
    """The hidden fields are disabled in the browser, so the form sends none of them."""
    client, Session, registry = dashboard_client
    response = await client.post(
        "/dashboard/test/items-new",
        data={"kind": "feature", "title": "Plain", "applies_to": "main"},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    async with Session() as session:
        item = await ItemService(ItemRepo(session), registry, session).get("test", "FEAT-0001")
    assert "result" not in item.custom_fields and "description" not in item.custom_fields


async def test_a_feature_form_that_still_sends_empty_test_fields_is_accepted(dashboard_client):
    client, Session, registry = dashboard_client
    response = await client.post(
        "/dashboard/test/items-new",
        data={
            "kind": "feature", "title": "Plain", "applies_to": "main",
            "custom_field__description": "", "custom_field__required_behavior": "",
            "custom_field__result": "",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text


async def test_a_test_item_without_the_required_field_is_refused(dashboard_client):
    client, *_ = dashboard_client
    response = await client.post(
        "/dashboard/test/items-new",
        data={"kind": "test", "title": "No behaviour", "applies_to": "main"},
        follow_redirects=False,
    )
    assert response.status_code != 303
    assert "required_behavior" in response.text


async def _create_test_item(client):
    response = await client.post(
        "/dashboard/test/items-new",
        data={
            "kind": "test", "title": "Login works", "applies_to": "main",
            "custom_field__description": "**Open** the page.\nThen log in.",
            "custom_field__required_behavior": "The dashboard opens.",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text


async def test_the_edit_form_of_a_test_item_shows_the_saved_text(dashboard_client):
    client, *_ = dashboard_client
    await _create_test_item(client)
    html = (await client.get("/dashboard/test/items/TEST-0001/edit")).text
    assert 'kind: "test"' in html
    desc = html[html.index('<textarea id="custom-field-description"'):]
    desc = desc[desc.index(">") + 1:desc.index("</textarea>")]
    assert desc == "**Open** the page.\nThen log in."
    assert '<option value="Not tested" selected>' in html


async def test_a_test_item_can_be_edited_from_the_form(dashboard_client):
    client, Session, registry = dashboard_client
    await _create_test_item(client)
    response = await client.post(
        "/dashboard/test/items/TEST-0001/edit",
        data={
            "title": "Login works", "applies_to": "main", "status": "proposed",
            "custom_field__description": "New text",
            "custom_field__required_behavior": "The dashboard opens.",
            "custom_field__result": "Failed",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    async with Session() as session:
        item = await ItemService(ItemRepo(session), registry, session).get("test", "TEST-0001")
    assert item.custom_fields["result"] == "Failed"
    assert item.custom_fields["description"] == "New text"


async def test_the_detail_page_shows_the_test_fields_as_markdown(dashboard_client):
    client, *_ = dashboard_client
    await _create_test_item(client)
    html = (await client.get("/dashboard/test/items/TEST-0001")).text
    assert "Required behaviour" in html and "Result" in html and "Not tested" in html
    assert 'class="md-field-source"' in html and 'class="md-content md-field"' in html
    assert "**Open** the page.\\nThen log in." in html  # the Markdown source, as JSON


async def test_the_detail_page_of_a_feature_hides_test_fields_it_may_still_store(
    dashboard_client,
):
    client, Session, registry = dashboard_client
    await client.post(
        "/dashboard/test/items-new",
        data={"kind": "feature", "title": "Was a test", "applies_to": "main"},
    )
    async with Session() as session:
        repo = ItemRepo(session)
        item = await repo.get_by_local_id("test", "FEAT-0001")
        item.custom_fields_json = '{"result": "Failed", "estimate": 3}'
        await session.commit()
    html = (await client.get("/dashboard/test/items/FEAT-0001")).text
    assert "Estimate" in html
    assert "Failed" not in html and "Result" not in html


async def test_cards_do_not_show_the_long_text_fields(dashboard_client):
    client, *_ = dashboard_client
    await _create_test_item(client)
    html = (await client.get("/dashboard/test/list")).text
    assert "TEST-0001" in html
    assert "Open</strong>" not in html and "Then log in" not in html
    assert "Result: Not tested" in html  # a short field still shows
