"""Tests for snapshot post-processing."""

from condaenvs.snapshot import clean_export


def test_prefix_line_removed_and_rest_identical():
    body = (
        "name: sci313\nchannels:\n  - conda-forge\n"
        "dependencies:\n  - numpy=2.1\n"
    )
    text = body + "prefix: /Users/x/miniforge3/envs/sci313\n"
    assert clean_export(text) == body


def test_text_without_prefix_unchanged():
    text = "name: sci313\ndependencies:\n  - numpy=2.1\n"
    assert clean_export(text) == text


def test_dependency_named_prefix_tools_kept():
    text = (
        "name: sci313\ndependencies:\n  - prefix-tools=1.0\n"
        "prefix: /Users/x/miniforge3/envs/sci313\n"
    )
    out = clean_export(text)
    assert "  - prefix-tools=1.0\n" in out
    assert "prefix: " not in out
