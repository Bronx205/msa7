import subprocess
from collections.abc import Sequence

import pytest

from msa7.adb import Adb, AdbError, Completed, DeviceLost, connect


def runner(devices: str, sdk: str = "36"):
    def run(args: Sequence[str]) -> Completed:
        if "devices" in args:
            return Completed(0, "List of devices attached\n" + devices, "")
        return Completed(0, sdk + "\n", "")

    return run


def test_connect_without_phone_explains_setup() -> None:
    with pytest.raises(AdbError, match="USB debugging.*Auto Blocker"):
        connect(run=runner(""))


def test_connect_unauthorized_says_to_allow_on_phone() -> None:
    with pytest.raises(AdbError, match="Allow"):
        connect(run=runner("S25\tunauthorized\n"))


def test_connect_several_phones_lists_serials() -> None:
    with pytest.raises(AdbError, match="AAA.*BBB.*--serial"):
        connect(run=runner("AAA\tdevice\nBBB\tdevice\n"))


def test_connect_picks_requested_serial() -> None:
    assert connect("BBB", run=runner("AAA\tdevice\nBBB\tdevice\n")).serial == "BBB"


def test_connect_unknown_serial_is_refused() -> None:
    with pytest.raises(AdbError, match="CCC"):
        connect("CCC", run=runner("AAA\tdevice\n"))


def test_connect_refuses_android_14() -> None:
    with pytest.raises(AdbError, match="Android 15"):
        connect(run=runner("AAA\tdevice\n", sdk="34"))


def test_shell_passes_awkward_names_literally() -> None:
    def local_shell(args: Sequence[str]) -> Completed:
        done = subprocess.run(["sh", "-c", args[-1]], capture_output=True, text=True, check=False)
        return Completed(done.returncode, done.stdout, done.stderr)

    name = "/a b/it's $x `id` صباح.jpg"
    assert Adb("S", run=local_shell).shell("printf", "%s", name) == name


def test_shell_failure_raises_unless_unchecked() -> None:
    adb = Adb("S", run=lambda _: Completed(1, "partial", "Permission denied"))
    with pytest.raises(AdbError, match="Permission denied"):
        adb.shell("find")
    assert adb.shell("find", check=False) == "partial"


@pytest.mark.parametrize(
    "stderr",
    ["adb: device 'S' not found", "error: no devices/emulators found", "error: device offline"],
)
def test_lost_phone_always_raises(stderr: str) -> None:
    adb = Adb("S", run=lambda _: Completed(1, "", stderr))
    with pytest.raises(DeviceLost):
        adb.shell("find", check=False)


@pytest.mark.parametrize("state", [Completed(1, "", "error"), Completed(0, "offline\n", "")])
def test_silent_failure_checks_whether_the_phone_is_gone(state: Completed) -> None:
    adb = Adb("S", run=lambda args: state if "get-state" in args else Completed(255, "", ""))
    with pytest.raises(DeviceLost):
        adb.shell("rm", "x", check=False)


def test_silent_failure_with_phone_present_names_the_command() -> None:
    present = Completed(0, "device\n", "")
    adb = Adb("S", run=lambda args: present if "get-state" in args else Completed(1, "", ""))
    with pytest.raises(AdbError, match="rm") as caught:
        adb.shell("rm", "x")
    assert not isinstance(caught.value, DeviceLost)
