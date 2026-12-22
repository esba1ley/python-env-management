---
date: 2026-12-18
author: esbailey
supersedes: []
superseded_by: []
---

# condaenvs plan approval


- **Concept:** `README.md` sets a policy for the standard Python
  environments (PEP 602 window of primary-2..primary+1; nested `dev`, `sci`,
  `esb` levels; monthly updates; annual rollover; minimal `base`), to be
  followed on macOS and Linux hosts. Nothing carried it out, and doing it by
  hand drifts across machines.
- **Decision:** Build `condaenvs` per
  `docs/superpowers/specs/2026-12-18-condaenvs-design.md` and
  `docs/superpowers/plans/2026-12-18-condaenvs.md` (12 tasks): a Python CLI
  run on `base`'s interpreter (stdlib + `ruamel.yaml` only); `policy.yml` as
  the single source of the window; stacked level templates (contents set
  with Erik from `esb312`); rebuild-and-swap updates; per-platform,
  version-only snapshots and `-archived-` snapshots; per-host branches named
  by a chosen alias (random fallback) pushed to the public
  `esba1ley/python-env-management` with per-host deploy keys; monthly
  launchd/systemd runs that skip every destructive decision; an interactive
  Claude Code command that asks before decisions and before pushing.
  Executed subagent-driven. Out of scope: project-specific environments,
  container images, Windows, exact-build reproducibility, managing
  `~/.zshrc` (default env switched to `esb313` by hand), PlantUML (external,
  Java).
- **Reasoning:** Python on `base` needs nothing installed on any host
  (verified on `osx-arm64` and on a `linux-aarch64` Pi); shell would need
  `yq`, Copier cannot bootstrap `dev`. Rebuild-and-swap never leaves a host
  without a working env and drops packages removed from templates, which
  in-place updates do not. Per-platform snapshots make version-only exports
  exact enough without cross-OS portability. Branch-per-host keeps automated
  commits off `develop` under GitFlow. Independent per-host resolution was
  chosen over one resolver per platform because month-boundary drift is
  acceptable; the resolver model is the upgrade path.
