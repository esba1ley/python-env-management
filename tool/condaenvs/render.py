"""Render stacked level templates into a conda environment spec."""

from collections.abc import Callable, Sequence
from io import StringIO

from ruamel.yaml import YAML

from condaenvs.naming import env_name, template_relpath


def _union(target: list, items: Sequence) -> None:
    """Append items not already in target (first occurrence wins)."""
    for item in items:
        if item not in target:
            target.append(item)


def render_spec(
    read_text: Callable[[str], str],
    levels: Sequence[str],
    level: str,
    version: str,
) -> dict:
    """Render the spec for ``level`` by stacking templates up to it.

    Parameters
    ----------
    read_text : callable
        Takes a repo-relative path and returns the file text.
    levels : sequence of str
        All levels, lowest first.
    level : str
        Target level; templates for levels up to and including it are used.
    version : str
        Python version such as ``"3.13"``; replaces ``X.YY`` in entries.

    Returns
    -------
    dict
        ``name``, ``channels`` and ``dependencies``; the last ends with a
        ``{"pip": [...]}`` entry only if any pip entries exist.
    """
    yaml = YAML(typ="safe")
    channels: list = []
    conda: list = []
    pip: list = []
    for lv in levels[: list(levels).index(level) + 1]:
        data = yaml.load(read_text(template_relpath(lv))) or {}
        _union(channels, data.get("channels") or [])
        for dep in data.get("dependencies") or []:
            if isinstance(dep, dict):
                _union(
                    pip,
                    [p.replace("X.YY", version) for p in dep.get("pip", [])],
                )
            else:
                _union(conda, [str(dep).replace("X.YY", version)])
    deps: list = list(conda)
    if pip:
        deps.append({"pip": pip})
    return {
        "name": env_name(level, version),
        "channels": channels,
        "dependencies": deps,
    }


def dump_yaml(data: dict) -> str:
    """Serialize ``data`` as block-style YAML.

    Parameters
    ----------
    data : dict
        Spec to serialize.

    Returns
    -------
    str
        YAML text.
    """
    yaml = YAML()
    yaml.default_flow_style = False
    yaml.indent(mapping=2, sequence=4, offset=2)
    buf = StringIO()
    yaml.dump(data, buf)
    return buf.getvalue()
