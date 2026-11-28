"""Endpoints of the update feature (FEAT-0014).

They live under ``/dashboard`` on purpose: the middleware lets only an **admin** credential (the
dashboard session or an admin token) into that path, while the ``/api`` paths also admit the
``read`` and ``agent`` scopes. Looking for a release, downloading one and (later) installing it
are administrator actions, and each one only happens when it is asked for.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse

from issuedeck.features.dashboard.github_jobs import Job, JobBusy, JobStore
from issuedeck.features.updates.staging import StageError

router = APIRouter(prefix="/dashboard/updates", tags=["updates"])

ACTOR = "dashboard"
_STATUS = {
    "busy": 409, "not_installed": 409, "not_staged": 409, "active_sessions": 409,
    "no_python": 409,
}


def _service(request: Request):
    return request.app.state.update_service


def _jobs(request: Request) -> JobStore:
    store = getattr(request.app.state, "update_jobs", None)
    if store is None:
        store = request.app.state.update_jobs = JobStore()
    return store


def _payload(request: Request) -> dict:
    service = _service(request)
    return {"state": service.state(), "banner": service.banner()}


def _error(kind: str, message: str, status: int) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": kind, "message": message, "details": {}}}, status_code=status,
    )


def _job_view(job: Job) -> dict[str, Any]:
    steps = [{"step": name, "params": params} for name, params in job.steps]
    return {
        "id": job.id, "state": job.state, "elapsed": round(job.elapsed, 1),
        "last": steps[-1] if steps else None, "steps": steps[-20:],
        "result": job.result, "error": job.error,
    }


@router.get("/state")
async def get_state(request: Request) -> JSONResponse:
    """The last result of the release check; asks GitHub for nothing."""
    return JSONResponse(_payload(request))


@router.post("/check")
async def check_now(request: Request) -> JSONResponse:
    """Ask GitHub for the latest release now (read only). A failure is part of the answer, not
    an error status: the state carries it."""
    await _service(request).check_now()
    return JSONResponse(_payload(request))


@router.get("/stage")
async def get_stage(request: Request) -> JSONResponse:
    """The result of the last download: running, ready (verified) or failed."""
    return JSONResponse({"stage": _service(request).stage_state()})


@router.post("/stage")
async def start_stage(request: Request, version: str = Form("")) -> JSONResponse:
    """Download and verify the installer of ``version`` in the background (the old version
    keeps running and nothing is installed). Answers at once with the job to follow."""
    service = _service(request)
    try:
        service._stageable(version)
    except StageError as exc:
        return _error(exc.kind, exc.message, _STATUS.get(exc.kind, 422))

    async def work(job: Job) -> dict[str, Any]:
        try:
            staged = await service.stage(version, progress=job.step, actor=ACTOR)
        except StageError as exc:
            return {"ok": False, "kind": exc.kind, "message": exc.message,
                    "attempts": exc.attempts}
        return {"ok": True, "version": staged.version, "sha256": staged.sha256,
                "size": staged.size, "attempts": staged.attempts}

    try:
        job = _jobs(request).start("stage", "update", work)
    except JobBusy:
        return _error("busy", "a download is already running", 409)
    return JSONResponse({"job": job.id}, status_code=202)


@router.get("/preflight")
async def get_preflight(request: Request) -> JSONResponse:
    """What the administrator should know before installing: active agent work sessions."""
    return JSONResponse(await _service(request).preflight())


@router.post("/apply")
async def apply_update(
    request: Request, version: str = Form(""), acknowledge: str = Form(""),
) -> JSONResponse:
    """Install the verified, staged update. Answers at once (202): the installation runs in a
    separate process that stops this server, installs and starts the new version. The browser
    then waits for ``/readyz`` and reads ``/dashboard/updates/status``."""
    service = _service(request)
    try:
        status = await service.apply(
            version, acknowledge=acknowledge in ("1", "true", "on"), actor=ACTOR,
        )
    except StageError as exc:
        body: dict[str, Any] = {"error": {"code": exc.kind, "message": exc.message, "details": {}}}
        if exc.kind == "active_sessions":
            body["error"]["details"] = await service.preflight()
        return JSONResponse(body, status_code=_STATUS.get(exc.kind, 422))
    return JSONResponse({"status": status}, status_code=202)


@router.get("/status")
async def get_status(request: Request) -> JSONResponse:
    """The state of the update that was started (also readable after the restart)."""
    return JSONResponse({"status": _service(request).status()})


@router.post("/status/seen")
async def status_seen(request: Request) -> JSONResponse:
    """The administrator has seen the outcome: the notice is not shown again."""
    _service(request).mark_seen()
    return JSONResponse({"ok": True})


@router.get("/stage/{job_id}")
async def get_stage_job(request: Request, job_id: str) -> JSONResponse:
    job = _jobs(request).get(job_id)
    if job is None:
        return _error("not_found", "no such download", 404)
    return JSONResponse(_job_view(job))
