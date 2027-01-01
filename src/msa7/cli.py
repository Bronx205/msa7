"""The msa7 command."""

import argparse
import sys
import tempfile
import webbrowser
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path, PurePosixPath

from msa7.adb import AdbError, DeviceLost, Phone, connect
from msa7.backup import Outcome, backup_and_delete
from msa7.caches import AppCache, clear_one, free_bytes, scan_caches, supports_cache_only, trim_all
from msa7.guard import delete_files
from msa7.leftovers import Kind, Leftover, LeftoverScan, scan_leftovers
from msa7.progress import working
from msa7.prompts import Option, agree, choose, tick
from msa7.review import run_review
from msa7.whatsapp import MediaFile, Reviewed, list_media, review_media

BACKUP_ROOT = Path.home() / "Msa7 Backups"
SHOWN_ROWS = 15
PROGRESS_EVERY = 50
KIND_NAMES: dict[Kind, str] = {
    "apk": "old installer",
    "thumbnail": "thumbnail",
    "temp": "unfinished download",
}


def size(count: int) -> str:
    for unit, factor in (("GB", 10**9), ("MB", 10**6)):
        if count >= factor:
            return f"{count / factor:.1f} {unit}"
    return f"{count / 1000:.0f} KB"


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def printable(text: str) -> str:
    """Phone file names may hold terminal control codes; show them as ?."""
    return "".join(char if char.isprintable() else "?" for char in text)


def has_keyboard() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def report_freed(before: int, after: int) -> None:
    print(f"Freed {size(max(after - before, 0))}, measured on the phone.")


def show_caches(caches: Sequence[AppCache]) -> None:
    total = sum(cache.bytes for cache in caches)
    print(f"\nApp caches: about {size(total)} in {plural(len(caches), 'app')}")
    print("  (the phone's own estimate, which it updates only now and then)")
    for number, cache in enumerate(caches[:SHOWN_ROWS], start=1):
        print(f"  {number:>2}. {size(cache.bytes):>9}  {printable(cache.package)}")
    if len(caches) > SHOWN_ROWS:
        print(f"      and {len(caches) - SHOWN_ROWS} smaller ones")


def show_leftovers(scan: LeftoverScan) -> None:
    print("\nLeftovers")
    for kind, name in KIND_NAMES.items():
        found = [item for item in scan.items if item.kind == kind]
        print(f"  {plural(len(found), name)}, {size(sum(item.bytes for item in found))}")
    orphans = [item for item in scan.items if item.kind == "orphan"]
    if orphans:
        print("  Folders of removed apps (msa7 does not delete these):")
    for item in orphans:
        print(f"    {size(item.bytes):>9}  {printable(item.path)}")
    for folder in scan.skipped:
        print(f"  Could not read {folder}")


def show_whatsapp(files: Sequence[MediaFile], skipped: int) -> None:
    print("\nWhatsApp")
    for kind, name in (("image", "picture"), ("video", "video")):
        found = [file for file in files if file.kind == kind]
        print(f"  {plural(len(found), name)}, {size(sum(file.bytes for file in found))}")
    if skipped:
        print(f"  {plural(skipped, 'file')} skipped because of an unusable name")


def open_review(url: str) -> None:
    print("\nChoose what goes in the page opening in your browser.")
    print(f"If it does not open, or you close it, use this address:\n  {url}")
    print("Press Ctrl-C to cancel and keep everything.", flush=True)
    webbrowser.open(url)


def _find_caches(phone: Phone) -> tuple[AppCache, ...]:
    with working("Reading app caches"):
        return scan_caches(phone)


def _find_leftovers(phone: Phone) -> LeftoverScan:
    with working("Looking for leftovers"):
        return scan_leftovers(phone)


def _find_media(phone: Phone) -> tuple[tuple[MediaFile, ...], int]:
    with working("Listing WhatsApp files"):
        return list_media(phone)


def _try(step: Callable[[], None]) -> None:
    """Run one step; only a lost phone stops the rest."""
    try:
        step()
    except DeviceLost:
        raise
    except AdbError as error:
        print(f"\n{error}")


def scan(phone: Phone) -> None:
    _try(lambda: show_caches(_find_caches(phone)))
    _try(lambda: show_leftovers(_find_leftovers(phone)))
    _try(lambda: show_whatsapp(*_find_media(phone)))


def _clear_selected(phone: Phone, chosen: Sequence[AppCache]) -> None:
    before = free_bytes(phone)
    for cache in chosen:
        with working(f"Clearing {printable(cache.package)}"):
            clear_one(phone, cache.package)
    report_freed(before, free_bytes(phone))


def _clear_all(phone: Phone) -> None:
    before = free_bytes(phone)
    print("Android clears these itself. It can take several minutes.")
    with working(
        "Clearing app caches",
        lambda: f"{size(max(free_bytes(phone) - before, 0))} freed so far",
    ):
        trim_all(phone)
    report_freed(before, free_bytes(phone))


def _choose_caches(phone: Phone, caches: Sequence[AppCache]) -> None:
    rows = [Option(f"{size(c.bytes):>9}  {printable(c.package)}", c) for c in caches]
    chosen = tick("Which apps?", rows)
    total = size(sum(cache.bytes for cache in chosen))
    if chosen and agree(f"Clear {plural(len(chosen), 'cache')}, about {total}?"):
        _clear_selected(phone, chosen)
    else:
        print("Nothing was cleared.")


def clean_caches(phone: Phone) -> None:
    caches: tuple[AppCache, ...] = ()
    try:
        caches = _find_caches(phone)
        show_caches(caches)
        if not caches:
            return
    except DeviceLost:
        raise
    except AdbError as error:
        print(f"\n{error} All caches can still be cleared together.")
    some = [Option("Choose apps", "some")] if caches and supports_cache_only(phone) else []
    print()
    answer = choose("App caches", [Option("Clear all", "all"), *some, Option("Back", "back")])
    if answer == "some":
        _choose_caches(phone, caches)
    elif answer == "all" and agree("Clear the cache of every app?"):
        _clear_all(phone)
    else:
        print("Nothing was cleared.")


def _pick_leftovers(items: Sequence[Leftover], name: str) -> tuple[Leftover, ...]:
    """Thumbnails go together; anything else is ticked by name."""
    if items[0].kind == "thumbnail":
        return tuple(items)
    rows = [
        Option(
            f"{size(item.bytes):>9}  {date.fromtimestamp(item.mtime)}  "
            f"{printable(PurePosixPath(item.path).name)}",
            item,
        )
        for item in items
    ]
    return tick(f"Which {name}s?", rows)


def clean_leftovers(phone: Phone) -> None:
    found = _find_leftovers(phone)
    show_leftovers(found)
    for kind, name in KIND_NAMES.items():
        items = [item for item in found.items if item.kind == kind]
        if not items:
            continue
        print()
        chosen = _pick_leftovers(items, name)
        summary = f"{plural(len(chosen), name)}, {size(sum(item.bytes for item in chosen))}"
        if chosen and agree(f"Delete {summary}? They are not backed up."):
            with working(f"Deleting {plural(len(chosen), name)}"):
                delete_files(phone, [item.path for item in chosen])
            print(f"Deleted {summary}.")
        else:
            print("Kept.")


def _review_all(phone: Phone, files: Sequence[MediaFile], work: Path) -> tuple[Reviewed, ...]:
    reviewed: tuple[Reviewed, ...] = ()
    print("\nChecking on this Mac. Nothing is uploaded or deleted.")
    for item in review_media(phone, files, work):
        reviewed = (*reviewed, item)
        if len(reviewed) % PROGRESS_EVERY == 0 or len(reviewed) == len(files):
            print(f"  {len(reviewed)} of {len(files)} checked", flush=True)
    return reviewed


def _show_backup(total: int) -> Callable[[int, Path], None]:
    def show(done: int, folder: Path) -> None:
        print(f"  {done} of {total} done" if done else f"Backing up to {folder}", flush=True)

    return show


def _report(outcome: Outcome) -> None:
    print(f"Freed {size(outcome.bytes)}: {plural(len(outcome.deleted), 'file')} deleted.")
    print(f"Backups: {outcome.folder}")
    if outcome.failed:
        print(f"{plural(len(outcome.failed), 'file')} could not be verified or deleted:")
    for path in outcome.failed[:SHOWN_ROWS]:
        print(f"  {printable(path)}")


def clean_whatsapp(phone: Phone) -> None:
    files, skipped = _find_media(phone)
    show_whatsapp(files, skipped)
    if not files:
        return
    with tempfile.TemporaryDirectory(prefix="msa7-") as work:
        reviewed = _review_all(phone, files, Path(work))
        chosen = run_review(reviewed, open_review)
    total = size(sum(file.bytes for file in chosen))
    question = f"Back up to this Mac, then delete {plural(len(chosen), 'file')}, {total}?"
    if chosen and agree(question):
        _report(backup_and_delete(phone, chosen, BACKUP_ROOT, _show_backup(len(chosen))))
    else:
        print("Nothing was deleted.")


def deep_clean(phone: Phone) -> None:
    _try(lambda: clean_caches(phone))
    _try(lambda: clean_leftovers(phone))
    _try(lambda: clean_whatsapp(phone))


def _run_task(task: Callable[[Phone], None], phone: Phone) -> None:
    """Run a menu task; a failure or Ctrl-C leads back to the menu."""
    try:
        task(phone)
    except (AdbError, OSError, ValueError) as error:
        print(f"\n{printable(str(error))}")
    except KeyboardInterrupt:
        print("\nStopped.")


def menu(phone: Phone) -> None:
    """Offer tasks until the user quits."""
    tasks: list[Option[Callable[[Phone], None] | None]] = [
        Option("Scan (deletes nothing)", scan),
        Option("Deep clean (everything, asking at each step)", deep_clean),
        Option("App caches", clean_caches),
        Option("Leftovers", clean_leftovers),
        Option("WhatsApp pictures and videos", clean_whatsapp),
        Option("Quit", None),
    ]
    while True:
        print()
        task = choose("What would you like to do?", tasks)
        if task is None:
            return
        _run_task(task, phone)


def main(argv: Sequence[str] | None = None) -> int:
    commands = {
        "menu": menu,
        "scan": scan,
        "caches": clean_caches,
        "leftovers": clean_leftovers,
        "whatsapp": clean_whatsapp,
    }
    parser = argparse.ArgumentParser(prog="msa7", description="Clean a connected Android phone.")
    parser.add_argument("command", nargs="?", choices=commands, default="menu")
    parser.add_argument("--serial", help="which phone to use when several are connected")
    options = parser.parse_args(argv)
    if options.command != "scan" and not has_keyboard():
        print("msa7 menus need a terminal. Only 'msa7 scan' works without one.", file=sys.stderr)
        return 1
    try:
        commands[options.command](connect(options.serial))
    except (AdbError, OSError, ValueError) as error:
        print(printable(str(error)), file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.", file=sys.stderr)
        return 130
    return 0
