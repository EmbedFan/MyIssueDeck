"""FEAT-0016: the document editor (create and edit, toolbar, background save, entry points)."""

import re

import httpx
import pytest

from issuedeck.app import create_app
from issuedeck.cli import _ensure_demo_config, _ensure_demo_project_config, _upgrade_database
from issuedeck.core.config import load_server_config
from issuedeck.features.dashboard.i18n import _MESSAGES

API = "/api/v1/projects/example"
DASH = "/dashboard/example"
DOCS = f"{DASH}/documents"
FETCH = {"X-Requested-With": "fetch", "Accept": "application/json"}


@pytest.fixture
async def world(tmp_path):
    config = tmp_path / "server.toml"
    _ensure_demo_config(config)
    server = load_server_config(config)
    _ensure_demo_project_config(server.projects_dir, "example")
    _upgrade_database(config)
    app = create_app(config)
    token = server.api_token.get_secret_value()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as dash, \
                httpx.AsyncClient(transport=transport, base_url="http://t",
                                  headers={"Authorization": f"Bearer {token}"}) as api:
            await dash.post("/dashboard/login", data={"token": token})
            yield api, dash


async def _item(api, title="An item"):
    r = await api.post(f"{API}/items", json={"kind": "feature", "title": title})
    assert r.status_code == 201, r.text
    return r.json()["local_id"]


def _new(**fields):
    return {"name": "plan.md", "body": "# Plan\n", "title": "", "kind": "other",
            "priority": "", **fields}


# ---- the editor page in creation mode ----

async def test_the_new_page_is_an_editor_with_a_toolbar_and_a_name_field(world):
    _api, dash = world

    page = await dash.get(f"{DOCS}/new")

    assert page.status_code == 200
    assert 'name="name"' in page.text and "data-editor-toolbar" in page.text
    for tool in ("bold", "italic", "strike", "code", "bullet", "number", "quote", "codeblock",
                 "link", "rule", "undo", "redo", "style"):
        assert f'data-tool="{tool}"' in page.text
    assert 'name="item"' not in page.text
    assert "/dashboard/static/js/doc_editor.js" in page.text


async def test_ctrl_s_and_cmd_s_are_handled_in_creation_and_edit_mode(world):
    api, dash = world
    await api.post(f"{API}/documents", json={"name": "a.md", "body": "x"})

    for url in (f"{DOCS}/new", f"{DOCS}/DOC-0001/edit"):
        text = (await dash.get(url)).text
        assert '@keydown.ctrl.s.window.prevent="save()"' in text
        assert '@keydown.meta.s.window.prevent="save()"' in text


async def test_the_new_page_with_an_item_carries_it_and_an_unknown_item_is_refused(world):
    api, dash = world
    local_id = await _item(api)

    page = await dash.get(f"{DOCS}/new", params={"item": local_id})
    unknown = await dash.get(f"{DOCS}/new", params={"item": "FEAT-9999"})

    assert f'name="item" value="{local_id}"' in page.text
    assert unknown.status_code == 404


async def test_new_is_not_read_as_a_document_id(world):
    _api, dash = world

    page = await dash.get(f"{DOCS}/new")

    assert page.status_code == 200 and 'data-document-error>' not in page.text


# ---- creating ----

async def test_creating_without_the_fetch_header_redirects_to_the_editor(world):
    api, dash = world

    r = await dash.post(f"{DOCS}/new", data=_new(title="T", kind="guide", priority="7"),
                        follow_redirects=False)

    assert r.status_code == 303 and r.headers["location"] == f"{DOCS}/DOC-0001/edit"
    doc = (await api.get(f"{API}/documents/DOC-0001")).json()
    assert (doc["name"], doc["title"], doc["kind"], doc["priority"]) == ("plan.md", "T", "guide", 7)
    assert doc["body"] == "# Plan\n"


async def test_creating_in_the_background_answers_json_and_links_nothing(world):
    api, dash = world
    local_id = await _item(api)

    r = await dash.post(f"{DOCS}/new", data=_new(), headers=FETCH)

    out = r.json()
    assert r.status_code == 200 and out["ok"] and out["id"] == "DOC-0001"
    assert out["revision"] == 1 and out["linked_to"] is None
    linked = (await api.get(f"{API}/items/{local_id}/documents")).json()
    assert linked["items"] == []


async def test_creating_from_an_item_links_the_document_to_it(world):
    api, dash = world
    local_id = await _item(api)

    r = await dash.post(f"{DOCS}/new", data=_new(item=local_id), headers=FETCH)

    assert r.json()["linked_to"] == local_id and r.json()["link_error"] is None
    page = await dash.get(f"{DASH}/items/{local_id}")
    assert 'data-linked-document="DOC-0001"' in page.text


async def test_creating_for_an_unknown_item_stores_nothing(world):
    api, dash = world

    r = await dash.post(f"{DOCS}/new", data=_new(item="FEAT-9999"), headers=FETCH)

    assert r.status_code == 404 and r.json()["ok"] is False
    assert (await api.get(f"{API}/documents")).json()["items"] == []


async def test_a_used_name_is_refused_and_never_replaced(world):
    api, dash = world
    await api.post(f"{API}/documents", json={"name": "plan.md", "body": "old"})

    r = await dash.post(f"{DOCS}/new", data=_new(body="new"), headers=FETCH)

    assert r.status_code == 409 and r.json()["error"]["code"] == "document_exists"
    assert (await api.get(f"{API}/documents/DOC-0001")).json()["body"] == "old"


async def test_an_empty_name_and_a_bad_priority_are_refused_and_the_page_keeps_the_text(world):
    api, dash = world

    empty = await dash.post(f"{DOCS}/new", data=_new(name="  "), headers=FETCH)
    bad = await dash.post(f"{DOCS}/new", data=_new(priority="abc", body="my text"))

    assert empty.status_code == 422
    assert bad.status_code == 422 and "my text" in bad.text and 'value="plan.md"' in bad.text
    assert (await api.get(f"{API}/documents")).json()["items"] == []


# ---- saving an existing document in the background ----

async def _edit_form(**changes):
    return {"body": "x", "revision": "1", "title": "", "kind": "other", "priority": "100",
            "shown_priority": "100", **changes}


async def test_a_background_save_answers_the_new_revision(world):
    api, dash = world
    await api.post(f"{API}/documents", json={"name": "a.md", "body": "one"})

    r = await dash.post(f"{DOCS}/DOC-0001/edit", data=await _edit_form(body="two"),
                        headers=FETCH)

    assert r.status_code == 200 and r.json()["ok"] and r.json()["revision"] == 2
    # the next save, with the revision it was given, goes through
    again = await dash.post(f"{DOCS}/DOC-0001/edit",
                            data=await _edit_form(body="three", revision="2"), headers=FETCH)
    assert again.status_code == 200 and again.json()["revision"] == 3


async def test_a_save_after_an_ai_change_gets_409_json_and_overwrites_nothing(world):
    api, dash = world
    await api.post(f"{API}/documents", json={"name": "a.md", "body": "one"})
    # the AI (MCP, same API) refines the text while the editor is open
    changed = await api.put(f"{API}/documents/DOC-0001",
                            json={"body": "refined by the AI", "revision": 1})
    assert changed.status_code == 200, changed.text

    r = await dash.post(f"{DOCS}/DOC-0001/edit", data=await _edit_form(body="mine"),
                        headers=FETCH)

    out = r.json()
    assert r.status_code == 409 and out["conflict"] is True and out["revision"] == 2
    assert out["body"] == "refined by the AI"
    assert (await api.get(f"{API}/documents/DOC-0001")).json()["body"] == "refined by the AI"


async def test_a_bad_priority_in_a_background_save_is_422_json(world):
    api, dash = world
    await api.post(f"{API}/documents", json={"name": "a.md", "body": "one"})

    r = await dash.post(f"{DOCS}/DOC-0001/edit", data=await _edit_form(priority="x1"),
                        headers=FETCH)

    assert r.status_code == 422 and r.json()["ok"] is False


async def test_the_plain_save_still_redirects(world):
    api, dash = world
    await api.post(f"{API}/documents", json={"name": "a.md", "body": "one"})

    r = await dash.post(f"{DOCS}/DOC-0001/edit", data=await _edit_form(), follow_redirects=False)

    assert r.status_code == 303 and r.headers["location"] == f"{DOCS}/DOC-0001"


# ---- entry points: all open in a new window ----

def _tag(html, marker):
    return re.search(r"<a [^>]*" + re.escape(marker) + r"[^>]*>", html, re.S).group(0)


async def test_the_entry_points_open_the_editor_in_a_new_window(world):
    api, dash = world
    local_id = await _item(api)
    await api.post(f"{API}/documents", json={"name": "a.md", "body": "x"})
    await dash.post(f"{DASH}/items/{local_id}/documents", data={"document_id": "DOC-0001"})

    documents = (await dash.get(DOCS)).text
    view = (await dash.get(f"{DOCS}/DOC-0001")).text
    item = (await dash.get(f"{DASH}/items/{local_id}")).text

    for tag in (_tag(documents, "data-new-document"),
                re.search(r'<a href="[^"]*/DOC-0001/edit"[^>]*>', documents).group(0),
                re.search(r'<a href="[^"]*/DOC-0001/edit"[^>]*>', view).group(0),
                _tag(item, "data-new-item-document"), _tag(item, "data-edit-linked-document")):
        assert 'target="_blank"' in tag and 'rel="noopener"' in tag
    assert f"/documents/new?item={local_id}" in item


# ---- texts ----

def test_the_editor_texts_exist_in_english_and_hungarian():
    from issuedeck.features.dashboard.i18n_hu import MESSAGES_HU

    keys = [k for k in _MESSAGES["en"] if k.startswith("editor.")]
    keys += ["documents.new", "documents.conflict_reload", "documents.conflict_keep",
             "documents.link_failed", "documents.name_hint", "documents.will_link"]
    assert len(keys) > 20
    for key in keys:
        assert key in MESSAGES_HU


async def test_the_editor_markup_has_no_broken_attributes(world):
    """A text with a double quote inside a double-quoted attribute broke the first draft."""
    from html.parser import HTMLParser

    api, dash = world
    await api.post(f"{API}/documents", json={"name": "a.md", "body": 'say "hi" and \'ho\''})
    bad = []

    class Parser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            bad.extend(n for n, _ in attrs if not re.fullmatch(r"[\w:@.\-\[\]]+", n))

    for url in (f"{DOCS}/new", f"{DOCS}/DOC-0001/edit"):
        Parser().feed((await dash.get(url)).text)
    assert bad == []
