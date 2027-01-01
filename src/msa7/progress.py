"""Show that a slow step is still running."""

import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TextIO

from msa7.adb import AdbError

TICK_SECONDS = 1.0
DETAIL_EVERY_TICKS = 5
CLEAR_LINE = "\r\x1b[K"


def _safe(detail: Callable[[], str]) -> str:
    try:
        return f", {detail()}"
    except AdbError:
        return ""


def _tick(
    message: str,
    detail: Callable[[], str] | None,
    screen: TextIO,
    stop: threading.Event,
    tick: float,
) -> None:
    started = time.monotonic()
    extra, count = "", 0
    while not stop.is_set():
        minutes, seconds = divmod(int(time.monotonic() - started), 60)
        screen.write(f"{CLEAR_LINE}{message}... {minutes}:{seconds:02}{extra}")
        screen.flush()
        count += 1
        if detail is not None and count % DETAIL_EVERY_TICKS == 0:
            extra = _safe(detail) or extra
        stop.wait(tick)


@contextmanager
def working(
    message: str,
    detail: Callable[[], str] | None = None,
    screen: TextIO | None = None,
    tick: float = TICK_SECONDS,
) -> Iterator[None]:
    """Keep a timer moving while the body runs. Plain text when not on a terminal."""
    out = sys.stdout if screen is None else screen
    if not out.isatty():
        out.write(f"{message}...\n")
        out.flush()
        yield
        return
    stop = threading.Event()
    ticker = threading.Thread(target=_tick, args=(message, detail, out, stop, tick), daemon=True)
    ticker.start()
    try:
        yield
    finally:
        stop.set()
        ticker.join()
        out.write(CLEAR_LINE)
        out.flush()
