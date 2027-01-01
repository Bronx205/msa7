"""List files on the phone with size and date."""

from collections.abc import Sequence
from dataclasses import dataclass

from msa7.adb import Phone

NEWLINE_PATTERN = "*\n*"


@dataclass(frozen=True)
class RemoteFile:
    path: str
    bytes: int
    mtime: int


def _parse_line(line: str) -> RemoteFile | None:
    parts = line.split("|", 2)
    if len(parts) != 3 or not (parts[0].isdigit() and parts[1].isdigit()):
        return None
    return RemoteFile(parts[2], int(parts[0]), int(parts[1]))


def find_files(phone: Phone, roots: Sequence[str]) -> tuple[RemoteFile, ...]:
    """Files under the roots. Missing roots are fine; newline names are left out."""
    output = phone.shell(
        "find", *roots, "-type", "f", "!", "-path", NEWLINE_PATTERN,
        "-exec", "stat", "-c", "%s|%Y|%n", "{}", "+",
        check=False,
    )  # fmt: skip
    parsed = (_parse_line(line) for line in output.split("\n"))
    return tuple(item for item in parsed if item is not None)


def count_newline_names(phone: Phone, roots: Sequence[str]) -> int:
    output = phone.shell(
        "find", *roots, "-type", "f", "-path", NEWLINE_PATTERN, "-exec", "echo", "x", ";",
        check=False,
    )  # fmt: skip
    return output.split().count("x")
