# Acceptance backlog

Checked items reflect user reports from one iPhone. Unchecked scenarios still need testing. Use invented names, synthetic tones or consented test clips and a spare MYO card. Keep exports, tokens, signed URLs and player identifiers out of reports. Record device and app versions, counts, timing and sanitized error classes only.

## Phone and Yoto

- [x] Import a WhatsApp export through Save File → YotoInbox and update an existing playlist with two new recordings. Confirm the staged ZIP is removed.
- [x] Run the synthetic silence self-test and see the YotoResult notification.
- [ ] Verify a-Shell doctor, Python imports, SQLite locking, TLS trust, Files paths, inbox permissions and recovery after app suspension. Confirm a forced failure displays failure.
- [ ] Test Safari PKCE through app suspension, complete callback visibility, hidden paste and later refresh. Revoke and reauthenticate. Check that logs, source and backup contain no tokens.
- [ ] Export a small iPhone group with an allowed and a denied sender, unrelated photo, text, localized timestamp and multiple voice notes. Compare dry-run counts, archive and chronological list. Check missing media and a smaller follow-up export.
- [ ] Test direct Ogg/Opus, MP3 and M4A upload, actual transcode response, normalization and fallback conversion. Compare intelligibility and volume. Check no unrelated media reached Yoto.
- [ ] Verify generated icons, titles, chapters, automatic advance, description marker visibility in content/mine and cover retention. Link once, update, compare card ID and confirm all other cards are unchanged.
- [ ] Interrupt during ZIP processing, PUT, polling and playlist creation. Retry and check no duplicate tracks or playlists. Repeat unchanged ZIP. Confirm successful cleanup, including failed staging copies after recovery.
- [ ] During playback import another message. Check uninterrupted audio, native resume after card removal, offline cache and reconnect. Try skip and paused tracks. Apply manual corrections and confirm priority order including all heard. Verify behavior at capacity.
- [ ] Back up, restore on a fresh installation with the first writer stopped, verify checksums and card identity, reauthenticate and sync.

## Linux and Pi

- [ ] Identify actual model, ARM ABI, RAM, storage, OS and systemd controllers. Follow LINUX.md. Record baseline and trial DNS latency, timeouts, swap, CPU, peak RSS and FTL health. Abort on regression.
- [ ] Verify low-resource deferral, disk limits, interruption, recovery and unit rollback. Confirm no listening sockets and no DNS configuration changes.
- [ ] On compatible hardware test optional WSS subscription, actual topic spelling, card/track matching and paused position. Check skipped tracks stay unheard and cached stale events are ignored where distinguishable.

## New inbox features

- [ ] Run the synthetic detector and YotoResult test on iPhone. Confirm the banner arrives without revealing names or file paths. Test an empty inbox and an ordinary export.
- [ ] Import a silent clip and a short spoken one. Confirm silent audio remains archived, speech plays, and repeated imports skip silent clips. Check force-audio with a known false positive.
- [ ] Verify manual heard and unheard publishing, partial progress, same-time ordering and newest first when all are heard. Confirm player resume behavior separately.
