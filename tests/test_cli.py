import shlex
from collections.abc import Callable
from pathlib import Path

import pytest

import msa7.cli as cli
from msa7.adb import AdbError, DeviceLost
from msa7.classify import Verdict
from msa7.whatsapp import MediaFile, Reviewed

DISKSTATS = 'Package Names: ["com.big","com.small"]\nCache Sizes: [5000000,1000]\n'
PHOTO = "/sdcard/Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Images/a.jpg"
DELETING = ("rm", "trim-caches", "clear")


class Phone:
    def __init__(self, cache_only: bool = True) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.cache_only = cache_only
        self.free_kb = [1000, 4000]

    def shell(self, *args: str, check: bool = True) -> str:
        self.calls.append(args)
        line = shlex.join(args)
        if line == "dumpsys diskstats":
            return DISKSTATS
        if line == "pm help":
            return "[--cache-only]" if self.cache_only else ""
        if line.startswith("pm clear"):
            return "Success"
        if line.startswith("df"):
            return f"header\n/dev/x 1 1 {self.free_kb.pop(0)} 1% /data\n"
        if args[0] == "readlink":
            return "".join(f"{p}\n" for p in args[2:])
        if args[0] == "sh":
            return "y\n" * len(args[4:])
        if "-printf" in args and "/sdcard/Download" in args:
            return "2000000|1|/sdcard/Download/old.apk\n3000000|1|/sdcard/Download/b.apk\n"
        if "-printf" in args:
            return f"1500000|1|{PHOTO}\n"
        if line.startswith("pm list"):
            return "package:com.big\n"
        if args[0] == "ls":
            return "com.gone\n" if args[-1].endswith("media") else ""
        return "4\t/x\n" if args[0] == "du" else ""

    def pull(self, remote: str, local: Path) -> None:
        raise AssertionError("nothing should be copied")

    def deleting(self) -> list[tuple[str, ...]]:
        return [c for c in self.calls if any(word in c for word in DELETING)]


Run = Callable[..., tuple[int, Phone]]


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch) -> Run:
    def start(*args: str, answers: tuple[str, ...] = (), phone: Phone | None = None):
        device = phone or Phone()
        replies = iter(answers)
        monkeypatch.setattr(cli, "connect", lambda serial: device)

        def reply(prompt: str = "") -> str:
            print(prompt)  # noqa: T201 - real prompts are visible too
            return next(replies)

        monkeypatch.setattr("builtins.input", reply)
        return cli.main(list(args)), device

    return start


def test_scan_reports_every_category_and_deletes_nothing(
    run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    code, phone = run("scan")
    out = capsys.readouterr().out
    assert code == 0 and phone.deleting() == []
    for text in ("5.0 MB", "com.big", "2 old installers", "1 picture", "1.5 MB", "com.gone"):
        assert text in out


def test_scan_continues_when_cache_report_is_unreadable(
    run: Run, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_: object) -> None:
        raise AdbError("no cache report")

    monkeypatch.setattr(cli, "scan_caches", fail)
    assert run("scan")[0] == 0
    out = capsys.readouterr().out
    assert "no cache report" in out and "old installers" in out


@pytest.mark.parametrize("answer", ["", "y", "no", "yes please"])
def test_anything_but_yes_cancels(run: Run, answer: str) -> None:
    assert run("caches", answers=(answer,))[1].deleting() == []
    assert run("leftovers", answers=(answer,))[1].deleting() == []


def test_clearing_all_caches_reports_measured_space(
    run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    _, phone = run("caches", answers=("yes",))
    assert phone.deleting() == [("pm", "trim-caches", "999G")]
    assert "Freed 3.1 MB" in capsys.readouterr().out


def test_selected_caches_need_numbers_then_yes(run: Run) -> None:
    _, phone = run("caches", answers=("2", "yes"))
    assert phone.deleting() == [("pm", "clear", "--cache-only", "com.small")]
    assert run("caches", answers=("2", "no"))[1].deleting() == []


@pytest.mark.parametrize("answer", ["0", "3", "1 x", "-1"])
def test_bad_numbers_cancel(run: Run, answer: str) -> None:
    assert run("caches", answers=(answer,))[1].deleting() == []


def test_numbers_are_not_offered_without_cache_only(run: Run) -> None:
    assert run("caches", answers=("2",), phone=Phone(cache_only=False))[1].deleting() == []


def test_leftovers_show_names_safely_then_delete(
    run: Run, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    clean = "2000000|1|/sdcard/Download/b.apk\n"
    phone = Phone()
    original = phone.shell
    monkeypatch.setattr(
        phone,
        "shell",
        lambda *a, check=True: clean if "-printf" in a else original(*a, check=check),
    )
    run("leftovers", answers=("yes",), phone=phone)
    out = capsys.readouterr().out
    assert "b.apk" in out and "1970-01-01" in out and "not backed up" in out and "com.gone" in out
    assert phone.deleting() == [("rm", "-f", "--", "/sdcard/Download/b.apk")]


def test_control_characters_never_reach_the_terminal() -> None:
    assert cli.printable("a\x1b[31m\udcffصباح") == "a?[31m?صباح"


def test_whatsapp_needs_selection_and_yes(
    run: Run, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    photo = MediaFile(PHOTO, 1_500_000, 1, "image")
    review = Reviewed(photo, Verdict.SUGGEST, False, None)
    sent: list[tuple[MediaFile, ...]] = []

    def backup(
        phone: object, files: tuple[MediaFile, ...], root: Path, progress: object
    ) -> cli.Outcome:
        sent.append(files)
        return cli.Outcome(root, (PHOTO,), (), 1_500_000)

    monkeypatch.setattr(cli, "review_media", lambda *_: iter([review]))
    monkeypatch.setattr(cli, "backup_and_delete", backup)
    monkeypatch.setattr(cli, "run_review", lambda *_: ())
    run("whatsapp")
    monkeypatch.setattr(cli, "run_review", lambda *_: (photo,))
    run("whatsapp", answers=("no",))
    assert sent == []
    run("whatsapp", answers=("yes",))
    assert sent == [(photo,)]
    assert "Freed 1.5 MB" in capsys.readouterr().out


@pytest.mark.parametrize("error", [AdbError("plug it in"), DeviceLost("plug it in")])
def test_phone_errors_print_one_line(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, error: AdbError
) -> None:
    def fail(_: str | None) -> None:
        raise error

    monkeypatch.setattr(cli, "connect", fail)
    assert cli.main(["scan"]) == 1
    assert capsys.readouterr().err == "plug it in\n"


@pytest.mark.parametrize("error", [KeyboardInterrupt, EOFError])
def test_interrupting_a_prompt_stops_quietly(
    run: Run, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, error: type
) -> None:
    def interrupt(_: object) -> None:
        raise error

    monkeypatch.setattr(cli, "scan_caches", interrupt)
    assert run("caches")[0] == 130
    assert "Stopped" in capsys.readouterr().err


def test_menu_scans_then_runs_the_choice(run: Run) -> None:
    assert run(answers=("5",))[1].deleting() == []
    assert run(answers=("2", "yes"))[1].deleting() == [("pm", "trim-caches", "999G")]


def test_deep_clean_asks_for_each_category(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []
    for name in ("clean_caches", "clean_leftovers", "clean_whatsapp"):
        monkeypatch.setattr(cli, name, lambda _, name=name: order.append(name))
    run(answers=("1",))
    assert order == ["clean_caches", "clean_leftovers", "clean_whatsapp"]


def test_caches_can_be_cleared_without_a_size_report(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_: object) -> None:
        raise AdbError("no cache report")

    monkeypatch.setattr(cli, "scan_caches", fail)
    assert run("caches", answers=("yes",))[1].deleting() == [("pm", "trim-caches", "999G")]


def test_deep_clean_goes_on_after_a_failed_step(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []

    def fail(_: object) -> None:
        raise AdbError("refused")

    monkeypatch.setattr(cli, "clean_caches", fail)
    monkeypatch.setattr(cli, "clean_leftovers", lambda _: order.append("leftovers"))
    monkeypatch.setattr(cli, "clean_whatsapp", lambda _: order.append("whatsapp"))
    run(answers=("1",))
    assert order == ["leftovers", "whatsapp"]


def test_review_address_is_printed_even_if_no_browser_opens(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("webbrowser.open", lambda _: False)
    cli.open_review("http://127.0.0.1:1/?t=x")
    out = capsys.readouterr().out
    assert "http://127.0.0.1:1/?t=x" in out and "Ctrl-C" in out


@pytest.mark.parametrize("error", [OSError("disk gone"), ValueError("Refusing to delete 'x'")])
def test_unexpected_problems_print_one_line(
    run: Run, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def fail(_: object) -> None:
        raise error

    monkeypatch.setattr(cli, "scan_leftovers", fail)
    assert run("leftovers")[0] == 1
    assert capsys.readouterr().err == f"{error}\n"


def test_clearing_says_it_is_working_before_it_starts(
    run: Run, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[str] = []
    monkeypatch.setattr(cli, "trim_all", lambda _: shown.append(capsys.readouterr().out))
    run("caches", answers=("yes",))
    assert "Clearing app caches" in shown[0] and "several minutes" in shown[0]
