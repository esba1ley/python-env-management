---
name: conda-envs
description: Use to interactively update or sync Erik's standard conda environments (dev, sci, esb), review pending archive, remove-archived and update-base decisions, and push the snapshot branch. Wraps bin/condaenvs from this repo.
---

# Sync the standard conda environments

Runs `bin/condaenvs` from the repo root, interactively. Claude Code cannot
answer TTY prompts, so every human decision is asked here and passed to
`sync` as a flag.

## Steps

1. Run `bin/condaenvs status`. It reports the version window, what a sync
   would change, and the pending decisions.
2. Summarize the window, the changes and the pending decisions for Erik.
3. Ask each pending decision with AskUserQuestion, one question per
   decision. If `status` shows no pending decisions, skip the questions and
   run `sync --no-push` with no decision flags. Map `status` output to
   questions:
   - "Out of window, pending archive" -> archive question (`--archive`).
   - "Pending base updates" -> update-base question (`--update-base`).
   - remove archived (`--remove-archived`): `status` does not list this
     directly. Ask it only if Erik said yes to archiving and at least one
     pending-archive env appears on the "Installed (owned)" line.
4. Run `env -u CONDA_PREFIX -u CONDA_DEFAULT_ENV bin/condaenvs sync
   --no-push <chosen flags>` in the background (Bash `run_in_background`,
   long timeout). It can take an hour. Wait for the
   completion notification; do not poll or sleep.
5. Summarize the report and the exit code: 0 ok, 1 failure, 2 usage,
   3 lock held (another sync is running; do not retry blindly).
6. Report the local snapshot commit and branch, then ask explicitly whether
   to push. Only on an explicit yes, run `bin/condaenvs push`.

## Rules

- The sync must run with no owned environment active. Conda refuses to
  remove its current environment, which it takes from `CONDA_PREFIX`, else
  `CONDA_DEFAULT_ENV`; the tool skips such an environment and reports a
  failure. The shell this skill runs in inherits Erik's active environment,
  so always prefix `sync` with `env -u CONDA_PREFIX -u CONDA_DEFAULT_ENV`
  as in step 4. If `status` prints a "Warning: ... active conda
  environment" line, tell Erik that the swap briefly removes that
  environment from under any shell that has it active.

- Never pass `--unattended`; it is for scheduled runs only.
- Always pass `--no-push` to `sync`. Never push without an explicit yes
  from Erik in this session.
- Do not add `--no-git` unless Erik asks for it.
- Never touch environments the tool does not own (see `status`).
- If a pronoun for Erik is needed, use they/them.
