"""Tests for the command-line interface and the sh shim."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from condaenvs import cli
from condaenvs.cli import main

SHIM = Path(__file__).resolve().parents[2] / "bin" / "condaenvs"


@pytest.fixture
def xdg(tmp_path, monkeypatch):
    """Point config and state at a temporary directory."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return tmp_path


def test_render_prints_spec(capsys):
    assert main(["render", "sci313"]) == 0
    out = capsys.readouterr().out
    assert "name: sci313" in out
    assert "python=3.13" in out


def test_render_rejects_unowned_name(capsys):
    assert main(["render", "py313"]) == 2
    assert "py313" in capsys.readouterr().err


def test_sync_unattended_with_decision_flag_is_usage_error():
    assert main(["sync", "--unattended", "--archive"]) == 2


def test_host_id_set_then_print(xdg, capsys):
    assert main(["host-id", "--set", "pi1"]) == 0
    capsys.readouterr()
    assert main(["host-id"]) == 0
    assert capsys.readouterr().out.strip() == "pi1"


def test_host_id_set_invalid(xdg, capsys):
    assert main(["host-id", "--set", "Bad Name"]) == 2
    assert "invalid host ID" in capsys.readouterr().err


def test_host_id_bad_stored_file_names_path(xdg, capsys):
    path = xdg / "config" / "condaenvs" / "host-id"
    path.parent.mkdir(parents=True)
    path.write_text("NOT VALID\n")
    assert main(["host-id"]) == 1
    err = capsys.readouterr().err
    assert str(path) in err
    assert "condaenvs host-id --set ALIAS" in err


def test_push_without_branch(xdg, capsys):
    assert main(["push"]) == 1
    assert "no branch" in capsys.readouterr().err


def test_push_runs_git_push(xdg, monkeypatch, capsys):
    state = xdg / "state" / "condaenvs"
    state.mkdir(parents=True)
    (state / "last-branch").write_text("ft/x/snapshots-a\n")
    calls = []

    def fake(args, *, cwd=None):
        calls.append(list(args))
        return cli.Result(tuple(args), 0, "", "")

    monkeypatch.setattr(cli, "subprocess_runner", fake)
    assert main(["push"]) == 0
    assert calls[0][-4:] == ["push", "-u", "origin", "ft/x/snapshots-a"]


def status_runner(base: Path):
    """Scripted runner for ``status``: git, conda info/list/update."""

    def fake(args, *, cwd=None):
        argv = list(args)
        if argv[0] == "git":
            if "rev-parse" in argv:
                return cli.Result(tuple(args), 1, "", "")
            return cli.Result(tuple(args), 0, "", "")
        if argv[1:3] == ["info", "--json"]:
            out = json.dumps({"platform": "osx-arm64"})
        elif argv[1:3] == ["env", "list"]:
            envs = [f"{base}/envs/{n}" for n in
                    ("dev313", "dev313-old", "tbms311", "dev310")]
            out = json.dumps({"envs": [str(base), *envs]})
        else:
            out = json.dumps({"actions": {"LINK": [{"name": "conda"}]}})
        return cli.Result(tuple(args), 0, out, "")

    return fake


def test_status_reads_only(xdg, monkeypatch, capsys):
    """Status lists owned envs and writes only the host ID."""
    base = xdg / "miniforge3"
    monkeypatch.setenv("CONDAENVS_BASE", str(base))
    monkeypatch.delenv("CONDA_PREFIX", raising=False)
    monkeypatch.delenv("CONDA_DEFAULT_ENV", raising=False)
    monkeypatch.setattr(cli, "subprocess_runner", status_runner(base))
    assert main(["status"]) == 0
    out = capsys.readouterr().out
    assert "osx-arm64" in out
    assert "dev313" in out
    assert "dev313-old" not in out
    assert "tbms311" not in out
    assert "dev310" in out
    assert "sci313" in out  # would be created
    assert "conda" in out  # pending base update
    assert "conda deactivate" not in out
    assert (xdg / "config" / "condaenvs" / "host-id").exists()
    assert not (xdg / "state").exists()


@pytest.mark.parametrize(
    ("active", "warned"), [("dev313", True), ("py313", False)]
)
def test_status_warns_on_active_owned_env(
    xdg, monkeypatch, capsys, active, warned
):
    base = xdg / "miniforge3"
    monkeypatch.setenv("CONDAENVS_BASE", str(base))
    monkeypatch.setenv("CONDA_PREFIX", f"{base}/envs/{active}")
    monkeypatch.setenv("CONDA_DEFAULT_ENV", active)
    monkeypatch.setattr(cli, "subprocess_runner", status_runner(base))
    assert main(["status"]) == 0
    out = capsys.readouterr().out
    assert ("conda deactivate" in out) is warned
    if warned:
        line = next(x for x in out.splitlines() if "conda deactivate" in x)
        assert line.startswith("Warning:") and "dev313" in line


def test_shim_runs_package(tmp_path):
    env = {
        **os.environ,
        "CONDAENVS_PYTHON": sys.executable,
        "CONDAENVS_BASE": "/nonexistent",
        "XDG_CONFIG_HOME": str(tmp_path),
    }
    done = subprocess.run(
        [str(SHIM), "host-id"], env=env, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    assert re.fullmatch(r"[0-9a-f]{8}", done.stdout.strip())


def test_shim_is_posix_sh():
    assert subprocess.run(["sh", "-n", str(SHIM)]).returncode == 0
    assert os.access(SHIM, os.X_OK)


def test_sync_sigterm_runs_cleanup(xdg, monkeypatch):
    """SIGTERM unwinds the run so its ``finally`` blocks clean up."""
    import signal

    cleaned = []

    def killed(**kwargs):
        try:
            os.kill(os.getpid(), signal.SIGTERM)
        finally:
            cleaned.append(True)

    before = signal.getsignal(signal.SIGTERM)
    monkeypatch.setattr(cli, "run_sync", killed)
    with pytest.raises(SystemExit) as exc:
        main(["sync", "--no-git"])
    assert exc.value.code == 128 + signal.SIGTERM
    assert cleaned == [True]
    assert signal.getsignal(signal.SIGTERM) == before


class _Report:
    def __init__(self, ok: bool) -> None:
        self.ok = ok

    def text(self, home: str) -> str:
        return "Rebuilt:\n- dev313"


def _raising(exc: BaseException):
    def run(**kwargs):
        raise exc

    return run


@pytest.mark.parametrize(
    ("run", "code"),
    [
        (_raising(cli.LockHeld("held")), 3),
        (_raising(cli.CondaError("conda broke")), 1),
        (_raising(KeyError("platform")), 1),
        (_raising(OSError(f"cannot write {Path.home()}/x")), 1),
        (_raising(AttributeError("no attr")), 1),
        (_raising(json.JSONDecodeError("bad", "doc", 0)), 1),
        (_raising(EOFError()), 1),
        (_raising(KeyboardInterrupt()), 1),
        (lambda **kw: _Report(False), 1),
        (lambda **kw: _Report(True), 0),
    ],
)
def test_sync_exit_codes(xdg, monkeypatch, capsys, run, code):
    monkeypatch.setattr(cli, "run_sync", run)
    assert main(["sync", "--no-git"]) == code
    assert str(Path.home()) not in capsys.readouterr().err


def test_sync_decider_gets_only_passed_flags(xdg, monkeypatch):
    seen = {}

    def run(**kwargs):
        seen.update(kwargs)
        return _Report(True)

    monkeypatch.setattr(cli, "run_sync", run)
    assert main(["sync", "--no-git", "--archive"]) == 0
    decider = seen["decider"]
    # stdin is not a terminal under pytest, so unset kinds are deferred.
    assert decider.decide("archive", "?") is True
    assert decider.decide("remove_archived", "?") is None
    assert decider.decide("update_base", "?") is None


def test_ask_eof_is_no(monkeypatch):
    def eof(prompt):
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    assert cli._ask("Archive?") is False
