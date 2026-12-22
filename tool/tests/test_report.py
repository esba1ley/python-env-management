"""Tests for the run report and path scrubbing."""

from condaenvs.report import Failure, Report, scrub


def test_scrub():
    assert scrub(
        "err in /Users/eb/miniforge3/x", "/Users/eb"
    ) == "err in ~/miniforge3/x"
    assert scrub(
        "/Users/eb2/x and /Users/eb", "/Users/eb"
    ) == "/Users/eb2/x and ~"


def test_scrub_empty_or_root_home_unchanged():
    assert scrub("a/b /c", "") == "a/b /c"
    assert scrub("a/b /c", "/") == "a/b /c"


def test_commit_message():
    r = Report(
        "linux-64",
        "pi1",
        rebuilt=["dev313"],
        failed=[
            Failure(
                "sci314", "mamba env create", "nothing provides /Users/eb/x"
            )
        ],
        skipped=["archive sci311"],
    )
    m = r.commit_message("/Users/eb")
    lines = m.splitlines()
    assert lines[0] == "chore(envs): update snapshots on linux-64 host pi1"
    assert lines[1] == ""
    assert "dev313" in m and "sci314" in m and "archive sci311" in m
    assert "/Users/eb" not in m and not r.ok
    assert all(line == line.rstrip() for line in lines)


def test_failure_tail_limited_to_last_20_lines():
    tail = "\n".join(f"line{i}" for i in range(30))
    r = Report("osx-arm64", "h", failed=[Failure("e", "cmd", tail)])
    m = r.commit_message("/Users/eb")
    assert "line29" in m and "line10" in m and "line9\n" not in m


def test_empty_report_is_ok_and_has_no_sections():
    r = Report("osx-arm64", "h")
    assert r.ok
    assert "Rebuilt" not in r.commit_message("/Users/eb")


def test_text_scrubs_home():
    r = Report("osx-arm64", "h", notes=["see /Users/eb/x"])
    assert "/Users/eb" not in r.text("/Users/eb")


def test_scrub_punctuation_boundaries():
    h = "/Users/eb"
    assert scrub("open '/Users/eb'", h) == "open '~'"
    assert scrub("PATH=/Users/eb:/usr/bin", h) == "PATH=~:/usr/bin"
    assert scrub("/Users/eb, x", h) == "~, x"
    assert scrub("(/Users/eb)", h) == "(~)"


def test_scrub_sibling_names_unchanged():
    assert scrub("/Users/eb-old/x", "/Users/eb") == "/Users/eb-old/x"


def test_scrub_trailing_slash_home():
    assert scrub("in /Users/eb/x", "/Users/eb/") == "in ~/x"
    assert scrub("a /b", "//") == "a /b"
