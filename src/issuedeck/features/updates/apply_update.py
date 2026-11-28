"""Runs the installer of a verified update (FEAT-0014, phase 3). Standard library only.

This file is copied to ``<install>/updates/apply_update.py`` and started by the running server
as a **detached process with the base interpreter** (never the ``.venv`` that is about to be
replaced). It must not import anything from ``issuedeck``: while it works, the server is
stopped, the environment is rebuilt and the package is replaced.

What it does, in this order, writing ``updates/status.json`` after every step:

1. check again that the downloaded ZIP still has the SHA-256 that was verified;
2. extract it to a new temporary folder (member names are checked);
3. run ``installer.py --target <install> --yes --silent --start`` (the installer stops the old
   server, backs up the data, builds the new environment beside the old one, migrates, starts
   the new server; on any failure it restores the old version and starts it again);
4. wait until the server answers on its port and decide: ``succeeded`` (the new version
   answers), ``rolled_back`` (the old version answers again) or ``failed`` (nothing answers).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

CHUNK = 1024 * 1024
MAX_UNPACKED = 1024 * 1024 * 1024  # 1 GB; the installer is about 140 MB unpacked
LOG_TAIL = 600
#: What a user may pass to the installer (proxy, TLS, pip and uv settings, the SQLAlchemy switches
#: needed where Windows application control blocks its native extension).
ENV_NAME = re.compile(
    r"^(PIP_[A-Z0-9_]{1,60}|UV_[A-Z0-9_]{1,60}|DISABLE_SQLALCHEMY_CEXT(_RUNTIME)?|"
    r"HTTPS?_PROXY|NO_PROXY|SSL_CERT_FILE|REQUESTS_CA_BUNDLE)$",
)
FINAL_STATES = ("succeeded", "rolled_back", "failed")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Status:
    """``updates/status.json``: written in one piece after every step."""

    def __init__(self, path: Path, **initial) -> None:
        self.path = path
        self.data = {"seen": False, **initial}

    def update(self, **changes) -> None:
        self.data.update(changes)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def finish(self, state: str, message: str, **extra) -> None:
        self.update(state=state, step="finished", message=message, finished_at=now(), **extra)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_extract(archive_path: Path, destination: Path) -> None:
    """Extract a ZIP into ``destination``; refuse names that would leave it."""
    root = destination.resolve()
    with zipfile.ZipFile(archive_path) as archive:
        total = sum(info.file_size for info in archive.infolist())
        if total > MAX_UNPACKED:
            raise ValueError("the installer is larger than allowed when unpacked")
        for info in archive.infolist():
            name = info.filename.replace("\\", "/")
            target = (destination / name).resolve()
            if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ".." in name.split("/"):
                raise ValueError(f"the installer has an unsafe path: {info.filename}")
            if root != target and root not in target.parents:
                raise ValueError(f"the installer has an unsafe path: {info.filename}")
        archive.extractall(destination)


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def wants_online(mode: str, install_info: dict, manifest: dict) -> bool:
    """``always``/``never`` as set; ``auto``: the installer bundle has libraries only for the
    Python versions of its manifest, so any other Python needs them downloaded."""
    if mode == "always":
        return True
    if mode == "never":
        return False
    tag = install_info.get("python_tag")
    tags = manifest.get("python_tags")
    return not (isinstance(tag, str) and isinstance(tags, list) and tag in tags)


def parse_env(lines: list[str]) -> dict[str, str]:
    """``NAME=value`` pairs for the installer; names outside the allowed list are refused."""
    result: dict[str, str] = {}
    for line in lines:
        name, sep, value = line.partition("=")
        name = name.strip()
        if not sep or not ENV_NAME.fullmatch(name) or any(ord(c) < 32 for c in line):
            raise ValueError(f"environment setting not allowed: {name or line!r}")
        result[name] = value.strip()
    return result


def probe_version(port: int) -> str | None:
    """The version the server on ``port`` reports at ``/readyz``, or ``None``."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/readyz", timeout=3) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError):
        return None
    version = data.get("version") if isinstance(data, dict) else None
    return version if isinstance(version, str) else None


def wait_for_version(
    port: int, wanted: str, timeout: float, *, poll: float = 2.0,
    sleep=time.sleep, clock=time.monotonic,
) -> str | None:
    """Poll until the server reports ``wanted``; at the deadline return what it reports *now*
    (another version, or ``None`` when nothing answers)."""
    deadline = clock() + timeout
    while True:
        current = probe_version(port)
        if current == wanted or clock() >= deadline:
            return current
        sleep(poll)


def newest_backup(install: Path, old_version: str, since: float) -> str:
    backups = install / "backups"
    found = [
        p for p in (backups.iterdir() if backups.is_dir() else [])
        if p.is_dir() and p.name.endswith(f"-{old_version}") and p.stat().st_mtime >= since - 5
    ]
    return max(found, key=lambda p: p.stat().st_mtime).name if found else ""


_STAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\s+")


def log_tail(path: Path) -> str:
    """The reason in a log: its last ``[error]`` line, else the last line that is not one of this
    helper's own ``---`` headers."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    lines = [_STAMP.sub("", ln.strip()) for ln in text.splitlines()
             if ln.strip() and not ln.startswith("---")]
    errors = [ln for ln in lines if ln.lower().startswith(("[error]", "failed", "error"))]
    chosen = errors[-1] if errors else (lines[-1] if lines else "")
    return re.sub(r"^\[error\]\s*", "", chosen, flags=re.I)[:LOG_TAIL]


def installer_reason(install: Path, since: float, fallback: Path) -> str:
    """Why the installer failed. With ``--silent`` it prints nothing; its reasons are in its own
    log (``logs/install-<time>.log``, the newest one written since ``since``), then in the output
    that this helper captured."""
    logs = install / "logs"
    recent = [p for p in (logs.glob("install-*.log") if logs.is_dir() else [])
              if p.stat().st_mtime >= since - 5]
    for path in sorted(recent, key=lambda p: p.stat().st_mtime, reverse=True):
        reason = log_tail(path)
        if reason:
            return reason
    return log_tail(fallback)


def run_installer(command: list[str], env: dict[str, str], cwd: Path, log: Path) -> int:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with log.open("ab") as out:
        out.write(f"\n--- {now()} {' '.join(command)}\n".encode())
        out.flush()
        result = subprocess.run(  # noqa: S603 - the command is built here from checked values
            command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
            stderr=subprocess.STDOUT, creationflags=flags, check=False,
        )
    return result.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the installer of a verified update.")
    parser.add_argument("--install", required=True)
    parser.add_argument("--zip", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--old-version", required=True)
    parser.add_argument("--new-version", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--online", choices=("auto", "always", "never"), default="auto")
    parser.add_argument("--env", action="append", default=[], help="NAME=value for the installer")
    parser.add_argument("--ready-timeout", type=float, default=240.0)
    parser.add_argument("--poll", type=float, default=2.0)
    args = parser.parse_args(argv)

    install = Path(args.install)
    updates = install / "updates"
    started = time.time()
    status = Status(
        updates / "status.json", state="running", step="starting", message="",
        old_version=args.old_version, new_version=args.new_version, backup="",
        started_at=now(), finished_at=None, pid=os.getpid(),
    )
    status.update()
    log = updates / "apply.log"
    scratch: Path | None = None
    try:
        status.update(step="verifying")
        archive = Path(args.zip)
        if not archive.is_file() or sha256_of(archive) != args.sha256.lower():
            status.finish("failed", "the downloaded file changed after it was verified; "
                                    "nothing was installed")
            return 3

        env = {**os.environ, **parse_env(args.env)}
        status.update(step="unpacking")
        scratch = Path(tempfile.mkdtemp(prefix="myissuedeck-update-"))
        safe_extract(archive, scratch)
        installer = scratch / "installer.py"
        if not installer.is_file():
            status.finish(
                "failed", "the downloaded file is not an installer; nothing was installed",
            )
            return 3
        online = wants_online(args.online, read_json(install / "install.json"),
                              read_json(scratch / "installer-manifest.json"))

        status.update(step="installing", online=online)
        command = [sys.executable, "-I", str(installer), "--target", str(install),
                   "--yes", "--silent", "--start"] + (["--online"] if online else [])
        code = run_installer(command, env, scratch, log)

        status.update(step="waiting_for_the_server", installer_exit_code=code)
        backup = newest_backup(install, args.old_version, started)
        if code == 0:
            seen = wait_for_version(args.port, args.new_version, args.ready_timeout,
                                    poll=args.poll)
            if seen == args.new_version:
                status.finish("succeeded", f"updated to {args.new_version}", backup=backup)
                return 0
            status.finish(
                "failed", "the installer finished but the new version does not answer"
                          + (f" (it answers {seen})" if seen else "") + "; see updates\\apply.log",
                backup=backup,
            )
            return 4
        reason = installer_reason(install, started, log) \
            or f"the installer failed (exit code {code}); see updates\\apply.log"
        seen = wait_for_version(args.port, args.old_version, min(args.ready_timeout, 120.0),
                                poll=args.poll)
        if seen == args.old_version:
            status.finish("rolled_back", reason or "the installer failed; the old version was "
                          "restored", backup=backup)
            return 5
        status.finish(
            "failed",
            ((reason + " - ") if reason else "")
            + "the old version does not answer; start the server by hand (see updates\\apply.log)",
            backup=backup,
        )
        return 6
    except Exception as exc:  # noqa: BLE001 - whatever happens must end in a status
        status.finish("failed", f"the update stopped: {exc.__class__.__name__}: {exc}"[:LOG_TAIL])
        return 7
    finally:
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
