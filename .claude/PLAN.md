Approved in 20261218T235418Z-esbailey-condaenvs-plan-approval.

# condaenvs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Python CLI, run on miniforge `base`'s interpreter, that keeps
the README's standard `dev`/`sci`/`esb` environments built for every Python
version in the policy window, snapshots them per platform, and delivers the
snapshots to `origin` on a per-host branch.

**Architecture:** Small stdlib-only modules (policy, naming, rendering,
conda and git clients behind one injectable runner, snapshot, report,
decisions, lock) composed by a `sync` orchestrator and an `argparse` CLI. A
POSIX `sh` shim finds `base`'s Python. Scheduler units and a Claude Code
skill wrap the CLI.

**Tech Stack:** Python ≥3.12 stdlib + `ruamel.yaml` (from conda's own
dependencies); conda 26.x / mamba 2.x; git; pytest and ruff from `dev313`;
launchd and systemd user units.

**Spec:** `docs/superpowers/specs/2026-12-18-condaenvs-design.md`

## Global Constraints

- Runtime imports: stdlib and `ruamel.yaml` only. Nothing installed into `base`.
- `requires-python >= 3.12`; tested in `dev313` now, `dev312` and `dev314`
  once they exist (Task 12). PEP 8, numpydoc docstrings, ruff,
  `line-length = 79`.
- Channel `conda-forge` only.
- Owned environment names: `<level>3<minor>` for a level in `policy.yml`,
  plus `<that>__new`. Nothing else is ever created, changed or removed.
  (This Mac has `dev313-old`, `py313`, `tbms311`…: all must stay untouched.)
- Snapshot path: `envs/<level>/<level><XYY>-resources-<platform>.yml`;
  archived: `envs/<level>/<level><XYY>-resources-archived-<platform>.yml`.
- Template path: `envs/<level>/<level>XYY-resources-template.yml`.
- Branch: `ft/<branch_user>/snapshots-<platform>-<host-id>-<YYYY-MM>`.
- Commit subject: `chore(envs): update snapshots on <platform> host <host-id>`.
- No hostname, no `$HOME` path, no personal email in anything committed.
- The tool never rebases, amends, force-pushes, or commits to `develop`/`main`.
- Host ID file `$XDG_CONFIG_HOME/condaenvs/host-id` (default
  `~/.config/condaenvs/host-id`); state dir `$XDG_STATE_HOME/condaenvs`
  (default `~/.local/state/condaenvs`).
- Commits in this repo follow `<type>(<scope>): <description>` and end with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Work happens on
  `ft/esbailey/condaenvs`.

Commands used throughout (from repo root):

```bash
TEST='(cd tool && ~/miniforge3/bin/conda run -n dev313 python -m pytest -q)'
LINT='~/miniforge3/bin/conda run -n dev313 ruff check tool'
```

## Review Focus

- `primary: 3.10` unquoted in `policy.yml` parses as float `3.1`: must fail
  loudly, never build 3.1 environments. Test in Task 1.
- A run killed between "remove `<env>`" and "rename `<env>__new`" leaves a
  stray `__new` and no `<env>`: the next run must discard the stray `__new`
  and rebuild, not trust it. Test in Task 8.
- The host's checkout is dirty or on another branch when `sync` runs: its
  files, index and HEAD must be unchanged afterwards. Test in Task 7.
- A second `sync` in the same month after the branch was pushed (and maybe
  merged and deleted): adds a commit, never force-pushes, never errors.
  Test in Task 7.
- Solver output naming `/Users/<name>/…` ends up in a public commit body:
  must be scrubbed to `~/…`, with no false match on `/Users/<name>2`. Test
  in Task 6.

---

### Task 1: Track existing files, scaffold the package, policy module — DONE

**Files:**
- Commit as-is first: `README.md`, `envs/**` (currently untracked)
- Create: `tool/pyproject.toml`, `tool/condaenvs/__init__.py`,
  `tool/condaenvs/policy.py`, `tool/tests/test_policy.py`, `policy.yml`

**Interfaces:**
- Produces:
  - `class PolicyError(ValueError)`
  - `@dataclass(frozen=True) class Policy: primary: str; older: int; newer: int; levels: tuple[str, ...]; branch_user: str`
  - `parse_policy(text: str) -> Policy`
  - `window(policy: Policy) -> list[str]` — e.g. `["3.11", "3.12", "3.13", "3.14"]`
  - `calendar_primary(today: datetime.date) -> str`

- [ ] **Step 1: Commit the untracked baseline** so later deletions of the
  legacy snapshots go through git:
  `git add README.md envs && git commit -m "docs(envs): track environment policy and templates"`
- [ ] **Step 2: Write `tool/pyproject.toml`** with `[project] requires-python = ">=3.12"`,
  `[tool.pytest.ini_options] pythonpath = ["."]`, `testpaths = ["tests"]`,
  `[tool.ruff] line-length = 79`, `[tool.ruff.lint] select = ["E", "F", "W", "I", "D", "UP", "B"]`,
  `pydocstyle.convention = "numpy"`. No build backend: the package is run
  from source via `PYTHONPATH`.
- [ ] **Step 3: Write `policy.yml`** exactly as the spec's Policy file block
  (`primary: "3.13"`, `older: 2`, `newer: 1`, `levels: [dev, sci, esb]`,
  `branch_user: esbailey`).
- [ ] **Step 4: Write the failing tests** in `tool/tests/test_policy.py`:

```python
P = 'primary: "3.13"\nolder: 2\nnewer: 1\nlevels: [dev, sci, esb]\nbranch_user: esbailey\n'

def test_window_default():
    assert window(parse_policy(P)) == ["3.11", "3.12", "3.13", "3.14"]

def test_window_crosses_two_digit_minor():
    p = parse_policy(P.replace('"3.13"', '"3.9"'))
    assert window(p) == ["3.7", "3.8", "3.9", "3.10"]

def test_unquoted_primary_rejected():
    with pytest.raises(PolicyError, match="quote"):
        parse_policy(P.replace('"3.13"', "3.10"))

@pytest.mark.parametrize("key", ["primary", "older", "newer", "levels", "branch_user"])
def test_missing_key_rejected(key): ...  # drop the line; PolicyError naming key

def test_levels_tuple_and_user():
    p = parse_policy(P)
    assert p.levels == ("dev", "sci", "esb") and p.branch_user == "esbailey"

@pytest.mark.parametrize("d,expected", [
    (date(2026, 12, 18), "3.13"), (date(2027, 9, 30), "3.13"),
    (date(2027, 10, 1), "3.14"), (date(2026, 9, 30), "3.12")])
def test_calendar_primary(d, expected):
    assert calendar_primary(d) == expected
```

- [ ] **Step 5: Run** `eval $TEST` — Expected: FAIL (ImportError).
- [ ] **Step 6: Implement `tool/condaenvs/policy.py`.** Parse with
  `ruamel.yaml.YAML(typ="safe")`. `primary` must be a `str` matching
  `^3\.\d+$`, else `PolicyError` whose message says to quote it.
  `calendar_primary`: `3.(Y-2013)` from 1 October of year Y, else `3.(Y-2014)`.
- [ ] **Step 7: Run** `eval $TEST && eval $LINT` — Expected: all pass, no lint findings.
- [ ] **Step 8: Commit** `feat(condaenvs): add policy file and window derivation`.

### Task 2: Naming, paths and host ID — DONE

**Files:**
- Create: `tool/condaenvs/naming.py`, `tool/condaenvs/paths.py`,
  `tool/condaenvs/hostid.py`, `tool/tests/test_naming.py`,
  `tool/tests/test_hostid.py`

**Interfaces:**
- Produces (`naming`):
  - `env_name(level: str, version: str) -> str` — `("sci", "3.13") -> "sci313"`
  - `temp_name(name: str) -> str` — `name + "__new"`
  - `parse_env_name(name: str, levels: Sequence[str]) -> tuple[str, str] | None`
  - `template_relpath(level: str) -> str`
  - `snapshot_relpath(level: str, version: str, platform: str, archived: bool = False) -> str`
  - `branch_name(user: str, platform: str, host_id: str, today: date) -> str`
- Produces (`paths`): `config_dir(env: Mapping[str, str] = os.environ) -> Path`,
  `state_dir(env: Mapping[str, str] = os.environ) -> Path`
- Produces (`hostid`): `validate_host_id(value: str) -> str` (raises
  `ValueError`), `load_or_create_host_id(path: Path, make: Callable[[], str] = lambda: secrets.token_hex(4)) -> str`,
  `set_host_id(path: Path, alias: str) -> str`

- [ ] **Step 1: Write the failing tests:**

```python
LV = ("dev", "sci", "esb")

@pytest.mark.parametrize("name,expected", [
    ("sci313", ("sci", "3.13")), ("dev39", ("dev", "3.9")),
    ("esb310", ("esb", "3.10")), ("dev313-old", None), ("dev313__new", None),
    ("py313", None), ("tbms311", None), ("devtools", None), ("dev3", None),
    ("dev2713", None), ("dev3013", None)])   # leading-zero minor rejected
def test_parse_env_name(name, expected):
    assert parse_env_name(name, LV) == expected

def test_paths():
    assert template_relpath("sci") == "envs/sci/sciXYY-resources-template.yml"
    assert snapshot_relpath("sci", "3.13", "osx-arm64") == "envs/sci/sci313-resources-osx-arm64.yml"
    assert snapshot_relpath("dev", "3.11", "linux-64", archived=True) == "envs/dev/dev311-resources-archived-linux-64.yml"

def test_branch_name():
    assert branch_name("esbailey", "linux-aarch64", "pi1", date(2027, 1, 3)) == \
        "ft/esbailey/snapshots-linux-aarch64-pi1-2027-01"

def test_xdg_dirs(tmp_path):
    assert config_dir({"XDG_CONFIG_HOME": str(tmp_path)}) == tmp_path / "condaenvs"
    assert state_dir({"HOME": "/h"}) == Path("/h/.local/state/condaenvs")

@pytest.mark.parametrize("bad", ["Pi1", "pi_1", "-pi", "pi-", "", "a" * 33, "example-host.local"])
def test_invalid_alias(bad): ...  # validate_host_id raises ValueError

def test_host_id_generated_once(tmp_path):
    f = tmp_path / "condaenvs" / "host-id"
    assert load_or_create_host_id(f, make=lambda: "3f9a1c0e") == "3f9a1c0e"
    assert load_or_create_host_id(f, make=lambda: "ffffffff") == "3f9a1c0e"

def test_set_host_id_overrides(tmp_path):
    f = tmp_path / "host-id"
    set_host_id(f, "pi1")
    assert load_or_create_host_id(f) == "pi1"
```

- [ ] **Step 2: Run** `eval $TEST` — Expected: FAIL (ImportError).
- [ ] **Step 3: Implement.** `parse_env_name` regex
  `^(<levels>)3(0|[1-9]\d*)$` but reject minor `0`; version is `f"3.{minor}"`.
  Host ID rule: `^[a-z0-9]+(-[a-z0-9]+)*$`, length ≤ 32. Files written with
  a trailing newline, read with `.strip()`; parent dirs created.
- [ ] **Step 4: Run** `eval $TEST && eval $LINT` — Expected: pass.
- [ ] **Step 5: Commit** `feat(condaenvs): add env naming, XDG paths and host ID`.

### Task 3: Stacked templates and rendering — DONE

**Files:**
- Modify: `envs/dev/devXYY-resources-template.yml`,
  `envs/sci/sciXYY-resources-template.yml`
- Create: `envs/esb/esbXYY-resources-template.yml`,
  `tool/condaenvs/render.py`, `tool/tests/test_render.py`

**Interfaces:**
- Consumes: `naming.env_name`, `naming.template_relpath`
- Produces:
  - `render_spec(read_text: Callable[[str], str], levels: Sequence[str], level: str, version: str) -> dict`
    — `read_text` takes a repo-relative path; returns
    `{"name", "channels", "dependencies"}`, the last ending with
    `{"pip": [...]}` only if any pip entries exist
  - `dump_yaml(data: dict) -> str`

- [ ] **Step 1: Rewrite the templates** (contents decided with Erik,
  2026-12-18, from `esb312`'s top-level packages). Remove `name:` and
  `prefix:` everywhere.
  - `dev`: its current list **plus** `cmake`, `clang-format`, `cython`,
    `pkg-config`, `bump2version`, `pyside6`, `pyqtgraph`, `pytest-qt`,
    `qt6-3d`, `qt6-charts`, `qt6-datavis3d`, `qt6-multimedia`, `pyserial`,
    `sphinxcontrib-plantuml`, `myst-parser`, `sphinx_rtd_theme`,
    `rstcheck`, `pyspellchecker`.
  - `sci`: ipython, hdf5, h5py, numpy, matplotlib, pandas, scipy, seaborn,
    statsmodels, sympy, `numba`, `scikit-learn`, `pywavelets`, `opencv`,
    `pytables`, `pytorch`, `torchvision`, `numexpr` (no `python`, no pip
    block).
  - `esb` (conda): `jupyter`, `ipympl`, `glue-vispy-viewers`, `pvextractor`,
    `graphviz`, `numbers-parser`, `npx`, `tokyocabinet`; `pip:` `bitscope`,
    `calmap`, `golfball`.
  - Dropped from `esb312` (Erik, 2026-12-18): `breathe`, `esbonio`,
    `ghp-import`, pip `pyqt6`, `cairo-devel-conda-aarch64`, and the
    orphaned libraries.
- [ ] **Step 2: Dry-run solve the full `esb` stack** for each platform
  (`osx-arm64`, `linux-64`, `linux-aarch64`) and Python 3.11–3.14:
  `CONDA_OVERRIDE_GLIBC=2.36 mamba create -n solvecheck --dry-run --platform <p> -c conda-forge --override-channels python=<v> <dev+sci+esb conda packages>`
  (the glibc override is needed when solving Linux from macOS, or `pytorch`
  fails spuriously). Expected: all 12 solve — they did on 2026-12-18. Any
  failure goes to Erik before continuing.
- [ ] **Step 3: Write the failing tests** (an in-memory `read_text` dict):

```python
T = {"envs/dev/devXYY-resources-template.yml": "channels: [conda-forge]\ndependencies:\n  - click\n  - python=X.YY\n  - pip\n  - pip:\n      - ct3\n",
     "envs/sci/sciXYY-resources-template.yml": "channels: [conda-forge]\ndependencies:\n  - numpy\n  - click\n",
     "envs/esb/esbXYY-resources-template.yml": "channels: [conda-forge]\ndependencies: []\n"}

def test_dev_render():
    s = render_spec(T.__getitem__, LV, "dev", "3.12")
    assert s["name"] == "dev312" and s["channels"] == ["conda-forge"]
    assert s["dependencies"] == ["click", "python=3.12", "pip", {"pip": ["ct3"]}]

def test_sci_stacks_and_dedupes():
    s = render_spec(T.__getitem__, LV, "sci", "3.13")
    assert s["dependencies"] == ["click", "python=3.13", "pip", "numpy", {"pip": ["ct3"]}]

def test_empty_esb_equals_sci_contents():
    assert render_spec(T.__getitem__, LV, "esb", "3.13")["dependencies"] == \
        render_spec(T.__getitem__, LV, "sci", "3.13")["dependencies"]

def test_no_prefix_and_roundtrip():
    out = dump_yaml(render_spec(T.__getitem__, LV, "sci", "3.10"))
    assert "prefix" not in out and "python=3.10" in out

def test_real_templates_render():  # reads the repo's actual files
    root = Path(__file__).parents[2]
    s = render_spec(lambda p: (root / p).read_text(), LV, "sci", "3.13")
    assert "python=3.13" in s["dependencies"] and "scipy" in s["dependencies"]
```

- [ ] **Step 4: Run** `eval $TEST` — Expected: FAIL.
- [ ] **Step 5: Implement `render.py`.** Union in level order, first
  occurrence wins, exact-string dedupe; `X.YY` replaced in every string
  entry; channels unioned the same way. `dump_yaml` uses
  `ruamel.yaml.YAML()` with block style.
- [ ] **Step 6: Run** `eval $TEST && eval $LINT` — Expected: pass.
- [ ] **Step 7: Commit** `feat(envs): stack level templates and render specs`.

### Task 4: Runner and conda client — DONE

**Files:**
- Create: `tool/condaenvs/runner.py`, `tool/condaenvs/conda.py`,
  `tool/tests/fakes.py`, `tool/tests/test_conda.py`

**Interfaces:**
- Produces (`runner`):
  - `@dataclass(frozen=True) class Result: args: tuple[str, ...]; returncode: int; stdout: str; stderr: str` with property `ok: bool`
  - `class Runner(Protocol): def __call__(self, args: Sequence[str], *, cwd: Path | None = None) -> Result`
  - `subprocess_runner(args, *, cwd=None) -> Result` — never raises on non-zero
- Produces (`conda`): `class CondaError(RuntimeError)`;
  `class Conda(run: Runner, base: Path)` with
  - `platform() -> str` (`conda info --json` → `platform`)
  - `env_names() -> set[str]` (`conda env list --json`; basenames of paths whose parent is named `envs`; base excluded)
  - `create(name: str, spec: Path) -> Result` (`mamba env create -y -n NAME -f SPEC`)
  - `remove(name: str) -> Result` (`conda env remove -y -n NAME`)
  - `rename(old: str, new: str) -> Result` (`conda rename -n OLD NEW`)
  - `export(name: str) -> str` (`conda env export -n NAME --no-builds`; `CondaError` on failure)
  - `base_updates() -> list[str]` (`conda update -n base --dry-run --json conda mamba`; names from `actions.LINK`, `[]` when no actions)
  - `update_base() -> Result` (`conda update -n base -y conda mamba`)
  - `clean() -> Result` (`conda clean -y --tarballs --packages`; frees the package cache on small disks such as a Pi's SD card; hard-linked envs are unaffected)
  - executables are `base / "bin" / "conda"` and `base / "bin" / "mamba"`
- Produces (`tests/fakes.py`): `class FakeRunner` — constructed with a list
  of `(prefix: tuple[str, ...], Result | Callable[[list[str]], Result])`
  rules matched against `args` after stripping the executable's directory;
  records `calls: list[list[str]]`; unmatched calls raise `AssertionError`.

- [ ] **Step 1: Write the failing tests:** one per `Conda` method against
  `FakeRunner`, asserting the exact argv and parsing. Fixtures: `env list`
  JSON containing `"/b"`, `"/b/envs/sci313"`, `"/b/envs/dev313-old"`,
  `"/other/place/x"` → `{"sci313", "dev313-old"}`; dry-run JSON with
  `{"actions": {"LINK": [{"name": "conda"}]}}` → `["conda"]`, and
  `{"message": "All requested packages already installed."}` → `[]`;
  `export` non-zero → `CondaError`.
- [ ] **Step 2: Add the opt-in integration test** marked
  `@pytest.mark.skipif(os.environ.get("CONDAENVS_INTEGRATION") != "1", ...)`:
  creates `condaenvs_itest__new` from a spec with only `zlib`, renames it to
  `condaenvs_itest`, exports, removes; asserts `"zlib="` in the export.
- [ ] **Step 3: Run** `eval $TEST` — Expected: FAIL.
- [ ] **Step 4: Implement** `runner.py` (`subprocess.run(..., capture_output=True, text=True, check=False)`) and `conda.py`.
- [ ] **Step 5: Run** `eval $TEST && eval $LINT`, then once
  `CONDAENVS_INTEGRATION=1 eval $TEST` — Expected: all pass.
- [ ] **Step 6: Commit** `feat(condaenvs): add command runner and conda client`.

### Task 5: Snapshot post-processing — DONE

**Files:**
- Create: `tool/condaenvs/snapshot.py`, `tool/tests/test_snapshot.py`

**Interfaces:**
- Produces: `clean_export(text: str) -> str` — removes every line starting
  with `prefix:`; all other bytes unchanged.

- [ ] **Step 1: Write the failing tests:** export with
  `prefix: /Users/x/miniforge3/envs/sci313` as last line → line gone,
  everything above identical; text without prefix → unchanged; a
  dependency named `prefix-tools=1.0` inside the list is kept.
- [ ] **Step 2: Run** `eval $TEST` — Expected: FAIL.
- [ ] **Step 3: Implement** with a line filter on `line.startswith("prefix:")`.
- [ ] **Step 4: Run** `eval $TEST && eval $LINT` — Expected: pass.
- [ ] **Step 5: Commit** `feat(condaenvs): strip prefix from snapshots`.

### Task 6: Report, scrubbing and decisions — DONE

**Files:**
- Create: `tool/condaenvs/report.py`, `tool/condaenvs/decisions.py`,
  `tool/tests/test_report.py`, `tool/tests/test_decisions.py`

**Interfaces:**
- Produces (`report`):
  - `@dataclass(frozen=True) class Failure: env: str; command: str; tail: str`
  - `@dataclass class Report: platform: str; host_id: str; rebuilt: list[str]; created: list[str]; failed: list[Failure]; unavailable: list[str]; archived: list[str]; removed: list[str]; skipped: list[str]; notes: list[str]` (lists default empty), with
    `ok -> bool` (no `failed`), `text(home: str) -> str`, `commit_message(home: str) -> str`
  - `scrub(text: str, home: str) -> str`
- Produces (`decisions`): `class Decider(answers: Mapping[str, bool], *, unattended: bool, interactive: bool, ask: Callable[[str], bool])`
  with `decide(kind: str, prompt: str) -> bool | None`. Kinds:
  `"archive"`, `"remove_archived"`, `"update_base"`.

- [ ] **Step 1: Write the failing tests:**

```python
def test_scrub():
    assert scrub("err in /Users/eb/miniforge3/x", "/Users/eb") == "err in ~/miniforge3/x"
    assert scrub("/Users/eb2/x and /Users/eb", "/Users/eb") == "/Users/eb2/x and ~"

def test_commit_message():
    r = Report("linux-64", "pi1", rebuilt=["dev313"], failed=[Failure("sci314", "mamba env create", "nothing provides /Users/eb/x")],
               skipped=["archive sci311"])
    m = r.commit_message("/Users/eb")
    assert m.splitlines()[0] == "chore(envs): update snapshots on linux-64 host pi1"
    assert "dev313" in m and "sci314" in m and "archive sci311" in m
    assert "/Users/eb" not in m and not r.ok

def test_decider():
    ask = lambda p: True
    assert Decider({"archive": True}, unattended=False, interactive=False, ask=ask).decide("archive", "?") is True
    assert Decider({}, unattended=True, interactive=True, ask=ask).decide("archive", "?") is None
    assert Decider({}, unattended=False, interactive=True, ask=ask).decide("archive", "?") is True
    assert Decider({}, unattended=False, interactive=False, ask=ask).decide("archive", "?") is None
```

- [ ] **Step 2: Run** `eval $TEST` — Expected: FAIL.
- [ ] **Step 3: Implement.** `scrub` regex `re.escape(home) + r"(?![^/\s])"`.
  Commit body sections in fixed order, each listed only when non-empty:
  Rebuilt, Created, Failed (env, command, scrubbed tail ≤ 20 lines), Not
  yet available, Archived, Removed, Skipped decisions, Notes.
- [ ] **Step 4: Run** `eval $TEST && eval $LINT` — Expected: pass.
- [ ] **Step 5: Commit** `feat(condaenvs): add run report, path scrubbing and decisions`.

### Task 7: Git client — DONE

**Files:**
- Create: `tool/condaenvs/gitops.py`, `tool/tests/test_gitops.py`

**Interfaces:**
- Consumes: `runner.Runner`, `runner.subprocess_runner`
- Produces: `class GitError(RuntimeError)`; `class Git(run: Runner, repo: Path)` with
  - `fetch() -> None` (`git fetch --prune origin`)
  - `show(path: str, ref: str = "origin/develop") -> str`
  - `has_ref(ref: str) -> bool`
  - `open_worktree(path: Path, branch: str) -> None` — local branch exists → check it out; else `origin/<branch>` exists → new local branch from it; else new branch from `origin/develop`
  - `remove_worktree(path: Path) -> None` (`--force`)
  - `commit(worktree: Path, paths: Sequence[str], message: str) -> bool` — `git add -A -- <paths>`; `False` and no commit if nothing staged
  - `push(branch: str) -> Result` (`git push -u origin <branch>`, never `--force`)
  - `tool_behind() -> bool` — `git diff --quiet HEAD origin/develop -- tool bin` returns 1

- [ ] **Step 1: Write the failing tests with real git** in `tmp_path`: a
  bare `origin.git` with a `develop` branch holding `policy.yml` and
  `envs/dev/x.yml`; a clone (`checkout`) with `user.email` set. Tests:
  - `test_show_reads_origin_develop`: after a new commit pushed to origin
    from a second clone, `fetch()` then `show("policy.yml")` returns the
    new content while the checkout's file is unchanged.
  - `test_checkout_untouched`: checkout on another branch with an
    uncommitted edit and a staged file; after `open_worktree`, writing a
    file in the worktree, `commit`, `push`, `remove_worktree`: checkout's
    `git status --porcelain`, `HEAD` and file contents are identical to
    before.
  - `test_commit_nothing_changed` → `False`, no new commit.
  - `test_second_run_same_month`: run the open/commit/push cycle twice
    with the same branch (second time after deleting the local branch, and
    a third time after deleting it on origin); each push succeeds, origin
    branch history only grows (old tip is an ancestor of new tip).
  - `test_tool_behind`: push a change under `tool/` from another clone,
    `fetch()` → `True`; without it → `False`.
- [ ] **Step 2: Run** `eval $TEST` — Expected: FAIL.
- [ ] **Step 3: Implement `gitops.py`.** Every call is `git -C <repo> …`
  (or `-C <worktree>`); any non-zero result except the documented ones
  raises `GitError` with the scrubbed stderr.
- [ ] **Step 4: Run** `eval $TEST && eval $LINT` — Expected: pass.
- [ ] **Step 5: Commit** `feat(condaenvs): add git worktree delivery`.

### Task 8: Lock and sync orchestration — DONE

**Files:**
- Create: `tool/condaenvs/lock.py`, `tool/condaenvs/sync.py`,
  `tool/tests/test_lock.py`, `tool/tests/test_sync.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `class LockHeld(RuntimeError)`; `host_lock(path: Path) -> ContextManager[None]` (`fcntl.flock(LOCK_EX | LOCK_NB)`)
  - `rebuild_and_swap(conda: Conda, name: str, spec_text: str, workdir: Path, *, installed: set[str], new_version: bool) -> Literal["rebuilt", "created", "failed", "unavailable"]` plus the failing `Result` (return a small dataclass `Outcome(kind, result)`)
  - `@dataclass class SyncOptions: use_git: bool = True; push: bool = True; unattended: bool = False`
  - `run_sync(*, repo: Path, conda: Conda, git: Git | None, decider: Decider, host_id: str, today: date, home: str, state: Path, opts: SyncOptions) -> Report`

Behavior pinned by the spec (`sync` steps 1–6): lock at `state/lock`; with
git: `fetch`, worktree at a temp dir, policy and templates read via
`git.show`, snapshots written into the worktree; without git: read and
write the checkout. `new_version` means `version > policy.primary` and the
env was never installed (`unavailable` instead of `failed`). Legacy files
`envs/dev/dev313-resources.yml` and `envs/sci/sci313-resources.yml` are
removed only when `platform == "osx-arm64"`. Base Python minor
(`sys.version_info`) ≠ `primary` → a note. Last committed branch written
to `state/last-branch`. Worktree removed in `finally`. After all builds and decisions, `conda.clean()` runs once; its failure is a note, not a failure.

- [ ] **Step 1: Write the failing tests** (`FakeRunner`-backed `Conda`, tree in `tmp_path`, `git=None` unless stated):
  - `test_lock_excludes_second_holder`: inside `host_lock(p)`, a second `host_lock(p)` raises `LockHeld`.
  - `test_swap_order`: success → calls are exactly: `mamba env create … -n sci313__new`, `conda env remove -n sci313`, `conda rename -n sci313__new sci313`, in that order; outcome `rebuilt`.
  - `test_stray_new_discarded`: `installed={"sci313__new"}` → first call is `conda env remove -y -n sci313__new`, then create; outcome `created`.
  - `test_failure_keeps_old`: create fails → no remove of `sci313`; `sci313__new` removed; outcome `failed`.
  - `test_new_version_unavailable`: create fails for `dev314` never installed, primary 3.13 → `unavailable`, `report.ok` true.
  - `test_snapshots_written`: two in-window envs succeed → files at `snapshot_relpath(...)` contain export text minus `prefix:`.
  - `test_legacy_removed_only_on_osx`: platform `linux-64` → legacy files still exist; `osx-arm64` → gone.
  - `test_unowned_envs_untouched`: installed `{"dev313-old", "py313", "tbms311"}` → no call mentions them.
  - `test_out_of_window_skipped_when_unattended`: installed `sci310` → `report.skipped == ["archive sci310"]`, no rename of files, no remove.
  - `test_archive_and_remove`: answers archive+remove → `sci310-resources-archived-<platform>.yml` exists, plain one gone, `conda env remove -y -n sci310` called; `report.archived`/`removed` set.
  - `test_base_update_skipped_and_applied`: `base_updates()` → `["conda"]`; unattended → skipped `"update base (conda)"`; answered → `conda update -n base -y conda mamba` called.
  - `test_with_git_no_hostname`: real temp git repo (Task 7 fixture), `socket.gethostname()` patched to `"example-host"` → branch exists on origin with the Global Constraints name, and `"example-host"` appears nowhere in `git log -p` of origin.
  - `test_clean_runs_once`: after a sync with two builds, exactly one `conda clean -y --tarballs --packages` call, after the last build.
  - `test_push_failure`: origin URL broken after commit → report has a failure, `ok` false, local branch has the commit.
- [ ] **Step 2: Run** `eval $TEST` — Expected: FAIL.
- [ ] **Step 3: Implement `lock.py` and `sync.py`.** Spec files written to
  `workdir` via `tempfile`. Envs built in policy level order per version;
  one failure never stops the remaining builds.
- [ ] **Step 4: Run** `eval $TEST && eval $LINT` — Expected: pass.
- [ ] **Step 5: Commit** `feat(condaenvs): add sync with rebuild-and-swap and archiving`.

### Task 9: CLI and shim — DONE

**Files:**
- Create: `tool/condaenvs/cli.py`, `tool/condaenvs/__main__.py`,
  `bin/condaenvs`, `tool/tests/test_cli.py`

**Interfaces:**
- Consumes: all modules above.
- Produces: `main(argv: Sequence[str] | None = None) -> int`. Subcommands:
  - `status` — host ID, platform, window, calendar mismatch warning,
    installed owned envs, envs a sync would create, out-of-window envs
    pending archive, pending base updates, "tool code behind origin/develop".
    Reads policy from `origin/develop` if that ref exists locally (no
    fetch), else the checkout. No writes except creating the host ID.
  - `render ENV` — prints `dump_yaml(render_spec(...))` from the checkout;
    exit 2 for a name `parse_env_name` rejects.
  - `sync [--unattended] [--archive] [--remove-archived] [--update-base] [--no-git] [--no-push]`
    — `--unattended` with any decision flag is a usage error (exit 2).
    Exit 0 if `report.ok`, 1 otherwise, 3 on `LockHeld`.
  - `push` — pushes the branch in `state/last-branch`; exit 1 if none.
  - `host-id [--set ALIAS]` — prints the ID; `--set` validates and stores.
- `bin/condaenvs` (POSIX `sh`, executable): base =
  `$CONDAENVS_BASE`, else `$(conda info --base)` if `conda` is on `PATH`,
  else `$HOME/miniforge3`; export `CONDAENVS_BASE`; python =
  `$CONDAENVS_PYTHON` or `$CONDAENVS_BASE/bin/python`;
  `PYTHONPATH="<repo>/tool" exec "$python" -m condaenvs "$@"`. `Conda`'s
  `base` comes from `CONDAENVS_BASE`, default `sys.prefix`.

- [ ] **Step 1: Write the failing tests:** `main(["render", "sci313"])`
  prints YAML containing `name: sci313` and `python=3.13`;
  `main(["render", "py313"]) == 2`; `main(["sync", "--unattended", "--archive"]) == 2`;
  `main(["host-id", "--set", "pi1"])` with `XDG_CONFIG_HOME` = tmp then
  `main(["host-id"])` prints `pi1`; `main(["push"]) == 1` with empty state;
  shim test: `subprocess.run(["bin/condaenvs", "host-id"], env={..., "CONDAENVS_PYTHON": sys.executable, "CONDAENVS_BASE": "/nonexistent", "XDG_CONFIG_HOME": tmp})`
  exits 0 and prints an 8-hex-character ID.
- [ ] **Step 2: Run** `eval $TEST` — Expected: FAIL.
- [ ] **Step 3: Implement** `cli.py` (argparse subparsers; `interactive =
  sys.stdin.isatty()`; `ask` uses `input()` with `[y/N]`), `__main__.py`,
  and the shim (`chmod +x`).
- [ ] **Step 4: Run** `eval $TEST && eval $LINT`, then by hand
  `bin/condaenvs status` and `bin/condaenvs render sci313` on this Mac —
  Expected: tests pass; status lists `dev313`, `sci313`, `esb311`–`esb313`
  as owned and does not list `dev313-old` or `tbms311`.
- [ ] **Step 5: Commit** `feat(condaenvs): add CLI and base-python shim`.

### Task 10: Scheduling and host install — DONE

**Files:**
- Create: `deploy/launchd/io.github.esba1ley.condaenvs.plist.in`,
  `deploy/systemd/condaenvs.service.in`, `deploy/systemd/condaenvs.timer`,
  `deploy/install-schedule.sh`, `deploy/README.md`,
  `tool/tests/test_deploy.py`

**Interfaces:**
- `deploy/install-schedule.sh [--print]` (POSIX `sh`): substitutes
  `@REPO@`, `@HOME@`, `@PATH@` (directory of `command -v git`, then
  `/usr/bin:/bin`); on macOS installs the plist into
  `~/Library/LaunchAgents` and runs `launchctl bootstrap gui/$(id -u)`; on
  Linux installs into `~/.config/systemd/user`, runs
  `systemctl --user daemon-reload && systemctl --user enable --now condaenvs.timer`
  and tells the user to run `loginctl enable-linger $USER` (user timers do
  not fire while logged out otherwise). `--print` writes the rendered
  units to stdout and installs nothing.

Pinned unit values: launchd `StartCalendarInterval` `Day=1 Hour=3 Minute=0`,
`ProgramArguments` = `@REPO@/bin/condaenvs sync --unattended`, logs
`@HOME@/Library/Logs/condaenvs.log`; systemd `OnCalendar=monthly`,
`Persistent=true`, `RandomizedDelaySec=1h`, service `Type=oneshot`.

- [ ] **Step 1: Write the failing tests:** run `install-schedule.sh --print`
  with `HOME` = tmp; parse the plist part with `plistlib` and assert the
  pinned values; assert the timer text has `OnCalendar=monthly` and
  `Persistent=true`; assert no `@` placeholders remain.
- [ ] **Step 2: Run** `eval $TEST` — Expected: FAIL.
- [ ] **Step 3: Write the unit files, script and `deploy/README.md`.** The
  README's per-host steps, in order: clone; `ssh-keygen -t ed25519 -N "" -f ~/.ssh/condaenvs_deploy -C "condaenvs <alias>"`;
  add it as a write-enabled deploy key titled `<hostname> (<alias>)`;
  `~/.ssh/config` `Host github-condaenvs` (`HostName github.com`,
  `IdentityFile ~/.ssh/condaenvs_deploy`, `IdentitiesOnly yes`);
  `git remote set-url origin git@github-condaenvs:esba1ley/python-env-management.git`;
  `git config user.email 61120205+esba1ley@users.noreply.github.com`;
  `bin/condaenvs host-id --set <alias>`; first interactive `bin/condaenvs sync`;
  `deploy/install-schedule.sh`. One-time repo step: the ruleset on
  `develop` and `main` (require PR, block force-push and deletion, no
  bypass), with the `gh api` command to create it.
- [ ] **Step 4: Run** `eval $TEST && eval $LINT`, plus
  `plutil -lint` on the printed plist — Expected: pass, `OK`.
- [ ] **Step 5: Commit** `feat(deploy): add monthly launchd and systemd schedules`.

### Task 11: Claude Code command — DONE

**Files:**
- Create: `.claude/skills/conda-envs/SKILL.md`

- [ ] **Step 1: Write the skill.** Frontmatter `name: conda-envs`,
  description: run the standard conda environment sync interactively. Body,
  in order: run `bin/condaenvs status`; summarize window, changes and
  pending decisions; ask Erik each pending decision (AskUserQuestion);
  run `bin/condaenvs sync --no-push` with the chosen flags (long timeout;
  run in background and wait for the notification); summarize the report
  and local commit; ask before `bin/condaenvs push`. Never pass
  `--unattended`; never push without an explicit yes.
- [ ] **Step 2: Verify** the skill is listed in a fresh Claude Code
  session in this repo (`/conda-envs` appears) — Expected: listed.
- [ ] **Step 3: Commit** `feat(claude): add conda-envs interactive command`.

### Task 12: Documentation, design record, live run — DOING (Steps 5-6 await Erik)

**Files:**
- Modify: `README.md`, `.claude/CLAUDE.md`, `.claude/ARCHITECTURE.md`

- [ ] **Step 1: README.** Add sections: policy file and the October
  rollover (edit `primary`, review, merge); template stacking; snapshot and
  archive filenames; commands; pointer to `deploy/README.md`.
- [ ] **Step 2: `.claude/CLAUDE.md`.** Build: none (run from source via
  `bin/condaenvs`). Test: the `TEST` command. Lint: the `LINT` command.
  Entry points: `tool/condaenvs/cli.py`, `sync.py`.
- [ ] **Step 3: `.claude/ARCHITECTURE.md`.** Replace the components with
  the built modules; mark elements decided by the approved design
  **fixed**, leave the one-resolver-per-platform upgrade **open**.
- [ ] **Step 4: Full verification:** `eval $TEST && eval $LINT` — Expected: pass.
- [ ] **Step 5: Live run on this Mac — only with Erik present and the `esb`
  solve check clean (Task 3 Step 2).** `bin/condaenvs sync --no-git` in the
  background; expect roughly 12 builds. Afterwards: `conda env list` shows
  `dev/sci/esb` × `311–314` (or 314 reported unavailable); unowned envs
  unchanged; snapshot files written into the checkout. Leave them
  uncommitted for Erik to review; they are not part of Step 7's commit.
- [ ] **Step 6: Cross-version tests:** run the `TEST` command with
  `-n dev312` and `-n dev314` — Expected: pass on both.
- [ ] **Step 7: Commit** `docs(condaenvs): document tool, policy and design record`.
