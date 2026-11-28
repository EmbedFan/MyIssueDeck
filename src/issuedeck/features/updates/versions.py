"""Release versions: ``v0.14.2`` or ``0.14.2``, compared numerically."""

from __future__ import annotations

import re

_VERSION_RE = re.compile(r"^v?(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})$")


def parse_version(text: object) -> tuple[int, int, int] | None:
    """The three numbers of a release version, or ``None``.

    Only plain ``major.minor.patch`` (with an optional leading ``v``) is a release: anything
    else, such as ``0.15.0-rc1``, ``0.15`` or ``latest``, is not offered for an update.
    """
    if not isinstance(text, str):
        return None
    match = _VERSION_RE.fullmatch(text.strip())
    if not match:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def is_newer(candidate: object, current: object) -> bool:
    """True when ``candidate`` is a release version higher than ``current``.

    A candidate that is not a release version is never newer. A current version that cannot be
    read (a development build) is treated as older than any release.
    """
    new = parse_version(candidate)
    if new is None:
        return False
    old = parse_version(current)
    return old is None or new > old


def installer_names(version: str) -> tuple[str, str]:
    """The two release assets of a version: the installer ZIP and its checksum file."""
    parsed = parse_version(version)
    if parsed is None:
        raise ValueError(f"not a release version: {version!r}")
    plain = ".".join(str(part) for part in parsed)
    name = f"myissuedeck-installer-{plain}-win64.zip"
    return name, f"{name}.sha256"
