"""The ``sync`` run: rebuild, snapshot, decide, deliver."""

import json
import os
import shutil
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Literal

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from condaenvs.conda import Conda, CondaError
from condaenvs.decisions import Decider
from condaenvs.gitops import Git, GitError
from condaenvs.lock import host_lock
from condaenvs.naming import (
    branch_name,
    env_name,
    parse_env_name,
    snapshot_relpath,
    temp_name,
)
from condaenvs.policy import Policy, parse_policy, window
from condaenvs.render import dump_yaml, render_spec
from condaenvs.report import Failure, Report, scrub
from condaenvs.runner import Result
from condaenvs.snapshot import clean_export

# Build-pinned snapshots from before per-platform names; both were made
# on osx-arm64, so only an osx-arm64 run may retire them.
_LEGACY_PLATFORM = "osx-arm64"
_LEGACY = {
    "envs/dev/dev313-resources.yml": ("dev", "3.13"),
    "envs/sci/sci313-resources.yml": ("sci", "3.13"),
}

_NOREPLY = "@users.noreply.github.com"
_EMAIL_HINT = (
    "not committed: user.email is not a GitHub noreply address "
    f"(*{_NOREPLY}); set it in the checkout with `git config "
    "user.email <id>+<user>@users.noreply.github.com` (see "
    "deploy/README.md) and re-run"
)

_ACTIVE_HINT = (
    "skipped: {name} is the active conda environment, which conda "
    "cannot remove; run `conda deactivate` (or use a shell with base or "
    "no environment active) and re-run"
)

Kind = Literal["rebuilt", "created", "failed", "unavailable"]


@dataclass(frozen=True)
class Outcome:
    """Result of one rebuild-and-swap.

    Parameters
    ----------
    kind : {"rebuilt", "created", "failed", "unavailable"}
        What happened to the environment.
    result : Result or None
        The failing command for ``failed`` and ``unavailable``.
    old_removed : bool
        ``name`` is gone or incomplete and must not be snapshotted: the
        old environment was removed but the new build could not be
        cloned into its place, or the clone lacks its pip packages.
    """

    kind: Kind
    result: Result | None = None
    old_removed: bool = False


@dataclass
class SyncOptions:
    """Switches for one sync run.

    Parameters
    ----------
    use_git : bool
        Deliver through a worktree of ``origin/develop``; otherwise read
        and write the checkout.
    push : bool
        Push the snapshot branch after committing.
    unattended : bool
        Never prompt (applied through the ``Decider``).
    """

    use_git: bool = True
    push: bool = True
    unattended: bool = False


def rebuild_and_swap(
    conda: Conda,
    name: str,
    spec_text: str,
    workdir: Path,
    *,
    installed: set[str],
    new_version: bool,
) -> Outcome:
    """Build ``name`` beside the old one, then swap it in.

    Parameters
    ----------
    conda : Conda
        Conda client.
    name : str
        Owned environment name.
    spec_text : str
        Rendered environment spec (YAML).
    workdir : pathlib.Path
        Directory for the temporary spec file.
    installed : set of str
        Environment names present before this build.
    new_version : bool
        The version is newer than the primary and ``name`` was never
        installed here; a failed build is then ``unavailable``.

    Returns
    -------
    Outcome
        ``rebuilt`` or ``created`` on success. On a failed build the old
        environment is untouched and the partial one removed. If the
        swap itself fails, ``failed`` carries the command that did, and
        the new build is kept under its temporary name (the only build
        known to be good); its stderr says so.

    Notes
    -----
    The swap clones the build with mamba and then reinstalls the spec's
    pip entries: ``conda rename`` fails on packages with a version
    epoch, and a mamba clone drops pip-installed packages.
    """
    tmp = temp_name(name)
    if tmp in installed:
        stray = conda.remove(tmp)
        if not stray.ok:
            return Outcome("failed", stray)
    with tempfile.NamedTemporaryFile(
        "w", suffix=".yml", dir=workdir, delete=False
    ) as fh:
        fh.write(spec_text)
    spec = Path(fh.name)
    try:
        built = conda.create(tmp, spec)
    finally:
        spec.unlink()
    if not built.ok:
        conda.remove(tmp)
        return Outcome("unavailable" if new_version else "failed", built)
    if name in installed:
        old = conda.remove(name)
        if not old.ok:
            note = f"the new build was kept in {tmp}"
            return Outcome("failed", _annotate(old, note))
    cloned = conda.clone(tmp, name)
    if not cloned.ok:
        conda.remove(name)  # a partial clone; the build in tmp is kept
        note = (
            f"{name} was removed; the new build is in {tmp}"
            if name in installed
            else f"the new build is in {tmp}"
        )
        return Outcome(
            "failed", _annotate(cloned, note), old_removed=name in installed
        )
    pip = _pip_entries(spec_text)
    if pip:
        installed_pip = conda.pip_install(name, pip)
        if not installed_pip.ok:
            note = (
                f"{name} is missing its pip packages; the complete build "
                f"is in {tmp}"
            )
            return Outcome(
                "failed", _annotate(installed_pip, note), old_removed=True
            )
    # A failed removal leaves a stray that the next run discards.
    conda.remove(tmp)
    return Outcome("rebuilt" if name in installed else "created")


def _pip_entries(spec_text: str) -> list[str]:
    """Return the pip entries of a rendered spec, in order."""
    data = YAML(typ="safe").load(spec_text) or {}
    for dep in data.get("dependencies") or []:
        if isinstance(dep, dict):
            return [str(p) for p in dep.get("pip") or []]
    return []


def _annotate(result: Result, note: str) -> Result:
    """Return ``result`` with ``note`` appended to its stderr."""
    stderr = f"{result.stderr.rstrip()}\n{note}".lstrip("\n")
    return replace(result, stderr=stderr)


def active_envs(environ: Mapping[str, str]) -> set[str]:
    """Return names conda treats as the current environment.

    ``conda env remove`` refuses to remove the environment named by
    ``CONDA_PREFIX``, or failing that ``CONDA_DEFAULT_ENV``. Both are
    reported, so a stale variable errs toward skipping.

    Parameters
    ----------
    environ : Mapping[str, str]
        Process environment, e.g. ``os.environ``.

    Returns
    -------
    set of str
        Base names of the active prefix and default environment.
    """
    names = set()
    for var in ("CONDA_PREFIX", "CONDA_DEFAULT_ENV"):
        value = environ.get(var, "").rstrip("/")
        if value:
            names.add(Path(value).name)
    return names


def _base_python() -> str:
    return f"{sys.version_info.major}.{sys.version_info.minor}"


def _minor(version: str) -> int:
    return int(version.split(".")[1])


def _tail(result: Result) -> str:
    return "\n".join(p for p in (result.stdout, result.stderr) if p.strip())


def _failure(env: str, result: Result, fallback: str) -> Failure:
    command = " ".join(result.args) or fallback
    return Failure(env, command, _tail(result))


def _platform(conda: Conda) -> str:
    try:
        return conda.platform()
    except json.JSONDecodeError as exc:
        raise CondaError(f"conda info: unreadable output: {exc}") from exc


def _env_names(conda: Conda) -> set[str]:
    try:
        return conda.env_names()
    except json.JSONDecodeError as exc:
        raise CondaError(f"conda env list: unreadable output: {exc}") from exc


def run_sync(
    *,
    repo: Path,
    conda: Conda,
    git: Git | None,
    decider: Decider,
    host_id: str,
    today: date,
    home: str,
    state: Path,
    opts: SyncOptions,
    base_python: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> Report:
    """Run one full sync on this host.

    Parameters
    ----------
    repo : pathlib.Path
        The host's checkout. With git it is never modified.
    conda : Conda
        Conda client.
    git : Git or None
        Git client; ``None`` (or ``opts.use_git`` false) reads and
        writes ``repo`` directly and commits nothing.
    decider : Decider
        Resolves archive, remove-archived and base-update decisions.
    host_id : str
        This host's public ID.
    today : datetime.date
        Date used in the branch name.
    home : str
        Home directory scrubbed from committed text.
    state : pathlib.Path
        State directory holding ``lock`` and ``last-branch``.
    opts : SyncOptions
        Run switches.
    base_python : str, optional
        ``X.Y`` of the base interpreter; defaults to the running one.
    environ : Mapping[str, str], optional
        Process environment used to find the active conda environment,
        which is never rebuilt; defaults to ``os.environ``.

    Returns
    -------
    Report
        What happened; ``report.ok`` is false if anything failed.

    Raises
    ------
    LockHeld
        If another run on this host is in progress.
    CondaError
        If the platform or installed environments cannot be read.
    GitError
        If fetching, reading the policy or preparing the worktree fails.
    """
    active = active_envs(os.environ if environ is None else environ)
    state.mkdir(parents=True, exist_ok=True)
    with host_lock(state / "lock"):
        platform = _platform(conda)
        report = Report(platform=platform, host_id=host_id)
        if git is None or not opts.use_git:

            def read(rel: str) -> str:
                return (repo / rel).read_text()

            _run(
                policy=parse_policy(read("policy.yml")),
                root=repo,
                read=read,
                conda=conda,
                decider=decider,
                report=report,
                base_python=base_python or _base_python(),
                active=active,
            )
            return report

        git.fetch()
        policy = parse_policy(git.show("policy.yml"))
        branch = branch_name(policy.branch_user, platform, host_id, today)
        scratch = Path(tempfile.mkdtemp(prefix="condaenvs-"))
        worktree = scratch / "worktree"
        try:
            git.open_worktree(worktree, branch)
            try:
                _run(
                    policy=policy,
                    root=worktree,
                    read=git.show,
                    conda=conda,
                    decider=decider,
                    report=report,
                    base_python=base_python or _base_python(),
                    active=active,
                )
                try:
                    if git.tool_behind():
                        report.notes.append(
                            "tool code differs from origin/develop; "
                            "pull the checkout"
                        )
                except GitError as exc:
                    report.notes.append(str(exc))
                if not git.user_email(worktree).endswith(_NOREPLY):
                    report.failed.append(
                        Failure("git", "git commit", _EMAIL_HINT)
                    )
                    return report
                message = report.commit_message(home)
                if git.commit(worktree, ["envs"], message):
                    (state / "last-branch").write_text(branch + "\n")
                    if opts.push:
                        _push(git, branch, home, report)
            finally:
                try:
                    git.remove_worktree(worktree)
                except GitError as exc:
                    report.notes.append(
                        f"could not remove the worktree ({exc}); the next "
                        "run removes it"
                    )
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        return report


def _push(git: Git, branch: str, home: str, report: Report) -> None:
    pushed = git.push(branch)
    if not pushed.ok:
        report.failed.append(
            Failure(
                "git",
                f"git push -u origin {branch}",
                scrub(_tail(pushed), home),
            )
        )


def _run(
    *,
    policy: Policy,
    root: Path,
    read: Callable[[str], str],
    conda: Conda,
    decider: Decider,
    report: Report,
    base_python: str,
    active: set[str],
) -> None:
    """Build, snapshot and decide; write snapshots under ``root``."""
    versions = window(policy)
    installed = _env_names(conda)
    present = set(installed)

    with tempfile.TemporaryDirectory(prefix="condaenvs-spec-") as workdir:
        for version in versions:
            for level in policy.levels:
                name = env_name(level, version)
                if name in active:
                    report.failed.append(
                        Failure(name, f"rebuild {name}",
                                _ACTIVE_HINT.format(name=name))
                    )
                    continue
                _build(
                    conda, policy, read, level, version, Path(workdir),
                    installed, present, report,
                )

    platform = report.platform
    for version in versions:
        for level in policy.levels:
            name = env_name(level, version)
            if name in present:
                _snapshot(conda, root, name, level, version, platform,
                          report)
    if platform == _LEGACY_PLATFORM:
        for rel, (level, version) in _LEGACY.items():
            replacement = root / snapshot_relpath(level, version, platform)
            if (root / rel).exists() and replacement.exists():
                (root / rel).unlink()

    _archive(conda, decider, policy, versions, root, present, report)
    _update_base(conda, decider, report)
    if base_python != policy.primary:
        report.notes.append(
            f"base Python {base_python} differs from primary "
            f"{policy.primary}; change it by hand if wanted"
        )
    cleaned = conda.clean()
    if not cleaned.ok:
        report.notes.append(f"conda clean failed: {_tail(cleaned)}")


def _build(
    conda: Conda,
    policy: Policy,
    read: Callable[[str], str],
    level: str,
    version: str,
    workdir: Path,
    installed: set[str],
    present: set[str],
    report: Report,
) -> None:
    name = env_name(level, version)
    try:
        spec = dump_yaml(render_spec(read, policy.levels, level, version))
    except (GitError, OSError, YAMLError) as exc:
        report.failed.append(Failure(name, f"render {name}", str(exc)))
        return
    # A stray temporary build means this version was built here before,
    # so a failed build is a failure, not "not yet available".
    new_version = (
        _minor(version) > _minor(policy.primary)
        and name not in installed
        and temp_name(name) not in installed
    )
    out = rebuild_and_swap(
        conda, name, spec, workdir,
        installed=installed, new_version=new_version,
    )
    present.discard(temp_name(name))
    if out.old_removed:
        present.discard(name)
    if out.kind in ("rebuilt", "created"):
        present.add(name)
        getattr(report, out.kind).append(name)
    elif out.kind == "unavailable":
        report.unavailable.append(name)
    else:
        report.failed.append(
            _failure(name, out.result, f"build {temp_name(name)}")
        )


def _snapshot(
    conda: Conda,
    root: Path,
    name: str,
    level: str,
    version: str,
    platform: str,
    report: Report,
) -> bool:
    """Write the cleaned export of ``name``; return whether it worked."""
    try:
        text = clean_export(conda.export(name))
    except CondaError as exc:
        report.failed.append(
            Failure(name, f"conda env export -n {name} --no-builds",
                    str(exc))
        )
        return False
    path = root / snapshot_relpath(level, version, platform)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return True


def _out_of_window(
    policy: Policy,
    versions: list[str],
    root: Path,
    platform: str,
    present: set[str],
) -> list[tuple[str, str]]:
    """Owned ``(level, version)`` outside the window.

    Covers environments installed here and, for this platform,
    snapshots whose environment is not installed. Sorted by version,
    then level order.
    """
    found = set()
    for name in present:
        parsed = parse_env_name(name, policy.levels)
        if parsed and parsed[1] not in versions:
            found.add(parsed)
    suffix = f"-resources-{platform}.yml"
    for level in policy.levels:
        folder = root / "envs" / level
        if not folder.is_dir():
            continue
        for path in folder.glob(f"{level}3*{suffix}"):
            parsed = parse_env_name(path.name[: -len(suffix)], policy.levels)
            if parsed and parsed[0] == level and parsed[1] not in versions:
                found.add(parsed)
    return sorted(
        found, key=lambda p: (_minor(p[1]), policy.levels.index(p[0]))
    )


def _archive(
    conda: Conda,
    decider: Decider,
    policy: Policy,
    versions: list[str],
    root: Path,
    present: set[str],
    report: Report,
) -> None:
    """Archive snapshots of out-of-window envs; optionally remove them."""
    platform = report.platform
    for level, version in _out_of_window(
        policy, versions, root, platform, present
    ):
        name = env_name(level, version)
        answer = decider.decide(
            "archive",
            f"Archive {name} (Python {version} is outside the window)?",
        )
        if answer is None:
            report.skipped.append(f"archive {name}")
            continue
        if not answer:
            continue
        installed = name in present
        if installed and not _snapshot(
            conda, root, name, level, version, platform, report
        ):
            continue
        plain = root / snapshot_relpath(level, version, platform)
        if plain.exists():
            plain.replace(
                root / snapshot_relpath(level, version, platform, True)
            )
        report.archived.append(name)
        if not installed:
            continue
        remove = decider.decide(
            "remove_archived", f"Remove the archived environment {name}?"
        )
        if remove is None:
            report.skipped.append(f"remove {name}")
        elif remove:
            res = conda.remove(name)
            if res.ok:
                present.discard(name)
                report.removed.append(name)
            else:
                report.failed.append(
                    _failure(name, res, f"conda env remove -y -n {name}")
                )


def _update_base(conda: Conda, decider: Decider, report: Report) -> None:
    """Offer a conda/mamba update of ``base``; never change its Python."""
    try:
        updates = conda.base_updates()
    except (CondaError, json.JSONDecodeError) as exc:
        report.notes.append(f"could not check base for updates: {exc}")
        return
    if not updates:
        return
    label = f"update base ({', '.join(updates)})"
    answer = decider.decide(
        "update_base", f"Update {', '.join(updates)} in base?"
    )
    if answer is None:
        report.skipped.append(label)
    elif answer:
        res = conda.update_base()
        if not res.ok:
            report.failed.append(
                _failure("base", res, "conda update -n base -y conda mamba")
            )
