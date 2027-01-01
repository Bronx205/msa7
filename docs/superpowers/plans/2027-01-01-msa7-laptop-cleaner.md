# Msa7 Laptop Cleaner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Mac command, `msa7`, that finds and safely removes clutter from a USB-connected Android phone.

**Architecture:** Thin ADB wrapper at the bottom; pure parsers and a pure classifier in the middle; a localhost review page and CLI on top. All deletion goes through one guarded function.

**Tech Stack:** Python 3.13 via uv, pyobjc (Vision, Quartz), ffmpeg, adb, stdlib `http.server`; pytest, pytest-cov, ruff, mypy.

**Spec:** `docs/superpowers/specs/2027-01-01-msa7-laptop-cleaner-design.md`

## Global Constraints
- macOS only; phone is Android 15+ (API 35), no root. No network calls except adb and 127.0.0.1.
- Never issue `pm clear` without `--cache-only`.
- Scanning deletes nothing. Every deletion follows an on-screen count, size and confirmation.
- Any analysis failure yields `UNCLEAR`, never preselected.
- Frozen dataclasses, full type hints, no `Any`, functions < 50 lines, 80%+ coverage.
- Gates per commit: `uv run ruff check . && uv run mypy src && uv run pytest`. Tests never touch a real phone.

## Review Focus
1. Cable pulled mid-run: stop with a clear message; nothing unverified is deleted (Task 5).
2. File names with spaces, quotes, `$`, Arabic or newlines: handled literally; newline names skipped and counted (Tasks 1, 4).
3. Receipts, tickets, IDs and screenshots have text and no face: must be `UNCLEAR` (Task 3).
4. Mac disk too full for a batch or backup: refuse before copying (Tasks 4, 5).
5. Zero, several or unauthorized phones: specific instruction for each (Task 1).

## Files
`src/msa7/`: `adb.py` transport · `guard.py` path rules and deletion · `caches.py` · `leftovers.py` · `classify.py` verdicts · `vision.py` Apple Vision and ffmpeg · `whatsapp.py` listing and batches · `backup.py` · `review.py` + `review.html` · `cli.py`. Tests mirror as `tests/test_<module>.py`; captured output in `tests/fixtures/`.

---

### Task 1: Project, ADB transport and path guard
**Files:** Create `pyproject.toml`, `.gitignore`, `src/msa7/{__init__,adb,guard}.py`, tests.

**Produces:**
- `class AdbError(Exception)`
- `class Adb(serial: str)`: `shell(*args: str) -> str` (each arg through `shlex.quote`), `pull(remote: str, local: Path) -> None`
- `connect(serial: str | None = None) -> Adb`
- `check_deletable(path: str) -> str`, raises `ValueError`; `delete_files(adb: Adb, paths: Sequence[str]) -> None`

- [ ] `git init`, branch `feature/laptop-cleaner`, scaffold, confirm gates run.
- [ ] Failing tests: `connect` with no device mentions "USB debugging" and "Auto Blocker"; unauthorized mentions "Allow" on the phone; two devices lists serials and `--serial`; `shell("rm", "/a b/it's $x.jpg")` passes the name literally.
- [ ] Failing tests: guard accepts `/sdcard/Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Images/a.jpg`, the same under `com.whatsapp.w4b`, `/sdcard/Download/x.apk`, `/sdcard/DCIM/.thumbnails/1.jpg`; rejects `/sdcard`, `/sdcard/DCIM/Camera/a.jpg`, any `..`, any newline, `/data/x`, and WhatsApp `Databases` or `Backups`.
- [ ] Run (FAIL), implement, run (PASS), commit `feat: add adb transport and path guard`.

`delete_files` uses `rm -f --` in groups of 50, never `-r`. Before deleting, resolve each path with `readlink -f` and re-check it, accepting `/storage/emulated/0` as `/sdcard`.

### Task 2: Caches and leftovers
**Files:** Create `caches.py`, `leftovers.py`, tests, fixtures.

**Produces:**
- `AppCache(package: str, bytes: int)`; `parse_diskstats(text: str) -> tuple[AppCache, ...]` (largest first); `scan_caches(adb) -> tuple[AppCache, ...]`; `trim_all(adb) -> None` (`pm trim-caches 999G`); `supports_cache_only(adb) -> bool` (reads `pm help`); `clear_one(adb, package: str) -> None`
- `Leftover(path: str, bytes: int, kind: Literal["apk","thumbnail","temp","orphan"])`; `scan_leftovers(adb) -> tuple[Leftover, ...]`

- [ ] Failing tests: diskstats package and cache arrays are paired and sorted; mismatched lengths raise `AdbError`; `clear_one` always sends `--cache-only`, rejects package names not matching `[A-Za-z0-9_.]+`, and raises when unsupported.
- [ ] Failing tests: an `Android/media/<pkg>` or `Android/data/<pkg>` folder is `orphan` only if `<pkg>` is missing from `pm list packages -u`; an empty package list yields no orphans; a permission error skips that folder and reports it.
- [ ] Run (FAIL), implement, run (PASS), commit `feat: scan caches and leftovers`.

Orphan folders are report-only in this version: removing them needs recursive deletion, which the guard forbids. Temp means `*.tmp` and `*.crdownload` in Download older than 7 days.

### Task 3: Classifier and Vision analysis
**Files:** Create `classify.py`, `vision.py`, tests, generated sample images.

**Produces:**
- `ImageFacts(faces: int, humans: int, text: str, has_barcode: bool, labels: frozenset[str])`
- `Verdict` enum `KEEP, SUGGEST, UNCLEAR`; `classify(facts: ImageFacts | None) -> Verdict`
- `analyze_image(path: Path) -> ImageFacts | None`; `video_has_people(path: Path) -> bool | None` (ffmpeg frames at 10%, 50%, 90%)

- [ ] Failing tests for `classify`, in rule order: `None` -> `UNCLEAR`; a face or human -> `KEEP`, even with "Good morning"; barcode -> `UNCLEAR`; a document, receipt or screenshot label -> `UNCLEAR`; over 40 words -> `UNCLEAR`; greeting phrase -> `SUGGEST`; anything else -> `UNCLEAR`.
- [ ] Failing tests for phrases: "GOOD MORNING", "Have a nice day", "Bonjour", "Bonne journée", "Bonne nuit", "صباح الخير", "صَبَاحُ الخير", "مساء الخير", "جمعة مباركة" match; "Invoice 2026" and "Réservation" do not. Normalise case, accents, Arabic diacritics and alef forms.
- [ ] Failing tests for `vision`: a rendered "Good morning" image and a rendered "صباح الخير" image both end as `SUGGEST`; a corrupt file returns `None`.
- [ ] Run (FAIL), implement, run (PASS), commit `feat: classify images offline`.

### Task 4: WhatsApp scan
**Files:** Create `whatsapp.py`, tests.

**Produces:**
- `MediaFile(path: str, bytes: int, mtime: int, kind: Literal["image","video"])`; `Reviewed(file: MediaFile, verdict: Verdict, has_people: bool | None, thumb: Path | None)`
- `list_media(adb) -> tuple[tuple[MediaFile, ...], int]` (files, skipped count)
- `review_media(adb, files: Sequence[MediaFile], work: Path) -> Iterator[Reviewed]`

- [ ] Failing tests: lists images and videos from WhatsApp and WhatsApp Business, including `Sent` and `Private`; names with spaces and Arabic survive; newline names are skipped and counted; no WhatsApp folder returns `((), 0)`.
- [ ] Failing tests: originals are removed after each batch of at most 200 files or 1 GB, with thumbnails kept; a batch larger than free Mac space minus 2 GB raises before pulling; videos are always `UNCLEAR`; one failed pull gives `UNCLEAR` and the run continues; a lost device raises `AdbError`.
- [ ] Run (FAIL), implement, run (PASS), commit `feat: scan WhatsApp media`.

### Task 5: Verified backup and deletion
**Files:** Create `backup.py`, tests.

**Produces:** `Outcome(deleted: tuple[str, ...], failed: tuple[str, ...], bytes: int)`; `backup_and_delete(adb, files: Sequence[MediaFile], root: Path) -> Outcome`

- [ ] Failing tests: the phone file is deleted only when its `sha256sum` equals the backup's; a mismatch leaves it and lists it in `failed`; insufficient Mac space raises before copying; an existing backup is never overwritten; disconnecting after file 2 of 5 deletes nothing unverified and keeps completed backups.
- [ ] Run (FAIL), implement, run (PASS), commit `feat: back up before deleting`.

Backups go to `~/Msa7 Backups/<YYYY-MM-DD-HHMMSS>/`, mirroring phone paths, and are never removed automatically.

### Task 6: Review page
**Files:** Create `review.py`, `review.html`, tests.

**Produces:** `run_review(items: Sequence[Reviewed]) -> tuple[MediaFile, ...]` (blocks until submit or cancel; cancel returns `()`)

- [ ] Failing tests: binds 127.0.0.1 on a random port; a missing or wrong token gives 403; a foreign `Host` gives 403; posting an unknown item id gives 400; only `SUGGEST` items start ticked; `KEEP` items are absent; file names are HTML-escaped.
- [ ] Run (FAIL), implement, run (PASS), commit `feat: add review page`.

Dark page with sections Suggested, Unclear images and Videos (people or no people); lazy-loaded thumbnails; tick-all per section; click to enlarge; a fixed bar with the selected count and size.

### Task 7: CLI, real-phone check and README
**Files:** Create `cli.py`, `README.md`, tests.

**Produces:** commands `msa7` (scan, then menu), `msa7 scan`, `msa7 caches`, `msa7 leftovers`, `msa7 whatsapp`; option `--serial`.

- [ ] Failing tests: `scan` issues no deleting command; each category shows count and size before asking; anything but typing `yes` cancels; `AdbError` prints one line and exits 1; cache results show the before and after difference actually measured.
- [ ] Run (FAIL), implement, run (PASS), commit `feat: add msa7 command`.
- [ ] With the S25 connected, run `msa7 scan` only. Save scrubbed `dumpsys diskstats` and `pm help` output as fixtures and fix any parser mismatch by test first.
- [ ] With the user's go-ahead, try `trim_all`, then delete one file they choose through the WhatsApp flow. Record the results in the README.
- [ ] Full gates with coverage at 80% or more, code review, commit `docs: add README`.
