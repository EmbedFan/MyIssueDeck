"""FEAT-0014 phase 3: the helper that runs the installer (standard library only).

``main()`` is run in this process with a fake installer inside a real ZIP and a real local HTTP
server that plays the dashboard's ``/readyz``; every outcome of an update is covered:
succeeded, rolled back, failed.
"""

import hashlib
import http.server
import json
import threading
import zipfile
from pathlib import Path

import pytest

from issuedeck.features.updates import apply_update as helper

OLD, NEW = "0.14.2", "0.15.0"


# ---------------------------------------------------------------- the pure functions

def test_the_helper_imports_nothing_from_the_package():
    """It runs while the package is replaced: standard library only."""
    source = Path(helper.__file__).read_text(encoding="utf-8")
    assert "import issuedeck" not in source and "from issuedeck" not in source


@pytest.mark.parametrize("name", [
    "../evil.txt", "a/../../evil.txt", "/abs.txt", "C:/win.txt", "c:\\win.txt", "a/..\\..\\b.txt",
])
def test_an_archive_with_an_unsafe_member_name_is_refused(tmp_path, name):
    archive = tmp_path / "x.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(name, "data")
    with pytest.raises(ValueError, match="unsafe path"):
        helper.safe_extract(archive, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists()


def test_a_normal_archive_is_extracted(tmp_path):
    archive = tmp_path / "x.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("installer.py", "print(1)")
        zf.writestr("payload/a.txt", "a")
    helper.safe_extract(archive, tmp_path / "out")
    assert (tmp_path / "out" / "installer.py").is_file()
    assert (tmp_path / "out" / "payload" / "a.txt").read_text() == "a"


@pytest.mark.parametrize("mode, tag, tags, expected", [
    ("always", "cp313", ["cp313"], True),
    ("never", "cp315", ["cp313"], False),
    ("auto", "cp315", ["cp311", "cp312", "cp313"], True),   # the bundle has no libraries for 3.15
    ("auto", "cp313", ["cp311", "cp312", "cp313"], False),
    ("auto", None, ["cp313"], True),                        # unknown Python: download to be safe
    ("auto", "cp313", None, True),                          # no list in the manifest
])
def test_online_is_decided_from_the_python_of_the_installation_and_the_bundle(
        mode, tag, tags, expected):
    info = {"python_tag": tag} if tag else {}
    manifest = {"python_tags": tags} if tags is not None else {}
    assert helper.wants_online(mode, info, manifest) is expected


def test_only_allowed_environment_settings_pass():
    assert helper.parse_env(["PIP_NO_BINARY=sqlalchemy", "DISABLE_SQLALCHEMY_CEXT=1",
                             "HTTPS_PROXY=http://p:3128"]) == {
        "PIP_NO_BINARY": "sqlalchemy", "DISABLE_SQLALCHEMY_CEXT": "1",
        "HTTPS_PROXY": "http://p:3128",
    }
    for bad in ("PATH=x", "PYTHONPATH=c:\\evil", "LD_PRELOAD=x", "NOVALUE", "=x", "PIP_X\n=1"):
        with pytest.raises(ValueError, match="not allowed"):
            helper.parse_env([bad])


def test_the_last_error_line_of_the_log_is_the_message(tmp_path):
    log = tmp_path / "apply.log"
    log.write_text("starting\n[error] the database migration failed\nRestoring...\n",
                   encoding="utf-8")
    assert helper.log_tail(log) == "the database migration failed"  # without the "[error]" tag
    log.write_text("--- 2026-11-28T20:45:08+00:00 python installer.py --target x\n",
                   encoding="utf-8")
    assert helper.log_tail(log) == ""  # this helper's own header is never the reason
    log.write_text("just text\nlast line\n", encoding="utf-8")
    assert helper.log_tail(log) == "last line"
    assert helper.log_tail(tmp_path / "missing.log") == ""


# ---------------------------------------------------------------- a stand-in for /readyz

class Readyz:
    """A local HTTP server whose version comes from a file, so that a fake installer can
    change it, like a restarted server would."""

    def __init__(self, version_file: Path):
        self.version_file = version_file
        handler = self._handler()
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def _handler(self):
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                text = outer.version_file.read_text(encoding="utf-8").strip() \
                    if outer.version_file.is_file() else ""
                if not text:
                    self.send_response(503)
                    self.end_headers()
                    return
                body = json.dumps({"status": "ready", "version": text}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                return None

        return Handler

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


# A fake installer: records how it was called and then does what the scenario says.
FAKE_INSTALLER = '''
import json, os, sys
from pathlib import Path
install = Path(sys.argv[sys.argv.index("--target") + 1])
Path(install, "installer-call.json").write_text(json.dumps({
    "argv": sys.argv[1:], "pip_no_binary": os.environ.get("PIP_NO_BINARY"),
    "sqlalchemy_switch": os.environ.get("DISABLE_SQLALCHEMY_CEXT"),
}), encoding="utf-8")
scenario = Path(install, "scenario.txt").read_text(encoding="utf-8").strip()
version_file = Path(install, "version.txt")
if scenario == "success":
    print("Update finished.")
    version_file.write_text("%(new)s")
elif scenario == "success_but_old":
    print("Update finished.")
elif scenario == "fail_restored":
    # like the real installer with --silent: nothing on the screen, the reasons in its own log
    logs = Path(install, "logs")
    logs.mkdir(exist_ok=True)
    Path(logs, "install-20261128T000000.log").write_text(
        "2026-11-28T21:45:51 FAILED: the database migration failed (exit 1): boom\\n"
        "2026-11-28T21:46:04 [error] the database migration failed (exit 1): boom\\n",
        encoding="utf-8")
    sys.exit(1)
elif scenario == "fail_silent":
    sys.exit(3)
elif scenario == "fail_nothing_runs":
    print("[error] the installer broke")
    version_file.write_text("")
    sys.exit(1)
'''


def _world(tmp_path, scenario, *, python_tag="cp315", manifest_tags=("cp311", "cp312", "cp313"),
           installer_source=None, extra_members=()):
    install = tmp_path / "install"
    (install / "updates").mkdir(parents=True)
    (install / "install.json").write_text(json.dumps(
        {"product": "myissuedeck", "version": OLD, "python_tag": python_tag}), encoding="utf-8")
    (install / "scenario.txt").write_text(scenario, encoding="utf-8")
    (install / "version.txt").write_text(OLD, encoding="utf-8")
    archive = install / "updates" / "installer.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        if installer_source is not False:
            zf.writestr("installer.py", installer_source or FAKE_INSTALLER % {"new": NEW})
        zf.writestr("installer-manifest.json", json.dumps({"python_tags": list(manifest_tags)}))
        for name, data in extra_members:
            zf.writestr(name, data)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    return install, archive, digest


def _run(install, archive, digest, port, *extra, timeout="1.5"):
    return helper.main([
        "--install", str(install), "--zip", str(archive), "--sha256", digest,
        "--old-version", OLD, "--new-version", NEW, "--port", str(port),
        "--ready-timeout", timeout, "--poll", "0.05", *extra,
    ])


def _status(install):
    return json.loads((install / "updates" / "status.json").read_text("utf-8"))


# ---------------------------------------------------------------- the outcomes

def test_a_successful_update_ends_as_succeeded_with_the_backup_named(tmp_path):
    install, archive, digest = _world(tmp_path, "success")
    (install / "backups" / f"20261128T120000-{OLD}").mkdir(parents=True)
    with Readyz(install / "version.txt") as server:
        code = _run(install, archive, digest, server.port)

    status = _status(install)
    assert code == 0 and status["state"] == "succeeded" and status["step"] == "finished"
    assert status["message"] == f"updated to {NEW}" and status["old_version"] == OLD
    assert status["new_version"] == NEW and status["backup"] == f"20261128T120000-{OLD}"
    assert status["finished_at"] and status["seen"] is False
    call = json.loads((install / "installer-call.json").read_text("utf-8"))
    argv = call["argv"]
    assert argv[argv.index("--target") + 1] == str(install)
    assert {"--yes", "--silent", "--start"} <= set(argv)  # unattended, and it starts the server
    assert not list(Path(archive.parent).glob("myissuedeck-update-*"))  # scratch folder removed


def test_a_failed_install_that_was_rolled_back_ends_as_rolled_back_with_the_reason(tmp_path):
    install, archive, digest = _world(tmp_path, "fail_restored")
    with Readyz(install / "version.txt") as server:  # the old version answers again
        code = _run(install, archive, digest, server.port)

    status = _status(install)
    assert code == 5 and status["state"] == "rolled_back"
    # the reason is the installer's own error line, without its time stamp and "[error]"
    assert status["message"] == "the database migration failed (exit 1): boom"
    assert not status["message"].startswith("---")  # never this helper's own header line
    assert status["installer_exit_code"] == 1


def test_an_installer_that_fails_silently_gets_a_message_that_names_the_exit_code(tmp_path):
    install, archive, digest = _world(tmp_path, "fail_silent")
    with Readyz(install / "version.txt") as server:
        code = _run(install, archive, digest, server.port)
    status = _status(install)
    assert code == 5 and status["state"] == "rolled_back"
    assert "exit code 3" in status["message"] and "apply.log" in status["message"]


def test_a_failed_install_where_nothing_answers_ends_as_failed(tmp_path):
    install, archive, digest = _world(tmp_path, "fail_nothing_runs")
    with Readyz(install / "version.txt") as server:
        code = _run(install, archive, digest, server.port)
    status = _status(install)
    assert code == 6 and status["state"] == "failed"
    assert "the installer broke" in status["message"]
    assert "start the server by hand" in status["message"]


def test_an_installer_that_finishes_but_leaves_the_old_version_is_a_failure(tmp_path):
    install, archive, digest = _world(tmp_path, "success_but_old")
    with Readyz(install / "version.txt") as server:
        code = _run(install, archive, digest, server.port, timeout="0.4")
    status = _status(install)
    assert code == 4 and status["state"] == "failed"
    assert "new version does not answer" in status["message"] and OLD in status["message"]


# ---------------------------------------------------------------- what stops the installer

def test_a_download_that_changed_after_it_was_verified_is_never_installed(tmp_path):
    install, archive, digest = _world(tmp_path, "success")
    archive.write_bytes(archive.read_bytes() + b"tampered")
    with Readyz(install / "version.txt") as server:
        code = _run(install, archive, digest, server.port)
    assert code == 3 and _status(install)["state"] == "failed"
    assert "changed after it was verified" in _status(install)["message"]
    assert not (install / "installer-call.json").exists()  # the installer never ran


def test_a_missing_download_is_never_installed(tmp_path):
    install, archive, digest = _world(tmp_path, "success")
    archive.unlink()
    assert _run(install, archive, digest, 1) == 3
    assert not (install / "installer-call.json").exists()


def test_an_archive_with_an_unsafe_path_is_never_installed(tmp_path):
    install, archive, digest = _world(tmp_path, "success", extra_members=[("../evil.txt", "x")])
    assert _run(install, archive, digest, 1) == 7
    status = _status(install)
    assert status["state"] == "failed" and "unsafe path" in status["message"]
    assert not (install / "installer-call.json").exists() and not (tmp_path / "evil.txt").exists()


def test_an_archive_without_an_installer_is_never_installed(tmp_path):
    install, archive, digest = _world(tmp_path, "success", installer_source=False)
    assert _run(install, archive, digest, 1) == 3
    assert "not an installer" in _status(install)["message"]


def test_an_environment_setting_that_is_not_allowed_stops_before_anything_runs(tmp_path):
    install, archive, digest = _world(tmp_path, "success")
    code = _run(install, archive, digest, 1, "--env", "PYTHONPATH=c:\\evil")
    assert code == 7 and "not allowed" in _status(install)["message"]
    assert not (install / "installer-call.json").exists()


# ---------------------------------------------------------------- how the installer is called

def test_the_allowed_environment_reaches_the_installer(tmp_path):
    install, archive, digest = _world(tmp_path, "success")
    with Readyz(install / "version.txt") as server:
        _run(install, archive, digest, server.port,
             "--env", "PIP_NO_BINARY=sqlalchemy", "--env", "DISABLE_SQLALCHEMY_CEXT=1")
    call = json.loads((install / "installer-call.json").read_text("utf-8"))
    assert call["pip_no_binary"] == "sqlalchemy" and call["sqlalchemy_switch"] == "1"


@pytest.mark.parametrize("mode, python_tag, expect_online", [
    ("auto", "cp315", True),     # this PC: the bundle has no libraries for Python 3.15
    ("auto", "cp313", False),
    ("always", "cp313", True),
    ("never", "cp315", False),
])
def test_online_is_passed_to_the_installer_as_decided(tmp_path, mode, python_tag, expect_online):
    install, archive, digest = _world(tmp_path, "success", python_tag=python_tag)
    with Readyz(install / "version.txt") as server:
        _run(install, archive, digest, server.port, "--online", mode)
    argv = json.loads((install / "installer-call.json").read_text("utf-8"))["argv"]
    assert ("--online" in argv) is expect_online
    assert _status(install)["online"] is expect_online


def test_the_status_is_written_before_the_work_and_at_every_step(tmp_path, monkeypatch):
    install, archive, digest = _world(tmp_path, "success")
    seen_steps = []
    real_update = helper.Status.update

    def spy(self, **changes):
        real_update(self, **changes)
        seen_steps.append((self.data["state"], self.data["step"]))

    monkeypatch.setattr(helper.Status, "update", spy)
    with Readyz(install / "version.txt") as server:
        _run(install, archive, digest, server.port)
    steps = [step for _, step in seen_steps]
    assert steps[0] == "starting"
    for step in ("verifying", "unpacking", "installing", "waiting_for_the_server", "finished"):
        assert step in steps
    assert steps.index("verifying") < steps.index("unpacking") < steps.index("installing")
