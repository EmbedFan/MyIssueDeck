"""FEAT-0014 phase 3: the helper is started so that it outlives the server."""

import json
import os
import sys
import time

import pytest

from issuedeck.features.updates import launch

PROBE = """\
import os, subprocess
filter_ = 'ProcessId=' + str(os.getpid())
query = '(Get-CimInstance Win32_Process -Filter "' + filter_ + '").ParentProcessId'
out = subprocess.run(['powershell', '-NoProfile', '-Command', query],
                     capture_output=True, text=True).stdout.strip()
open(r'{marker}', 'w').write(out)
"""


def _wait_for(path):
    for _ in range(150):  # the helper starts in the background
        if path.is_file() and path.stat().st_size:
            return
        time.sleep(0.1)


def test_the_interpreter_for_the_helper_is_never_inside_the_installation_environment(tmp_path):
    found = launch.base_python(tmp_path)
    assert found is not None and found.is_file()
    assert (tmp_path / ".venv").resolve() not in found.resolve().parents


def test_an_interpreter_inside_the_environment_is_refused(tmp_path, monkeypatch):
    environment = tmp_path / ".venv" / "Scripts"
    environment.mkdir(parents=True)
    inside = environment / "python.exe"
    inside.write_text("", encoding="utf-8")
    monkeypatch.setattr(launch.sys, "_base_executable", str(inside), raising=False)
    monkeypatch.setattr(launch.sys, "base_prefix", str(tmp_path / "nothing"))
    assert launch.base_python(tmp_path) is None


def test_a_detached_command_really_runs_and_survives_its_starter(tmp_path):
    marker = tmp_path / "marker.json"
    code = (
        "import json, os, sys; "
        f"data = {{'pid': os.getpid(), 'argv': sys.argv[1:]}}; "
        f"open({str(marker)!r}, 'w').write(json.dumps(data))"
    )
    launch.launch_detached([sys.executable, "-I", "-c", code, "one", "two"], tmp_path)

    _wait_for(marker)
    data = json.loads(marker.read_text("utf-8"))
    assert data["argv"] == ["one", "two"] and data["pid"] != 0


@pytest.mark.skipif(sys.platform != "win32", reason="the process tree is a Windows matter")
def test_the_helper_is_not_a_child_of_the_process_that_started_it(tmp_path):
    """taskkill /T kills the children of the server: the helper must have another parent."""
    marker = tmp_path / "parent.txt"
    probe = tmp_path / "probe.py"
    probe.write_text(PROBE.replace("{marker}", str(marker)), encoding="utf-8")

    launch.launch_detached([sys.executable, "-I", str(probe)], tmp_path)

    _wait_for(marker)
    parent = int(marker.read_text("utf-8").strip())
    assert parent != os.getpid(), "the helper must not be a child of the starter"
