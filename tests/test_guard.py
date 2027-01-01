import pytest

from msa7.adb import AdbError
from msa7.guard import check_deletable, delete_files

WA = "/sdcard/Android/media/com.whatsapp/WhatsApp/Media"


@pytest.mark.parametrize(
    "path",
    [
        f"{WA}/WhatsApp Images/a.jpg",
        f"{WA}/WhatsApp Images/Sent/it's صباح $x.jpg",
        f"{WA}/WhatsApp Video/Private/v.mp4",
        f"{WA}/.Statuses/s.mp4",
        "/sdcard/Android/media/com.whatsapp/WhatsApp/accounts/1001/Media/WhatsApp Images/a.jpg",
        "/sdcard/Android/media/com.whatsapp.w4b/WhatsApp Business/Media"
        "/WhatsApp Business Images/a.jpg",
        "/sdcard/WhatsApp/Media/WhatsApp Images/a.jpg",
        "/sdcard/Download/x.apk",
        "/sdcard/Download/sub/y.crdownload",
        "/sdcard/DCIM/.thumbnails/1.jpg",
    ],
)
def test_allows_known_clutter(path: str) -> None:
    assert check_deletable(path) == path


def test_normalises_storage_path() -> None:
    assert check_deletable("/storage/emulated/0/Download/x.apk") == "/sdcard/Download/x.apk"


@pytest.mark.parametrize(
    "path",
    [
        "/sdcard",
        "/sdcard/DCIM/Camera/a.jpg",
        f"{WA}/WhatsApp Images/../../../../../../DCIM/Camera/a.jpg",
        f"{WA}/WhatsApp Images/a\n.jpg",
        f"{WA}/WhatsApp Images",
        f"{WA}/WhatsApp Documents/a.pdf",
        "/sdcard/Android/media/com.whatsapp/WhatsApp/Databases/msgstore.db.crypt14",
        "/sdcard/Android/media/com.whatsapp/WhatsApp/Backups/a.jpg",
        "/data/x",
        "/sdcard/Download/thesis.pdf",
        "Download/x.apk",
        "",
    ],
)
def test_rejects_everything_else(path: str) -> None:
    with pytest.raises(ValueError):
        check_deletable(path)


class Recorder:
    """Phone stand-in recording shell calls; `resolved` overrides readlink output."""

    def __init__(self, resolved: dict[str, str] | None = None) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.resolved = resolved or {}

    def shell(self, *args: str, check: bool = True) -> str:
        self.calls.append(args)
        if args[0] == "readlink":
            return "".join(
                self.resolved.get(p, p.replace("/sdcard", "/storage/emulated/0")) + "\n"
                for p in args[2:]
            )
        return ""

    def removed(self) -> list[tuple[str, ...]]:
        return [c for c in self.calls if c[0] == "rm"]


def test_delete_removes_in_groups_of_50_without_recursion() -> None:
    phone = Recorder()
    paths = [f"/sdcard/Download/{i}.apk" for i in range(120)]
    delete_files(phone, paths)
    assert [len(c) - 3 for c in phone.removed()] == [50, 50, 20]
    assert all(c[:3] == ("rm", "-f", "--") for c in phone.removed())


def test_one_bad_path_stops_everything() -> None:
    phone = Recorder()
    with pytest.raises(ValueError):
        delete_files(phone, ["/sdcard/Download/x.apk", "/sdcard/DCIM/Camera/a.jpg"])
    assert phone.calls == []


def test_link_pointing_at_camera_is_not_deleted() -> None:
    link = "/sdcard/Download/x.apk"
    phone = Recorder({link: "/storage/emulated/0/DCIM/Camera/a.jpg"})
    with pytest.raises(ValueError):
        delete_files(phone, [link])
    assert phone.removed() == []


def test_unresolvable_path_is_not_deleted() -> None:
    class Silent(Recorder):
        def shell(self, *args: str, check: bool = True) -> str:
            self.calls.append(args)
            return ""

    phone = Silent()
    with pytest.raises(AdbError):
        delete_files(phone, ["/sdcard/Download/x.apk"])
    assert phone.removed() == []
