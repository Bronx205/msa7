"""Find WhatsApp pictures and videos and work out which are clutter."""

import tempfile
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal

from msa7.adb import AdbError, DeviceLost, Phone
from msa7.classify import Verdict, classify
from msa7.guard import VIDEO_EXTENSIONS, check_deletable
from msa7.listing import RemoteFile, count_newline_names, find_files
from msa7.space import ensure_space
from msa7.vision import analyze_image, make_thumbnail, video_has_people

ROOTS = (
    "/sdcard/Android/media/com.whatsapp",
    "/sdcard/Android/media/com.whatsapp.w4b",
    "/sdcard/WhatsApp",
    "/sdcard/WhatsApp Business",
)
BATCH_FILES = 200
BATCH_BYTES = 1024**3
WORKERS = 4


@dataclass(frozen=True)
class MediaFile:
    path: str
    bytes: int
    mtime: int
    kind: Literal["image", "video"]


@dataclass(frozen=True)
class Reviewed:
    file: MediaFile
    verdict: Verdict
    has_people: bool | None
    thumb: Path | None


def _extension(path: str) -> str:
    return PurePosixPath(path).suffix.lower().lstrip(".")


def _as_media(file: RemoteFile) -> MediaFile | None:
    try:
        path = check_deletable(file.path)
    except ValueError:
        return None
    kind: Literal["image", "video"] = "video" if _extension(path) in VIDEO_EXTENSIONS else "image"
    return MediaFile(path, file.bytes, file.mtime, kind)


def list_media(phone: Phone) -> tuple[tuple[MediaFile, ...], int]:
    """WhatsApp media, and how many files were skipped for unusable names."""
    found = (_as_media(file) for file in find_files(phone, ROOTS))
    return tuple(file for file in found if file is not None), count_newline_names(phone, ROOTS)


def batches(files: Sequence[MediaFile]) -> Iterator[tuple[MediaFile, ...]]:
    batch: tuple[MediaFile, ...] = ()
    for file in files:
        size = sum(item.bytes for item in batch) + file.bytes
        if batch and (len(batch) == BATCH_FILES or size > BATCH_BYTES):
            yield batch
            batch = ()
        batch = (*batch, file)
    if batch:
        yield batch


def _review_one(phone: Phone, file: MediaFile, folder: Path, thumb: Path) -> Reviewed:
    local = folder / f"{thumb.stem}.{_extension(file.path)}"
    try:
        phone.pull(file.path, local)
    except DeviceLost:
        raise
    except AdbError:
        return Reviewed(file, Verdict.UNCLEAR, None, None)
    preview = thumb if make_thumbnail(local, thumb) else None
    if local.stat().st_size != file.bytes:
        return Reviewed(file, Verdict.UNCLEAR, None, preview)
    if file.kind == "video":
        return Reviewed(file, Verdict.UNCLEAR, video_has_people(local), preview)
    facts = analyze_image(local)
    people = None if facts is None else bool(facts.faces or facts.humans)
    return Reviewed(file, classify(facts), people, preview)


def _review_batch(
    phone: Phone, batch: Sequence[MediaFile], thumbs: Sequence[Path], work: Path
) -> tuple[Reviewed, ...]:
    with (
        tempfile.TemporaryDirectory(dir=work) as folder,
        ThreadPoolExecutor(WORKERS) as pool,
    ):
        jobs = [
            pool.submit(_review_one, phone, file, Path(folder), thumb)
            for file, thumb in zip(batch, thumbs, strict=True)
        ]
        try:
            return tuple(job.result() for job in jobs)
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise


def review_media(phone: Phone, files: Sequence[MediaFile], work: Path) -> Iterator[Reviewed]:
    """Copy, analyse and discard files batch by batch. Only thumbnails stay in `work`."""
    done = 0
    for batch in batches(files):
        ensure_space(work, sum(file.bytes for file in batch))
        thumbs = [work / f"{done + index}.jpg" for index in range(len(batch))]
        yield from _review_batch(phone, batch, thumbs, work)
        done += len(batch)
