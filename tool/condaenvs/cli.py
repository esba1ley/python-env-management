"""Command-line interface: ``status``, ``render``, ``sync``, ``push``."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from condaenvs.conda import Conda, CondaError
from condaenvs.decisions import Decider
from condaenvs.gitops import Git, GitError
from condaenvs.hostid import (
    load_or_create_host_id,
    set_host_id,
    validate_host_id,
)
from condaenvs.lock import LockHeld
from condaenvs.naming import env_name, parse_env_name
from condaenvs.paths import config_dir, state_dir
from condaenvs.policy import (
    Policy,
    PolicyError,
    calendar_primary,
    parse_policy,
    window,
)
from condaenvs.render import dump_yaml, render_spec
from condaenvs.report import scrub
from condaenvs.runner import Result, subprocess_runner
from condaenvs.sync import (
    SyncOptions,
    _out_of_window,
    active_envs,
    run_sync,
)

_REPO = Path(__file__).resolve().parents[2]
_DECISION_FLAGS = (
    ("archive", "--archive"),
    ("remove_archived", "--remove-archived"),
    ("update_base", "--update-base"),
)

__all__ = ["Result", "main"]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="condaenvs", description="Manage standard conda environments."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="show what a sync would do")
    render = sub.add_parser("render", help="print a rendered env spec")
    render.add_argument("env")
    sync = sub.add_parser("sync", help="rebuild, snapshot and deliver")
    sync.add_argument("--unattended", action="store_true")
    sync.add_argument("--archive", action="store_true")
    sync.add_argument("--remove-archived", action="store_true")
    sync.add_argument("--update-base", action="store_true")
    sync.add_argument("--no-git", action="store_true")
    sync.add_argument("--no-push", action="store_true")
    sub.add_parser("push", help="push the last run's branch")
    host = sub.add_parser("host-id", help="show or set this host's ID")
    host.add_argument("--set", dest="alias", metavar="ALIAS")
    return parser


def _err(message: str) -> None:
    print(message, file=sys.stderr)


def _conda() -> Conda:
    base = os.environ.get("CONDAENVS_BASE") or sys.prefix
    return Conda(subprocess_runner, Path(base))


def _ask(prompt: str) -> bool:
    """Ask a yes/no question; end of input means no."""
    try:
        answer = input(f"{prompt} [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")


def _host_id() -> str:
    """Return the host ID, raising ``ValueError`` naming the file."""
    path = config_dir() / "host-id"
    try:
        return load_or_create_host_id(path)
    except ValueError as exc:
        raise ValueError(
            f"{exc} (stored in {path}); fix it with "
            "`condaenvs host-id --set ALIAS`"
        ) from exc


def _cmd_render(args: argparse.Namespace) -> int:
    policy = parse_policy((_REPO / "policy.yml").read_text())
    parsed = parse_env_name(args.env, policy.levels)
    if parsed is None:
        _err(
            f"{args.env!r} is not an owned environment name "
            f"(levels: {', '.join(policy.levels)}; e.g. "
            f"{env_name(policy.levels[0], policy.primary)})"
        )
        return 2
    level, version = parsed
    spec = render_spec(
        lambda rel: (_REPO / rel).read_text(), policy.levels, level, version
    )
    print(dump_yaml(spec), end="")
    return 0


def _cmd_host_id(args: argparse.Namespace) -> int:
    path = config_dir() / "host-id"
    if args.alias is not None:
        try:
            validate_host_id(args.alias)
        except ValueError as exc:
            _err(str(exc))
            return 2
        print(set_host_id(path, args.alias))
        return 0
    try:
        print(_host_id())
    except ValueError as exc:
        _err(str(exc))
        return 1
    return 0


def _cmd_push(_args: argparse.Namespace) -> int:
    marker = state_dir() / "last-branch"
    branch = marker.read_text().strip() if marker.exists() else ""
    if not branch:
        _err(f"no branch to push ({marker} is missing or empty)")
        return 1
    home = str(Path.home())
    result = Git(subprocess_runner, _REPO).push(branch)
    if not result.ok:
        _err(scrub((result.stderr or result.stdout).strip(), home))
        return 1
    print(f"pushed {branch}")
    return 0


def _on_sigterm(signum: int, _frame: object) -> None:
    """Turn SIGTERM into ``SystemExit`` so ``finally`` blocks run."""
    raise SystemExit(128 + signum)


def _cmd_sync(args: argparse.Namespace) -> int:
    previous = signal.signal(signal.SIGTERM, _on_sigterm)
    try:
        return _sync(args)
    finally:
        signal.signal(signal.SIGTERM, previous)


def _sync(args: argparse.Namespace) -> int:
    answers = {
        key: True for key, flag in _DECISION_FLAGS
        if getattr(args, key)
    }
    home = str(Path.home())
    try:
        host_id = _host_id()
        decider = Decider(
            answers,
            unattended=args.unattended,
            interactive=sys.stdin.isatty(),
            ask=_ask,
        )
        git = None if args.no_git else Git(subprocess_runner, _REPO)
        report = run_sync(
            repo=_REPO,
            conda=_conda(),
            git=git,
            decider=decider,
            host_id=host_id,
            today=date.today(),
            home=home,
            state=state_dir(),
            opts=SyncOptions(
                use_git=not args.no_git,
                push=not args.no_push,
                unattended=args.unattended,
            ),
        )
    except LockHeld as exc:
        _err(scrub(f"another sync is running: {exc}", home))
        return 3
    except ValueError as exc:  # includes PolicyError, JSONDecodeError
        _err(scrub(str(exc), home))
        return 1
    except (CondaError, GitError) as exc:
        _err(scrub(str(exc), home))
        return 1
    except KeyboardInterrupt:
        _err("interrupted")
        return 1
    except (KeyError, OSError, AttributeError, EOFError) as exc:
        _err(scrub(f"sync failed: {type(exc).__name__}: {exc}", home))
        return 1
    text = report.text(home)
    if text:
        print(text)
    return 0 if report.ok else 1


def _read_policy(git: Git) -> tuple[Policy, str]:
    """Read the policy from ``origin/develop`` if present, else disk."""
    try:
        if git.has_ref("origin/develop"):
            return parse_policy(git.show("policy.yml")), "origin/develop"
    except GitError:
        pass
    return parse_policy((_REPO / "policy.yml").read_text()), "checkout"


def _cmd_status(_args: argparse.Namespace) -> int:
    home = str(Path.home())
    git = Git(subprocess_runner, _REPO)
    conda = _conda()
    try:
        host_id = _host_id()
        policy, source = _read_policy(git)
        versions = window(policy)
        platform = conda.platform()
        installed = conda.env_names()
    except (ValueError, CondaError, GitError) as exc:
        _err(scrub(str(exc), home))
        return 1
    owned = sorted(
        n for n in installed if parse_env_name(n, policy.levels)
    )
    wanted = [
        env_name(lv, v) for v in versions for lv in policy.levels
    ]
    create = [n for n in wanted if n not in installed]
    pending = [
        env_name(lv, v)
        for lv, v in _out_of_window(
            policy, versions, _REPO, platform, set(installed)
        )
    ]
    print(f"Host ID:   {host_id}")
    print(f"Platform:  {platform}")
    print(f"Policy:    read from {source}")
    print(f"Primary:   {policy.primary}")
    print(f"Window:    {', '.join(versions)}")
    calendar = calendar_primary(date.today())
    if calendar != policy.primary:
        print(
            f"Warning:   the PEP 602 calendar implies primary {calendar}, "
            f"but policy.yml says {policy.primary}"
        )
    for name in sorted(active_envs(os.environ)):
        if parse_env_name(name, policy.levels):
            print(
                f"Warning:   {name} is the active conda environment; sync "
                "will not rebuild it. Run `conda deactivate` (or use a "
                "shell with base or no environment active) first"
            )
    _show("Installed (owned)", owned)
    _show("Sync would create", create)
    _show("Out of window, pending archive", pending)
    try:
        updates = conda.base_updates()
    except (CondaError, ValueError) as exc:
        print(f"Base updates: could not check ({scrub(str(exc), home)})")
    else:
        _show("Pending base updates", updates)
    try:
        if git.has_ref("origin/develop") and git.tool_behind():
            print("Note:      tool code differs from origin/develop")
    except GitError:
        pass
    return 0


def _show(title: str, items: Sequence[str]) -> None:
    print(f"{title}: {', '.join(items) if items else '(none)'}")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line.

    Parameters
    ----------
    argv : sequence of str, optional
        Arguments after the program name; defaults to ``sys.argv[1:]``.

    Returns
    -------
    int
        Exit status: 0 success, 1 failure, 2 usage error, 3 lock held.
    """
    parser = _parser()
    try:
        args = parser.parse_args(argv)
        if args.command == "sync" and args.unattended and any(
            getattr(args, key) for key, _ in _DECISION_FLAGS
        ):
            parser.error(
                "--unattended cannot be combined with decision flags"
            )
    except SystemExit as exc:  # argparse usage errors and --help
        return exc.code if isinstance(exc.code, int) else 2
    try:
        return {
            "status": _cmd_status,
            "render": _cmd_render,
            "sync": _cmd_sync,
            "push": _cmd_push,
            "host-id": _cmd_host_id,
        }[args.command](args)
    except PolicyError as exc:
        _err(scrub(str(exc), str(Path.home())))
        return 1
