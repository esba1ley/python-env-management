"""Read ``policy.yml`` and derive the supported Python version window."""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

_KEYS = ("primary", "older", "newer", "levels", "branch_user")
_PRIMARY_RE = re.compile(r"^3\.\d+$")


class PolicyError(ValueError):
    """The policy file is missing, malformed or inconsistent."""


@dataclass(frozen=True)
class Policy:
    """Parsed contents of ``policy.yml``.

    Attributes
    ----------
    primary : str
        Primary Python version, e.g. ``"3.13"``.
    older : int
        Number of minor versions below ``primary`` to carry.
    newer : int
        Number of minor versions above ``primary`` to carry.
    levels : tuple of str
        Environment levels in build order.
    branch_user : str
        User name embedded in snapshot branch names.
    """

    primary: str
    older: int
    newer: int
    levels: tuple[str, ...]
    branch_user: str


def parse_policy(text: str) -> Policy:
    """Parse policy YAML text.

    Parameters
    ----------
    text : str
        Contents of ``policy.yml``.

    Returns
    -------
    Policy
        The validated policy.

    Raises
    ------
    PolicyError
        If the YAML is invalid, a key is missing, or a value is malformed.
    """
    try:
        data = YAML(typ="safe").load(text)
    except YAMLError as exc:
        raise PolicyError(f"policy is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise PolicyError("policy must be a YAML mapping")
    for key in _KEYS:
        if key not in data:
            raise PolicyError(f"policy is missing required key: {key}")

    primary = data["primary"]
    if not isinstance(primary, str) or not _PRIMARY_RE.match(primary):
        raise PolicyError(
            f"primary must be a quoted string like \"3.13\", got {primary!r}"
            " (quote it so YAML does not read 3.10 as 3.1)"
        )
    for key in ("older", "newer"):
        value = data[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise PolicyError(f"{key} must be a non-negative integer")
    levels = data["levels"]
    if not isinstance(levels, list) or not levels or not all(
        isinstance(x, str) for x in levels
    ):
        raise PolicyError("levels must be a non-empty list of strings")
    user = data["branch_user"]
    if not isinstance(user, str) or not user:
        raise PolicyError("branch_user must be a non-empty string")

    return Policy(
        primary=primary,
        older=data["older"],
        newer=data["newer"],
        levels=tuple(levels),
        branch_user=user,
    )


def window(policy: Policy) -> list[str]:
    """Return the carried Python versions, oldest first.

    Parameters
    ----------
    policy : Policy
        The policy to expand.

    Returns
    -------
    list of str
        Versions from ``primary - older`` to ``primary + newer``.

    Raises
    ------
    PolicyError
        If ``older`` reaches below minor version 0.
    """
    minor = int(policy.primary.split(".")[1])
    if minor - policy.older < 0:
        raise PolicyError("older reaches below Python 3.0")
    return [
        f"3.{m}"
        for m in range(minor - policy.older, minor + policy.newer + 1)
    ]


def calendar_primary(today: datetime.date) -> str:
    """Return the primary version the calendar implies (PEP 602).

    A new minor release appears each October, and the primary is the
    newest one that has left full bugfix support.

    Parameters
    ----------
    today : datetime.date
        The date to evaluate.

    Returns
    -------
    str
        ``3.(Y-2013)`` from 1 October of year Y, else ``3.(Y-2014)``.
    """
    offset = 2013 if today.month >= 10 else 2014
    return f"3.{today.year - offset}"
