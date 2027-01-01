"""Look at pictures and videos offline with Apple Vision and ffmpeg."""

import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

import objc
import Vision
from Foundation import NSURL

from msa7.classify import ImageFacts
from msa7.guard import VIDEO_EXTENSIONS

LANGUAGES = ("ar-SA", "fr-FR", "en-US")
LABEL_CONFIDENCE = 0.5
FRAME_POSITIONS = (0.1, 0.5, 0.9)
THUMBNAIL_PIXELS = 480
TOOL_TIMEOUT_SECONDS = 60


def _run_tool(args: Sequence[str]) -> str | None:
    """Output of a local tool, or None if it failed."""
    try:
        done = subprocess.run(
            list(args),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=TOOL_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def _inspect(path: Path) -> ImageFacts | None:
    with objc.autorelease_pool():
        faces = Vision.VNDetectFaceRectanglesRequest.alloc().init()
        humans = Vision.VNDetectHumanRectanglesRequest.alloc().init()
        barcodes = Vision.VNDetectBarcodesRequest.alloc().init()
        labels = Vision.VNClassifyImageRequest.alloc().init()
        text = Vision.VNRecognizeTextRequest.alloc().init()
        text.setRecognitionLanguages_(LANGUAGES)
        requests = (faces, humans, barcodes, labels, text)
        url = NSURL.fileURLWithPath_(str(path))
        handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(url, None)
        succeeded, _ = handler.performRequests_error_(requests, None)
        if not succeeded or any(request.results() is None for request in requests):
            return None
        lines = (line.topCandidates_(1) for line in text.results())
        return ImageFacts(
            faces=len(faces.results()),
            humans=len(humans.results()),
            text="\n".join(str(best[0].string()) for best in lines if best),
            has_barcode=len(barcodes.results()) > 0,
            labels=frozenset(
                str(label.identifier())
                for label in labels.results()
                if label.confidence() >= LABEL_CONFIDENCE
            ),
        )


def analyze_image(path: Path) -> ImageFacts | None:
    """Everything the classifier needs, or None if any part of it failed."""
    try:
        return _inspect(path)
    except Exception:  # Apple's frameworks raise many types; any failure means "unclear"
        return None


def _duration(path: Path) -> float | None:
    output = _run_tool(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]
    )
    try:
        return float(output) if output else None
    except ValueError:
        return None


def _save_frame(path: Path, second: float, out: Path) -> bool:
    scale = f"scale='min({THUMBNAIL_PIXELS * 2},iw)':-2"
    command = ["ffmpeg", "-v", "error", "-y", "-ss", f"{second:.2f}", "-i", str(path)]
    return _run_tool([*command, "-frames:v", "1", "-vf", scale, str(out)]) is not None and (
        out.exists()
    )


def video_has_people(path: Path) -> bool | None:
    """Check three frames. None means at least one could not be checked."""
    duration = _duration(path)
    if duration is None:
        return None
    unsure = False
    with tempfile.TemporaryDirectory() as folder:
        for index, position in enumerate(FRAME_POSITIONS):
            frame = Path(folder) / f"{index}.jpg"
            saved = _save_frame(path, duration * position, frame)
            facts = analyze_image(frame) if saved else None
            if facts is not None and (facts.faces or facts.humans):
                return True
            unsure = unsure or facts is None
    return None if unsure else False


def make_thumbnail(path: Path, out: Path) -> bool:
    if path.suffix.lower().lstrip(".") in VIDEO_EXTENSIONS:
        return _save_frame(path, (_duration(path) or 0) * FRAME_POSITIONS[0], out)
    size = str(THUMBNAIL_PIXELS)
    command = ["sips", "-Z", size, "-s", "format", "jpeg", str(path), "--out", str(out)]
    return _run_tool(command) is not None and out.exists()
