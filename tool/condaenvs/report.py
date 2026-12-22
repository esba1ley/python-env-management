"""Run report: what a sync did, scrubbed for public history."""

import re
from dataclasses import dataclass, field

_TAIL_LINES = 20


def scrub(text: str, home: str) -> str:
    """Replace the home directory in ``text`` with ``~``.

    Parameters
    ----------
    text : str
        Text that may contain absolute paths.
    home : str
        The home directory; a trailing ``/`` is ignored. If empty or
        ``/`` the text is returned unchanged, since replacing it would
        mangle every path.

    Returns
    -------
    str
        ``text`` with each occurrence of ``home`` not followed by a
        word character, ``.`` or ``-`` replaced by ``~``. So
        ``/Users/eb2`` and ``/Users/eb-old`` are not matched by
        ``/Users/eb``, but ``'/Users/eb'`` and ``/Users/eb:`` are.
    """
    home = home.rstrip("/")
    if not home:
        return text
    return re.sub(re.escape(home) + r"(?![\w.\-])", "~", text)


@dataclass(frozen=True)
class Failure:
    """A failed command.

    Parameters
    ----------
    env : str
        Environment name.
    command : str
        The command that failed.
    tail : str
        Trailing command output.
    """

    env: str
    command: str
    tail: str


@dataclass
class Report:
    """Outcome of one sync run."""

    platform: str
    host_id: str
    rebuilt: list[str] = field(default_factory=list)
    created: list[str] = field(default_factory=list)
    failed: list[Failure] = field(default_factory=list)
    unavailable: list[str] = field(default_factory=list)
    archived: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True when no command failed."""
        return not self.failed

    def text(self, home: str) -> str:
        """Render the body sections, scrubbed of ``home``.

        Parameters
        ----------
        home : str
            Home directory to replace with ``~``.

        Returns
        -------
        str
            Sections in fixed order, each only when non-empty, with no
            trailing whitespace.
        """
        blocks: list[str] = []
        simple = [
            ("Rebuilt", self.rebuilt),
            ("Created", self.created),
        ]
        later = [
            ("Not yet available", self.unavailable),
            ("Archived", self.archived),
            ("Removed", self.removed),
            ("Skipped decisions", self.skipped),
            ("Notes", self.notes),
        ]
        for title, items in simple:
            blocks.append(_section(title, items))
        if self.failed:
            lines = ["Failed:"]
            for f in self.failed:
                lines.append(f"- {f.env}: {f.command}")
                tail = f.tail.splitlines()[-_TAIL_LINES:]
                lines.extend(f"    {t}" for t in tail)
            blocks.append("\n".join(lines))
        for title, items in later:
            blocks.append(_section(title, items))
        body = "\n\n".join(b for b in blocks if b)
        body = scrub(body, home)
        return "\n".join(line.rstrip() for line in body.splitlines())

    def commit_message(self, home: str) -> str:
        """Build the commit message for the snapshot commit.

        Parameters
        ----------
        home : str
            Home directory to replace with ``~``.

        Returns
        -------
        str
            Subject line, blank line, then the body sections.
        """
        subject = (
            f"chore(envs): update snapshots on {self.platform} "
            f"host {self.host_id}"
        )
        body = self.text(home)
        return f"{subject}\n\n{body}\n" if body else f"{subject}\n"


def _section(title: str, items: list[str]) -> str:
    if not items:
        return ""
    return "\n".join([f"{title}:", *(f"- {i}" for i in items)])
