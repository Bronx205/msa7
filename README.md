# msa7

Cleans an Android phone (Android 15 or newer) connected to a Mac by USB: app
caches, leftover files, and WhatsApp clutter such as "Good morning" pictures.

## Setup

1. On the Mac: `brew install android-platform-tools ffmpeg uv`
2. On the phone: Settings > About phone > Software information, tap Build number
   seven times, then turn on USB debugging in Developer options.
3. On Samsung: if the connection is blocked, turn off Auto Blocker in
   Settings > Security and privacy. Turn it back on when you finish.
4. Plug in the phone, unlock it and tap Allow.

## Use

Run these from this folder:

| Command | What it does |
| --- | --- |
| `uv run msa7 scan` | Shows what could be freed. Deletes nothing. |
| `uv run msa7` | Opens a menu with every task, including Deep clean |
| `uv run msa7 cache` | Clears all app caches, or selected ones if the phone supports it |
| `uv run msa7 leftovers` | Installers over 30 days old, thumbnails, downloads unfinished for 7 days |
| `uv run msa7 whatsapp` | Checks pictures and videos, then opens a review page |

Move with the arrow keys and press Enter to choose. In lists, Space ticks an item and
typing searches. Ctrl-C stops a task and returns to the menu.

Nothing is deleted until you choose Yes. No is always selected first.

## How WhatsApp pictures are sorted

- **People found:** kept, and not offered for deletion.
- **Greeting and almost no other words, no people:** offered and already ticked.
- **Everything else, and all videos:** offered, not ticked.

Detection can make mistakes, so look through the page before you confirm.
Everything runs on the Mac; no picture is uploaded. The first check can take
about a minute to start while macOS loads its recognition models.

## Backups

WhatsApp files are copied to `~/Msa7 Backups`, and each copy is compared with the
original before the phone's file is deleted. msa7 never removes backups. Delete
that folder yourself when you no longer need it. Installers, thumbnails and
unfinished downloads are not backed up.

## Limits

- "Clear all" uses Android's own space-freeing command. It may also remove instant
  apps and temporary install files.
- System update files need root, so msa7 cannot remove them.
- Folders of removed apps are listed but not deleted.
- Some deleted WhatsApp media cannot be downloaded again from the chat.

## Development

`uv run ruff check . && uv run mypy src`
