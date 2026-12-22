"""Tests for naming and paths."""

from datetime import date
from pathlib import Path

import pytest

from condaenvs.naming import (
    branch_name,
    env_name,
    parse_env_name,
    snapshot_relpath,
    temp_name,
    template_relpath,
)
from condaenvs.paths import config_dir, state_dir

LV = ("dev", "sci", "esb")


def test_env_and_temp_name():
    assert env_name("sci", "3.13") == "sci313"
    assert temp_name("sci313") == "sci313__new"


@pytest.mark.parametrize(
    "name,expected",
    [
        ("sci313", ("sci", "3.13")),
        ("dev39", ("dev", "3.9")),
        ("esb310", ("esb", "3.10")),
        ("dev313-old", None),
        ("dev313__new", None),
        ("dev313\n", None),
        ("py313", None),
        ("tbms311", None),
        ("devtools", None),
        ("dev3", None),
        ("dev2713", None),
        ("dev3013", None),
    ],
)
def test_parse_env_name(name, expected):
    assert parse_env_name(name, LV) == expected


def test_paths():
    assert (
        template_relpath("sci") == "envs/sci/sciXYY-resources-template.yml"
    )
    assert (
        snapshot_relpath("sci", "3.13", "osx-arm64")
        == "envs/sci/sci313-resources-osx-arm64.yml"
    )
    assert (
        snapshot_relpath("dev", "3.11", "linux-64", archived=True)
        == "envs/dev/dev311-resources-archived-linux-64.yml"
    )


def test_branch_name():
    assert (
        branch_name("esbailey", "linux-aarch64", "pi1", date(2027, 1, 3))
        == "ft/esbailey/snapshots-linux-aarch64-pi1-2027-01"
    )


def test_xdg_dirs(tmp_path):
    assert (
        config_dir({"XDG_CONFIG_HOME": str(tmp_path)})
        == tmp_path / "condaenvs"
    )
    assert state_dir({"HOME": "/h"}) == Path("/h/.local/state/condaenvs")
    assert config_dir({"HOME": "/h"}) == Path("/h/.config/condaenvs")
