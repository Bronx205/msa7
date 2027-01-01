"""App cache sizes and cleaning. App data is never touched."""

import json
import re
from dataclasses import dataclass

from msa7.adb import AdbError, Phone

PACKAGE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.]*")
TRIM_TARGET = "999G"


@dataclass(frozen=True)
class AppCache:
    package: str
    bytes: int


def _json_row(text: str, label: str) -> list[object]:
    match = re.search(rf"^\s*{label}: (\[.*\])\s*$", text, re.MULTILINE)
    if match is None:
        raise AdbError("The phone did not report app cache sizes.")
    try:
        row = json.loads(match.group(1))
    except json.JSONDecodeError as error:
        raise AdbError("The phone's cache report is unreadable.") from error
    return list(row)


def parse_diskstats(text: str) -> tuple[AppCache, ...]:
    """Caches from `dumpsys diskstats`, largest first."""
    names, sizes = _json_row(text, "Package Names"), _json_row(text, "Cache Sizes")
    if len(names) != len(sizes):
        raise AdbError("The phone's cache report is incomplete.")
    caches = (
        AppCache(name, size)
        for name, size in zip(names, sizes, strict=True)
        if isinstance(name, str) and isinstance(size, int) and size > 0
    )
    return tuple(sorted(caches, key=lambda cache: cache.bytes, reverse=True))


def scan_caches(phone: Phone) -> tuple[AppCache, ...]:
    return parse_diskstats(phone.shell("dumpsys", "diskstats"))


def free_bytes(phone: Phone) -> int:
    """Free space on the phone's data partition."""
    rows = [line.split() for line in phone.shell("df", "-k", "/data").splitlines()]
    if len(rows) < 2 or len(rows[-1]) < 4 or not rows[-1][3].isdigit():
        raise AdbError("The phone did not report its free space.")
    return int(rows[-1][3]) * 1024


def trim_all(phone: Phone) -> None:
    """Ask Android to drop cached files of every app."""
    phone.shell("pm", "trim-caches", TRIM_TARGET)


def supports_cache_only(phone: Phone) -> bool:
    return "--cache-only" in phone.shell("pm", "help", check=False)


def clear_one(phone: Phone, package: str) -> None:
    """Clear one app's cache. Without --cache-only this would wipe its data."""
    if PACKAGE_NAME.fullmatch(package) is None:
        raise ValueError(f"Not an app name: {package!r}")
    if not supports_cache_only(phone):
        raise AdbError("This phone can only clear all caches together.")
    reply = phone.shell("pm", "clear", "--cache-only", package)
    if "Success" not in reply:
        raise AdbError(f"The phone refused to clear the cache of {package}.")
