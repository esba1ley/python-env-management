"""Test doubles shared across the test suite."""

from collections.abc import Callable, Sequence
from pathlib import Path

from condaenvs.runner import Result

Rule = tuple[tuple[str, ...], "Result | Callable[[list[str]], Result]"]


class FakeRunner:
    """Scripted stand-in for a ``Runner``.

    Parameters
    ----------
    rules : list of (tuple of str, Result or callable)
        Ordered ``(prefix, response)`` rules.  The first rule whose
        prefix matches the start of the arguments (after the
        executable's directory is stripped) answers the call.  A
        callable receives the stripped argument list and returns a
        ``Result``.

    Attributes
    ----------
    calls : list of list of str
        Every call's stripped arguments, in order.
    """

    def __init__(self, rules: list[Rule]) -> None:
        self.rules = list(rules)
        self.calls: list[list[str]] = []

    def __call__(
        self, args: Sequence[str], *, cwd: Path | None = None
    ) -> Result:
        """Match ``args`` against the rules and record the call."""
        argv = list(args)
        if argv:
            argv[0] = Path(argv[0]).name
        self.calls.append(argv)
        for prefix, response in self.rules:
            if tuple(argv[: len(prefix)]) == prefix:
                if callable(response):
                    return response(argv)
                return response
        raise AssertionError(f"unexpected call: {argv}")


def ok(stdout: str = "", stderr: str = "") -> Result:
    """Build a successful ``Result``."""
    return Result((), 0, stdout, stderr)


def fail(stderr: str = "boom", code: int = 1) -> Result:
    """Build a failed ``Result``."""
    return Result((), code, "", stderr)
