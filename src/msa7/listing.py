"""List files on the phone with size and date."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from msa7.adb import AdbError, Phone

NEWLINE_PATTERN = "*\n*"
LISTING_LINE = re.compile(r"(\d+)\|(-?\d+)(?:\.\d+)?\|(.+)")
EXISTS_SCRIPT = 'for f; do if [ -e "$f" ]; then echo y; else echo n; fi; done'


@dataclass(frozen=True)
class RemoteFile:
    path: str
    bytes: int
    mtime: int


def existing(phone: Phone, paths: Sequence[str]) -> tuple[str, ...]:
    """The paths that exist. Raises unless the phone answers for every one."""
    answers = phone.shell("sh", "-c", EXISTS_SCRIPT, "sh", *paths).split()
    if len(answers) != len(paths):
        raise AdbError("The phone did not say which files exist.")
    return tuple(path for path, answer in zip(paths, answers, strict=True) if answer == "y")


def _parse_line(line: str) -> RemoteFile:
    match = LISTING_LINE.fullmatch(line)
    if match is None:
        raise AdbError("The phone sent a file list msa7 cannot read.")
    return RemoteFile(match[3], int(match[1]), int(match[2]))


def find_files(phone: Phone, roots: Sequence[str]) -> tuple[RemoteFile, ...]:
    """Every file under the roots that exist, except names containing a newline."""
    present = existing(phone, roots)
    if not present:
        return ()
    output = phone.shell(
        "find", *present, "-type", "f", "!", "-path", NEWLINE_PATTERN,
        "-printf", "%s|%T@|%p\\n",
    )  # fmt: skip
    return tuple(_parse_line(line) for line in output.split("\n") if line)


def count_newline_names(phone: Phone, roots: Sequence[str]) -> int:
    output = phone.shell(
        "find", *roots, "-type", "f", "-path", NEWLINE_PATTERN, "-exec", "echo", "x", ";",
        check=False,
    )  # fmt: skip
    return output.split().count("x")
