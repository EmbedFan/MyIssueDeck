"""Shared fixture of the update tests: the real application with a scripted GitHub."""

import json
import sys
from pathlib import Path

import httpx
import pytest

from issuedeck import __version__
from issuedeck.app import create_app
from issuedeck.cli import _ensure_demo_config, _ensure_demo_project_config, _upgrade_database
from issuedeck.core.config import load_server_config
from issuedeck.features.updates.service import UpdateService

from .fake_releases import FakeReleases, release_payload

NEWER = "99.0.0"


async def _nosleep(seconds):
    return None


@pytest.fixture
async def shell(tmp_path):
    config = tmp_path / "server.toml"
    _ensure_demo_config(config)
    with config.open("a", encoding="utf-8") as out:
        out.write('\n[[tokens]]\nname = "reader"\ntoken = "read-secret"\nscopes = ["read"]\n'
                  '\n[[tokens]]\nname = "agent"\ntoken = "agent-secret"\nscopes = ["agent"]\n')
    server = load_server_config(config)
    _ensure_demo_project_config(server.projects_dir, "example")
    _upgrade_database(config)
    app = create_app(config)
    admin = server.api_token.get_secret_value()

    def install(*, installed=True, payload=None, scripted=None):
        """Replace the update service: installed copy or not, with a scripted GitHub."""
        fake = scripted or FakeReleases(payload or release_payload(NEWER))
        folder = tmp_path / "install"
        folder.mkdir(exist_ok=True)
        info = folder / "install.json"
        info.unlink(missing_ok=True)
        if installed:
            info.write_text(json.dumps(
                {"product": "myissuedeck", "version": __version__, "port": 8765}), encoding="utf-8")
        app.state.update_service = UpdateService(
            data_dir=server.data_dir, install_dir=folder, runtime=app.state.runtime_settings,
            transport=fake.transport, sleep=_nosleep,
            session_factory=app.state.session_factory,
            # nothing is really started: the command is recorded (see ``launched``)
            launcher=lambda command, cwd: launched.append((command, cwd)),
            python_finder=lambda install_dir: Path(sys.executable),
        )
        return fake

    launched: list = []

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            yield {"client": client, "app": app, "admin": admin, "install": install,
                   "launched": launched, "server": server, "folder": tmp_path / "install"}
