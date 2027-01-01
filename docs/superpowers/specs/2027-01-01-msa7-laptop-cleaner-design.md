# Msa7: laptop-run Android cleaner (design)

Status: approved 2027-01-01. Replaces the earlier Android app idea.

## Intent
Recover real storage on a USB-connected Android phone, especially WhatsApp
clutter, without ever losing personal photos. Main phone: Galaxy S25 Ultra;
should work on any Android 15+ phone.

## Goals
- `msa7` scans and reports what can be freed, by category. Scanning deletes nothing.
- App caches: size per app, clear all at once. Clear selected apps only if a
  cache-only command is confirmed to work on the phone.
- Leftovers: old APKs, thumbnails, temp files, folders of uninstalled apps.
- WhatsApp: images and videos copied to the Mac in batches and classified.
  - Greeting-style image, no face: preselected.
  - Any face: kept, never suggested.
  - Unclear images and all videos: shown, not preselected.
- Review in a local browser page with thumbnails, then confirm count and size.

## Non-goals
Root, system update files, an on-phone app, Windows/Linux, cloud processing.

## Anti-goals (failure even if it "works")
- Deleting a personal photo the user did not tick.
- Wiping app data. Plain `pm clear PACKAGE` must never be issued.
- Uploading anything.

## Safety rules
- WhatsApp files are backed up on the Mac; the phone copy is deleted only after
  the backup is verified.
- Classification failure of any kind means "unclear", never preselected.
- Deletion is limited to allowed folders; paths are validated and shell-quoted.
- The review page listens on localhost only and requires a per-run token.
- Phone commands are checked read-only on the real phone before deletion is enabled.

## Approaches
1. Python + ADB + Apple Vision (chosen): offline face detection and Arabic,
   French and English text recognition, small codebase.
2. Plain shell script: cannot recognise images.
3. Full Mac app: more work for the same result.
An on-phone app was dropped: Android hides other apps' private caches from it.

## Known facts and unknowns
- This Mac: Apple M1, adb, ffmpeg and uv installed; Vision lists ar-SA, fr-FR, en-US.
- Unverified until a phone is connected: `pm trim-caches`, cache-only clearing,
  `dumpsys diskstats` output on One UI, access to `Android/data`, WhatsApp paths.
- Phone needs USB debugging; Samsung Auto Blocker may need to be off.

## Left to the builder
Module layout, classifier thresholds, backup location and retention, page styling
(simple, dark).
