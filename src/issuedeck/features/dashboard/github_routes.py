"""Dashboard page for exporting projects to GitHub and importing them back (FEA-0008).

Export: pick a project, check what would change, export. Import: load the projects found in
the repository, pick one, check the content with the FEA-0007 preview (nothing is written),
then apply. The settings (repository, branch, folder, token variable) are on the Settings page;
the token itself is read from the environment variable and never shown.

The page does not reload. Its script (``github.js``) starts every action as a background job
(``X-Requested-With: github-job``), shows the steps while the job runs, and puts the finished
result into the page. Without JavaScript the forms are ordinary posts and the same work runs
inside the request.
"""

from __future__ import annotations

import asyncio
import os
import re
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse

from issuedeck.core.config import ConfigRegistry
from issuedeck.core.errors import GitHubConfigError, IssueDeckError
from issuedeck.features.dashboard.github_jobs import Job, JobBusy, JobStore
from issuedeck.features.dashboard.helpers import get_jinja_env, render
from issuedeck.features.dashboard.i18n import language_from_request, make_translator
from issuedeck.features.dashboard.routes import _ctx
from issuedeck.features.dashboard.snapshot_routes import (
    UPLOAD_DIR_NAME,
    _checked,
    _forget_old_uploads,
    _form,
    _page,
    _target_key,
)
from issuedeck.features.export.snapshot_import import import_snapshot
from issuedeck.features.github_sync.export_check import ExportCheckCache, local_fingerprint
from issuedeck.features.github_sync.remote_cache import RemoteListCache
from issuedeck.features.github_sync.service import (
    ExportReport,
    GitHubSettings,
    RemoteProject,
    export_project,
    fetch_snapshot,
    list_projects,
)

router = APIRouter(prefix="/dashboard/github", tags=["dashboard"])

ACTOR = "dashboard"
JOB_HEADER = "x-requested-with"
JOB_HEADER_VALUE = "github-job"
CONFLICT_POLICIES = ("keep", "newer", "overwrite")
_TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")
_COMMIT_RE = re.compile(r"^[0-9a-f]{7,64}$")
Progress = Callable[..., None] | None


@dataclass
class _Env:
    """Everything a piece of work needs, captured when the request arrives, so that a job can
    keep running after the response has been sent."""

    registry: ConfigRegistry
    session_factory: Any
    runtime: Any
    settings: GitHubSettings
    transport: Any
    environ: Any
    upload_dir: Any
    t: Callable[..., str]
    cache: RemoteListCache
    refresh_minutes: int
    export_cache: ExportCheckCache
    documents_dir: Any
    images_dir: Any


def _env(request: Request) -> _Env:
    runtime = request.app.state.runtime_settings
    registry = request.app.state.registry
    return _Env(
        registry=registry,
        session_factory=request.app.state.session_factory,
        runtime=runtime,
        settings=GitHubSettings.from_group(runtime.settings()["github"]),
        transport=getattr(request.app.state, "github_transport", None),
        environ=getattr(request.app.state, "github_environ", None),
        upload_dir=registry.server.data_dir / UPLOAD_DIR_NAME,
        t=make_translator(language_from_request(request)),
        cache=_cache(request),
        refresh_minutes=int(runtime.settings()["github"].get("refresh_minutes", 60)),
        export_cache=_export_cache(request),
        documents_dir=getattr(request.app.state, "documents_dir", None),
        images_dir=getattr(request.app.state, "images_dir", None),
    )


def _cache(request: Request) -> RemoteListCache:
    """The project list of the repository (IS-0018); the application makes it at start."""
    cache = getattr(request.app.state, "github_remote_cache", None)
    if cache is None:
        cache = request.app.state.github_remote_cache = RemoteListCache()
    return cache


def _export_cache(request: Request) -> ExportCheckCache:
    """What an export would change (IS-0019); the application makes it at start."""
    cache = getattr(request.app.state, "github_export_check", None)
    if cache is None:
        cache = request.app.state.github_export_check = ExportCheckCache()
    return cache


def _wants_job(request: Request) -> bool:
    return request.headers.get(JOB_HEADER, "").lower() == JOB_HEADER_VALUE


def _jobs(request: Request) -> JobStore:
    store = getattr(request.app.state, "github_jobs", None)
    if store is None:
        store = request.app.state.github_jobs = JobStore()
    return store


def _token_present(settings: GitHubSettings, environ) -> bool:
    return bool((environ if environ is not None else os.environ).get(settings.token_env, ""))


# ---------------------------------------------------------------------------
# the work (the same for a job and for a plain post)
# ---------------------------------------------------------------------------

async def _export_work(env: _Env, project: str, action: str, progress: Progress) -> ExportReport:
    if project not in {p.key for p in env.registry.all_projects()} or action not in (
        "preview", "export", "status",
    ):
        raise GitHubConfigError(env.t("github.error.options"))
    if action in ("preview", "status"):
        # IS-0019: the check goes through the cache. "status" (the page, a changed selector)
        # costs one request when nothing changed; "preview" (Check again now) always builds.
        return await _check_export(env, project, force=action == "preview", progress=progress)
    session = env.session_factory()
    try:
        report = await export_project(
            session=session, registry=env.registry, project_key=project,
            settings=env.settings, environ=env.environ, transport=env.transport,
            dry_run=action != "export", runtime=env.runtime, actor=ACTOR, progress=progress,
        )
    finally:
        await session.close()
    if action == "export":
        env.cache.invalidate()  # the repository changed: read the project list again (IS-0018)
        # IS-0019: the stored check result is about the old repository; the next check (the loop
        # within 30 seconds, or the next time the page is opened) compares again
        env.export_cache.invalidate(project)
    return report


async def _check_export(
    env: _Env, project: str, *, force: bool, progress: Progress = None,
) -> ExportReport:
    env.export_cache.mark_viewed(project)
    entry = await env.export_cache.check(
        env.settings, project, session_factory=env.session_factory, registry=env.registry,
        documents_dir=env.documents_dir, images_dir=env.images_dir, environ=env.environ,
        transport=env.transport, force=force, progress=progress,
    )
    return entry.report


async def _export_check_in_background(env: _Env, project: str, *, force: bool = False) -> None:
    """Look again without making anybody wait; a failure is remembered by the cache."""
    try:
        await _check_export(env, project, force=force)
    except Exception:  # noqa: BLE001 - remembered by the cache and shown on the page
        pass


async def _fingerprint(env: _Env, project: str) -> str:
    async with env.session_factory() as session:
        return await local_fingerprint(
            session, env.registry, project,
            documents_dir=env.documents_dir, images_dir=env.images_dir,
        )


def _export_meta(
    env: _Env, project: str, report: ExportReport | None = None, *, stale: bool = False,
) -> dict[str, Any] | None:
    """What the page says about the stored result of the export check; nothing for the result
    of a real export (it is not a check)."""
    if report is not None and report.commit_sha:
        return None
    entry = env.export_cache.get(env.settings, project)
    if entry is None:
        return None
    error, error_at = env.export_cache.error_for(env.settings, project)
    return {
        "built": _stamp(entry.built_at), "checked": _stamp(entry.checked_at),
        "error": error, "error_at": _stamp(error_at), "stale": stale,
        "refresh_minutes": env.refresh_minutes,
    }


async def _list_work(env: _Env, revision: str, progress: Progress) -> list[RemoteProject]:
    if not revision.strip():
        # The branch itself: read it again now and keep the result for the page (IS-0018).
        entry = await env.cache.refresh(
            env.settings, environ=env.environ, transport=env.transport, force=True,
            progress=progress,
        )
        return entry.projects
    return await list_projects(
        env.settings, revision=revision or None, environ=env.environ,
        transport=env.transport, progress=progress,
    )


def _list_meta(env: _Env, revision: str) -> dict[str, Any] | None:
    """What the page says about the age of the list (only for the branch, not another revision)."""
    if revision.strip():
        return None
    entry = env.cache.get(env.settings)
    if entry is None:
        return None
    return {
        "updated": _stamp(entry.fetched_at), "checked": _stamp(entry.checked_at),
        "error": env.cache.error, "error_at": _stamp(env.cache.error_at),
        "refresh_minutes": env.refresh_minutes,
    }


def _stamp(moment) -> str:
    return moment.strftime("%Y-%m-%d %H:%M UTC") if moment is not None else ""


async def _check_in_background(env: _Env) -> None:
    """A page was opened and the list is old: look at the repository, the page does not wait."""
    try:
        await env.cache.refresh(env.settings, environ=env.environ, transport=env.transport)
    except Exception:  # noqa: BLE001 - remembered by the cache and shown on the page
        pass


async def _preview_work(
    env: _Env, source: str, revision: str, mode: str, new_key: str, target: str,
    conflict: str, progress: Progress,
) -> dict[str, Any]:
    if not _checked(mode, conflict) or not source.strip():
        raise GitHubConfigError(env.t("github.error.options"))
    env.upload_dir.mkdir(parents=True, exist_ok=True)
    _forget_old_uploads(env.upload_dir)
    token = secrets.token_hex(16)
    stored = env.upload_dir / f"{token}.zip"
    session = env.session_factory()
    try:
        commit = await fetch_snapshot(
            env.settings, source.strip(), stored, revision=revision.strip() or None,
            environ=env.environ, transport=env.transport, progress=progress,
        )
        if progress:
            progress("checking")
        report = await import_snapshot(
            session=session, registry=env.registry, bundle_path=stored, mode=mode,
            project_key=_target_key(mode, new_key, target), conflict=conflict, apply=False,
        )
    except BaseException:
        stored.unlink(missing_ok=True)
        raise
    finally:
        await session.close()
    return {
        "report": report, "token": token, "commit": commit,
        "form": _form(mode, new_key, target, conflict),
        "source": source.strip(), "revision": revision.strip(),
    }


async def _apply_work(
    env: _Env, token: str, source: str, revision: str, commit: str, mode: str,
    new_key: str, target: str, conflict: str, progress: Progress,
):
    stored = env.upload_dir / f"{token}.zip"
    if (
        not _TOKEN_RE.fullmatch(token) or not stored.exists() or not _checked(mode, conflict)
        or (commit and not _COMMIT_RE.fullmatch(commit))
    ):
        raise GitHubConfigError(env.t("snapshot.error.expired"))
    session = env.session_factory()
    try:
        if progress:
            progress("importing")
        report = await import_snapshot(
            session=session, registry=env.registry, bundle_path=stored, mode=mode,
            project_key=_target_key(mode, new_key, target), conflict=conflict, apply=True,
        )
    finally:
        await session.close()
        stored.unlink(missing_ok=True)
    env.runtime.record("github.import", ACTOR, {
        "project": report.project_key, "source_project": source,
        "repository": env.settings.repository, "branch": env.settings.branch,
        "revision": revision or env.settings.branch, "commit": commit, "mode": mode,
        "conflict": conflict, "items_created": report.items_created,
        "items_updated": report.items_updated,
    })
    return report


# ---------------------------------------------------------------------------
# the page
# ---------------------------------------------------------------------------

def _page_context(request: Request, env: _Env, **extra):
    return render(
        "pages/github.html", request,
        status_code=extra.pop("status_code", 200),
        **_ctx(request),
        active_page="github",
        gh=env.settings,
        token_present=_token_present(env.settings, env.environ),
        targets=[(p.key, p.name) for p in env.registry.all_projects()],
        conflict_policies=CONFLICT_POLICIES,
        selected=extra.pop("selected", ""),
        error=extra.pop("error", None),
        export_report=extra.pop("export_report", None),
        export_meta=extra.pop("export_meta", None),
        export_autostart=extra.pop("export_autostart", False),
        remote=extra.pop("remote", None),
        revision=extra.pop("revision", ""),
        **extra,
    )


@router.get("")
async def github_page(
    request: Request, project: str = "", load: str = "", revision: str = "",
):
    env = _env(request)
    remote: list[RemoteProject] | None = None
    error = None
    status = 200
    autostart = False
    if load:
        try:
            remote = await _list_work(env, revision, None)
        except IssueDeckError as exc:
            error, status = exc.message, exc.http_status
    elif not revision.strip():
        # IS-0018: the list is already there; no button has to be pressed.
        entry = env.cache.get(env.settings)
        if entry is not None:
            remote = entry.projects
            if env.refresh_minutes and env.cache.should_check_on_open(env.settings):
                _remember(request, asyncio.create_task(_check_in_background(env)))
        else:
            autostart = _token_present(env.settings, env.environ)
    known = {p.key for p in env.registry.all_projects()}
    selected = project if project in known else ""
    export_report = export_meta = None
    export_autostart = False
    if known and _token_present(env.settings, env.environ):
        # IS-0019: what an export would change is already there; no button has to be pressed.
        selected = selected or env.registry.all_projects()[0].key
        env.export_cache.mark_viewed(selected)
        entry = env.export_cache.get(env.settings, selected)
        if entry is None:
            export_autostart = True
        else:
            export_report = entry.report
            fingerprint = await _fingerprint(env, selected)
            stale = fingerprint != entry.local_fp
            if env.refresh_minutes and env.export_cache.should_check_on_open(
                env.settings, selected, fingerprint,
            ):
                _remember(request, asyncio.create_task(
                    _export_check_in_background(env, selected),
                ))
            export_meta = _export_meta(env, selected, stale=stale)
    return _page_context(
        request, env, selected=selected,
        remote=remote, revision=revision, error=error, status_code=status,
        remote_meta=_list_meta(env, revision), autostart=autostart,
        export_report=export_report, export_meta=export_meta, export_autostart=export_autostart,
    )


def _remember(request: Request, task: asyncio.Task) -> None:
    """Keep a reference to a background task until it is done (the loop holds only a weak one)."""
    tasks = getattr(request.app.state, "github_background_tasks", None)
    if tasks is None:
        tasks = request.app.state.github_background_tasks = set()
    tasks.add(task)
    task.add_done_callback(tasks.discard)


# ---------------------------------------------------------------------------
# jobs
# ---------------------------------------------------------------------------

def _start(
    request: Request, env: _Env, kind: str, key: str,
    work: Callable[[Job], Awaitable[Any]],
) -> JSONResponse:
    try:
        job = _jobs(request).start(kind, key, work)
    except JobBusy:
        return JSONResponse(
            {"error": env.t("github.error.busy")}, status_code=409,
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse({"job": job.id}, status_code=202, headers={"Cache-Control": "no-store"})


def _fragment(request: Request, env: _Env, job: Job) -> str:
    """The HTML that replaces a result area when a job is done."""
    ctx = {**_ctx(request), "request": request}
    templates = get_jinja_env()
    if job.kind == "export":
        return templates.get_template("components/github_export_result.html").render(
            **ctx, export_report=job.result,
            export_meta=_export_meta(env, job.key, job.result),
        )
    if job.kind == "list":
        return templates.get_template("components/github_remote.html").render(
            **ctx, remote=job.result["remote"], revision=job.result["revision"],
            remote_meta=_list_meta(env, job.result["revision"]),
            targets=[(p.key, p.name) for p in env.registry.all_projects()],
            conflict_policies=CONFLICT_POLICIES,
        )
    common = {"live_actions": True, "cancel_url": "/dashboard/github"}
    if job.kind == "import_preview":
        result = job.result
        return templates.get_template("components/snapshot_report.html").render(
            **ctx, **common, report=result["report"], applied=False, token=result["token"],
            form=result["form"], apply_action="/dashboard/github/import/apply",
            extra_fields={"source": result["source"], "revision": result["revision"],
                          "commit": result["commit"]},
        )
    return templates.get_template("components/snapshot_report.html").render(
        **ctx, **common, report=job.result, applied=True, form=_form(),
    )


@router.get("/jobs/{job_id}")
async def github_job(request: Request, job_id: str):
    env = _env(request)
    job = _jobs(request).get(job_id)
    if job is None:
        return JSONResponse(
            {"state": "unknown", "error": env.t("github.error.job_unknown")},
            status_code=404, headers={"Cache-Control": "no-store"},
        )
    payload: dict[str, Any] = {
        "state": job.state,
        "elapsed": round(job.elapsed, 1),
        "steps": [env.t(f"github.step.{step}", **params) for step, params in job.steps],
    }
    if job.state == "done":
        payload["html"] = _fragment(request, env, job)
    elif job.state == "error":
        payload["error"], payload["status"] = job.error, job.status
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------------------
# export
# ---------------------------------------------------------------------------

@router.post("/export")
async def github_export(
    request: Request, project: str = Form(""), action: str = Form("preview"),
):
    env = _env(request)
    if _wants_job(request):
        async def work(job: Job):
            return await _export_work(env, project, action, job.step)
        return _start(request, env, "export", project, work)
    try:
        report = await _export_work(env, project, action, None)
    except IssueDeckError as exc:
        return _page_context(
            request, env, selected=project, error=exc.message, status_code=exc.http_status,
        )
    return _page_context(request, env, selected=project, export_report=report)


# ---------------------------------------------------------------------------
# listing the repository
# ---------------------------------------------------------------------------

@router.post("/list")
async def github_list(request: Request, revision: str = Form("")):
    env = _env(request)
    if not _wants_job(request):
        try:
            remote = await _list_work(env, revision, None)
        except IssueDeckError as exc:
            return _page_context(request, env, error=exc.message, status_code=exc.http_status)
        return _page_context(request, env, remote=remote, revision=revision)

    async def work(job: Job):
        return {"remote": await _list_work(env, revision, job.step), "revision": revision}
    return _start(request, env, "list", "", work)


# ---------------------------------------------------------------------------
# import
# ---------------------------------------------------------------------------

@router.post("/import/preview")
async def github_import_preview(
    request: Request,
    source: str = Form(""),
    revision: str = Form(""),
    mode: str = Form("create"),
    new_key: str = Form(""),
    target: str = Form(""),
    conflict: str = Form("newer"),
):
    env = _env(request)
    if _wants_job(request):
        async def work(job: Job):
            return await _preview_work(
                env, source, revision, mode, new_key, target, conflict, job.step,
            )
        return _start(request, env, "import_preview", source.strip(), work)
    form = _form(mode, new_key, target, conflict)
    try:
        result = await _preview_work(env, source, revision, mode, new_key, target, conflict, None)
    except IssueDeckError as exc:
        return _page(request, status_code=exc.http_status, form=form, error=exc.message,
                     cancel_url="/dashboard/github")
    return _page(
        request, form=form, report=result["report"], token=result["token"],
        cancel_url="/dashboard/github", apply_action="/dashboard/github/import/apply",
        extra_fields={"source": result["source"], "revision": result["revision"],
                      "commit": result["commit"]},
    )


@router.post("/import/apply")
async def github_import_apply(
    request: Request,
    token: str = Form(...),
    source: str = Form(""),
    revision: str = Form(""),
    commit: str = Form(""),
    mode: str = Form("create"),
    new_key: str = Form(""),
    target: str = Form(""),
    conflict: str = Form("newer"),
):
    env = _env(request)
    if _wants_job(request):
        async def work(job: Job):
            return await _apply_work(
                env, token, source, revision, commit, mode, new_key, target, conflict, job.step,
            )
        return _start(request, env, "import_apply", token, work)
    form = _form(mode, new_key, target, conflict)
    try:
        report = await _apply_work(
            env, token, source, revision, commit, mode, new_key, target, conflict, None,
        )
    except IssueDeckError as exc:
        return _page(request, status_code=exc.http_status, form=form, error=exc.message,
                     cancel_url="/dashboard/github")
    return _page(request, form=_form(), report=report, applied=True,
                 cancel_url="/dashboard/github")
