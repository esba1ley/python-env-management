# condaenvs: standard conda environment manager — design

Date: 2026-12-18. Status: approved by Erik, 2026-12-18.

## Intent

`README.md` defines a policy for the standard Python environments on every
machine Erik uses: which Python versions to carry, which three nested levels
(`dev`, `sci`, `esb`) to build for each, monthly updates, an annual version
rollover, and a `base` environment holding only conda/mamba tooling.
Following that policy by hand across several machines is tedious and drifts.
`condaenvs` is the tool that carries it out, on macOS and on Linux, and
records what each machine actually installed in this repository.

Why: regression testing of software across every currently supported Python
version, with the primary version current, and a durable, per-platform
record of what each environment contained, including versions that have
left the window.

## Goals

- Build and keep current `<level><XYY>` environments for every Python
  version in the window, on each host that runs the tool.
- Monthly unattended runs on each host: rebuild, snapshot, commit, push a
  branch for review.
- Interactive runs (from a shell or a Claude Code command) that also carry
  out the steps needing a human decision.
- Per-platform snapshots of each environment, committed to the repo, and an
  archived snapshot for each version that leaves the window.

## Non-goals

- Project-specific environments. The tool never creates, changes or removes
  an environment whose name it does not own (see Ownership).
- Building container images. Apptainer/Docker images may consume rendered
  specs or snapshots, but the tool does not run inside an image or build one.
  (Builder's call, made here: an image is immutable, so "update monthly"
  has no meaning inside one.)
- Windows.
- Exact-build reproducibility. Snapshots pin versions, not build strings.

## Anti-goals (a failure even if it technically works)

- An unattended run that removes or archives an environment, changes `base`,
  or writes to `develop`.
- A failed rebuild that leaves a host without a working environment it had
  before the run.
- Installing anything into `base` beyond what conda and mamba require.
- A run that disturbs uncommitted work in the host's checkout.
- Any history rewrite (rebase, amend, force-push) by the tool.

## Constraints

- Runs on `base`'s own Python interpreter using only the standard library
  plus `ruamel.yaml`, which conda already depends on (verified: `ruamel.yaml`
  0.19.1 in `base` on the dev Mac, Python 3.13.7, conda 26.11.0,
  mamba 2.10.0). Nothing may be installed into `base` for the tool.
- Must not need Claude Code: Linux hosts may not have it.
- Platforms in scope: `osx-arm64` and Linux (`linux-64`, `linux-aarch64`,
  e.g. Debian, Raspberry Pi OS). Use POSIX-portable behavior throughout.
- Channel: `conda-forge` only.
- Git workflow is GitFlow (see the user's global rules): hosts never commit
  to `develop` or `main`; branch names follow
  `ft/<user>/<description>`; no history rewriting.

## Approaches considered

Language/runtime:

1. **Python CLI on `base`'s interpreter — chosen.** Already present on every
   miniforge install with a YAML library; portable; testable with pytest.
2. POSIX shell. Needs `yq` on every host; window logic, template stacking and
   git orchestration get fragile in shell.
3. Copier templates. Copier lives in `dev`, so it cannot bootstrap `dev`; it
   only covers rendering, not update, snapshot or git.

Monthly update method:

1. **Rebuild and swap — chosen.** Build a fresh environment under a temporary
   name; on success, replace the old one. A failed build leaves the working
   environment untouched, and the result always matches the template (packages
   dropped from a template disappear; everything goes to latest).
2. Update in place (`mamba update --all`). Faster, but never removes packages
   dropped from a template, keeps hand-installed extras, and a half-applied
   update can leave the environment broken.

Snapshot content:

1. **Every installed package, exact version, no build string, one file per
   platform — chosen.** Exact enough for a per-platform record, and the
   per-platform filename means no file has to resolve on another OS.
2. Only template-named packages pinned to installed versions. Portable across
   platforms, but loses the transitive versions; unnecessary once snapshots
   are per-platform.
3. Full export with build strings (today's `*-resources.yml`). Rejected by
   the user: snapshot versions, not builds.

How hosts deliver snapshots: **per-host, per-run branch (named by an opaque
host ID, not the hostname) pushed to `origin`,
reviewed and merged by Erik — chosen**, over local-only commits (manual
collection) and direct pushes to `develop` (violates GitFlow, no review).

How runs start: **both — chosen.** A scheduler runs the tool monthly
unattended on every host; on demand, a shell invocation or a Claude Code
command runs it interactively.

## Design

### Repository layout

```
policy.yml                                  version window and levels
envs/<level>/<level>XYY-resources-template.yml    level's own additions
envs/<level>/<level><XYY>-resources-<platform>.yml          snapshot
envs/<level>/<level><XYY>-resources-archived-<platform>.yml archived snapshot
tool/condaenvs/                             Python package
tool/tests/                                 pytest suite
bin/condaenvs                               POSIX sh shim: finds base python, runs the package
deploy/launchd/   deploy/systemd/           scheduler unit files + install notes
.claude/skills/conda-envs/SKILL.md          interactive Claude Code command
```

The `<platform>` token is conda's subdir as reported by `conda info --json`
(`platform` key), e.g. `osx-arm64`, `linux-64`, `linux-aarch64`.

### Policy file

`policy.yml` is the single source of the window, so every host agrees and the
October rollover is one reviewed commit:

```yaml
primary: "3.13"      # most recent version out of full bugfix support (PEP 602)
older: 2             # carry primary-2 .. primary-1
newer: 1             # carry primary+1
levels: [dev, sci, esb]   # build order; each level stacks on the previous
branch_user: esbailey     # <user> in snapshot branch names
```

The window is derived: with `primary: "3.13"` it is 3.11, 3.12, 3.13, 3.14.

`status` also computes the primary the PEP 602 calendar implies for today
(3.N leaves full bugfix support in October two years after its release; so
from October of year Y the primary is `3.(Y-2013)`) and warns when
`policy.yml` disagrees. It never edits `policy.yml` itself.

### Templates and stacking

Each `<level>XYY-resources-template.yml` lists only that level's additions:

- `dev`: its current list, with `python=X.YY`.
- `sci`: only what it adds over `dev` (ipython, hdf5, h5py, numpy,
  matplotlib, pandas, scipy, seaborn, statsmodels, sympy).
- `esb`: created empty (additions to be filled in by Erik).

Rendering `<level><XYY>` unions the `dependencies` (conda) and nested `pip`
lists of every level up to and including it, substitutes `X.YY`, sets
`name`, and drops `prefix`. Duplicate names are allowed and collapse. The
templates keep their current filenames; their `name:` and `prefix:` lines
are removed (rendering supplies the name).

### Ownership

The tool owns exactly the environments named `<level><XYY>` for a level in
`policy.yml` and any `3.YY`, plus its own temporary `<name>__new`. It never
touches any other environment. `base` is handled only as described below.

### Commands

- `condaenvs status` — window, owned environments installed on this host,
  what a `sync` would do, pending decisions, policy/calendar mismatch. No
  side effects.
- `condaenvs render <env>` — print the rendered spec for `<env>` to stdout.
- `condaenvs push` — push the branch of the most recent unpushed run.
- `condaenvs sync` — the full run:
  1. Acquire a lock (one run per host at a time).
  1a. `git fetch origin` and create the worktree (see Git delivery). Read
     `policy.yml` and the templates from the worktree, i.e. from
     `origin/develop`, so a reviewed rollover or template change reaches
     every host on its next run without anyone pulling. The tool's own code
     runs from the host's checkout; `status` and the report say when that
     checkout is behind `origin/develop` (the tool never pulls it). With
     `--no-git`, read from the checkout instead. (Our call: unattended hosts
     run only code a human pulled, but follow the reviewed policy.)
  2. For each version in the window, each level in order: render, rebuild
     and swap (below). Versions entering the window are created; this is
     non-destructive and happens unattended too.
  3. Snapshot each environment that now exists.
  4. Handle decisions (below).
  5. Commit (below), unless `--no-git`; then push the branch unless `--no-push`.
  6. Print a report; exit non-zero if any build failed.

### Rebuild and swap

1. Create `<env>__new` from the rendered spec with `mamba env create`.
2. On failure: remove `<env>__new` if partially created, keep `<env>`
   untouched, record the failure (env, command, the tail of solver output),
   continue with the next environment. A failure on a version that has never
   existed on this host (typically primary+1 before conda-forge has full
   coverage) is reported as "not yet available", not as an error that fails
   the run. (Builder decides the exact classification heuristic.)
3. On success: remove `<env>`, then move `<env>__new` to `<env>`. The
   brief window between the two is accepted. (Builder decides between
   `conda rename` and an equivalent; whichever is used must leave a usable
   `<env>` or a clear report if interrupted.)
   The tool clones `<env>__new` to `<env>` with `mamba create --clone`, then
   reinstalls the spec's pip entries into the clone and removes `<env>__new`:
   `conda rename` breaks on epoch-versioned packages and a mamba clone drops
   pip-installed packages.

### Snapshots

`conda env export -n <env> --no-builds`, with the `prefix:` line removed,
written to `envs/<level>/<level><XYY>-resources-<platform>.yml`. The existing
build-pinned `dev313-resources.yml` and `sci313-resources.yml` came from
`osx-arm64`; only an `osx-arm64` run removes them, when it writes their
`-osx-arm64` replacements. Git keeps their history.

No per-platform package exclusion in templates. Checked 2026-12-18: every
`dev` and `sci` template package that might plausibly lack builds (pylance,
cppcheck, pandoc, doxygen, pyright, cpplint, copier, nodejs, h5py,
statsmodels) is on conda-forge for `linux-64` and `linux-aarch64`. A package
that later goes missing on one platform shows up as a reported build failure
on that host; add an exclusion mechanism then, not now.

### Decisions (need a human)

Each decision has a flag; when the flag is absent the tool prompts if stdin
is a TTY, and otherwise skips it and lists it in the report and commit
message. `--unattended` forces skip-and-report regardless of TTY.

- **Archive** (`--archive`): for an owned environment installed on this host
  whose version is outside the window — refresh its snapshot, then rename it
  to `...-resources-archived-<platform>.yml`.
- **Remove archived env** (`--remove-archived`): after archiving, remove the
  environment from this host.
- **Update base** (`--update-base`): when conda or mamba in `base` have
  updates available (detected with a dry run), update them. When `base`'s
  Python minor version differs from `primary`, report it only; changing it
  is out of the tool's scope.

The Claude Code command cannot answer TTY prompts, so it runs `status`,
asks Erik each pending decision, and calls `sync` with the matching flags.

### Git delivery

The remote is `origin` = `git@github.com:esba1ley/python-env-management`,
a **public** repository. Everything the tool pushes is world-readable, so:

- **No hostnames in the repo.** Each host has a host ID stored outside the
  repo in `~/.config/condaenvs/host-id`. The install steps ask Erik for an
  alias that reveals nothing about the machine (e.g. `pi1`, `mac-studio`;
  lowercase kebab-case, validated); if none is given, the tool generates 8
  random hex characters on its first run. Branch names, commit messages and
  reports use the ID, never the hostname. `condaenvs status` prints the
  local ID. The ID-to-machine mapping is kept in the title of each host's
  deploy key (e.g. `example-host (pi1)`), visible only to repo admins.
- **No personal paths.** Report text and commit bodies replace `$HOME` with
  `~` (solver errors can contain absolute paths). Snapshots already drop
  `prefix:`.
- **No personal email.** Commits use the GitHub noreply address
  `61120205+esba1ley@users.noreply.github.com`, set as repo-local
  `user.email` in each host's checkout by the install steps.

Mechanics:

- The host's checkout must not be disturbed: the tool does its git work in
  a temporary `git worktree` created from `origin/develop` after
  `git fetch origin`, writes snapshots there, and removes the worktree
  afterwards. (Builder decides whether environment snapshots are produced
  directly into the worktree or copied.)
- Branch: `ft/<user>/snapshots-<platform>-<host-id>-<YYYY-MM>`, e.g.
  `ft/esbailey/snapshots-linux-aarch64-pi1-2027-01`. `<user>` comes from
  `branch_user` in `policy.yml` (the noreply email's local part is not a
  usable name). If that branch already exists on `origin` (a second run in
  the same month, not yet merged), check it out and add a commit; never
  force-push.
- Commit message:
  `chore(envs): update snapshots on <platform> host <host-id>`, body listing
  rebuilt, created, failed and archived environments and every skipped
  decision.
- `git push -u origin <branch>`. A push failure is reported and fails the
  run; the local commit stays.
- Nothing is committed if no snapshot changed.

Hosts on the same platform resolve independently, so their monthly branches
touch the same snapshot files and can conflict. Accepted (Erik, 2026-12-18):
small month-boundary drift between same-platform hosts is fine. At review,
merge the most recent branch's snapshot for a platform. Switching to one
designated resolver per platform, with the others installing from the
merged snapshot, is the known upgrade path if drift causes trouble.

Credentials and protection (install steps in `deploy/`):

- One GitHub **deploy key with write access per host**, generated on the
  host without a passphrase, used only for this repository through a
  dedicated `Host` alias in `~/.ssh/config` (so a scheduled job needs no
  ssh-agent or Keychain). Revoke one host by deleting its key.
- A GitHub ruleset on `develop` and `main` requiring a pull request and
  blocking force-pushes and deletion, with no bypass for deploy keys. A
  compromised host can then create branches, but cannot change `develop`
  or `main`.

### Scheduling

- macOS: a launchd user agent (`~/Library/LaunchAgents`), monthly
  (`StartCalendarInterval` day 1), running `bin/condaenvs sync --unattended`,
  logging to a file under `~/Library/Logs/`.
- Linux: a systemd user service and timer, `OnCalendar=monthly`,
  `Persistent=true` so a missed run happens at next boot; logs via journald.
- `deploy/` holds the unit files and the per-OS install steps.

### Claude Code command

`.claude/skills/conda-envs/SKILL.md`: run `bin/condaenvs status`; summarize
the window, what changed, and pending decisions; ask Erik about each
decision; run `bin/condaenvs sync --no-push` with the chosen flags;
summarize the report and the local commit; ask before running the push
(`bin/condaenvs push`, which pushes the run's branch). Erik's rules require
Claude to ask before any push; the scheduled run pushes without asking
because Erik set up that automation.

### Testing

pytest suite in `tool/tests/`, run from a `devXYY` environment (pytest is
not in `base` and must not be). Unit tests cover window derivation, the
calendar check, template stacking/rendering, ownership matching, snapshot
post-processing and branch naming. conda/mamba/git calls go through one
thin runner module so tests can substitute a fake; one opt-in integration
test builds a tiny real environment. The code must run on the oldest Python
that `base` can carry under the policy (primary minor version).

## README changes that go with this

- Describe stacking, snapshots, archiving, the policy file and the tool.

## Left to the builder

- Internal module structure of `tool/condaenvs/`.
- Exact `status` and report formatting.
- How `bin/condaenvs` locates `base` (e.g. `conda info --base`, falling back
  to `~/miniforge3`).
- Lock-file location and stale-lock handling.
- The items marked "Builder decides" above.
