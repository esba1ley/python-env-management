"""Deliver commits through a throwaway worktree, never the host checkout."""

import tempfile
from collections.abc import Sequence
from pathlib import Path

from condaenvs.report import scrub
from condaenvs.runner import Result, Runner


class GitError(RuntimeError):
    """A git command failed unexpectedly."""


class Git:
    """Git operations against one repository through a ``Runner``.

    Parameters
    ----------
    run : Runner
        Command runner.
    repo : pathlib.Path
        The host's checkout; it is only read, never modified.
    """

    def __init__(self, run: Runner, repo: Path) -> None:
        self._run = run
        self._repo = repo

    def _git(
        self, *args: str, where: Path | None = None, ok: Sequence[int] = (0,)
    ) -> Result:
        """Run ``git -C <where or repo> args``; raise on unlisted status."""
        cmd = ("git", "-C", str(where or self._repo), *args)
        result = self._run(cmd)
        if result.returncode not in ok:
            msg = scrub(result.stderr.strip(), str(Path.home()))
            raise GitError(f"git {args[0]} failed: {msg}")
        return result

    def fetch(self) -> None:
        """Fetch and prune ``origin``."""
        self._git("fetch", "--prune", "origin")

    def show(self, path: str, ref: str = "origin/develop") -> str:
        """Return the content of ``path`` at ``ref`` without a checkout."""
        return self._git("show", f"{ref}:{path}").stdout

    def has_ref(self, ref: str) -> bool:
        """Report whether ``ref`` resolves to a commit."""
        result = self._git(
            "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}",
            ok=(0, 1),
        )
        return result.ok

    def open_worktree(self, path: Path, branch: str) -> None:
        """Add a worktree at ``path`` (which must not exist) on ``branch``.

        An existing local branch is checked out; otherwise a new local
        branch starts from ``origin/<branch>``, else from
        ``origin/develop``. An existing branch is never reset.

        A worktree left behind by a killed run (one this tool made, in a
        ``condaenvs-*`` directory of the system temp dir) is removed
        first, so it cannot hold ``branch``; other worktrees are kept.
        """
        self._git("worktree", "prune")
        for stale in self._stale_worktrees(branch):
            self._git("worktree", "remove", "--force", str(stale))
        if self.has_ref(f"refs/heads/{branch}"):
            self._git("worktree", "add", str(path), branch)
        elif self.has_ref(f"refs/remotes/origin/{branch}"):
            self._git(
                "worktree", "add", "-b", branch, str(path),
                f"origin/{branch}",
            )
        else:
            self._git(
                "worktree", "add", "-b", branch, str(path), "origin/develop"
            )

    def _stale_worktrees(self, branch: str) -> list[Path]:
        """Worktrees of earlier runs that have ``branch`` checked out."""
        listing = self._git("worktree", "list", "--porcelain").stdout
        temp = Path(tempfile.gettempdir()).resolve()
        found = []
        for block in listing.split("\n\n"):
            fields = dict(
                line.partition(" ")[::2] for line in block.splitlines()
            )
            if fields.get("branch") != f"refs/heads/{branch}":
                continue
            path = Path(fields.get("worktree", ""))
            scratch = path.parent
            if (
                path.name == "worktree"
                and scratch.name.startswith("condaenvs-")
                and scratch.parent.resolve() == temp
            ):
                found.append(path)
        return found

    def remove_worktree(self, path: Path) -> None:
        """Remove the worktree at ``path``."""
        self._git("worktree", "remove", "--force", str(path))

    def user_email(self, worktree: Path) -> str:
        """Return the effective ``user.email`` in ``worktree``, or ``""``."""
        result = self._git(
            "config", "--get", "user.email", where=worktree, ok=(0, 1)
        )
        return result.stdout.strip()

    def commit(
        self, worktree: Path, paths: Sequence[str], message: str
    ) -> bool:
        """Stage ``paths`` and commit; return False if nothing changed."""
        self._git("add", "-A", "--", *paths, where=worktree)
        staged = self._git(
            "diff", "--cached", "--quiet", where=worktree, ok=(0, 1)
        )
        if staged.ok:
            return False
        self._git("commit", "-q", "-m", message, where=worktree)
        return True

    def push(self, branch: str) -> Result:
        """Push ``branch`` to origin (never forced); return the result."""
        return self._run(
            ("git", "-C", str(self._repo), "push", "-u", "origin", branch)
        )

    def tool_behind(self) -> bool:
        """Report whether ``tool`` or ``bin`` differ from origin/develop."""
        result = self._git(
            "diff", "--quiet", "HEAD", "origin/develop", "--", "tool", "bin",
            ok=(0, 1),
        )
        return result.returncode == 1
