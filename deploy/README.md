# Host setup for condaenvs

Each host runs `bin/condaenvs sync --unattended` monthly and pushes
snapshots to a branch on `origin`. Steps below are per host; `<alias>` is
a short lowercase kebab-case name that reveals nothing about the machine
(for example `pi1`) and `<hostname>` is the real machine name. Neither
the hostname nor home paths belong in the repository.

## Prerequisites

- miniforge installed under `$HOME`, with `base` untouched.
- PlantUML is an external tool: each host installs it separately (it
  needs a Java runtime). It is not part of any conda environment.

## Per-host steps

1. Clone the repository and `cd` into it.
2. Create a deploy key for this host:

       ssh-keygen -t ed25519 -N "" -f ~/.ssh/condaenvs_deploy -C "condaenvs <alias>"

3. Add `~/.ssh/condaenvs_deploy.pub` to the repository as a
   write-enabled deploy key titled `<hostname> (<alias>)`. The title is
   the only place the alias-to-machine mapping is recorded.
4. Add to `~/.ssh/config`:

       Host github-condaenvs
           HostName github.com
           IdentityFile ~/.ssh/condaenvs_deploy
           IdentitiesOnly yes

5. Point the checkout at that host entry:

       git remote set-url origin git@github-condaenvs:esba1ley/python-env-management.git

6. Commit with the GitHub noreply address, never a personal email:

       git config user.email 61120205+esba1ley@users.noreply.github.com

7. Record the host ID:

       bin/condaenvs host-id --set <alias>

8. Run a first, interactive sync and answer its prompts, from a shell
   with no owned environment active (conda cannot remove the active one;
   the tool skips it and reports a failure):

       conda deactivate    # repeat until base or none is active
       bin/condaenvs sync

9. Install the schedule:

       deploy/install-schedule.sh

   Use `deploy/install-schedule.sh --print` to inspect the rendered
   units without installing anything.

   - macOS installs a launchd agent (day 1 of each month, 03:00) into
     `~/Library/LaunchAgents`; the log is `~/Library/Logs/condaenvs.log`.
   - Linux installs a systemd user timer (`OnCalendar=monthly`,
     `Persistent=true`, up to 1h random delay); logs are in journald.
     User timers do not fire while logged out unless lingering is on:

         loginctl enable-linger $USER

## One-time repository step

Protect `develop` and `main` with a ruleset that requires a pull
request, blocks force-pushes and deletion, and lets only the repository
admin role bypass it. The admin (Erik) can still push local merges to
`develop` and `main`; deploy keys are not admins, so a compromised host can
only create branches:

    gh api repos/esba1ley/python-env-management/rulesets --method POST --input - <<'JSON'
    {
      "name": "protect-develop-and-main",
      "target": "branch",
      "enforcement": "active",
      "bypass_actors": [
        {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}
      ],
      "conditions": {
        "ref_name": {
          "include": ["refs/heads/develop", "refs/heads/main"],
          "exclude": []
        }
      },
      "rules": [
        {"type": "pull_request",
         "parameters": {
           "required_approving_review_count": 0,
           "dismiss_stale_reviews_on_push": false,
           "require_code_owner_review": false,
           "require_last_push_approval": false,
           "required_review_thread_resolution": false}},
        {"type": "non_fast_forward"},
        {"type": "deletion"}
      ]
    }
    JSON
