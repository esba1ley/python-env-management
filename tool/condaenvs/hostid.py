"""Per-host identifier used in snapshot branch names."""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable
from pathlib import Path

_MAX_LEN = 32
_HOST_ID_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def validate_host_id(value: str) -> str:
    """Return ``value`` if it is a valid host ID.

    Raises
    ------
    ValueError
        If ``value`` is not lowercase alphanumerics and single hyphens,
        or is longer than 32 characters.
    """
    if len(value) > _MAX_LEN or _HOST_ID_RE.fullmatch(value) is None:
        raise ValueError(
            f"invalid host ID {value!r}: use lowercase letters, digits "
            f"and single hyphens, at most {_MAX_LEN} characters"
        )
    return value


def _write(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value + "\n")


def load_or_create_host_id(
    path: Path, make: Callable[[], str] = lambda: secrets.token_hex(4)
) -> str:
    """Read the host ID from ``path``, creating it on first use."""
    if path.exists():
        return validate_host_id(path.read_text().strip())
    value = validate_host_id(make())
    _write(path, value)
    return value


def set_host_id(path: Path, alias: str) -> str:
    """Validate ``alias`` and store it as the host ID."""
    value = validate_host_id(alias)
    _write(path, value)
    return value
