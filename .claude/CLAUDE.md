# managing_conda

Top-level project instructions for Claude Code. Overrides global rules where
they conflict. Governance rules are in `rules/governance.md`; where the work
stands is below.

@STATUS.md

## Build / Test
- Build: none; run from source via `bin/condaenvs`.
- Test: `(cd tool && ~/miniforge3/bin/conda run -n dev313 python -m pytest -q)`;
  set `CONDAENVS_INTEGRATION=1` to include the opt-in real-conda test.
- Lint: `~/miniforge3/bin/conda run -n dev313 ruff check tool`

## Conventions
- Environments are managed with miniforge (`conda`/`mamba`), conda-forge
  channel only.
- Environment names are `<level><XYY>` where `XYY` is Python `X.YY`
  (e.g. `dev313`). Levels nest: `dev` ⊂ `sci` ⊂ `esb`.
- `envs/<level>/<level>XYY-resources-template.yml` is the source of truth for
  requested packages; only `python=X.YY` is pinned there.
- Templates list only that level's additions; `condaenvs` stacks them
  (`dev` then `sci` then `esb`) when rendering.
- `envs/<level>/<level><XYY>-resources-<platform>.yml` are version-only
  snapshots written by `condaenvs sync` (archived: `-resources-archived-`).
  Regenerate them; do not hand-edit. The legacy build-pinned
  `<level>313-resources.yml` files are removed by the first osx-arm64 sync.
- `policy.yml` holds the window (`primary`, `older`, `newer`), the levels and
  `branch_user`. The October rollover edits `primary` there.
- The repository is public: no hostnames, home paths or personal email in
  anything committed; hosts are identified by an opaque host ID.
- The tool never commits to `develop`/`main` and never rewrites history.
- `base` holds only conda/mamba tooling, pinned to the primary Python version.
- Supported versions: the primary version (most recent to leave full bugfix
  support, PEP 602), two older, and the next one; `v3.11`–`v3.14` while
  `v3.13` is primary (Oct 2026 – Oct 2027).
- Project-specific environments are out of scope.

## Entry Points
- `README.md` — environment policy and tool usage.
- `tool/condaenvs/cli.py` — argument parsing and command dispatch.
- `tool/condaenvs/sync.py` — the `sync` run.
- `bin/condaenvs` — POSIX shim that finds `base` Python and runs the package.
- `policy.yml` — version window and levels.
- `envs/` — per-level templates and per-platform snapshots.
- `deploy/` — launchd/systemd units and per-host setup.
- `.claude/skills/conda-envs/SKILL.md` — interactive Claude Code command.
