"""Tests for the scheduling units rendered by deploy/install-schedule.sh."""

import os
import plistlib
import re
import subprocess
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
SCRIPT = DEPLOY / "install-schedule.sh"
MARK = re.compile(r"^=== (.+) ===$", re.MULTILINE)


@pytest.fixture
def units(tmp_path):
    """Return the printed units keyed by file name."""
    env = dict(os.environ, HOME=str(tmp_path))
    out = subprocess.run(
        ["sh", str(SCRIPT), "--print"],
        env=env, capture_output=True, text=True, check=True,
    ).stdout
    parts = MARK.split(out)
    bodies = [p.lstrip() for p in parts[2::2]]
    return dict(zip(parts[1::2], bodies, strict=True)), tmp_path, out


def test_plist_values(units):
    parts, home, _ = units
    plist = plistlib.loads(
        parts["io.github.esba1ley.condaenvs.plist"].encode()
    )
    assert plist["StartCalendarInterval"] == {
        "Day": 1, "Hour": 3, "Minute": 0,
    }
    args = plist["ProgramArguments"]
    assert args[0].endswith("/bin/condaenvs")
    assert args[1:] == ["sync", "--unattended"]
    log = str(home / "Library" / "Logs" / "condaenvs.log")
    assert plist["StandardOutPath"] == log
    assert plist["StandardErrorPath"] == log


def test_timer_and_service(units):
    parts, _, _ = units
    timer = parts["condaenvs.timer"]
    assert "OnCalendar=monthly" in timer
    assert "Persistent=true" in timer
    assert "RandomizedDelaySec=1h" in timer
    service = parts["condaenvs.service"]
    assert "Type=oneshot" in service
    assert "sync --unattended" in service


def test_no_placeholders_remain(units):
    _, _, out = units
    assert "@REPO@" not in out
    assert "@HOME@" not in out
    assert "@PATH@" not in out


def test_print_installs_nothing(units):
    _, home, _ = units
    assert list(home.iterdir()) == []
