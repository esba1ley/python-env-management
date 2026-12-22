# Claude Code tools to manage Python environments

This repository contains Claude Code rules, tools, and anything else to manage
Python environments.

## Python Environment Management

Python environments are to be managed via [miniforge] [conda] and/or [mamba].

## Management to the [Annual Release Cycle for Python]

### Definition: "Primary Python Version"

**primary version**: The primary version of python used for active development
and analysis shall be the version that most recently came out of the "full
bugfix support period." This advances by one version per year and between
October 2026 and October 2027 is Python `v3.13`.

### Staying Current

#### Monthly updates

Every month, all standard python environments shall be checked for updates and
upgraded to the latest versions of all packages.

#### Annual updates

At all times, I want to carry all currently supported versions of Python for
regression testing of software, anchored around the current primary version.
That means according to the [Annual Release Cycle for Python], the primary
version, plus two older versions and the next version which will come out of
"full bugfix support" next October. For example, if `v3.13` is the primary
version, then we should have environments for `v3.11` through `v3.14` available
at all 3 environment levels: `dev`, `sci`, and `esb`.


## Standard Python Environments

Standard environments are split into four levels described in the
subsections below, where `XYY` below means a python version `X.YY` and all
associated dependencies.  This syntax is used in the `envs/**/*-template.yml`
files, which is also where the list of requested packages is maintained.

Any other environments other than the ones listed below are project-specific
and are to be managed manually by a human user or another GenAI Agent as part of
another context independent from this one.

### base

The base environment installed by default by [miniforge] is a special
environment for managing [conda]/[mamba] tooling dependencies only, pinned to
the current primary version of python.   No additional packages shall be
installed into this environment than what [conda] and [mamba] require for the
primary version of python.  

It should be kept up to date whenever the tools state they are out of date, so
the user should be prompted to do so.

### devXYY 

Basic development tools only listed in `envs/dev/devXYY-resources-template.yml`.
The only pinned version is python, designated by `X.YY`.

### sciXYY

Intent is to provide all of `devXYY` plus scientific computing add-ons, listed
in `envs/sci/sciXYY-resources-template.yml`.

### esbXYY

Intent is to provide all of `sciXYY` plus additional workflow add-ons that Erik
likes to use on a regular basis, listed in `envs/esb/esbXYY-resources-template.yml`.

## The `condaenvs` tool

`bin/condaenvs` carries out the policy above on macOS and Linux. It runs on
`base`'s own Python using only the standard library and `ruamel.yaml`, which
conda already depends on; nothing is installed into `base`. It only ever
creates, changes or removes environments it owns: `<level>3<minor>` for a
level in `policy.yml` (for example `dev313`), plus its temporary
`<name>__new`. Project-specific environments are never touched.

Design: `docs/superpowers/specs/2026-12-18-condaenvs-design.md`. Host
scheduling and per-host setup: [`deploy/README.md`](deploy/README.md).

### Commands

Run from a checkout with `bin/condaenvs <command>`.

- `status`: show the version window, owned environments on this host, what a
  `sync` would do, pending decisions, and any mismatch between `policy.yml`
  and the PEP 602 calendar. No side effects.
- `render <env>`: print the rendered spec for one environment, such as
  `render sci313`.
- `sync`: rebuild each environment in the window (levels in order), snapshot
  it, handle decisions, then commit and push a per-host branch. Flags:
  `--unattended` (never prompt; skip every decision and report it),
  `--archive`, `--remove-archived`, `--update-base` (answer the decisions
  below yes), `--no-git` (no worktree, commit or push; read policy and
  templates from the checkout), `--no-push` (commit only).
- `push`: push the branch of the most recent run that was not pushed.
- `host-id`: show this host's ID; `--set ALIAS` chooses one.

A failed rebuild keeps the existing environment. A Python version that has
never existed on the host and cannot be solved yet (typically the next
version before conda-forge covers it) is reported as not yet available and
does not fail the run.

### Policy file and the October rollover

`policy.yml` is the single source of the supported-version window, so every
host agrees:

```yaml
primary: "3.13"
older: 2
newer: 1
levels: [dev, sci, esb]
branch_user: <user>
```

The window is `primary - older` through `primary + newer`. Hosts read the
policy and templates from `origin/develop` on every run, so a reviewed change
reaches them without a pull. In October, when a new version leaves full
bugfix support, edit `primary` in `policy.yml`, review, and merge it to
`develop`. Each host's next run builds the version entering the window
(unattended runs do this) and, only on request, archives the one leaving it.
`status` computes the primary implied by the calendar and warns if
`policy.yml` disagrees; it never edits the file.

### Template stacking

Each `envs/<level>/<level>XYY-resources-template.yml` lists only that
level's own additions. Rendering `<level><XYY>` unions the conda and `pip`
dependencies of every level up to and including it (`dev`, then `sci`, then
`esb`), substitutes `X.YY`, and sets the name. Duplicates collapse. Use
`render` to see the result.

### Snapshots and archives

After a sync, each environment is exported by version only (no build
strings, no `prefix:`), one file per platform:

- `envs/<level>/<level><XYY>-resources-<platform>.yml`
- `envs/<level>/<level><XYY>-resources-archived-<platform>.yml` for an
  environment whose version has left the window and which was archived on
  request (`--archive`, optionally `--remove-archived` to also remove it
  from the host).

`<platform>` is conda's subdir, such as `osx-arm64`, `linux-64` or
`linux-aarch64`. Snapshots are a record, not an installer; regenerate them,
do not hand-edit.

### Delivery

Each host commits snapshots in a throwaway git worktree from `origin/develop`
(the checkout is not disturbed) onto the branch
`ft/<branch_user>/snapshots-<platform>-<host-id>-<YYYY-MM>` and pushes it for
review. The tool never commits to `develop` or `main`, rebases, amends or
force-pushes. The repository is public, so branch names and reports use an
opaque host ID, home paths are replaced by `~`, and commits use a GitHub
noreply address.

### Default shell environment

Making `esb313` the default interactive environment (for example
`conda activate esb313` in `~/.zshrc`) is a manual step; the tool does not
edit shell startup files.


[miniforge]: https://github.com/conda-forge/miniforge
[conda]: https://docs.conda.io/en/latest/
[mamba]: https://github.com/mamba-org/mamba
[Annual Release Cycle for Python]: https://peps.python.org/pep-0602/