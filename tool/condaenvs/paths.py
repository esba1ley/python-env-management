"""XDG-based configuration and state directories."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

_APP = "condaenvs"


def _xdg(env: Mapping[str, str], var: str, default: str) -> Path:
    base = env.get(var)
    if base:
        return Path(base) / _APP
    return Path(env["HOME"]) / default / _APP


def config_dir(env: Mapping[str, str] = os.environ) -> Path:
    """Return ``$XDG_CONFIG_HOME/condaenvs`` (default ``~/.config``)."""
    return _xdg(env, "XDG_CONFIG_HOME", ".config")


def state_dir(env: Mapping[str, str] = os.environ) -> Path:
    """Return ``$XDG_STATE_HOME/condaenvs`` (default ``~/.local/state``)."""
    return _xdg(env, "XDG_STATE_HOME", ".local/state")
