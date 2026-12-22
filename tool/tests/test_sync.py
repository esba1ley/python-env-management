"""Tests for sync orchestration: rebuild-and-swap, snapshots, decisions."""

import json
import socket
import subprocess
from datetime import date
from pathlib import Path

import pytest
from fakes import FakeRunner, fail, ok

from condaenvs.conda import Conda
from condaenvs.decisions import Decider
from condaenvs.gitops import Git, GitError
from condaenvs.naming import branch_name, snapshot_relpath
from condaenvs.runner import subprocess_runner
from condaenvs.sync import SyncOptions, rebuild_and_swap, run_sync

TODAY = date(2026, 12, 18)
HOME = "/home/tester"
CREATE = ("mamba", "env", "create")
REMOVE = ("conda", "env", "remove")
CLONE = ("mamba", "create")
PIP = ("mamba", "run")
SPEC_PIP = (
    "name: sci313\ndependencies:\n  - python\n  - pip\n"
    "  - pip:\n    - six\n    - git+https://example.invalid/x.git\n"
)
CLONE_CALL = ["mamba", "create", "-y", "-n", "sci313", "--clone",
              "sci313__new"]
PIP_CALL = ["mamba", "run", "-n", "sci313", "python", "-m", "pip",
            "install", "--no-input", "six",
            "git+https://example.invalid/x.git"]
RM_NEW = ["conda", "env", "remove", "-y", "-n", "sci313__new"]
RM_OLD = ["conda", "env", "remove", "-y", "-n", "sci313"]
CLEAN = ["conda", "clean", "-y", "--tarballs", "--packages"]
TEMPLATES = {
    "envs/dev/devXYY-resources-template.yml": (
        "channels:\n  - conda-forge\ndependencies:\n  - python=X.YY\n"
    ),
    "envs/sci/sciXYY-resources-template.yml": (
        "channels:\n  - conda-forge\ndependencies:\n  - numpy\n"
    ),
}
LEGACY = ("envs/dev/dev313-resources.yml", "envs/sci/sci313-resources.yml")


def policy_text(older: int = 0, newer: int = 0) -> str:
    return (
        'primary: "3.13"\n'
        f"older: {older}\nnewer: {newer}\n"
        "levels: [dev, sci]\nbranch_user: tester\n"
    )


def write_tree(root: Path, policy: str) -> None:
    """Write policy, templates and legacy snapshots under ``root``."""
    files = {"policy.yml": policy, **TEMPLATES}
    files.update({rel: "legacy\n" for rel in LEGACY})
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)


def export_of(argv: list[str]):
    name = argv[argv.index("-n") + 1]
    return ok(
        f"name: {name}\nchannels:\n  - conda-forge\n"
        f"dependencies:\n  - python\nprefix: {HOME}/mf/envs/{name}\n"
    )


def fake_conda(
    *,
    installed=(),
    platform="osx-arm64",
    create=None,
    updates=(),
    extra=(),
):
    """Return a ``Conda`` over a scripted runner, and the runner."""
    envs = [f"{HOME}/mf/envs/{n}" for n in installed] + [f"{HOME}/mf"]
    link = [{"name": n} for n in updates]
    rules = [
        *extra,
        (("conda", "info", "--json"), ok(json.dumps({"platform": platform}))),
        (("conda", "env", "list", "--json"), ok(json.dumps({"envs": envs}))),
        (CREATE, create or ok()),
        (REMOVE, ok()),
        (CLONE, ok()),
        (PIP, ok()),
        (("conda", "env", "export"), export_of),
        (
            ("conda", "update", "-n", "base", "--dry-run"),
            ok(json.dumps({"actions": {"LINK": link}})),
        ),
        (("conda", "update", "-n", "base", "-y"), ok()),
        (("conda", "clean"), ok()),
    ]
    fake = FakeRunner(rules)
    return Conda(fake, Path("/mf")), fake


def decider(answers=None, unattended=True):
    return Decider(
        answers or {}, unattended=unattended, interactive=False,
        ask=lambda prompt: pytest.fail(f"asked: {prompt}"),
    )


def sync(tmp_path, conda, *, git=None, answers=None, opts=None, **kw):
    repo = kw.pop("repo", tmp_path / "repo")
    return run_sync(
        repo=repo,
        conda=conda,
        git=git,
        decider=decider(answers),
        host_id="pi1",
        today=TODAY,
        home=HOME,
        state=tmp_path / "state",
        opts=opts or SyncOptions(use_git=git is not None),
        base_python=kw.pop("base_python", "3.13"),
        environ=kw.pop("environ", {}),
        **kw,
    )


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    write_tree(root, policy_text())
    return root


def mentions(fake: FakeRunner, word: str) -> list[list[str]]:
    return [c for c in fake.calls if any(word in a for a in c)]


# rebuild_and_swap -------------------------------------------------------


def test_swap_order(tmp_path):
    conda, fake = fake_conda()
    out = rebuild_and_swap(
        conda, "sci313", SPEC_PIP, tmp_path,
        installed={"sci313"}, new_version=False,
    )
    assert out.kind == "rebuilt"
    assert out.result is None
    create, remove, clone, pip, remove_new = fake.calls
    assert create[:3] == list(CREATE)
    assert create[create.index("-n") + 1] == "sci313__new"
    assert remove == RM_OLD
    assert clone == CLONE_CALL
    assert pip == PIP_CALL
    assert remove_new == RM_NEW
    assert list(tmp_path.iterdir()) == []


def test_swap_without_pip_entries_skips_pip(tmp_path):
    conda, fake = fake_conda()
    out = rebuild_and_swap(
        conda, "sci313", "name: sci313\ndependencies:\n  - python\n",
        tmp_path, installed={"sci313"}, new_version=False,
    )
    assert out.kind == "rebuilt"
    assert fake.calls[1:] == [RM_OLD, CLONE_CALL, RM_NEW]
    assert not [c for c in fake.calls if tuple(c[:2]) == PIP]


def test_stray_new_discarded(tmp_path):
    conda, fake = fake_conda()
    out = rebuild_and_swap(
        conda, "sci313", "name: sci313\n", tmp_path,
        installed={"sci313__new"}, new_version=False,
    )
    assert out.kind == "created"
    assert fake.calls[0] == RM_NEW
    assert fake.calls[1][:3] == list(CREATE)
    assert fake.calls[2:] == [CLONE_CALL, RM_NEW]


def test_failure_keeps_old(tmp_path):
    conda, fake = fake_conda(create=fail("solver: nothing provides x"))
    out = rebuild_and_swap(
        conda, "sci313", "name: sci313\n", tmp_path,
        installed={"sci313"}, new_version=False,
    )
    assert out.kind == "failed"
    assert "nothing provides" in out.result.stderr
    assert RM_OLD not in fake.calls
    assert RM_NEW in fake.calls
    assert CLONE_CALL not in fake.calls


def test_old_remove_failure_keeps_new(tmp_path):
    conda, fake = fake_conda(
        extra=[(tuple(RM_OLD), fail("busy"))]
    )
    out = rebuild_and_swap(
        conda, "sci313", "name: sci313\n", tmp_path,
        installed={"sci313"}, new_version=False,
    )
    assert out.kind == "failed"
    assert not out.old_removed
    assert len(fake.calls) == 2
    assert fake.calls[0][:3] == list(CREATE)
    assert fake.calls[1] == RM_OLD
    assert "busy" in out.result.stderr
    assert "the new build was kept in sci313__new" in out.result.stderr


def test_clone_failure_reports_removed_old(tmp_path):
    conda, fake = fake_conda(extra=[(CLONE, fail("clone broke"))])
    out = rebuild_and_swap(
        conda, "sci313", SPEC_PIP, tmp_path,
        installed={"sci313"}, new_version=False,
    )
    assert out.kind == "failed"
    assert out.old_removed
    assert fake.calls[0][:3] == list(CREATE)
    # The partial clone is removed; the good build is kept.
    assert fake.calls[1:] == [RM_OLD, CLONE_CALL, RM_OLD]
    assert "clone broke" in out.result.stderr
    assert (
        "sci313 was removed; the new build is in sci313__new"
        in out.result.stderr
    )


def test_clone_failure_on_new_env(tmp_path):
    conda, fake = fake_conda(extra=[(CLONE, fail("clone broke"))])
    out = rebuild_and_swap(
        conda, "sci313", SPEC_PIP, tmp_path,
        installed=set(), new_version=False,
    )
    assert out.kind == "failed"
    assert not out.old_removed
    assert fake.calls[1:] == [CLONE_CALL, RM_OLD]
    assert "the new build is in sci313__new" in out.result.stderr
    assert "was removed" not in out.result.stderr


def test_clone_failure_ignores_cleanup_failure(tmp_path):
    conda, fake = fake_conda(
        extra=[(CLONE, fail("clone broke")),
               (tuple(RM_OLD), lambda argv: (
                   ok() if fake.calls.count(RM_OLD) == 1 else fail("gone")))]
    )
    out = rebuild_and_swap(
        conda, "sci313", SPEC_PIP, tmp_path,
        installed={"sci313"}, new_version=False,
    )
    assert out.kind == "failed"
    assert "clone broke" in out.result.stderr
    assert "gone" not in out.result.stderr


def test_pip_failure_keeps_new(tmp_path):
    conda, fake = fake_conda(extra=[(PIP, fail("pip broke"))])
    out = rebuild_and_swap(
        conda, "sci313", SPEC_PIP, tmp_path,
        installed={"sci313"}, new_version=False,
    )
    assert out.kind == "failed"
    assert out.old_removed
    assert fake.calls[1:] == [RM_OLD, CLONE_CALL, PIP_CALL]
    assert RM_NEW not in fake.calls
    assert "pip broke" in out.result.stderr
    assert (
        "sci313 is missing its pip packages; the complete build is in "
        "sci313__new" in out.result.stderr
    )


def test_new_removal_failure_still_succeeds(tmp_path):
    conda, fake = fake_conda(extra=[(tuple(RM_NEW), fail("busy"))])
    out = rebuild_and_swap(
        conda, "sci313", SPEC_PIP, tmp_path,
        installed={"sci313"}, new_version=False,
    )
    assert out.kind == "rebuilt"
    assert out.result is None
    assert fake.calls[-1] == RM_NEW


# run_sync without git ---------------------------------------------------


def test_new_version_unavailable(tmp_path):
    write_tree(tmp_path / "repo", policy_text(newer=1))

    def create(argv):
        return fail("no python 3.14") if "dev314__new" in argv else ok()

    conda, fake = fake_conda(installed=["dev313", "sci313"], create=create)
    report = sync(tmp_path, conda)
    assert report.unavailable == ["dev314"]
    assert report.ok
    assert report.rebuilt == ["dev313", "sci313"]
    assert report.created == ["sci314"]


def test_failed_build_with_stray_new_is_failed(tmp_path):
    """A stray ``__new`` shows the version was built here before."""
    write_tree(tmp_path / "repo", policy_text(newer=1))

    def create(argv):
        return fail("solver") if "dev314__new" in argv else ok()

    conda, _ = fake_conda(installed=["dev313", "sci313", "dev314__new"],
                          create=create)
    report = sync(tmp_path, conda)
    assert report.unavailable == []
    assert [f.env for f in report.failed] == ["dev314"]


def test_failure_on_installed_env_fails_run(tmp_path, repo):
    def create(argv):
        return fail("boom") if "dev313__new" in argv else ok()

    conda, _ = fake_conda(installed=["dev313"], create=create)
    report = sync(tmp_path, conda)
    assert [f.env for f in report.failed] == ["dev313"]
    assert not report.ok
    assert report.created == ["sci313"]
    # The old env still exists and is snapshotted.
    assert (repo / snapshot_relpath("dev", "3.13", "osx-arm64")).exists()


def test_clone_failure_not_snapshotted(tmp_path, repo):
    conda, fake = fake_conda(
        installed=["dev313", "sci313"],
        extra=[(CLONE + ("-y", "-n", "sci313"), fail("nope"))],
    )
    report = sync(tmp_path, conda)
    (failure,) = report.failed
    assert failure.env == "sci313"
    assert "sci313 was removed; the new build is in sci313__new" in (
        failure.tail
    )
    assert ["conda", "env", "export", "-n", "sci313", "--no-builds"] not in (
        fake.calls
    )
    assert report.rebuilt == ["dev313"]


def test_pip_failure_not_snapshotted(tmp_path, repo):
    (repo / "envs/sci/sciXYY-resources-template.yml").write_text(
        "dependencies:\n  - pip\n  - pip:\n    - six\n"
    )
    conda, fake = fake_conda(
        installed=["dev313", "sci313"],
        extra=[(PIP + ("-n", "sci313"), fail("pip broke"))],
    )
    report = sync(tmp_path, conda)
    (failure,) = report.failed
    assert failure.env == "sci313"
    assert "sci313 is missing its pip packages" in failure.tail
    assert ["conda", "env", "export", "-n", "sci313", "--no-builds"] not in (
        fake.calls
    )
    assert RM_NEW not in fake.calls
    assert report.rebuilt == ["dev313"]


def test_missing_template_does_not_stop_builds(tmp_path, repo):
    (repo / "envs/sci/sciXYY-resources-template.yml").unlink()
    (repo / "policy.yml").write_text(policy_text(newer=1))
    conda, fake = fake_conda(platform="linux-64")
    report = sync(tmp_path, conda)
    assert report.created == ["dev313", "dev314"]
    assert [(f.env, f.command) for f in report.failed] == [
        ("sci313", "render sci313"),
        ("sci314", "render sci314"),
    ]
    assert not report.ok
    for version in ("3.13", "3.14"):
        assert (repo / snapshot_relpath("dev", version, "linux-64")).exists()
    assert fake.calls[-1] == CLEAN


def test_snapshots_written(tmp_path, repo):
    conda, _ = fake_conda(platform="linux-64")
    report = sync(tmp_path, conda)
    assert report.created == ["dev313", "sci313"]
    for level in ("dev", "sci"):
        snap = repo / snapshot_relpath(level, "3.13", "linux-64")
        text = snap.read_text()
        assert f"name: {level}313\n" in text
        assert "prefix:" not in text


def test_legacy_removed_only_on_osx(tmp_path, repo):
    conda, _ = fake_conda(platform="linux-64")
    sync(tmp_path, conda)
    assert all((repo / rel).exists() for rel in LEGACY)

    conda, _ = fake_conda(platform="osx-arm64")
    sync(tmp_path, conda)
    assert not any((repo / rel).exists() for rel in LEGACY)


def test_unowned_envs_untouched(tmp_path, repo):
    conda, fake = fake_conda(installed=["dev313-old", "py313", "tbms311"])
    sync(tmp_path, conda, answers={"archive": True,
                                   "remove_archived": True})
    for name in ("dev313-old", "py313", "tbms311"):
        assert not mentions(fake, name)


def test_out_of_window_skipped_when_unattended(tmp_path, repo):
    plain = repo / snapshot_relpath("sci", "3.10", "osx-arm64")
    plain.write_text("old\n")
    conda, fake = fake_conda(installed=["sci310"])
    report = sync(tmp_path, conda)
    assert report.skipped == ["archive sci310"]
    assert plain.read_text() == "old\n"
    assert not (
        repo / snapshot_relpath("sci", "3.10", "osx-arm64", archived=True)
    ).exists()
    assert not mentions(fake, "sci310")


def test_archive_and_remove(tmp_path, repo):
    plain = repo / snapshot_relpath("sci", "3.10", "osx-arm64")
    archived = repo / snapshot_relpath("sci", "3.10", "osx-arm64", True)
    plain.write_text("old\n")
    conda, fake = fake_conda(installed=["sci310"])
    report = sync(
        tmp_path, conda,
        answers={"archive": True, "remove_archived": True},
    )
    assert archived.exists()
    assert "name: sci310\n" in archived.read_text()
    assert not plain.exists()
    assert ["conda", "env", "remove", "-y", "-n", "sci310"] in fake.calls
    assert report.archived == ["sci310"]
    assert report.removed == ["sci310"]


def test_archive_kept_env_asks_remove(tmp_path, repo):
    conda, fake = fake_conda(installed=["sci310"])
    report = sync(tmp_path, conda, answers={"archive": True})
    assert report.archived == ["sci310"]
    assert report.skipped == ["remove sci310"]
    assert ["conda", "env", "remove", "-y", "-n", "sci310"] not in fake.calls


def test_archive_snapshot_without_env(tmp_path, repo):
    plain = repo / snapshot_relpath("dev", "3.11", "osx-arm64")
    plain.write_text("old\n")
    other = repo / snapshot_relpath("dev", "3.11", "linux-64")
    other.write_text("other\n")
    conda, fake = fake_conda()
    report = sync(tmp_path, conda, answers={"archive": True})
    archived = repo / snapshot_relpath("dev", "3.11", "osx-arm64", True)
    assert archived.read_text() == "old\n"
    assert not plain.exists()
    assert other.read_text() == "other\n"
    assert report.archived == ["dev311"]
    assert not mentions(fake, "dev311")


def test_base_update_skipped_and_applied(tmp_path, repo):
    update = ["conda", "update", "-n", "base", "-y", "conda", "mamba"]
    conda, fake = fake_conda(updates=["conda"])
    report = sync(tmp_path, conda)
    assert report.skipped == ["update base (conda)"]
    assert update not in fake.calls

    conda, fake = fake_conda(updates=["conda"])
    report = sync(tmp_path, conda, answers={"update_base": True})
    assert report.skipped == []
    assert update in fake.calls


def test_base_python_mismatch_note(tmp_path, repo):
    conda, _ = fake_conda()
    report = sync(tmp_path, conda, base_python="3.12")
    assert any("3.12" in n and "3.13" in n for n in report.notes)
    conda, _ = fake_conda()
    assert sync(tmp_path, conda, base_python="3.13").notes == []


def test_clean_runs_once(tmp_path, repo):
    conda, fake = fake_conda()
    sync(tmp_path, conda)
    assert fake.calls.count(CLEAN) == 1
    last_create = max(
        i for i, c in enumerate(fake.calls) if c[:3] == list(CREATE)
    )
    assert fake.calls.index(CLEAN) > last_create
    assert fake.calls[-1] == CLEAN


def test_clean_failure_is_note(tmp_path, repo):
    conda, _ = fake_conda(extra=[(("conda", "clean"), fail("disk"))])
    report = sync(tmp_path, conda)
    assert report.ok
    assert any("clean" in n for n in report.notes)


# run_sync with git ------------------------------------------------------


@pytest.fixture
def isolated_git(monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def sh(*args: str, cwd: Path | None = None) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return proc.stdout


NOREPLY = "1+tester@users.noreply.github.com"


def configure(repo: Path, email: str = NOREPLY) -> None:
    sh("config", "user.name", "Test", cwd=repo)
    sh("config", "user.email", email, cwd=repo)
    sh("config", "commit.gpgsign", "false", cwd=repo)


@pytest.fixture
def origin(tmp_path, isolated_git):
    bare = tmp_path / "origin.git"
    sh("init", "-q", "--bare", "-b", "develop", str(bare))
    seed = tmp_path / "seed"
    seed.mkdir()
    sh("init", "-q", "-b", "develop", cwd=seed)
    configure(seed)
    write_tree(seed, policy_text())
    sh("add", "-A", cwd=seed)
    sh("commit", "-q", "-m", "seed", cwd=seed)
    sh("remote", "add", "origin", str(bare), cwd=seed)
    sh("push", "-q", "origin", "develop", cwd=seed)
    return bare


@pytest.fixture
def checkout(origin, tmp_path):
    dest = tmp_path / "checkout"
    sh("clone", "-q", str(origin), str(dest))
    configure(dest)
    return dest


BRANCH = branch_name("tester", "linux-64", "pi1", TODAY)


def test_with_git_no_hostname(tmp_path, origin, checkout, monkeypatch):
    monkeypatch.setattr(socket, "gethostname", lambda: "example-host")
    conda, _ = fake_conda(platform="linux-64")
    git = Git(subprocess_runner, checkout)
    before = sh("status", "--porcelain", cwd=checkout)
    report = sync(tmp_path, conda, git=git, repo=checkout)
    assert report.ok
    assert sh("rev-parse", "--verify", BRANCH, cwd=origin).strip()
    log = sh("log", "-p", "--all", cwd=origin)
    assert "chore(envs): update snapshots on linux-64 host pi1" in log
    assert "dev313-resources-linux-64.yml" in log
    assert "example-host" not in log
    assert HOME not in log
    assert sh("status", "--porcelain", cwd=checkout) == before
    assert (tmp_path / "state" / "last-branch").read_text().strip() == BRANCH
    assert sh("worktree", "list", "--porcelain", cwd=checkout).count(
        "worktree "
    ) == 1


@pytest.mark.parametrize("email", ["tester@example.com", None])
def test_commit_needs_noreply_email(tmp_path, origin, checkout, email):
    if email is None:
        sh("config", "--unset", "user.email", cwd=checkout)
    else:
        sh("config", "user.email", email, cwd=checkout)
    conda, _ = fake_conda(platform="linux-64")
    git = Git(subprocess_runner, checkout)
    report = sync(tmp_path, conda, git=git, repo=checkout)
    assert not report.ok
    (failure,) = report.failed
    assert failure.env == "git"
    assert "users.noreply.github.com" in failure.tail
    assert "deploy/README.md" in failure.tail
    if email:
        assert email not in report.text(HOME)
    # Nothing committed: the branch, if made, still sits on develop.
    if sh("branch", "--list", BRANCH, cwd=checkout).strip():
        assert sh("rev-parse", BRANCH, cwd=checkout) == sh(
            "rev-parse", "origin/develop", cwd=checkout
        )
    assert not (tmp_path / "state" / "last-branch").exists()
    assert not sh("branch", "--list", BRANCH, cwd=origin).strip()


def test_worktree_removal_failure_is_note(tmp_path, origin, checkout,
                                          monkeypatch):
    conda, _ = fake_conda(platform="linux-64")
    git = Git(subprocess_runner, checkout)
    real = git.remove_worktree

    def broken(path):
        real(path)
        raise GitError("git worktree failed: locked")

    monkeypatch.setattr(git, "remove_worktree", broken)
    report = sync(tmp_path, conda, git=git, repo=checkout)
    assert report.ok
    assert report.created == ["dev313", "sci313"]
    assert any("locked" in n for n in report.notes)
    assert sh("rev-parse", "--verify", BRANCH, cwd=origin).strip()


def test_push_failure(tmp_path, origin, checkout):
    sh("config", "remote.origin.pushurl", str(tmp_path / "gone.git"),
       cwd=checkout)
    conda, _ = fake_conda(platform="linux-64")
    git = Git(subprocess_runner, checkout)
    report = sync(tmp_path, conda, git=git, repo=checkout)
    assert not report.ok
    assert [f.env for f in report.failed] == ["git"]
    subject = sh("log", "-1", "--format=%s", BRANCH, cwd=checkout)
    assert subject.strip() == (
        "chore(envs): update snapshots on linux-64 host pi1"
    )
    assert not subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", BRANCH],
        cwd=origin, capture_output=True,
    ).returncode == 0


def test_no_push_option(tmp_path, origin, checkout):
    conda, _ = fake_conda(platform="linux-64")
    git = Git(subprocess_runner, checkout)
    report = sync(tmp_path, conda, git=git, repo=checkout,
                  opts=SyncOptions(push=False))
    assert report.ok
    assert sh("rev-parse", "--verify", BRANCH, cwd=checkout).strip()
    assert (tmp_path / "state" / "last-branch").read_text().strip() == BRANCH


def test_missing_template_with_git(tmp_path, origin, checkout):
    sh("rm", "-q", "envs/sci/sciXYY-resources-template.yml", cwd=checkout)
    sh("commit", "-q", "-m", "drop sci", cwd=checkout)
    sh("push", "-q", "origin", "develop", cwd=checkout)
    conda, _ = fake_conda(platform="linux-64")
    git = Git(subprocess_runner, checkout)
    report = sync(tmp_path, conda, git=git, repo=checkout)
    assert [f.env for f in report.failed] == ["sci313"]
    assert report.created == ["dev313"]
    log = sh("log", "-p", BRANCH, cwd=origin)
    assert "dev313-resources-linux-64.yml" in log
    assert "render sci313" in log


# active environment -----------------------------------------------------


@pytest.mark.parametrize(
    "environ",
    [
        {"CONDA_PREFIX": f"{HOME}/mf/envs/dev313"},
        {"CONDA_DEFAULT_ENV": "dev313"},
    ],
)
def test_active_owned_env_not_rebuilt(tmp_path, repo, environ):
    conda, fake = fake_conda(installed=["dev313", "sci313"])
    report = sync(tmp_path, conda, environ=environ)
    assert not mentions(fake, "dev313__new")
    assert ["conda", "env", "remove", "-y", "-n", "dev313"] not in fake.calls
    (failure,) = report.failed
    assert failure.env == "dev313"
    assert "conda deactivate" in failure.tail
    assert HOME not in failure.tail
    assert report.rebuilt == ["sci313"]
    # The untouched old env is still snapshotted.
    assert (repo / snapshot_relpath("dev", "3.13", "osx-arm64")).exists()


def test_active_unowned_env_ignored(tmp_path, repo):
    conda, _ = fake_conda(installed=["dev313", "sci313"])
    environ = {
        "CONDA_PREFIX": f"{HOME}/mf/envs/esb312",
        "CONDA_DEFAULT_ENV": "esb312",
    }
    report = sync(tmp_path, conda, environ=environ)
    assert report.ok
    assert report.rebuilt == ["dev313", "sci313"]


def test_active_envs_helper():
    from condaenvs.sync import active_envs

    assert active_envs({}) == set()
    assert active_envs(
        {"CONDA_PREFIX": "/x/envs/dev313", "CONDA_DEFAULT_ENV": "dev313"}
    ) == {"dev313"}
    assert active_envs({"CONDA_PREFIX": "/x/mf/", "CONDA_DEFAULT_ENV": "base"}
                       ) == {"mf", "base"}
