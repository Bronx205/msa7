"""Find installers, thumbnails, stale downloads and folders of removed apps."""

import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from msa7.adb import AdbError, DeviceLost, Phone
from msa7.caches import PACKAGE_NAME
from msa7.guard import check_deletable
from msa7.listing import RemoteFile, find_files

Kind = Literal["apk", "thumbnail", "temp", "orphan"]
DOWNLOADS = "/sdcard/Download"
THUMBNAIL_ROOTS = tuple(
    f"/sdcard/{folder}/.thumbnails" for folder in ("DCIM", "Pictures", "Movies", "Music")
)
APP_FOLDERS = ("/sdcard/Android/data", "/sdcard/Android/media")
TEMP_AGE_SECONDS = 7 * 86400
APK_AGE_SECONDS = 30 * 86400


@dataclass(frozen=True)
class Leftover:
    path: str
    bytes: int
    kind: Kind
    mtime: int = 0


@dataclass(frozen=True)
class LeftoverScan:
    items: tuple[Leftover, ...]
    skipped: tuple[str, ...]


def _kind_of(file: RemoteFile, now: int) -> Kind | None:
    try:
        check_deletable(file.path)
    except ValueError:
        return None
    if "/.thumbnails/" in file.path:
        return "thumbnail"
    is_apk = file.path.lower().endswith(".apk")
    if now - file.mtime <= (APK_AGE_SECONDS if is_apk else TEMP_AGE_SECONDS):
        return None
    return "apk" if is_apk else "temp"


def _files(phone: Phone, now: int) -> Iterator[Leftover]:
    for file in find_files(phone, (DOWNLOADS, *THUMBNAIL_ROOTS)):
        kind = _kind_of(file, now)
        if kind is not None:
            yield Leftover(file.path, file.bytes, kind, file.mtime)


def _installed(phone: Phone) -> frozenset[str]:
    lines = phone.shell("pm", "list", "packages", "-u").splitlines()
    return frozenset(line.removeprefix("package:").strip() for line in lines if line.strip())


def _folder_bytes(phone: Phone, path: str) -> int:
    size = phone.shell("du", "-sk", path, check=False).split("\t")[0].strip()
    return int(size) * 1024 if size.isdigit() else 0


def _orphans_in(phone: Phone, root: str, installed: frozenset[str]) -> tuple[Leftover, ...]:
    names = phone.shell("ls", "-1", root).splitlines()
    return tuple(
        Leftover(f"{root}/{name}", _folder_bytes(phone, f"{root}/{name}"), "orphan")
        for name in names
        if "." in name and PACKAGE_NAME.fullmatch(name) and name not in installed
    )


def scan_leftovers(phone: Phone, now: int | None = None) -> LeftoverScan:
    files = tuple(_files(phone, int(time.time()) if now is None else now))
    installed = _installed(phone)
    if not installed:
        return LeftoverScan(files, ())
    orphans: tuple[Leftover, ...] = ()
    skipped: tuple[str, ...] = ()
    for root in APP_FOLDERS:
        try:
            orphans = (*orphans, *_orphans_in(phone, root, installed))
        except DeviceLost:
            raise
        except AdbError:
            skipped = (*skipped, root)
    return LeftoverScan((*files, *orphans), skipped)
