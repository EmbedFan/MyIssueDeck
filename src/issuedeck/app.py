"""FastAPI application assembly."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from issuedeck import __version__
from issuedeck.core.auth import BearerTokenCredential, BearerTokenMiddleware
from issuedeck.core.config import (
    ConfigRegistry,
    load_project_config,
    load_server_config,
)
from issuedeck.core.db import make_engine, make_session_factory
from issuedeck.core.errors import ConfigError, install_error_handlers
from issuedeck.core.events import get_bus
from issuedeck.core.live_watch import ChangeWatcher
from issuedeck.core.logging import configure_logging
from issuedeck.core.runtime_settings import RuntimeSettings
from issuedeck.core.webhooks import WebhookDispatcher
from issuedeck.features.dashboard.document_routes import router as dashboard_documents_router
from issuedeck.features.dashboard.github_routes import router as github_router
from issuedeck.features.dashboard.help_routes import router as help_router
from issuedeck.features.dashboard.image_routes import router as dashboard_images_router
from issuedeck.features.dashboard.live_routes import router as live_router
from issuedeck.features.dashboard.routes import router as dashboard_router
from issuedeck.features.dashboard.settings_routes import (
    apply_tracking_defaults,
)
from issuedeck.features.dashboard.settings_routes import router as settings_router
from issuedeck.features.dashboard.snapshot_routes import router as snapshot_router
from issuedeck.features.documents.routes import item_router as item_documents_router
from issuedeck.features.documents.routes import router as documents_router
from issuedeck.features.github_sync.export_check import ExportCheckCache, export_check_config
from issuedeck.features.github_sync.remote_cache import RemoteListCache, remote_list_config
from issuedeck.features.images.routes import item_router as item_images_router
from issuedeck.features.images.routes import router as images_router
from issuedeck.features.items.models import Item
from issuedeck.features.items.routes import router as items_router
from issuedeck.features.projects.routes import router as projects_router
from issuedeck.features.relationships.routes import router as relationships_router
from issuedeck.features.search.routes import router as search_router
from issuedeck.features.updates.routes import router as updates_router
from issuedeck.features.updates.service import UpdateService
from issuedeck.features.work_sessions.routes import router as work_sessions_router


def _build_registry(server_toml: Path) -> ConfigRegistry:
    server_cfg = load_server_config(server_toml)

    projects: dict = {}
    if server_cfg.projects_dir.exists():
        for toml_file in sorted(server_cfg.projects_dir.glob("*.toml")):
            pc = load_project_config(toml_file)
            if pc.key != toml_file.stem:
                raise ConfigError(
                    f"{toml_file}: key '{pc.key}' must equal filename stem "
                    f"'{toml_file.stem}'"
                )
            if pc.key in projects:
                raise ConfigError(f"duplicate project key '{pc.key}'")
            projects[pc.key] = pc

    return ConfigRegistry(server=server_cfg, projects=projects)


async def _validate_db_against_registry(
    session_factory, registry: ConfigRegistry,
) -> None:
    async with session_factory() as s:
        known = {p.key for p in registry.all_projects()}
        rows = (await s.execute(
            select(Item.project_key, Item.local_id, Item.kind, Item.status)
        )).all()
        orphans: list[str] = []
        for project_key, local_id, kind, status in rows:
            if project_key not in known:
                orphans.append(f"project '{project_key}' ({local_id})")
                continue
            pc = registry.project(project_key)
            if kind not in pc.kinds:
                orphans.append(f"kind '{kind}' in {project_key}/{local_id}")
            if status not in pc.statuses:
                orphans.append(f"status '{status}' in {project_key}/{local_id}")
        if orphans:
            lines = "\n  - ".join(orphans)
            raise ConfigError(
                "items table references values not declared in current config:\n"
                f"  - {lines}"
            )


def create_app(server_toml: Path | str) -> FastAPI:
    registry = _build_registry(Path(server_toml))
    server_cfg = registry.server

    configure_logging(server_cfg.log_level)

    server_cfg.data_dir.mkdir(parents=True, exist_ok=True)
    db_path = server_cfg.data_dir / "tracker.db"
    engine = make_engine(
        f"sqlite+aiosqlite:///{db_path}",
        busy_timeout_ms=server_cfg.sqlite.busy_timeout_ms,
    )
    session_factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await _validate_db_against_registry(session_factory, registry)
        # Live dashboard updates (FEA-0006): notice changes written by other processes.
        watcher = asyncio.create_task(ChangeWatcher(session_factory, get_bus()).run())
        # Looking for a newer release (FEAT-0014): only an installed copy asks GitHub, and it
        # never updates by itself.
        update_check = asyncio.create_task(app.state.update_service.run_periodic())
        # The project list of the GitHub repository is kept ready for the import page (IS-0018);
        # it only runs when the token variable is set, and it never writes project data.
        remote_list = asyncio.create_task(
            app.state.github_remote_cache.run_periodic(lambda: remote_list_config(app)),
        )
        # What an export would change, kept fresh for the projects somebody looks at (IS-0019);
        # it only runs a dry run, never an export.
        export_check = asyncio.create_task(
            app.state.github_export_check.run_periodic(lambda: export_check_config(app)),
        )
        yield
        watcher.cancel()
        update_check.cancel()
        remote_list.cancel()
        export_check.cancel()
        get_bus().close()  # end the open event streams so shutdown is not held up
        with suppress(asyncio.CancelledError):
            await watcher
        with suppress(asyncio.CancelledError):
            await update_check
        with suppress(asyncio.CancelledError):
            await remote_list
        with suppress(asyncio.CancelledError):
            await export_check
        await engine.dispose()

    app = FastAPI(title="IssueDeck", version=__version__, lifespan=lifespan)
    app.state.registry = registry
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.images_dir = server_cfg.data_dir / "images"
    app.state.documents_dir = server_cfg.data_dir / "documents"
    app.state.images_config = server_cfg.images
    app.state.webhook_dispatcher = WebhookDispatcher(
        server_cfg.webhooks,
        server_cfg.notifications,
        server_cfg.email_notifications,
    )

    runtime_settings = RuntimeSettings(server_cfg.data_dir)
    app.state.runtime_settings = runtime_settings
    app.state.github_remote_cache = RemoteListCache()
    app.state.github_export_check = ExportCheckCache()
    app.state.server_toml = Path(server_toml)
    app.state.update_service = UpdateService(
        data_dir=server_cfg.data_dir,
        install_dir=Path(server_toml).resolve().parent,
        runtime=runtime_settings,
        session_factory=session_factory,
    )

    def _auth_credentials() -> list[BearerTokenCredential]:
        # Read on every request so tokens changed on the settings page (config
        # tokens and runtime tokens) apply without a restart.
        config_tokens = [
            BearerTokenCredential(
                name=token.name,
                token=token.token.get_secret_value(),
                scopes=frozenset(token.normalized_scopes()),
            )
            for token in server_cfg.auth_tokens()
        ]
        return [*config_tokens, *runtime_settings.token_credentials()]
    apply_tracking_defaults(registry, runtime_settings.settings()["default_estimated_time"])

    install_error_handlers(app)
    app.add_middleware(
        BearerTokenMiddleware,
        tokens=[],
        token_provider=_auth_credentials,
        exempt_paths=(
            "/",
            "/healthz",
            "/readyz",
            "/favicon.ico",
            "/dashboard/login",
            "/dashboard/language",
            "/dashboard/static",
        ),
        dashboard_paths=("/dashboard",),
    )

    # Projects router first so GET /api/v1/projects matches projects, not items
    app.include_router(projects_router)
    app.include_router(items_router)
    app.include_router(work_sessions_router)
    app.include_router(relationships_router)
    app.include_router(search_router)
    app.include_router(images_router)
    app.include_router(item_images_router)
    app.include_router(documents_router)
    app.include_router(item_documents_router)
    # The settings router must come before the dashboard router: its fixed path
    # /dashboard/settings would otherwise match the project route /dashboard/{key}.
    app.include_router(settings_router)
    app.include_router(dashboard_images_router)
    app.include_router(dashboard_documents_router)
    app.include_router(snapshot_router)
    app.include_router(github_router)
    app.include_router(updates_router)
    app.include_router(help_router)
    app.include_router(live_router)
    app.include_router(dashboard_router)

    static_dir = Path(__file__).resolve().parent / "features" / "dashboard" / "static"
    app.mount(
        "/dashboard/static",
        StaticFiles(directory=str(static_dir)),
        name="dashboard-static",
    )

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        # browsers ask for this address by default, even when a page declares its icons
        return FileResponse(
            static_dir / "img" / "favicon.ico", media_type="image/x-icon",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/", include_in_schema=False)
    async def root():
        response = RedirectResponse(url="/dashboard/", status_code=303)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok", "version": __version__}

    @app.get("/readyz")
    async def readyz():
        return {
            "status": "ready",
            "version": __version__,
            "projects": len(registry.all_projects()),
        }

    return app
