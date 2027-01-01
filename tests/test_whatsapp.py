from pathlib import Path

import pytest

import msa7.whatsapp as whatsapp
from msa7.adb import AdbError, DeviceLost
from msa7.classify import ImageFacts, Verdict
from msa7.space import NotEnoughSpace
from msa7.whatsapp import MediaFile, batches, list_media, review_media

WA = "/sdcard/Android/media/com.whatsapp/WhatsApp/Media"
BIZ = "/sdcard/Android/media/com.whatsapp.w4b/WhatsApp Business/Media"
GREETING = ImageFacts(0, 0, "Good morning", False, frozenset())


class Phone:
    def __init__(self, listing: str = "", newlines: int = 0) -> None:
        self.listing, self.newlines = listing, newlines
        self.pulled: list[Path] = []
        self.fail: dict[str, Exception] = {}
        self.short: set[str] = set()

    def shell(self, *args: str, check: bool = True) -> str:
        if args[0] == "sh":
            return "y\n" * len(args[4:])
        return "x\n" * self.newlines if "echo" in args else self.listing

    def pull(self, remote: str, local: Path) -> None:
        if remote in self.fail:
            raise self.fail[remote]
        local.write_bytes(b"12" if remote in self.short else b"123")
        self.pulled.append(local)


def image(name: str, size: int = 3) -> MediaFile:
    return MediaFile(f"{WA}/WhatsApp Images/{name}", size, 1, "image")


@pytest.fixture(autouse=True)
def fake_vision(monkeypatch: pytest.MonkeyPatch) -> None:
    def thumbnail(source: Path, out: Path) -> bool:
        out.write_bytes(b"thumb")
        return True

    monkeypatch.setattr(whatsapp, "analyze_image", lambda _: GREETING)
    monkeypatch.setattr(whatsapp, "video_has_people", lambda _: True)
    monkeypatch.setattr(whatsapp, "make_thumbnail", thumbnail)


def test_lists_both_apps_with_awkward_names() -> None:
    paths = [
        f"{WA}/WhatsApp Images/a b|c.jpg",
        f"{WA}/WhatsApp Images/Sent/صباح.jpg",
        f"{WA}/WhatsApp Video/Private/v.mp4",
        f"{BIZ}/WhatsApp Business Images/z.png",
    ]
    ignored = [f"{WA}/WhatsApp Documents/cv.pdf", f"{WA}/WhatsApp Images/.nomedia"]
    listing = "".join(f"7|9|{p}\n" for p in [*paths, *ignored])
    files, skipped = list_media(Phone(listing, newlines=2))
    assert [f.path for f in files] == paths
    assert [f.kind for f in files] == ["image", "image", "video", "image"]
    assert skipped == 2


def test_no_whatsapp_gives_nothing() -> None:
    assert list_media(Phone()) == ((), 0)


def test_batches_respect_count_and_size() -> None:
    assert [len(b) for b in batches([image(str(i)) for i in range(450)])] == [200, 200, 50]
    big = [image(str(i), 600 * 1024**2) for i in range(3)]
    assert [len(b) for b in batches(big)] == [1, 1, 1]


def test_originals_are_removed_and_thumbnails_kept(tmp_path: Path) -> None:
    phone = Phone()
    reviewed = list(review_media(phone, [image("a.jpg"), image("b.jpg")], tmp_path))
    assert [r.verdict for r in reviewed] == [Verdict.SUGGEST, Verdict.SUGGEST]
    assert all(r.thumb is not None and r.thumb.exists() for r in reviewed)
    assert len(phone.pulled) == 2
    assert not any(path.exists() for path in phone.pulled)


def test_full_mac_disk_stops_before_copying(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("msa7.space.free_space", lambda _: 2 * 1024**3 + 2)
    phone = Phone()
    with pytest.raises(NotEnoughSpace):
        list(review_media(phone, [image("a.jpg", 3)], tmp_path))
    assert phone.pulled == []


def test_videos_are_never_suggested(tmp_path: Path) -> None:
    clip = MediaFile(f"{WA}/WhatsApp Video/v.mp4", 3, 1, "video")
    (only,) = review_media(Phone(), [clip], tmp_path)
    assert (only.verdict, only.has_people) == (Verdict.UNCLEAR, True)


def test_failed_copy_is_unclear_and_scan_continues(tmp_path: Path) -> None:
    phone = Phone()
    phone.fail = {image("a.jpg").path: AdbError("read error")}
    first, second = review_media(phone, [image("a.jpg"), image("b.jpg")], tmp_path)
    assert (first.verdict, first.thumb) == (Verdict.UNCLEAR, None)
    assert second.verdict is Verdict.SUGGEST


def test_truncated_copy_is_unclear(tmp_path: Path) -> None:
    phone = Phone()
    phone.short = {image("a.jpg").path}
    (only,) = review_media(phone, [image("a.jpg")], tmp_path)
    assert only.verdict is Verdict.UNCLEAR


def test_lost_phone_stops_the_scan(tmp_path: Path) -> None:
    phone = Phone()
    phone.fail = {image("a.jpg").path: DeviceLost("gone")}
    with pytest.raises(DeviceLost):
        list(review_media(phone, [image("a.jpg"), image("b.jpg")], tmp_path))
