"""Checks for the update settings (FEAT-0014).

Kept apart from ``runtime_settings`` like the GitHub settings, so that the validator and the
release check read the repository in exactly the same way.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from issuedeck.core.errors import InvalidSetting
from issuedeck.core.github_settings import clean_token_env, parse_repository

DEFAULT_UPDATE_REPOSITORY = "EmbedFan/MyIssueDeck"
MIN_CHECK_HOURS = 1
MAX_CHECK_HOURS = 168  # one week
ONLINE_MODES = ("auto", "always", "never")
MAX_ENV_LINES = 20
#: What may be set for the installer: proxy, TLS, pip and uv settings, and the switches that are
#: needed where Windows application control blocks the native extension of SQLAlchemy.
ENV_NAME_RE = re.compile(
    r"^(PIP_[A-Z0-9_]{1,60}|UV_[A-Z0-9_]{1,60}|DISABLE_SQLALCHEMY_CEXT(_RUNTIME)?|"
    r"HTTPS?_PROXY|NO_PROXY|SSL_CERT_FILE|REQUESTS_CA_BUNDLE)$",
)


def clean_check_hours(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float) or int(value) != value:
        raise InvalidSetting(
            "hours between checks must be a whole number", details={"field": "check_hours"},
        )
    hours = int(value)
    if not MIN_CHECK_HOURS <= hours <= MAX_CHECK_HOURS:
        raise InvalidSetting(
            f"hours between checks must be {MIN_CHECK_HOURS} to {MAX_CHECK_HOURS}",
            details={"field": "check_hours"},
        )
    return hours


def clean_optional_token_env(value: object) -> str:
    """The name of the environment variable that holds a token; empty when none is needed
    (the releases of a public repository can be read without one)."""
    text = value.strip() if isinstance(value, str) else ""
    return clean_token_env(text) if text else ""


def clean_online(value: object) -> str:
    if value not in ONLINE_MODES:
        raise InvalidSetting(
            f"online must be one of: {', '.join(ONLINE_MODES)}", details={"field": "online"},
        )
    return str(value)


def clean_installer_env(value: object) -> str:
    """Lines ``NAME=value`` for the installer, normalised to one per line."""
    text = value if isinstance(value, str) else ""
    lines = [line.strip() for line in text.replace("\r", "").split("\n") if line.strip()]
    if len(lines) > MAX_ENV_LINES:
        raise InvalidSetting(
            f"at most {MAX_ENV_LINES} installer environment settings",
            details={"field": "installer_env"},
        )
    for line in lines:
        name, sep, _value = line.partition("=")
        bad = (
            not sep or not ENV_NAME_RE.fullmatch(name.strip()) or len(line) > 300
            or any(ord(c) < 32 for c in line) or "=" in name
        )
        if bad:
            raise InvalidSetting(
                f"installer environment setting not allowed: {name.strip() or line[:40]!r} "
                "(NAME=value; PIP_*, UV_*, DISABLE_SQLALCHEMY_CEXT*, proxy and certificate "
                "variables only)",
                details={"field": "installer_env"},
            )
    return "\n".join(lines)


def validate_updates(
    group: dict[str, Any], *, bool_check: Callable[[object, str], bool],
) -> dict[str, Any]:
    """Check a complete ``updates`` group and return it normalised."""
    parse_repository(group.get("repository"))
    return {
        "repository": str(group["repository"]).strip(),
        "auto_check": bool_check(group.get("auto_check"), "check automatically"),
        "check_hours": clean_check_hours(group.get("check_hours")),
        "token_env": clean_optional_token_env(group.get("token_env")),
        "online": clean_online(group.get("online")),
        "installer_env": clean_installer_env(group.get("installer_env")),
    }
