from pathlib import Path

import pytest

from msa7.adb import AdbError
from msa7.caches import (
    AppCache,
    clear_one,
    free_bytes,
    parse_diskstats,
    supports_cache_only,
    trim_all,
)

FIXTURE = Path(__file__).parent / "fixtures" / "diskstats.txt"


class Scripted:
    def __init__(self, replies: dict[str, str]) -> None:
        self.replies = replies
        self.calls: list[tuple[str, ...]] = []

    def shell(self, *args: str, check: bool = True) -> str:
        self.calls.append(args)
        return self.replies.get(" ".join(args), "")

    def pull(self, remote: str, local: Path) -> None:
        raise NotImplementedError


HELP = {"pm help": "  clear [--user USER_ID] [--cache-only] PACKAGE\n"}


def test_caches_are_paired_sorted_and_non_empty() -> None:
    assert parse_diskstats(FIXTURE.read_text()) == (
        AppCache("com.big", 9000),
        AppCache("com.small", 100),
    )


@pytest.mark.parametrize(
    "text",
    [
        'Package Names: ["a","b"]\nCache Sizes: [1]',
        "Package Names: [broken\nCache Sizes: [1]",
        "nothing useful",
    ],
)
def test_unreadable_diskstats_raises(text: str) -> None:
    with pytest.raises(AdbError):
        parse_diskstats(text)


def test_clear_one_only_clears_cache() -> None:
    phone = Scripted({**HELP, "pm clear --cache-only com.big": "Success\n"})
    clear_one(phone, "com.big")
    clears = [c for c in phone.calls if c[:2] == ("pm", "clear")]
    assert clears == [("pm", "clear", "--cache-only", "com.big")]


def test_clear_one_refuses_when_phone_lacks_cache_only() -> None:
    phone = Scripted({"pm help": "  clear [--user USER_ID] PACKAGE\n"})
    assert not supports_cache_only(phone)
    with pytest.raises(AdbError):
        clear_one(phone, "com.big")
    assert all(c[:2] != ("pm", "clear") for c in phone.calls)


@pytest.mark.parametrize("name", ["", "--user", "com.big; rm", "a b"])
def test_clear_one_rejects_odd_package_names(name: str) -> None:
    phone = Scripted(HELP)
    with pytest.raises(ValueError):
        clear_one(phone, name)
    assert phone.calls == []


def test_clear_one_reports_phone_refusal() -> None:
    phone = Scripted({**HELP, "pm clear --cache-only com.big": "Failed\n"})
    with pytest.raises(AdbError, match="com.big"):
        clear_one(phone, "com.big")


def test_trim_all_uses_trim_command_only() -> None:
    phone = Scripted({})
    trim_all(phone)
    assert phone.calls == [("pm", "trim-caches", "999G")]


def test_free_bytes_reads_available_column() -> None:
    table = (
        "Filesystem 1K-blocks Used Available Use% Mounted on\n/dev/block/dm-5 100 60 40 60% /data\n"
    )
    assert free_bytes(Scripted({"df -k /data": table})) == 40 * 1024


def test_free_bytes_raises_on_unknown_output() -> None:
    with pytest.raises(AdbError):
        free_bytes(Scripted({}))
