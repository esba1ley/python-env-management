"""Tests for the per-host run lock."""

import pytest

from condaenvs.lock import LockHeld, host_lock


def test_lock_excludes_second_holder(tmp_path):
    path = tmp_path / "state" / "lock"
    with host_lock(path):
        with pytest.raises(LockHeld):
            with host_lock(path):
                pass


def test_lock_released_after_exit(tmp_path):
    path = tmp_path / "lock"
    with host_lock(path):
        pass
    with host_lock(path):
        pass
