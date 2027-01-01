import hashlib
import shlex
from pathlib import Path

import pytest

from msa7.adb import AdbError, DeviceLost
from msa7.backup import backup_and_delete
from msa7.space import NotEnoughSpace
from msa7.whatsapp import MediaFile

FOLDER = "/sdcard/Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Images"


class Phone:
    """Phone with files in memory. Copies can be corrupted or the cable cut."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = dict(files)
        self.corrupt: set[str] = set()
        self.pulls_before_loss = 10**6
        self.pulls = 0
        self.rm_error: AdbError | None = None
        self.removed_before_error = 0

    def shell(self, *args: str, check: bool = True) -> str:
        if args[0] == "sha256sum":
            found = [p for p in args[1:] if p in self.files]
            return "".join(f"{hashlib.sha256(self.files[p]).hexdigest()}  {p}\n" for p in found)
        if args[0] == "readlink":
            return "".join(f"{p}\n" for p in args[2:])
        if args[0] == "rm":
            if self.rm_error:
                for path in args[3 : 3 + self.removed_before_error]:
                    del self.files[path]
                raise self.rm_error
            self.files = {p: b for p, b in self.files.items() if p not in args[3:]}
            return ""
        if args[:2] == ("sh", "-c"):
            return "".join("y\n" if p in self.files else "n\n" for p in args[4:])
        raise AssertionError(shlex.join(args))

    def pull(self, remote: str, local: Path) -> None:
        if self.pulls >= self.pulls_before_loss:
            raise DeviceLost("The phone disconnected.")
        self.pulls += 1
        local.write_bytes(b"bad" if remote in self.corrupt else self.files[remote])


def make(count: int) -> tuple[Phone, list[MediaFile]]:
    data = {f"{FOLDER}/it's صباح {i}.jpg": f"photo{i}".encode() for i in range(count)}
    return Phone(data), [MediaFile(p, len(b), 1, "image") for p, b in data.items()]


def saved(root: Path) -> set[bytes]:
    return {p.read_bytes() for p in root.rglob("*.jpg")}


def test_files_are_backed_up_then_deleted(tmp_path: Path) -> None:
    phone, files = make(120)
    outcome = backup_and_delete(phone, files, tmp_path)
    assert phone.files == {}
    assert len(saved(outcome.folder)) == 120
    assert set(outcome.deleted) == {f.path for f in files}
    assert (outcome.failed, outcome.bytes) == ((), sum(f.bytes for f in files))


def test_mismatched_copy_stays_on_phone(tmp_path: Path) -> None:
    phone, files = make(3)
    phone.corrupt = {files[1].path}
    outcome = backup_and_delete(phone, files, tmp_path)
    assert set(phone.files) == {files[1].path}
    assert outcome.failed == (files[1].path,)
    assert outcome.bytes == files[0].bytes + files[2].bytes
    assert saved(outcome.folder) == {b"photo0", b"photo2"}


def test_full_disk_stops_before_copying(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("msa7.space.free_space", lambda _: 10)
    phone, files = make(2)
    with pytest.raises(NotEnoughSpace):
        backup_and_delete(phone, files, tmp_path)
    assert (phone.pulls, len(phone.files)) == (0, 2)


def test_names_equal_on_mac_do_not_overwrite_each_other(tmp_path: Path) -> None:
    data = {f"{FOLDER}/a.jpg": b"one", f"{FOLDER}/A.jpg": b"two"}
    files = [MediaFile(p, 3, 1, "image") for p in data]
    outcome = backup_and_delete(Phone(data), files, tmp_path)
    assert saved(outcome.folder) == {b"one", b"two"}


def test_two_runs_use_separate_folders(tmp_path: Path) -> None:
    first = backup_and_delete(*make(1), tmp_path)
    second = backup_and_delete(*make(1), tmp_path)
    assert first.folder != second.folder


def test_lost_cable_deletes_nothing_unverified(tmp_path: Path) -> None:
    phone, files = make(5)
    phone.pulls_before_loss = 2
    with pytest.raises(DeviceLost, match="0 files were deleted"):
        backup_and_delete(phone, files, tmp_path)
    assert len(phone.files) == 5
    assert saved(tmp_path) == {b"photo0", b"photo1"}


def test_camera_photo_is_refused_before_anything_happens(tmp_path: Path) -> None:
    phone = Phone({"/sdcard/DCIM/Camera/me.jpg": b"me"})
    with pytest.raises(ValueError):
        backup_and_delete(phone, [MediaFile("/sdcard/DCIM/Camera/me.jpg", 2, 1, "image")], tmp_path)
    assert phone.pulls == 0


def test_phone_refusing_to_delete_is_reported(tmp_path: Path) -> None:
    phone, files = make(2)
    phone.rm_error = AdbError("Permission denied")
    outcome = backup_and_delete(phone, files, tmp_path)
    assert (outcome.deleted, len(outcome.failed), outcome.bytes) == ((), 2, 0)


def test_partly_failed_delete_is_reported_truthfully(tmp_path: Path) -> None:
    phone, files = make(5)
    phone.rm_error, phone.removed_before_error = AdbError("I/O error"), 3
    outcome = backup_and_delete(phone, files, tmp_path)
    assert outcome.deleted == tuple(f.path for f in files[:3])
    assert outcome.failed == tuple(f.path for f in files[3:])
    assert len(saved(outcome.folder)) == 5


def test_lost_cable_while_deleting_admits_uncertainty(tmp_path: Path) -> None:
    phone, files = make(55)
    phone.pulls_before_loss = 53
    with pytest.raises(DeviceLost, match="50 files were deleted.*Up to 5 more"):
        backup_and_delete(phone, files, tmp_path)


def test_progress_names_the_folder_before_and_during(tmp_path: Path) -> None:
    phone, files = make(55)
    seen: list[tuple[int, Path]] = []
    outcome = backup_and_delete(phone, files, tmp_path, lambda n, where: seen.append((n, where)))
    assert seen == [(0, outcome.folder), (50, outcome.folder), (55, outcome.folder)]
