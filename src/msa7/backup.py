"""Copy files to the Mac, prove the copies are identical, then delete."""

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import batched, count
from pathlib import Path

from msa7.adb import AdbError, DeviceLost, Phone
from msa7.guard import GROUP_SIZE, check_deletable, delete_files
from msa7.space import ensure_space
from msa7.whatsapp import MediaFile

Progress = Callable[[int, Path], object]
EXISTS_SCRIPT = 'for f; do if [ -e "$f" ]; then echo y; else echo n; fi; done'


@dataclass(frozen=True)
class Copy:
    path: Path
    checksum: str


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


def _copy(phone: Phone, file: MediaFile, folder: Path) -> Copy | None:
    """The finished copy, or None if it could not be made."""
    target: Path | None = None
    try:
        wanted = folder / check_deletable(file.path).removeprefix("/sdcard/")
        wanted.parent.mkdir(parents=True, exist_ok=True)
        target = _unused(wanted)
        phone.pull(file.path, target)
        with target.open("rb") as copy:
            return Copy(target, hashlib.file_digest(copy, "sha256").hexdigest())
    except (AdbError, OSError, UnicodeError) as error:
        if target is not None:
            target.unlink(missing_ok=True)
        if isinstance(error, DeviceLost):
            raise
        return None


def _phone_checksums(phone: Phone, paths: Sequence[str]) -> dict[str, str]:
    lines = phone.shell("sha256sum", *paths, check=False).split("\n")
    return {line[66:]: line[:64] for line in lines if len(line) > 66}


def _gone(phone: Phone, files: Sequence[MediaFile]) -> tuple[MediaFile, ...]:
    """After a failed delete, the files the phone says no longer exist."""
    paths = [file.path for file in files]
    answers = phone.shell("sh", "-c", EXISTS_SCRIPT, "sh", *paths, check=False).split()
    if len(answers) != len(files):
        return ()
    return tuple(file for file, answer in zip(files, answers, strict=True) if answer == "n")


def _process(phone: Phone, group: Sequence[MediaFile], folder: Path) -> tuple[MediaFile, ...]:
    """Back up one group and delete the verified files. Returns what was deleted."""
    copies = {file.path: _copy(phone, file, folder) for file in group}
    originals = _phone_checksums(phone, tuple(copies))
    verified: tuple[MediaFile, ...] = ()
    for file in group:
        copy = copies[file.path]
        if copy is not None and copy.checksum == originals.get(file.path):
            verified = (*verified, file)
        elif copy is not None:
            copy.path.unlink(missing_ok=True)
    if not verified:
        return ()
    try:
        delete_files(phone, [file.path for file in verified])
    except DeviceLost:
        raise
    except (AdbError, ValueError):
        return _gone(phone, verified)
    return verified


def backup_and_delete(
    phone: Phone,
    files: Sequence[MediaFile],
    root: Path,
    progress: Progress = lambda done, folder: None,
) -> Outcome:
    for file in files:
        check_deletable(file.path)
    folder = _new_folder(root)
    ensure_space(folder, sum(file.bytes for file in files))
    progress(0, folder)
    deleted: tuple[MediaFile, ...] = ()
    handled = 0
    for group in batched(files, GROUP_SIZE, strict=False):
        try:
            deleted = (*deleted, *_process(phone, group, folder))
        except DeviceLost as error:
            raise DeviceLost(
                f"The phone disconnected. {len(deleted)} files were deleted before that. "
                f"Up to {len(group)} more may be gone too. Everything deleted is backed up in "
                f"{folder}. Reconnect and run msa7 again."
            ) from error
        handled += len(group)
        progress(handled, folder)
    gone = frozenset(file.path for file in deleted)
    return Outcome(
        folder=folder,
        deleted=tuple(file.path for file in deleted),
        failed=tuple(file.path for file in files if file.path not in gone),
        bytes=sum(file.bytes for file in deleted),
    )
