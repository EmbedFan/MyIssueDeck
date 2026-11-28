"""Starting the update helper so that it outlives the server (FEAT-0014, phase 3).

The installer stops the running server with ``taskkill /T /F``, which also kills every process
that was started by the server. The helper therefore must not be a child of the server: it is
started by a short-lived intermediate Python that exits at once, so the helper's parent is gone
and the tree of the server does not contain it. It runs with the **base interpreter** (the one
the ``.venv`` was created from), because the ``.venv`` is replaced during the update.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_DETACHED = 0x00000008  # DETACHED_PROCESS
_NEW_GROUP = 0x00000200  # CREATE_NEW_PROCESS_GROUP
_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW

#: The intermediate: start the real command, detached, and exit.
_INTERMEDIATE = (
    "import json, subprocess, sys; "
    "subprocess.Popen(json.loads(sys.argv[1]), cwd=sys.argv[2], close_fds=True, "
    "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, "
    "creationflags=int(sys.argv[3]))"
)


def base_python(install_dir: Path) -> Path | None:
    """An interpreter outside the environment of the installation, or ``None``."""
    environment = (Path(install_dir) / ".venv").resolve()
    for candidate in (
        getattr(sys, "_base_executable", None),
        Path(sys.base_prefix) / "python.exe",
        Path(sys.base_prefix) / "bin" / "python3",
    ):
        if not candidate:
            continue
        path = Path(candidate)
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if path.is_file() and environment not in resolved.parents:
            return path
    return None


def launch_detached(command: list[str], cwd: Path) -> None:
    """Start ``command`` so that it survives the end of this process and of its process tree."""
    if sys.platform == "win32":
        flags = _DETACHED | _NEW_GROUP | _NO_WINDOW
        subprocess.Popen(  # noqa: S603 - the command is built by the service from checked values
            [command[0], "-I", "-c", _INTERMEDIATE, json.dumps(command), str(cwd), str(flags)],
            cwd=cwd, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=flags,
        )
        return
    subprocess.Popen(  # noqa: S603
        command, cwd=cwd, close_fds=True, start_new_session=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
