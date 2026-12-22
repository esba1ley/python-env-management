"""Post-process exported environment snapshots."""


def clean_export(text: str) -> str:
    """Remove the machine-specific ``prefix:`` line from an export.

    Parameters
    ----------
    text : str
        Output of ``conda env export``.

    Returns
    -------
    str
        The export with every line starting with ``prefix:`` removed.
        All other lines are returned unchanged.

    Notes
    -----
    Only lines starting at column 0 are matched, so an indented
    dependency such as ``prefix-tools=1.0`` is kept.
    """
    lines = text.splitlines(keepends=True)
    return "".join(
        line for line in lines if not line.startswith("prefix:")
    )
