"""Tests for the policy module."""

from datetime import date

import pytest

from condaenvs.policy import (
    PolicyError,
    calendar_primary,
    parse_policy,
    window,
)

P = (
    'primary: "3.13"\nolder: 2\nnewer: 1\n'
    "levels: [dev, sci, esb]\nbranch_user: esbailey\n"
)


def test_window_default():
    assert window(parse_policy(P)) == ["3.11", "3.12", "3.13", "3.14"]


def test_window_crosses_two_digit_minor():
    p = parse_policy(P.replace('"3.13"', '"3.9"'))
    assert window(p) == ["3.7", "3.8", "3.9", "3.10"]


def test_unquoted_primary_rejected():
    with pytest.raises(PolicyError, match="quote"):
        parse_policy(P.replace('"3.13"', "3.10"))


@pytest.mark.parametrize(
    "key", ["primary", "older", "newer", "levels", "branch_user"]
)
def test_missing_key_rejected(key):
    text = "".join(
        line for line in P.splitlines(keepends=True)
        if not line.startswith(key + ":")
    )
    with pytest.raises(PolicyError, match=key):
        parse_policy(text)


def test_levels_tuple_and_user():
    p = parse_policy(P)
    assert p.levels == ("dev", "sci", "esb")
    assert p.branch_user == "esbailey"


@pytest.mark.parametrize(
    "d,expected",
    [
        (date(2026, 12, 18), "3.13"),
        (date(2027, 9, 30), "3.13"),
        (date(2027, 10, 1), "3.14"),
        (date(2026, 9, 30), "3.12"),
    ],
)
def test_calendar_primary(d, expected):
    assert calendar_primary(d) == expected
