# Architecture — managing_conda

Steady-state description of the design: what it is and why. Mark each element
**fixed** (committed) or **open** (under discussion). Open elements become
fixed via an entry in `decisions/`.

Elements marked **fixed** were committed by decision
`20261218T235418Z-esbailey-condaenvs-plan-approval` (design in
`docs/superpowers/specs/2026-12-18-condaenvs-design.md`).

## Overview
- `condaenvs`, a Python CLI that keeps a fixed set of standard miniforge
  environments current on each host (macOS, Linux): one set per supported
  Python version, at three nested levels (`dev`, `sci`, `esb`), plus a minimal
  `base` it does not otherwise change. **fixed**
- Runs on `base`'s own interpreter with stdlib and `ruamel.yaml` only;
  nothing is installed into `base`. **fixed**

## Components
Package `tool/condaenvs/`:
- `cli.py` — argument parsing and dispatch of `status`, `render`, `sync`,
  `push`, `host-id`. **fixed**
- `sync.py` — the `sync` run: lock, fetch, rebuild-and-swap, snapshot,
  decisions, commit, report. **fixed**
- `policy.py` — reads `policy.yml`, derives the version window, checks it
  against the PEP 602 calendar. **fixed**
- `render.py` — stacks level templates into one environment spec. **fixed**
- `naming.py` — environment, snapshot, archive and branch names; ownership
  matching. **fixed**
- `conda.py` — thin client over `conda`/`mamba` (list, create, clone,
  pip install, remove, export, dry-run update). **fixed**
- `runner.py` — the single place external commands run; tests substitute a
  fake. **fixed**
- `snapshot.py` — post-processes exports (drops `prefix:`). **fixed**
- `decisions.py` — archive, remove-archived and update-base: flag, prompt on
  a TTY, or skip and report. **fixed**
- `gitops.py` — throwaway worktree from `origin/develop`, per-host branch,
  commit and push; never touches the checkout. **fixed**
- `hostid.py` — opaque per-host ID (chosen alias, random fallback). **fixed**
- `paths.py` — XDG config and state directories. **fixed**
- `lock.py` — one run per host at a time. **fixed**
- `report.py` — run report, with home paths scrubbed for public history.
  **fixed**
- `bin/condaenvs` — POSIX shim that locates `base` Python. **fixed**

Repository data and delivery:
- `policy.yml` — `primary`, `older`, `newer`, `levels`, `branch_user`; the
  single source of the window. **fixed**
- `envs/<level>/<level>XYY-resources-template.yml` — each level's additions
  only. **fixed**
- `envs/<level>/<level><XYY>-resources[-archived]-<platform>.yml` —
  version-only, per-platform snapshots. **fixed**
- `deploy/` — launchd (macOS) and systemd (Linux) monthly schedules; per-host
  deploy key and setup steps. **fixed**
- `.claude/skills/conda-envs/SKILL.md` — interactive command that asks about
  each decision and before any push. **fixed**
- `base` environment — conda/mamba only, primary Python; updated only on
  request. **fixed**

## Data Flow
- Policy and templates (from `origin/develop` via worktree; the checkout with
  `--no-git`) → render each `<level><XYY>` in the window, levels in order →
  `<env>__new` built, then swapped over `<env>` only on success → snapshot
  export per platform → commit to branch
  `ft/<user>/snapshots-<platform>-<host-id>-<YYYY-MM>` → push for review.
  Scheduled runs skip every destructive decision. **fixed**

## Key Choices
- Python CLI on `base`, not shell (no `yq` on every host) and not Copier
  (which lives in `dev`). **fixed**
- Rebuild and swap rather than update in place: a failed build leaves the
  working environment; results always match the template. **fixed**
- Swap = mamba clone + pip reinstall of the spec's pip entries, because
  `conda rename` breaks on epoch-versioned packages and a mamba clone drops
  pip packages. **fixed**
- Version-only snapshots, one file per platform; no build strings. **fixed**
- Per-host, per-run branch with an opaque host ID, reviewed and merged by a
  human; never `develop`/`main`, no history rewrite. **fixed**
- conda-forge is the only channel. **fixed**
- Window anchored on PEP 602: primary plus two older and the next. **fixed**
- Out of scope: project-specific environments, container images, Windows,
  managing `~/.zshrc`, PlantUML (external, needs Java). **fixed**
- Hosts on one platform resolve independently, so their snapshots can drift
  and conflict; one designated resolver per platform, the others installing
  from the merged snapshot, is the upgrade path. **open**
- No per-platform package exclusions in templates; add a mechanism only when
  a package goes missing on a platform. **open**
- `esb` on small disks (for example a Raspberry Pi): a primary-version-only
  fallback if the full window does not fit. **open**
