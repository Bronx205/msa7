"""Talk to one Android phone through adb."""

import shlex
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

MIN_SDK = 35
TIMEOUT_SECONDS = 900
LOST_PHONE_MARKERS = (
    "no devices",
    "device offline",
    "device still authorizing",
    "device unauthorized",
    "error: closed",
    "connection reset",
)
SETUP_HELP = (
    "No phone found. Plug it in, turn on USB debugging in Developer options, "
    "and on Samsung turn off Auto Blocker in Security and privacy."
)


class AdbError(Exception):
    """A phone command failed."""


class DeviceLost(AdbError):
    """The phone disconnected."""


@dataclass(frozen=True)
class Completed:
    code: int
    stdout: str
    stderr: str


Runner = Callable[[Sequence[str]], Completed]


class Phone(Protocol):
    """What the rest of the tool needs from a phone."""

    def shell(self, *args: str, check: bool = True) -> str: ...

    def pull(self, remote: str, local: Path) -> None: ...


def run_process(args: Sequence[str]) -> Completed:
    try:
        done = subprocess.run(
            list(args),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="surrogateescape",
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError as error:
        raise AdbError("adb is not installed. Run: brew install android-platform-tools") from error
    except subprocess.TimeoutExpired as error:
        raise AdbError("The phone took too long to answer.") from error
    return Completed(done.returncode, done.stdout, done.stderr)


def _is_lost(stderr: str) -> bool:
    text = stderr.lower()
    return any(marker in text for marker in LOST_PHONE_MARKERS) or (
        "device '" in text and "not found" in text
    )


@dataclass(frozen=True)
class Adb:
    serial: str
    run: Runner = field(default=run_process, repr=False)

    def shell(self, *args: str, check: bool = True) -> str:
        """Run a phone command; every argument reaches it literally."""
        return self._call(["shell", shlex.join(args)], check)

    def pull(self, remote: str, local: Path) -> None:
        self._call(["pull", "-a", remote, str(local)], check=True)

    def _call(self, args: Sequence[str], check: bool) -> str:
        done = self.run(["adb", "-s", self.serial, *args])
        if done.code != 0:
            if _is_lost(done.stderr) or (not done.stderr.strip() and not self._is_present()):
                raise DeviceLost("The phone disconnected. Reconnect it and run msa7 again.")
            if check:
                detail = (done.stderr or done.stdout).strip() or " ".join(args)
                raise AdbError(f"Phone command failed: {detail}")
        return done.stdout

    def _is_present(self) -> bool:
        """adb can fail without a word when the cable is pulled, so ask."""
        state = self.run(["adb", "-s", self.serial, "get-state"])
        return state.code == 0 and state.stdout.strip() == "device"


def _list_devices(run: Runner) -> dict[str, str]:
    done = run(["adb", "devices"])
    if done.code != 0:
        raise AdbError(f"adb could not start: {done.stderr.strip()}")
    rows = (line.split("\t") for line in done.stdout.splitlines()[1:])
    return {row[0]: row[1].strip() for row in rows if len(row) == 2}


def _choose(devices: dict[str, str], serial: str | None) -> str:
    if not devices:
        raise AdbError(SETUP_HELP)
    if serial is not None:
        if serial not in devices:
            raise AdbError(f"Phone {serial} is not connected. Found: {', '.join(devices)}")
        return serial
    if len(devices) > 1:
        raise AdbError(f"Several phones found: {', '.join(devices)}. Pick one with --serial.")
    return next(iter(devices))


def connect(serial: str | None = None, run: Runner = run_process) -> Adb:
    devices = _list_devices(run)
    chosen = _choose(devices, serial)
    state = devices[chosen]
    if state == "unauthorized":
        raise AdbError("Unlock the phone and tap Allow on the USB debugging prompt.")
    if state != "device":
        raise AdbError(f"The phone is {state}. Unplug it, plug it back in and try again.")
    adb = Adb(chosen, run)
    sdk = adb.shell("getprop", "ro.build.version.sdk").strip()
    if not sdk.isdigit() or int(sdk) < MIN_SDK:
        raise AdbError("msa7 needs Android 15 or newer.")
    return adb
