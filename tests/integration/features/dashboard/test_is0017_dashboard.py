"""IS-0017: the counts for the project-name tooltip, the version tooltip, F1 and the help text."""

import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from issuedeck.core.config import (
    BranchConfig,
    ConfigRegistry,
    KindConfig,
    ProjectConfig,
    ServerConfig,
    StatusConfig,
)
from issuedeck.core.errors import install_error_handlers
from issuedeck.features.dashboard import help_build
from issuedeck.features.dashboard.routes import _version_tip
from issuedeck.features.dashboard.routes import router as dashboard_router
from issuedeck.features.items.models import Base


@pytest.fixture
async def client_and_service():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    registry = ConfigRegistry(
        server=ServerConfig(api_token="t"),
        projects={"test": ProjectConfig(
            key="test", name="Test project",
            kinds={"feature": KindConfig(label="Feature", prefix="FEAT")},
            statuses={
                "proposed": StatusConfig(label="Proposed"),
                "in_progress": StatusConfig(label="In progress"),
                "done": StatusConfig(label="Done", terminal=True),
            },
            branches=[BranchConfig(key="main", label="Main")],
        )},
    )
    app = FastAPI()
    app.state.registry = registry
    app.state.session_factory = Session
    install_error_handlers(app)
    app.include_router(dashboard_router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        yield client, Session, registry
    await engine.dispose()


async def _make(client, title, status):
    response = await client.post(
        "/dashboard/test/items-new",
        data={"kind": "feature", "title": title, "applies_to": "main"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    if status != "proposed":
        local_id = response.headers["location"].rsplit("/", 1)[1]
        moved = await client.patch(
            f"/dashboard/test/items/{local_id}/status", json={"status": status},
        )
        assert moved.status_code == 200, moved.text


async def test_counts_endpoint_gives_all_items_and_the_items_in_progress(client_and_service):
    client, *_ = client_and_service
    empty = (await client.get("/dashboard/test/counts")).json()
    assert empty == {"total": 0, "working": 0}
    await _make(client, "a", "proposed")
    await _make(client, "b", "in_progress")
    await _make(client, "c", "in_progress")
    await _make(client, "d", "proposed")  # (done needs a ship record, so it is not used here)
    response = await client.get("/dashboard/test/counts")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"total": 4, "working": 2}


async def test_counts_endpoint_404_for_an_unknown_project(client_and_service):
    client, *_ = client_and_service
    assert (await client.get("/dashboard/nope/counts")).status_code >= 400


async def test_the_page_carries_the_tooltip_data_f1_and_the_help_link(client_and_service):
    client, *_ = client_and_service
    html = (await client.get("/dashboard/test")).text
    assert "data-project-tip" in html
    assert 'data-counts-url="/dashboard/test/counts"' in html
    assert 'data-tip-template="Test project: {total} items, {working} in progress"' in html
    assert re.search(
        r'data-app-version\s+title="Version [^"]+\. This copy is not an installed copy', html,
    )
    assert "data-help-link" in html
    assert "event.key === 'F1'" in html and "window.open(helpLink.href, 'issuedeck-help')" in html


class _Service:
    def __init__(self, installed, state):
        self._installed, self._state = installed, state

    def is_installed_copy(self):
        return self._installed

    def state(self):
        return self._state


class _Request:
    def __init__(self, service):
        self.app = type("A", (), {"state": type("S", (), {"update_service": service})()})()


def _t(key, **params):
    return key + "|" + ",".join(f"{k}={v}" for k, v in sorted(params.items()))


def test_version_tip_for_each_state_of_the_update_check():
    assert _version_tip(_Request(None), _t).startswith("tip.version_dev|")
    assert _version_tip(_Request(_Service(False, {})), _t).startswith("tip.version_dev|")
    never = _Service(True, {"checked_at": None})
    assert _version_tip(_Request(never), _t).startswith("tip.version_never|")
    ok = _Service(True, {"checked_at": "2026-11-29T08:15:00+00:00", "error": None, "newer": False})
    tip = _version_tip(_Request(ok), _t)
    assert tip.startswith("tip.version_ok|") and "when=2026-11-29 08:15" in tip
    newer = _Service(True, {"checked_at": "2026-11-29T08:15:00+00:00", "newer": True,
                            "latest": {"version": "0.16.0"}})
    tip = _version_tip(_Request(newer), _t)
    assert tip.startswith("tip.version_newer|") and "latest=0.16.0" in tip
    failed = _Service(True, {"checked_at": "2026-11-29T08:15:00+00:00", "error": {"message": "x"}})
    assert _version_tip(_Request(failed), _t).startswith("tip.version_error|")
    garbled = _Service(True, {"checked_at": "not a date", "newer": False})
    assert "when=not a date" in _version_tip(_Request(garbled), _t)


def test_the_help_describes_live_updates_updating_and_f1_in_every_language():
    for lang in ("en", "hu", "zh-CN"):
        source = help_build.source_path(lang).read_text(encoding="utf-8")
        anchors = help_build.anchors(source)
        assert "live-updates" in anchors and "updating" in anchors, lang
        live = source.split("{#live-updates}")[1].split("{#settings}")[0]
        for number in ("5", "300", "30", "3"):  # fallback range and defaults, highlight default
            assert number in live, (lang, number)
        updating = source.split("{#updating}")[1].split("{#shortcuts}")[0]
        for value in ("168", "24", "EmbedFan/MyIssueDeck", "SHA-256"):
            assert value in updating, (lang, value)
        assert "`F1`" in source.split("{#shortcuts}")[1].split("{#mcp}")[0], lang
        built = Path(help_build.html_path(lang)).read_text(encoding="utf-8")
        assert 'id="live-updates"' in built and 'id="updating"' in built, lang
