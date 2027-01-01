"""Keep the Mac from filling up."""

import shutil
from pathlib import Path

from msa7.adb import AdbError

RESERVE_BYTES = 2 * 1024**3


class NotEnoughSpace(AdbError):
    """The Mac has too little free space for the next copy."""


def free_space(folder: Path) -> int:
    return shutil.disk_usage(folder).free


def ensure_space(folder: Path, needed: int) -> None:
    if free_space(folder) - RESERVE_BYTES < needed:
        raise NotEnoughSpace(
            f"Your Mac needs {(needed + RESERVE_BYTES) / 1e9:.1f} GB free for this copy. "
            "Free some space or select fewer files."
        )
