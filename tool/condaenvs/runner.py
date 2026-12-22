"""Run external commands and capture their result."""

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class Result:
    """Outcome of one command.

    Parameters
    ----------
    args : tuple of str
        The command line that ran.
    returncode : int
        Process exit status.
    stdout : str
        Captured standard output.
    stderr : str
        Captured standard error.
    """

    args: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        """Report whether the command exited with status 0."""
        return self.returncode == 0


class Runner(Protocol):
    """Callable that runs a command line and returns its ``Result``."""

    def __call__(
        self, args: Sequence[str], *, cwd: Path | None = None
    ) -> Result:
        """Run ``args`` in ``cwd`` and return the ``Result``."""
        ...


def subprocess_runner(
    args: Sequence[str], *, cwd: Path | None = None
) -> Result:
    """Run a command with `subprocess`; never raise on a non-zero exit.

    Parameters
    ----------
    args : sequence of str
        Command and arguments.
    cwd : pathlib.Path, optional
        Working directory.

    Returns
    -------
    Result
        Exit status and captured output.
    """
    proc = subprocess.run(
        list(args), cwd=cwd, capture_output=True, text=True, check=False
    )
    return Result(tuple(args), proc.returncode, proc.stdout, proc.stderr)
