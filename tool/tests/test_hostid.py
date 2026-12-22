"""Tests for the host ID."""

import pytest

from condaenvs.hostid import (
    load_or_create_host_id,
    set_host_id,
    validate_host_id,
)


@pytest.mark.parametrize(
    "bad",
    ["Pi1", "pi_1", "-pi", "pi-", "", "a" * 33, "example-host.local", "pi1\n"],
)
def test_invalid_alias(bad):
    with pytest.raises(ValueError):
        validate_host_id(bad)


def test_valid_alias():
    assert validate_host_id("pi-1") == "pi-1"
    assert validate_host_id("a" * 32) == "a" * 32


def test_host_id_generated_once(tmp_path):
    f = tmp_path / "condaenvs" / "host-id"
    assert load_or_create_host_id(f, make=lambda: "3f9a1c0e") == "3f9a1c0e"
    assert f.read_text() == "3f9a1c0e\n"
    assert load_or_create_host_id(f, make=lambda: "ffffffff") == "3f9a1c0e"


def test_set_host_id_overrides(tmp_path):
    f = tmp_path / "host-id"
    set_host_id(f, "pi1")
    assert load_or_create_host_id(f) == "pi1"


def test_set_host_id_rejects_invalid(tmp_path):
    with pytest.raises(ValueError):
        set_host_id(tmp_path / "host-id", "Bad_Name")
    assert not (tmp_path / "host-id").exists()
