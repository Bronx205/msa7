from pathlib import Path

import pytest

from msa7.adb import AdbError, DeviceLost
from msa7.leftovers import Leftover, scan_leftovers


class Phone:
    def __init__(
        self,
        found: dict[str, str] | None = None,
        folders: dict[str, str | Exception] | None = None,
        packages: str = "package:com.here\n",
    ) -> None:
        self.found = found or {}
        self.folders = folders or {}
        self.packages = packages
        self.calls: list[tuple[str, ...]] = []

    def shell(self, *args: str, check: bool = True) -> str:
        self.calls.append(args)
        if args[0] == "sh":
            return "y\n" * len(args[4:])
        if args[0] == "find":
            return "".join(out for root, out in self.found.items() if root in args)
        if args[:3] == ("pm", "list", "packages"):
            assert "-u" in args
            return self.packages
        if args[0] == "ls":
            reply = self.folders.get(args[-1], "")
            if isinstance(reply, Exception):
                raise reply
            return reply
        if args[0] == "du":
            return f"5\t{args[-1]}\n"
        raise AssertionError(args)

    def pull(self, remote: str, local: Path) -> None:
        raise NotImplementedError


def test_finds_apks_and_thumbnails_but_not_documents() -> None:
    phone = Phone(
        found={
            "/sdcard/Download": "10|1|/sdcard/Download/a b.apk\n9|1|/sdcard/Download/cv.pdf\n",
            "/sdcard/DCIM/.thumbnails": "3|1|/sdcard/DCIM/.thumbnails/1.jpg\n",
        }
    )
    assert scan_leftovers(phone).items == (
        Leftover("/sdcard/Download/a b.apk", 10, "apk", 1),
        Leftover("/sdcard/DCIM/.thumbnails/1.jpg", 3, "thumbnail", 1),
    )


def test_only_old_temp_files_are_listed() -> None:
    now = 100 * 86400
    old, fresh = now - 8 * 86400, now - 6 * 86400
    phone = Phone(
        found={
            "/sdcard/Download": f"1|{old}|/sdcard/Download/o.tmp\n"
            f"1|{fresh}|/sdcard/Download/f.crdownload\n"
        }
    )
    assert [i.path for i in scan_leftovers(phone, now=now).items] == ["/sdcard/Download/o.tmp"]


def test_orphans_are_folders_of_missing_packages() -> None:
    phone = Phone(folders={"/sdcard/Android/media": "com.here\ncom.gone\nnotes\n"})
    assert scan_leftovers(phone).items == (
        Leftover("/sdcard/Android/media/com.gone", 5 * 1024, "orphan"),
    )


def test_empty_package_list_reports_no_orphans() -> None:
    phone = Phone(folders={"/sdcard/Android/media": "com.gone\n"}, packages="")
    assert scan_leftovers(phone).items == ()


def test_unreadable_folder_is_skipped_and_reported() -> None:
    phone = Phone(
        folders={
            "/sdcard/Android/data": AdbError("Permission denied"),
            "/sdcard/Android/media": "com.gone\n",
        }
    )
    scan = scan_leftovers(phone)
    assert scan.skipped == ("/sdcard/Android/data",)
    assert [i.path for i in scan.items] == ["/sdcard/Android/media/com.gone"]


def test_lost_phone_is_not_treated_as_unreadable_folder() -> None:
    with pytest.raises(DeviceLost):
        scan_leftovers(Phone(folders={"/sdcard/Android/data": DeviceLost("gone")}))


def test_recent_installers_are_not_listed() -> None:
    now = 100 * 86400
    old, fresh = now - 31 * 86400, now - 29 * 86400
    listing = f"1|{old}|/sdcard/Download/o.apk\n1|{fresh}|/sdcard/Download/f.apk\n"
    (only,) = scan_leftovers(Phone(found={"/sdcard/Download": listing}), now=now).items
    assert (only.path, only.mtime) == ("/sdcard/Download/o.apk", old)
