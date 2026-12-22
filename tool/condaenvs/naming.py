"""Environment, file and branch naming rules."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date


def env_name(level: str, version: str) -> str:
    """Return the environment name for a level and Python version.

    Parameters
    ----------
    level : str
        Level name, e.g. ``"sci"``.
    version : str
        Python version, e.g. ``"3.13"``.

    Returns
    -------
    str
        Name such as ``"sci313"``.
    """
    return f"{level}{version.replace('.', '')}"


def temp_name(name: str) -> str:
    """Return the temporary build name for an environment name."""
    return f"{name}__new"


def parse_env_name(
    name: str, levels: Sequence[str]
) -> tuple[str, str] | None:
    """Split an owned environment name into level and version.

    Parameters
    ----------
    name : str
        Candidate environment name.
    levels : Sequence[str]
        Level names owned by the policy.

    Returns
    -------
    tuple of str or None
        ``(level, "3.<minor>")``, or ``None`` if ``name`` is not owned.
    """
    if not levels:
        return None
    alt = "|".join(re.escape(lv) for lv in levels)
    m = re.fullmatch(rf"({alt})3([1-9]\d*)", name)
    if m is None:
        return None
    return m.group(1), f"3.{m.group(2)}"


def template_relpath(level: str) -> str:
    """Return the repo-relative template path for a level."""
    return f"envs/{level}/{level}XYY-resources-template.yml"


def snapshot_relpath(
    level: str, version: str, platform: str, archived: bool = False
) -> str:
    """Return the repo-relative snapshot path.

    Parameters
    ----------
    level : str
        Level name.
    version : str
        Python version, e.g. ``"3.13"``.
    platform : str
        Conda platform, e.g. ``"osx-arm64"``.
    archived : bool, optional
        Use the archived-snapshot name.
    """
    tag = "-archived" if archived else ""
    name = env_name(level, version)
    return f"envs/{level}/{name}-resources{tag}-{platform}.yml"


def branch_name(user: str, platform: str, host_id: str, today: date) -> str:
    """Return the snapshot branch name for a host and month."""
    return (
        f"ft/{user}/snapshots-{platform}-{host_id}-{today:%Y-%m}"
    )
