"""Thin client over the ``conda`` and ``mamba`` executables."""

import json
from collections.abc import Sequence
from pathlib import Path

from condaenvs.runner import Result, Runner


class CondaError(RuntimeError):
    """A conda command that must succeed did not."""


class Conda:
    """Run conda commands against one miniforge installation.

    Parameters
    ----------
    run : Runner
        Command runner.
    base : pathlib.Path
        Root of the conda installation (its ``base`` environment).
    """

    def __init__(self, run: Runner, base: Path) -> None:
        self._run = run
        self._conda = str(base / "bin" / "conda")
        self._mamba = str(base / "bin" / "mamba")

    def _json(self, *args: str) -> dict:
        res = self._run([self._conda, *args])
        if not res.ok:
            raise CondaError(f"conda {' '.join(args)}: {res.stderr.strip()}")
        return json.loads(res.stdout)

    def platform(self) -> str:
        """Return conda's platform string, e.g. ``osx-arm64``."""
        return self._json("info", "--json")["platform"]

    def env_names(self) -> set[str]:
        """Return names of named environments under an ``envs`` dir.

        The base environment and environments elsewhere are excluded.
        """
        paths = self._json("env", "list", "--json")["envs"]
        return {
            Path(p).name for p in paths if Path(p).parent.name == "envs"
        }

    def create(self, name: str, spec: Path) -> Result:
        """Create environment ``name`` from the spec file with mamba."""
        return self._run(
            [self._mamba, "env", "create", "-y", "-n", name, "-f", str(spec)]
        )

    def remove(self, name: str) -> Result:
        """Remove environment ``name``."""
        return self._run([self._conda, "env", "remove", "-y", "-n", name])

    def clone(self, src: str, dst: str) -> Result:
        """Create environment ``dst`` as a clone of ``src`` with mamba.

        Unlike ``conda rename``, this handles packages with a version
        epoch; it does not carry over pip-installed packages.
        """
        return self._run(
            [self._mamba, "create", "-y", "-n", dst, "--clone", src]
        )

    def pip_install(self, name: str, requirements: Sequence[str]) -> Result:
        """Install pip ``requirements`` into environment ``name``.

        ``--no-input`` keeps unattended runs from ever prompting.
        """
        return self._run(
            [self._mamba, "run", "-n", name, "python", "-m", "pip",
             "install", "--no-input", *requirements]
        )

    def export(self, name: str) -> str:
        """Return the build-free YAML export of environment ``name``.

        Raises
        ------
        CondaError
            If the export fails.
        """
        res = self._run(
            [self._conda, "env", "export", "-n", name, "--no-builds"]
        )
        if not res.ok:
            raise CondaError(f"export {name}: {res.stderr.strip()}")
        return res.stdout

    def base_updates(self) -> list[str]:
        """Return names of ``conda``/``mamba`` packages a base update links.

        Returns
        -------
        list of str
            Empty when nothing would change.
        """
        data = self._json(
            "update", "-n", "base", "--dry-run", "--json", "conda", "mamba"
        )
        link = (data.get("actions") or {}).get("LINK") or []
        return [pkg["name"] for pkg in link]

    def update_base(self) -> Result:
        """Update ``conda`` and ``mamba`` in the base environment."""
        return self._run(
            [self._conda, "update", "-n", "base", "-y", "conda", "mamba"]
        )

    def clean(self) -> Result:
        """Delete cached tarballs and unused packages.

        Frees space on small disks; hard-linked environments are
        unaffected.
        """
        return self._run(
            [self._conda, "clean", "-y", "--tarballs", "--packages"]
        )
