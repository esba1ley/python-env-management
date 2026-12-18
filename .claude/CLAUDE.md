# managing_conda

Top-level project instructions for Claude Code. Overrides global rules where
they conflict. Governance rules are in `rules/governance.md`; where the work
stands is below.

@STATUS.md

## Build / Test
- Build: <command>
- Test: <command>
- Lint: <command>

## Conventions
- Environments are managed with miniforge (`conda`/`mamba`), conda-forge
  channel only.
- Environment names are `<level><XYY>` where `XYY` is Python `X.YY`
  (e.g. `dev313`). Levels nest: `dev` ⊂ `sci` ⊂ `esb`.
- `envs/<level>/<level>XYY-resources-template.yml` is the source of truth for
  requested packages; only `python=X.YY` is pinned there.
- `envs/<level>/<level><XYY>-resources.yml` files are full, build-pinned
  exports of a realized environment (platform-specific: osx-arm64 build
  strings, absolute `prefix:` under `~/miniforge3`). Regenerate them; do not
  hand-edit.
- `base` holds only conda/mamba tooling, pinned to the primary Python version.
- Supported versions: the primary version (most recent to leave full bugfix
  support, PEP 602), two older, and the next one; `v3.11`–`v3.14` while
  `v3.13` is primary (Oct 2026 – Oct 2027).
- Project-specific environments are out of scope.

## Entry Points
- `README.md` — environment policy (levels, versions, update cadence).
- `envs/` — per-level templates and resolved exports.
