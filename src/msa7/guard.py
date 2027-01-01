"""The only place that deletes files from the phone."""

import re
from collections.abc import Sequence
from itertools import batched

from msa7.adb import AdbError, Phone

GROUP_SIZE = 50
STORAGE_ALIASES = ("/storage/emulated/0/", "/storage/self/primary/")
IMAGE_EXTENSIONS = ("jpg", "jpeg", "png", "webp", "gif", "heic")
VIDEO_EXTENSIONS = ("mp4", "3gp", "mkv", "mov", "webm")

_IMAGES = "|".join(IMAGE_EXTENSIONS)
_MEDIA = "|".join(IMAGE_EXTENSIONS + VIDEO_EXTENSIONS)
_WHATSAPP_ROOT = (
    r"/sdcard/(?:Android/media/com\.whatsapp(?:\.w4b)?/)?WhatsApp(?: Business)?"
    r"(?:/accounts/\d+)?/Media"
)
_ALLOWED = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"{_WHATSAPP_ROOT}/(?:WhatsApp(?: Business)? (?:Images|Video)|\.Statuses)"
        rf"/.+\.(?:{_MEDIA})",
        r"/sdcard/Download/.+\.(?:apk|tmp|crdownload)",
        rf"/sdcard/(?:DCIM|Pictures|Movies|Music)/\.thumbnails/.+\.(?:{_IMAGES})",
    )
)


def check_deletable(path: str) -> str:
    """Return the path in /sdcard form, or raise if it is not known clutter."""
    alias = next((a for a in STORAGE_ALIASES if path.startswith(a)), None)
    clean = f"/sdcard/{path[len(alias) :]}" if alias else path
    unsafe = any(ord(char) < 32 for char in clean) or ".." in clean.split("/")
    if unsafe or not any(rule.fullmatch(clean) for rule in _ALLOWED):
        raise ValueError(f"Refusing to delete {path!r}")
    return clean


def delete_files(phone: Phone, paths: Sequence[str]) -> None:
    """Delete known clutter only. Every path is checked before anything goes."""
    safe = tuple(check_deletable(path) for path in paths)
    for group in batched(safe, GROUP_SIZE, strict=False):
        resolved = phone.shell("readlink", "-f", *group).splitlines()
        if len(resolved) != len(group):
            raise AdbError("The phone could not confirm where these files are. Nothing deleted.")
        for target in resolved:
            check_deletable(target)
        phone.shell("rm", "-f", "--", *group)
