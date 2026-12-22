"""Tests for the git client, using real git inside ``tmp_path``."""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from condaenvs.gitops import Git, GitError
from condaenvs.runner import Result, subprocess_runner

BRANCH = "ft/tester/snapshots-linux-abc-2026-12"


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch):
    """Keep the user's global and system git config out of the tests."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def sh(*args: str, cwd: Path | None = None) -> str:
    """Run git and return stdout, raising on failure."""
    proc = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return proc.stdout


def configure(repo: Path) -> None:
    """Set repo-local identity and disable signing."""
    sh("config", "user.name", "Test", cwd=repo)
    sh("config", "user.email", "test@example.invalid", cwd=repo)
    sh("config", "commit.gpgsign", "false", cwd=repo)


def clone(origin: Path, dest: Path) -> Path:
    """Clone ``origin`` into ``dest`` and configure it."""
    sh("clone", "-q", str(origin), str(dest))
    configure(dest)
    return dest


@pytest.fixture
def origin(tmp_path):
    """Bare origin whose ``develop`` holds a policy and one env file."""
    bare = tmp_path / "origin.git"
    sh("init", "-q", "--bare", "-b", "develop", str(bare))
    seed = tmp_path / "seed"
    seed.mkdir()
    sh("init", "-q", "-b", "develop", cwd=seed)
    configure(seed)
    (seed / "policy.yml").write_text("v1\n")
    (seed / "envs" / "dev").mkdir(parents=True)
    (seed / "envs" / "dev" / "x.yml").write_text("x\n")
    (seed / "tool").mkdir()
    (seed / "tool" / "t.py").write_text("t\n")
    sh("add", "-A", cwd=seed)
    sh("commit", "-q", "-m", "seed", cwd=seed)
    sh("remote", "add", "origin", str(bare), cwd=seed)
    sh("push", "-q", "origin", "develop", cwd=seed)
    return bare


@pytest.fixture
def checkout(origin, tmp_path):
    """Clone origin as the host checkout, on ``develop``."""
    return clone(origin, tmp_path / "checkout")


@pytest.fixture
def other(origin, tmp_path):
    """Clone origin a second time, to push changes from."""
    return clone(origin, tmp_path / "other")


@pytest.fixture
def git(checkout):
    return Git(subprocess_runner, checkout)


def push_change(other: Path, rel: str, text: str) -> None:
    """Commit ``text`` at ``rel`` in ``other`` and push to develop."""
    target = other / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    sh("add", "-A", cwd=other)
    sh("commit", "-q", "-m", "change", cwd=other)
    sh("push", "-q", "origin", "develop", cwd=other)


def deliver(git: Git, tmp_path: Path, name: str, text: str) -> bool:
    """Run one open/commit/push/remove cycle."""
    wt = tmp_path / name
    git.open_worktree(wt, BRANCH)
    try:
        (wt / "snap.yml").write_text(text)
        changed = git.commit(wt, ["snap.yml"], "chore: snap")
        assert git.push(BRANCH).ok
    finally:
        git.remove_worktree(wt)
    return changed


def test_show_reads_origin_develop(git, checkout, other):
    push_change(other, "policy.yml", "v2\n")
    git.fetch()
    assert git.show("policy.yml") == "v2\n"
    assert (checkout / "policy.yml").read_text() == "v1\n"


def test_has_ref(git):
    assert git.has_ref("origin/develop")
    assert not git.has_ref("origin/nope")


def test_checkout_untouched(git, checkout, tmp_path):
    sh("checkout", "-q", "-b", "mine", cwd=checkout)
    (checkout / "policy.yml").write_text("edited\n")
    (checkout / "staged.txt").write_text("s\n")
    sh("add", "staged.txt", cwd=checkout)
    before = (
        sh("status", "--porcelain", cwd=checkout),
        sh("rev-parse", "HEAD", cwd=checkout),
        (checkout / "policy.yml").read_text(),
        (checkout / "staged.txt").read_text(),
    )
    assert deliver(git, tmp_path, "wt", "a\n")
    after = (
        sh("status", "--porcelain", cwd=checkout),
        sh("rev-parse", "HEAD", cwd=checkout),
        (checkout / "policy.yml").read_text(),
        (checkout / "staged.txt").read_text(),
    )
    assert before == after
    assert not (tmp_path / "wt").exists()


def test_commit_nothing_changed(git, tmp_path):
    wt = tmp_path / "wt"
    git.open_worktree(wt, BRANCH)
    try:
        tip = sh("rev-parse", "HEAD", cwd=wt)
        assert git.commit(wt, ["policy.yml"], "chore: none") is False
        assert sh("rev-parse", "HEAD", cwd=wt) == tip
    finally:
        git.remove_worktree(wt)


def test_second_run_same_month(git, checkout, origin, tmp_path):
    assert deliver(git, tmp_path, "wt1", "one\n")
    tip1 = sh("rev-parse", BRANCH, cwd=origin).strip()

    sh("branch", "-D", BRANCH, cwd=checkout)
    git.fetch()
    assert deliver(git, tmp_path, "wt2", "two\n")
    tip2 = sh("rev-parse", BRANCH, cwd=origin).strip()
    assert tip1 != tip2
    sh("merge-base", "--is-ancestor", tip1, tip2, cwd=origin)

    sh("branch", "-D", BRANCH, cwd=checkout)
    sh("push", "-q", "origin", "--delete", BRANCH, cwd=checkout)
    git.fetch()
    assert deliver(git, tmp_path, "wt3", "three\n")
    assert sh("rev-parse", BRANCH, cwd=origin).strip()


def test_existing_local_branch_reused_not_reset(git, checkout, origin,
                                                tmp_path):
    assert deliver(git, tmp_path, "wt1", "one\n")
    tip1 = sh("rev-parse", BRANCH, cwd=origin).strip()
    # An unpushed local commit: a reset to origin/<branch> would drop it.
    wt = tmp_path / "local"
    git.open_worktree(wt, BRANCH)
    try:
        (wt / "local.yml").write_text("local\n")
        assert git.commit(wt, ["local.yml"], "chore: local")
    finally:
        git.remove_worktree(wt)
    local = sh("rev-parse", BRANCH, cwd=checkout).strip()
    assert local != tip1
    git.fetch()
    assert deliver(git, tmp_path, "wt2", "two\n")
    tip2 = sh("rev-parse", BRANCH, cwd=origin).strip()
    sh("merge-base", "--is-ancestor", tip1, tip2, cwd=origin)
    sh("merge-base", "--is-ancestor", local, tip2, cwd=origin)


@pytest.fixture
def systemp(tmp_path, monkeypatch):
    """Stand-in system temp dir, as ``tempfile.gettempdir`` reports it."""
    root = tmp_path / "systemp"
    root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(root))
    return root


def stale_worktree(checkout: Path, path: Path) -> None:
    """Register a worktree at ``path`` on ``BRANCH``, as a killed run would.

    ``BRANCH`` must already exist locally.
    """
    sh("worktree", "add", "-q", str(path), BRANCH, cwd=checkout)


@pytest.mark.parametrize("dir_present", [True, False])
def test_open_worktree_clears_stale_run(git, checkout, tmp_path, systemp,
                                        dir_present):
    assert deliver(git, tmp_path, "wt1", "one\n")
    stale = systemp / "condaenvs-killed" / "worktree"
    stale.parent.mkdir()
    stale_worktree(checkout, stale)
    if not dir_present:
        shutil.rmtree(stale.parent)
    wt = tmp_path / "wt2"
    git.open_worktree(wt, BRANCH)
    try:
        listing = sh("worktree", "list", "--porcelain", cwd=checkout)
        assert str(stale) not in listing
        assert sh("rev-parse", "--abbrev-ref", "HEAD", cwd=wt).strip() == (
            BRANCH
        )
    finally:
        git.remove_worktree(wt)


def test_open_worktree_leaves_foreign_worktree(git, checkout, tmp_path,
                                               systemp):
    assert deliver(git, tmp_path, "wt1", "one\n")
    mine = tmp_path / "erik-worktree"
    stale_worktree(checkout, mine)
    with pytest.raises(GitError):
        git.open_worktree(tmp_path / "wt2", BRANCH)
    assert mine.is_dir()
    assert str(mine) in sh("worktree", "list", "--porcelain", cwd=checkout)


def test_tool_behind(git, other):
    git.fetch()
    assert git.tool_behind() is False
    push_change(other, "tool/new.py", "n\n")
    git.fetch()
    assert git.tool_behind() is True


def test_push_never_forces():
    calls = []

    def runner(args, *, cwd=None):
        calls.append(list(args))
        return Result(tuple(args), 0, "", "")

    Git(runner, Path("/repo")).push("br")
    (argv,) = calls
    assert argv[-4:] == ["push", "-u", "origin", "br"]
    assert not {"--force", "-f", "--force-with-lease"} & set(argv)
    assert not any(a.startswith("--force") for a in argv)


def test_failure_raises_scrubbed(tmp_path):
    home = str(Path.home())

    def runner(args, *, cwd=None):
        return Result(tuple(args), 128, "", f"fatal: {home}/x bad")

    with pytest.raises(GitError) as exc:
        Git(runner, tmp_path).fetch()
    assert home not in str(exc.value)
