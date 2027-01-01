import io
import threading

import pytest

from msa7.adb import AdbError
from msa7.progress import working


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def run_until(text: str, screen: Terminal, **options: object) -> None:
    """Keep working until the text shows up, or give up after two seconds."""
    with working("Clearing", screen=screen, tick=0.01, **options):  # type: ignore[arg-type]
        pause = threading.Event()
        for _ in range(200):
            if text in screen.getvalue():
                return
            pause.wait(0.01)


def test_message_and_timer_show_immediately_and_keep_moving() -> None:
    screen = Terminal()
    run_until("0:00", screen)
    assert "Clearing" in screen.getvalue()
    assert screen.getvalue().count("\r") >= 2


def test_detail_is_shown() -> None:
    screen = Terminal()
    run_until("3 GB freed so far", screen, detail=lambda: "3 GB freed so far")
    assert "3 GB freed so far" in screen.getvalue()


def test_failing_detail_never_stops_the_work() -> None:
    def fail() -> str:
        raise AdbError("busy")

    screen = Terminal()
    run_until("0:00", screen, detail=fail)
    assert "busy" not in screen.getvalue()


def test_plain_output_gets_one_line() -> None:
    screen = io.StringIO()
    with working("Clearing", screen=screen, tick=0.01):
        pass
    assert screen.getvalue() == "Clearing...\n"


def test_errors_inside_pass_through_and_timer_stops() -> None:
    before = threading.active_count()
    with pytest.raises(AdbError), working("Clearing", screen=Terminal(), tick=0.01):
        raise AdbError("lost")
    assert threading.active_count() == before
