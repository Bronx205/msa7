"""Copy files to the Mac, prove the copies are identical, then delete."""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import batched, count
from pathlib import Path

from msa7.adb import AdbError, DeviceLost, Phone
from msa7.guard import GROUP_SIZE, check_deletable, delete_files
from msa7.space import ensure_space
from msa7.whatsapp import MediaFile


@dataclass(frozen=True)
class Outcome:
    folder: Path
    deleted: tuple[str, ...]
    failed: tuple[str, ...]
    bytes: int


def _unused(path: Path) -> Path:
    """The path itself, or the same name with a number if it is taken."""
    names = (path.with_stem(f"{path.stem} ({number})") for number in count(2))
    return path if not path.exists() else next(name for name in names if not name.exists())


def _new_folder(root: Path) -> Path:
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = _unused(root / datetime.now().strftime("%Y-%m-%d-%H%M%S"))
    folder.mkdir(mode=0o700)
    return folder


def _copy(phone: Phone, file: MediaFile, folder: Path) -> str | None:
    """Checksum of the finished copy, or None if it could not be made."""
    try:
        target = folder / check_deletable(file.path).removeprefix("/sdcard/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target = _unused(target)
        phone.pull(file.path, target)
        with target.open("rb") as copy:
            return hashlib.file_digest(copy, "sha256").hexdigest()
    except DeviceLost:
        raise
    except (AdbError, OSError, UnicodeError):
        return None


def _phone_checksums(phone: Phone, paths: Sequence[str]) -> dict[str, str]:
    lines = phone.shell("sha256sum", *paths, check=False).split("\n")
    return {line[66:]: line[:64] for line in lines if len(line) > 66}


def _process(phone: Phone, group: Sequence[MediaFile], folder: Path) -> tuple[MediaFile, ...]:
    """Back up one group and delete the verified files. Returns what was deleted."""
    copies = {file.path: _copy(phone, file, folder) for file in group}
    originals = _phone_checksums(phone, tuple(copies))
    verified = tuple(
        file
        for file in group
        if copies[file.path] is not None and copies[file.path] == originals.get(file.path)
    )
    if not verified:
        return ()
    try:
        delete_files(phone, [file.path for file in verified])
    except DeviceLost:
        raise
    except (AdbError, ValueError):
        return ()
    return verified


def backup_and_delete(phone: Phone, files: Sequence[MediaFile], root: Path) -> Outcome:
    for file in files:
        check_deletable(file.path)
    folder = _new_folder(root)
    ensure_space(folder, sum(file.bytes for file in files))
    deleted: tuple[MediaFile, ...] = ()
    for group in batched(files, GROUP_SIZE, strict=False):
        try:
            deleted = (*deleted, *_process(phone, group, folder))
        except DeviceLost as error:
            raise DeviceLost(
                f"The phone disconnected. {len(deleted)} files were deleted before that, "
                f"and their backups are in {folder}. Reconnect and run msa7 again."
            ) from error
    gone = frozenset(file.path for file in deleted)
    return Outcome(
        folder=folder,
        deleted=tuple(file.path for file in deleted),
        failed=tuple(file.path for file in files if file.path not in gone),
        bytes=sum(file.bytes for file in deleted),
    )
