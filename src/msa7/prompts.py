"""Questions answered with the arrow keys."""

from collections.abc import Sequence
from dataclasses import dataclass

import questionary
from questionary import Choice, Style

STYLE = Style(
    [
        ("qmark", "fg:ansigreen bold"),
        ("question", "bold"),
        ("pointer", "fg:ansigreen bold"),
        ("highlighted", "fg:ansigreen bold"),
        ("selected", "fg:ansigreen"),
        ("answer", "fg:ansigreen"),
    ]
)


@dataclass(frozen=True)
class Option[T]:
    label: str
    value: T


def choose[T](question: str, options: Sequence[Option[T]]) -> T:
    """One option, picked with the arrow keys and Enter."""
    rows = [Choice(option.label, value=index) for index, option in enumerate(options)]
    picked: int = questionary.select(
        question, rows, style=STYLE, instruction="(arrows, then Enter)"
    ).unsafe_ask()
    return options[picked].value


def tick[T](question: str, options: Sequence[Option[T]]) -> tuple[T, ...]:
    """Any number of options. Nothing is ticked to begin with."""
    rows = [Choice(option.label, value=index) for index, option in enumerate(options)]
    picked: list[int] = questionary.checkbox(
        question,
        rows,
        style=STYLE,
        instruction="(Space ticks, type to search, Enter when done)",
        use_jk_keys=False,
        use_search_filter=True,
    ).unsafe_ask()
    return tuple(options[index].value for index in sorted(picked))


def agree(question: str) -> bool:
    """Yes or no. No comes first, so pressing Enter alone never deletes."""
    return choose(question, [Option("No", False), Option("Yes", True)])
