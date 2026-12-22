"""Decide destructive or notable actions, interactively or not."""

from collections.abc import Callable, Mapping


class Decider:
    """Resolve yes/no decisions from presets, or by asking.

    Parameters
    ----------
    answers : Mapping[str, bool]
        Preset answers keyed by kind (``"archive"``,
        ``"remove_archived"``, ``"update_base"``).
    unattended : bool
        If true, never ask; unanswered kinds are deferred.
    interactive : bool
        Whether a person can be asked (stdin is a terminal).
    ask : Callable[[str], bool]
        Prompts the person with a question and returns the answer.
    """

    def __init__(
        self,
        answers: Mapping[str, bool],
        *,
        unattended: bool,
        interactive: bool,
        ask: Callable[[str], bool],
    ) -> None:
        self._answers = answers
        self._unattended = unattended
        self._interactive = interactive
        self._ask = ask

    def decide(self, kind: str, prompt: str) -> bool | None:
        """Return the decision for ``kind``.

        Parameters
        ----------
        kind : str
            Decision kind, the key into the preset answers.
        prompt : str
            Question shown when the person must be asked.

        Returns
        -------
        bool or None
            The preset answer if any; otherwise the person's answer
            when attended and interactive; otherwise ``None``
            (deferred, to be reported as skipped).
        """
        if kind in self._answers:
            return self._answers[kind]
        if self._unattended or not self._interactive:
            return None
        return self._ask(prompt)
