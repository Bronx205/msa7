import subprocess
from pathlib import Path

import pytest
from samples import draw
from test_classify import MESSAGES

from msa7.classify import Verdict, classify
from msa7.vision import analyze_image, make_thumbnail, video_has_people

FACE = Path(__file__).parent / "fixtures" / "face.jpg"


def video_from(picture: Path, out: Path) -> Path:
    command = ["ffmpeg", "-v", "error", "-loop", "1", "-i", str(picture), "-t", "2", "-r", "5"]
    subprocess.run([*command, "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


@pytest.mark.parametrize("text", ["Good morning", "Bonne journée", "صباح الخير"])
def test_greeting_picture_is_suggested(tmp_path: Path, text: str) -> None:
    assert classify(analyze_image(draw(tmp_path / "g.jpg", text))) is Verdict.SUGGEST


def test_face_is_kept_even_under_a_greeting(tmp_path: Path) -> None:
    picture = draw(tmp_path / "f.jpg", "Good morning", photo=FACE)
    found = analyze_image(picture)
    assert found is not None and "good morning" in found.text.lower()
    assert classify(found) is Verdict.KEEP


def test_invoice_is_unclear(tmp_path: Path) -> None:
    text = "INVOICE 2026\nTotal 120.00 EUR\nDue 12/01/2027"
    assert classify(analyze_image(draw(tmp_path / "i.jpg", text))) is Verdict.UNCLEAR


def test_corrupt_or_missing_picture_gives_nothing(tmp_path: Path) -> None:
    broken = tmp_path / "b.jpg"
    broken.write_bytes(b"not a picture")
    assert analyze_image(broken) is None
    assert analyze_image(tmp_path / "missing.jpg") is None


def test_video_people_detection(tmp_path: Path) -> None:
    assert video_has_people(video_from(FACE, tmp_path / "p.mp4")) is True
    plain = draw(tmp_path / "t.jpg", "Hello")
    assert video_has_people(video_from(plain, tmp_path / "t.mp4")) is False


def test_corrupt_video_gives_nothing(tmp_path: Path) -> None:
    broken = tmp_path / "b.mp4"
    broken.write_bytes(b"nope")
    assert video_has_people(broken) is None


def test_thumbnails_for_pictures_and_videos(tmp_path: Path) -> None:
    clip = video_from(FACE, tmp_path / "p.mp4")
    for source in (FACE, clip):
        out = tmp_path / f"{source.stem}-thumb.jpg"
        assert make_thumbnail(source, out)
        assert out.read_bytes()[:2] == b"\xff\xd8"
    assert not make_thumbnail(tmp_path / "missing.jpg", tmp_path / "x.jpg")


@pytest.mark.parametrize("size", [30, 48])
@pytest.mark.parametrize("text", MESSAGES)
def test_rendered_messages_are_never_suggested(tmp_path: Path, text: str, size: int) -> None:
    assert classify(analyze_image(draw(tmp_path / "m.jpg", text, size))) is Verdict.UNCLEAR


def test_crash_inside_apple_vision_gives_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def crash(_: Path) -> None:
        raise ValueError("NSInvalidArgumentException")

    monkeypatch.setattr("msa7.vision._inspect", crash)
    assert analyze_image(FACE) is None
