# Architecture — managing_conda

Steady-state description of the design: what it is and why. Mark each element
**fixed** (committed) or **open** (under discussion). Open elements become
fixed via an entry in `decisions/`.

## Overview
- Claude Code rules and tools that keep a fixed set of standard miniforge
  Python environments current on this host: one set per supported Python
  version, at three nested levels (`dev`, `sci`, `esb`), plus a minimal
  `base`. **open**

## Components
- `README.md` — the environment policy: levels, supported-version window,
  monthly and annual update cadence. **open**
- `envs/<level>/<level>XYY-resources-template.yml` — requested top-level
  packages per level, with only `python=X.YY` pinned. **open**
- `envs/<level>/<level><XYY>-resources.yml` — build-pinned exports of each
  realized environment. **open**
- `base` environment — conda/mamba tooling only, primary Python version.
  **open**
- `esb` level — workflow add-ons on top of `sci`; directory exists, no
  template yet. **open**
- Claude Code rules/tools that create, update and export the environments —
  not yet written. **open**

## Data Flow
- Template (`XYY` substituted) → `mamba env create`/`update` → realized env
  under `~/miniforge3/envs/` → exported to `<level><XYY>-resources.yml`.
  **open**

## Key Choices
- miniforge with conda-forge as the only channel. **open**
- Supported-version window anchored on PEP 602: primary version plus two
  older and the next one. **open**
- Each level's template repeats the lower level's packages rather than
  layering. **open**
