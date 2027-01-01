from pathlib import Path

import pytest

from msa7.adb import AdbError
from msa7.listing import RemoteFile, existing, find_files


class Phone:
    def __init__(self, listing: str = "", present: tuple[str, ...] = ("/a", "/b")) -> None:
        self.listing, self.present = listing, present
        self.finds: list[tuple[str, ...]] = []
        self.error: AdbError | None = None

    def shell(self, *args: str, check: bool = True) -> str:
        if args[:2] == ("sh", "-c"):
            return "".join("y\n" if p in self.present else "n\n" for p in args[4:])
        self.finds.append(args)
        if self.error and check:
            raise self.error
        return self.listing

    def pull(self, remote: str, local: Path) -> None:
        raise NotImplementedError


def test_reads_size_date_and_name() -> None:
    phone = Phone("7|1767467335.126489754|/a/x|y صباح.jpg\n3|12|/a/z.jpg\n")
    assert find_files(phone, ["/a"]) == (
        RemoteFile("/a/x|y صباح.jpg", 7, 1767467335),
        RemoteFile("/a/z.jpg", 3, 12),
    )


def test_listing_never_passes_names_to_another_program() -> None:
    """`-exec … +` overflows Android's argument limit in big folders."""
    phone = Phone()
    find_files(phone, ["/a"])
    assert "-printf" in phone.finds[0] and "-exec" not in phone.finds[0]


def test_only_existing_folders_are_searched() -> None:
    phone = Phone()
    find_files(phone, ["/a", "/gone", "/b"])
    assert phone.finds[0][:4] == ("find", "/a", "/b", "-type")
    assert find_files(phone, ["/gone"]) == ()
    assert len(phone.finds) == 1


def test_incomplete_listing_is_an_error() -> None:
    phone = Phone("7|1|/a/x.jpg\n")
    phone.error = AdbError("Argument list too long")
    with pytest.raises(AdbError, match="too long"):
        find_files(phone, ["/a"])


def test_unreadable_line_is_an_error() -> None:
    with pytest.raises(AdbError):
        find_files(Phone("7|1|/a/x.jpg\ngarbage\n"), ["/a"])


def test_existing_needs_one_answer_per_path() -> None:
    class Silent(Phone):
        def shell(self, *args: str, check: bool = True) -> str:
            return ""

    assert existing(Phone(), ["/a", "/gone"]) == ("/a",)
    with pytest.raises(AdbError):
        existing(Silent(), ["/a"])
