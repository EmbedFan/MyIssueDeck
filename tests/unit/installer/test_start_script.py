"""IS-0016: the start script of an installation starts the server through Python.

Where Windows application control blocks the freshly built ``issuedeck.exe`` launcher, the signed
``python.exe`` still runs the same package, so the script must not use the launcher.
"""

from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "installer" / "payload" / "start-server.ps1"


def _code_lines() -> list[str]:
    """The lines of the script that are not comments."""
    return [
        line for line in SCRIPT.read_text(encoding="utf-8-sig").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def test_the_server_is_started_with_python_dash_m():
    code = "\n".join(_code_lines())
    assert r"'.venv\Scripts\python.exe'" in code
    assert "-ArgumentList '-m', 'issuedeck', 'serve', '--config', 'server.toml'" in code


def test_the_launcher_executable_is_not_used():
    assert [line for line in _code_lines() if "issuedeck.exe" in line] == []


def test_port_check_pid_file_logs_and_exit_codes_are_kept():
    code = "\n".join(_code_lines())
    for kept in ("Get-NetTCPConnection", "run\\server.pid", "server.err.log", "server.out.log",
                 "exit 2", "exit 3", "exit 0"):
        assert kept in code, kept
