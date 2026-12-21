# Family Voice for Yoto

![Local statement coverage](https://img.shields.io/badge/coverage-86%25-brightgreen)

Export a WhatsApp group with media on an iPhone. A Shortcut passes its ZIP to a-Shell. Python archives allowed recordings and updates one Make Your Own playlist. Link the physical card once in Yoto. No bot, extra number, server, subscription or iOS signing is needed. Yoto receives the selected audio, titles, icons and playlist metadata. Its cloud service and internet connectivity are required for sync.

**Validation status** — development build. Automated tests use synthetic recordings and mocked APIs. The inbox handoff and real Yoto uploads have also been exercised on an iPhone. The optional notification banner and FFmpeg silence detection still need phone validation. See [device acceptance](HARDWARE.md) before relying on it with children. The coverage badge records the local run. CI produces a fresh coverage report per run.

- [Install entirely on iPhone and build the Shortcut](IPHONE.md)
- [Optional Linux and Pi-hole deployment](LINUX.md)
- [Implementation plan and upstream assessment](PLAN.md)

## Daily use

Leave the first sender blank at setup to include everyone. This sets `"everyone": true` and uses people for optional aliases. Existing restricted configurations remain restricted. Only export the intended group. The configured group name labels the playlist. WhatsApp text exports lack a trustworthy group ID and sender names can be imitated. Use trusted exports, get consent and check material for young listeners. The allowlist applies to incoming messages. Removing a sender leaves archived tracks in place. Exclude individual IDs to remove them from the next playlist.

Run commands from the extracted source directory with Python 3.10+ and SQLite. No pip packages are needed for normal use.

```sh
python3 voice.py doctor
python3 voice.py setup
python3 voice.py auth
python3 voice.py finish
python3 voice.py import chat.zip --dry-run
python3 voice.py import chat.zip --local
python3 voice.py list
python3 voice.py import chat.zip
python3 voice.py status
python3 voice.py heard 3
python3 voice.py unheard 3
python3 voice.py exclude 3
python3 voice.py include 3
python3 voice.py sync
python3 voice.py backup ~/family-backup.zip
python3 voice.py restore ~/family-backup.zip
```

These are individual examples. Restore requires a fresh data directory. Dry runs read and hash without recording messages or using the network. Local imports commit recordings for review before sync. Direct CLI imports leave the caller's ZIP alone. Only the dedicated Shortcut copy is automatically removed. Status reports counts and bytes by stage. List shows private aliases, local time, last observed seconds and publication state. Avoid sharing its output.

## Configuration and ordering

Edit config.json in the data directory when idle. Keep a backup. Example settings follow.

```json
{
  "group": "Family messages", "client": "YOUR_PUBLIC_CLIENT_ID",
  "order": "dmy", "people": {"Grandpa": "Pop", "Alice": "Mum"},
  "avatars": {"Grandpa": "1sgpmnb"},
  "priority": true, "archive": "audio",
  "archive_mb": 2000, "zip_mb": 1500, "reserve_mb": 300,
  "pi": false, "loudnorm": true
}
```

People keys must match exported names exactly after formatting marks are removed. A blank alias uses the name. Icons default to deterministic pixel portraits. Optional avatar codes follow the palette in avatar.py. Use dmy, mdy or ymd for ambiguous dates. Four-digit year first is recognized automatically. Times are local wall time. Time-zone changes and ambiguous DST hours cannot be recovered. The parser accepts numeric dates with common separators, 12/24-hour clocks, Unicode direction marks, localized angle-bracket labels and filename followed by a parenthesized label. Unsupported lines are ignored. Check counts against a sample before enabling unattended publication. Use UTF-8 exports with _chat.txt or one text file. ZIP64, comments, encrypted files, duplicate basenames, over 20,000 entries, text over 16 MB and suspicious compression are rejected.

New installations play oldest unheard first, followed by heard recordings newest first. Existing settings are preserved. Run `python3 voice.py preferences --order unheard` to enable this, or use `--order chronological` for strict date order. Run `python3 voice.py queue` to preview candidate order before capacity and upload checks. Use `python3 voice.py heard 3 --sync` or `python3 voice.py unheard 3 --sync` to save a correction and publish immediately. The optional sync publishes all queued changes. Correct heard status manually and sync. Partial positions remain advisory. [Player events](https://yoto.dev/players-mqtt/mqtt-docs/) report playing, paused or stopped and position. A stop or transition does not establish completion. No event marks a recording heard. The app never sends play, seek, skip or stop. [Native resume](https://yoto.dev/reference/card-content-schema/) defaults to 30 days. Firmware, caching and chapter renumbering can affect the actual start after edits. Sync when idle if continuity matters.

Each recording gets a separate chapter with one track. [Yoto limits](https://us.yotoplay.com/make-your-own) are 100 tracks, 1 hour and 100 MB each, 500 MB total. We use decimal MB conservatively. Source size is checked before upload. Duration and resulting size come from Yoto. The first tracks that fit are published. Held recordings stay local. Mark older recordings heard in priority mode or exclude some to rotate the selection. With no remaining chapter the sync stops and any existing playlist remains playable. Unlink it manually if necessary.

## Silence checks

Before uploading a new recording up to 2 MB, the app uses local FFmpeg if available to measure its peak across all channels. A complete measurement at or below −80 dBFS marks the recording silent. The original stays in the archive and is skipped on future syncs. There is no minimum clip length. Large files, Pi mode, unavailable filters and inconclusive checks (including recordings that reach the five-minute scan limit) continue through the usual upload path. No conversion is needed. A prior upload error can be screened on the next sync. Already published media is left alone.

Use `list` to find silent IDs, then `python3 voice.py force-audio 3` and `python3 voice.py sync` to include a false positive. Use `python3 voice.py preferences --silence off` to disable new checks. Previously flagged clips still need an explicit override. See [iPhone notifications](IPHONE.md#notifications-and-listening-order).

## Recovery and privacy

- Keep one active installation. Never concurrently publish from a restored copy and the original. This project creates its own playlist. Leave its description marker intact and avoid editing its contents elsewhere. The marker and saved ID must agree. Cover art is carried forward. No unrelated card is selected by title.
- Re-run the same export after interruption. Already committed recordings survive. Repeated audio bytes map to one recording even across filenames and senders. A partial export never deletes history. Missing files are counted and can arrive later. Storage exhaustion stops the import. Free space and repeat. Keep the ZIP until recovery succeeds.
- Run sync for pending uploads. Transcoding is polled in bounded batches. GET and signed PUT retry transient failures. An interruption before the upload ID is committed may leave an unused remote object. After persistent transcode failure use `retry ID` to queue a fresh upload or exclude it. Ready tracks publish while new pending tracks keep their upload IDs. Run sync later to check them again and insert completed tracks in order. If a previously published track is being retried, publication waits to avoid removing it. If a create response was lost, retry sync to find the marker. Only after independently confirming absence in the correct account use `retry-create` and sync again.
- The [upload guide](https://yoto.dev/myo/uploading-to-cards/) shows signed uploads and a loudnorm switch. We try the original Ogg/Opus directly with audio/ogg, requesting normalization by default. The schema includes Opus. If normalized audio is unavailable after polling, the app checks loudnorm=false once on the same upload and uses that result if ready. Playback volume may vary. A 404 or missing audio hash does not establish a codec failure. Acceptance of WhatsApp files and normalization behavior need live checks. MP3, M4A, AAC, WAV, FLAC, AMR, OGG, OGA and WebM use matching MIME types. See device guides for conversion.
- Backup ZIPs contain private unencrypted originals, SQLite state and config. Protect them in encrypted storage. Only restore trusted backups. Restore validates checksums, resets the archive to the new audio subdirectory and keeps credentials separate. Verify list before syncing an old backup, which can roll back playlist contents. To migrate a custom archive, copy the files first and change archive to the new directory. Paths can be relative to state or absolute.
- Credentials and pending PKCE state use private files with mode 0600, outside the project and app backup. They rely on device security and may be included in OS backups. No Keychain integration. Use a device passcode, restrict app access and revoke credentials if the device is lost. No analytics, incoming network service or chat text logging.

## Development

MIT fork of [vidhimehta/family-voice-card](https://github.com/vidhimehta/family-voice-card/tree/83a54f090e4aa023d5b9eb181ba0b349ece8b252). Upstream copyright and license retained. Adapted the PKCE parameters, media and card workflow and pixel portraits. See [AGENTS.md](AGENTS.md) for checks and contribution workflow.

Import and sync print progress to standard error. The Shortcut retains its short final summary. Recording numbers count the eligible archive entries, including previously uploaded recordings. Transcoding counters show polling attempts, not a percent or time estimate.

### If you deleted the dedicated playlist

Only after confirming deletion in the original Yoto account, run `python3 voice.py recover-deleted`. The command refuses recovery if the library still lists the saved ID or description marker. It retires the old binding and syncs using existing media and upload checkpoints. If interrupted, run normal sync. Link the replacement playlist to your MYO card once. A missing playlist in a different account is not proof of deletion.

Explicit service errors are counted separately from pending uploads. Sync retains each upload ID and rechecks it without sending the audio again. Diagnostic labels are hints based on recognized response terms. Filtered terms include only recognized vocabulary and bounded measurements. Omitted words may affect meaning. A reference to seconds alone does not establish a minimum length. Unclassified means no safe category was recognized. Raw service messages are never printed. A later successful result clears the error automatically.

See [Remove test recordings](IPHONE.md#remove-test-recordings) for preview, permanent local removal, playlist cleanup and export deduplication.
