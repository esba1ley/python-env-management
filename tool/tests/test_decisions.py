"""Tests for the interactive/unattended decision policy."""

from condaenvs.decisions import Decider


def ask(prompt):
    return True


def test_preset_answer_wins():
    d = Decider({"archive": True}, unattended=False, interactive=False,
                ask=ask)
    assert d.decide("archive", "?") is True


def test_preset_false_is_honoured():
    d = Decider({"archive": False}, unattended=False, interactive=True,
                ask=ask)
    assert d.decide("archive", "?") is False


def test_unattended_returns_none():
    d = Decider({}, unattended=True, interactive=True, ask=ask)
    assert d.decide("archive", "?") is None


def test_interactive_asks():
    d = Decider({}, unattended=False, interactive=True, ask=ask)
    assert d.decide("archive", "?") is True


def test_noninteractive_returns_none():
    d = Decider({}, unattended=False, interactive=False, ask=ask)
    assert d.decide("archive", "?") is None
