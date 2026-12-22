"""Tests for the conda client."""

import json
import os
from pathlib import Path

import pytest
from fakes import FakeRunner, fail, ok

from condaenvs.conda import Conda, CondaError
from condaenvs.runner import Result, subprocess_runner

BASE = Path("/b")


def make(*rules):
    fake = FakeRunner(list(rules))
    return Conda(fake, BASE), fake


def test_result_ok():
    assert Result(("x",), 0, "", "").ok
    assert not Result(("x",), 2, "", "").ok


def test_subprocess_runner_never_raises():
    res = subprocess_runner(["sh", "-c", "echo hi; echo err >&2; exit 3"])
    assert (res.returncode, res.stdout, res.stderr) == (3, "hi\n", "err\n")
    assert not res.ok


def test_platform():
    conda, fake = make(
        (
            ("conda", "info", "--json"),
            ok(json.dumps({"platform": "osx-arm64"})),
        )
    )
    assert conda.platform() == "osx-arm64"
    assert fake.calls == [["conda", "info", "--json"]]


def test_executable_paths():
    seen = []
    conda = Conda(
        lambda a, cwd=None: seen.append(list(a)) or ok('{"platform": "p"}'),
        BASE,
    )
    conda.platform()
    conda.create("x", Path("s.yml"))
    assert seen[0][0] == "/b/bin/conda"
    assert seen[1][0] == "/b/bin/mamba"


def test_env_names():
    data = {
        "envs": [
            "/b",
            "/b/envs/sci313",
            "/b/envs/dev313-old",
            "/other/place/x",
        ]
    }
    conda, fake = make((("conda", "env", "list"), ok(json.dumps(data))))
    assert conda.env_names() == {"sci313", "dev313-old"}
    assert fake.calls == [["conda", "env", "list", "--json"]]


def test_create():
    conda, fake = make((("mamba",), ok()))
    conda.create("dev313__new", Path("/s/spec.yml"))
    assert fake.calls == [
        ["mamba", "env", "create", "-y", "-n", "dev313__new",
         "-f", "/s/spec.yml"]
    ]


def test_remove():
    conda, fake = make((("conda",), ok()))
    conda.remove("dev313__new")
    assert fake.calls == [
        ["conda", "env", "remove", "-y", "-n", "dev313__new"]
    ]


def test_clone():
    conda, fake = make((("mamba",), ok()))
    conda.clone("dev313__new", "dev313")
    assert fake.calls == [
        ["mamba", "create", "-y", "-n", "dev313", "--clone", "dev313__new"]
    ]


def test_pip_install():
    conda, fake = make((("mamba",), ok()))
    conda.pip_install("esb313", ["ct3", "git+https://example.invalid/x.git"])
    assert fake.calls == [
        ["mamba", "run", "-n", "esb313", "python", "-m", "pip", "install",
         "--no-input", "ct3", "git+https://example.invalid/x.git"]
    ]


def test_export():
    conda, fake = make((("conda",), ok("name: x\n")))
    assert conda.export("x") == "name: x\n"
    assert fake.calls == [
        ["conda", "env", "export", "-n", "x", "--no-builds"]
    ]


def test_export_failure():
    conda, _ = make((("conda",), fail("nope")))
    with pytest.raises(CondaError, match="nope"):
        conda.export("x")


DRY = ["conda", "update", "-n", "base", "--dry-run", "--json"]


def test_base_updates():
    out = json.dumps({"actions": {"LINK": [{"name": "conda"}]}})
    conda, fake = make((("conda", "update"), ok(out)))
    assert conda.base_updates() == ["conda"]
    assert fake.calls == [DRY + ["conda", "mamba"]]


@pytest.mark.parametrize(
    "out",
    [
        {"message": "All requested packages already installed."},
        {"actions": {}},
        {"actions": {"LINK": []}},
    ],
)
def test_base_updates_none(out):
    conda, _ = make((("conda", "update"), ok(json.dumps(out))))
    assert conda.base_updates() == []


def test_base_updates_failure():
    conda, _ = make((("conda", "update"), fail("bad")))
    with pytest.raises(CondaError):
        conda.base_updates()


def test_update_base():
    conda, fake = make((("conda",), ok()))
    conda.update_base()
    assert fake.calls == [
        ["conda", "update", "-n", "base", "-y", "conda", "mamba"]
    ]


def test_clean():
    conda, fake = make((("conda",), ok()))
    conda.clean()
    assert fake.calls == [
        ["conda", "clean", "-y", "--tarballs", "--packages"]
    ]


def test_fake_runner_unmatched():
    with pytest.raises(AssertionError):
        FakeRunner([])(["/x/conda", "info"])


@pytest.mark.skipif(
    os.environ.get("CONDAENVS_INTEGRATION") != "1",
    reason="set CONDAENVS_INTEGRATION=1 to run against real conda",
)
def test_integration_roundtrip(tmp_path):
    """Build, clone and pip-reinstall, as rebuild-and-swap does.

    ``x264`` carries a version epoch (``1!...``), which ``conda rename``
    cannot clone; ``six`` stands in for pip-only packages, which a mamba
    clone drops.
    """
    base = Path.home() / "miniforge3"
    conda = Conda(subprocess_runner, base)
    new, final = "condaenvs_itest__new", "condaenvs_itest"
    spec = tmp_path / "spec.yml"
    spec.write_text(
        "name: ignored\nchannels:\n  - conda-forge\ndependencies:\n"
        "  - python=3.12\n  - x264\n  - pip\n  - pip:\n    - six\n"
    )
    try:
        assert conda.create(new, spec).ok
        cloned = conda.clone(new, final)
        assert cloned.ok, cloned.stderr
        assert conda.pip_install(final, ["six"]).ok
        listed = subprocess_runner(
            [str(base / "bin" / "conda"), "list", "-n", final, "x264"]
        )
        assert "x264" in listed.stdout
        shown = subprocess_runner(
            [str(base / "bin" / "mamba"), "run", "-n", final,
             "python", "-m", "pip", "show", "six"]
        )
        assert shown.ok, shown.stderr
    finally:
        names = conda.env_names()
        for name in (new, final):
            if name in names:
                conda.remove(name)
