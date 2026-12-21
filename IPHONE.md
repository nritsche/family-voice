# iPhone setup

1. Install the full **a-Shell** from the App Store and launch it once. In Files, download the source ZIP, tap to expand it, then move the folder containing voice.py directly into **On My iPhone → a-Shell**. Name that folder **family-voice**. Keep it separate from **FamilyVoice**, which will hold your data.
2. Open the [Yoto dashboard](https://dashboard.yoto.dev/) in Safari using the parent account. Register a **public client**, enable user:content:manage and offline_access where offered, and register exactly `http://127.0.0.1:8787/callback`. Copy the client ID. No secret is needed. See [Yoto native PKCE](https://yoto.dev/authentication/headless-cli-auth/).
3. In a-Shell enter the following one line at a time.

```sh
cd ~/Documents/family-voice
python3 voice.py doctor
python3 voice.py setup
python3 voice.py auth
```

Use Python 3.10 or newer. Confirm SQLite and TLS load. Enter any Yoto playlist title, client ID and date order. Leave the first sender blank to import everyone, including future participants. For a restricted list enter exact sender names and finish with a blank name. Your WhatsApp group keeps its existing name. Check the export carefully because the app cannot verify which group it came from. Use aliases to avoid uploading full names. Check that the **FamilyVoice** folder appears in Files. If a-Shell does not expose SHORTCUTS and the folder is missing, verify the paths before importing.

4. Copy the full authorization URL printed by auth into Safari. Sign in and consent. The browser should end at a failed loopback page since no local server is listening. Tap the address bar and copy the entire attempted URL including code and state. Return to a-Shell. If it restarted, change directory again. Run `python3 voice.py finish` and paste at the hidden prompt. Do not paste into a shell command, screenshot or share the URL. Clear the clipboard. If Safari hides the URL try another iOS browser or restart auth. The verifier survives suspension, expires locally after 15 minutes and is replaced on a new auth. Expired or revoked refresh credentials require repeating auth and finish.
5. For initial validation export a small synthetic group with media and save a copy as **test.zip** in a-Shell via Files. Run `python3 voice.py import ~/Documents/test.zip --dry-run` and check new and missing counts. Delete that copy in Files when finished.

## Recommended Share Sheet Shortcut

Use the built-in Save File and URL actions. Keep the existing code folder at ~/Documents/family-voice. In Files, create an empty **YotoInbox** folder directly in **On My iPhone → a-Shell**. Only put disposable WhatsApp export copies there.

1. In Shortcuts, create Send to Yoto. Enable Show in Share Sheet for files. Receive one ZIP from the Share Sheet. Remove Set Name. Set **Save File** input directly to the **Shortcut Input** variable. Turn **Ask Where To Save** off. Tap the blue destination folder and select **On My iPhone → a-Shell → YotoInbox**. Leave Subpath empty. Disable overwrite so a failed import stays available.
2. Add **URL** with exactly `ashell:python3%20~/Documents/family-voice/shortcut.py%20--inbox`. Keep the URL fixed. Add **Open URLs** using that URL.
3. Export with media. Keep a-Shell in the foreground. Expect a summary in the terminal. The script processes exactly one ZIP, with any filename, and removes that staging copy after success. An error, unmatched audio, missing media or multiple ZIPs may leave the ZIP for inspection. Move any retained copies out of the inbox before sharing again. To resume, leave only the intended export and run `python3 ~/Documents/family-voice/shortcut.py --inbox`.

Run `python3 ~/Documents/family-voice/shortcut.py --check` for local read-only diagnostics. It checks voice.zip and numbered variants in a-Shell Documents and ZIPs in YotoInbox. Compare the latest eligible attachment time with the new voice message. Unmatched counts include unrelated audio files. A previously purged recording matched the same audio bytes by SHA-256. Removing a WhatsApp message does not create that fingerprint. No audio or messages are sent during the check. Times are local to the export. Keep the terminal output private.

## Alternative using a-Shell actions

Use Apple's Shortcuts editor. This is a manual recipe. No unsigned shortcut file needs installing.

1. Create **Send to family card**. Enable **Show in Share Sheet**, receiving Files or Archives. Stop if no input is supplied. Allow one WhatsApp ZIP per invocation.
2. Add **Set Name** on Shortcut Input and set the complete filename to **voice.zip**. Use **a-Shell → Put File** with that renamed result and the default shared Shortcuts directory. Overwrite only this staging copy. If prompted to replace a failed export, finish recovering it first.
3. Add **a-Shell → Execute Command**. Force **In App**. Enter the two fixed commands below as separate lines. Do not interpolate a filename or chat text. Leave the starting directory at its default.

```sh
python3 ~/Documents/family-voice/shortcut.py
open shortcuts://
```

4. Add **a-Shell → Get File** for **voice-result.txt** in the default directory. Use **Get Text from Input** then **Show Result**. The script also prints the summary in a-Shell. If control stays there, return manually. Check the console if Execute Command itself failed. A previous result file may be stale if Python never started.
5. Open WhatsApp → group info → Export Chat → Attach Media → Send to family card. Approve app switching and local file access. Stay foregrounded, unlocked and online. Wait for the counts. After the first successful upload, use the parent Yoto app to link this playlist to the dedicated MYO card. Later imports update its saved ID.

[Upstream a-Shell instructions](https://github.com/holzschu/a-shell#shortcuts) document Put/Get File, the shared $SHORTCUTS directory and In App execution. The extension has fewer libraries. Use the main app for Python, SQLite and HTTPS. App switching and large Share Sheet transfers may be suspended. No background task runs. Retry the same export or run `python3 ~/Documents/family-voice/shortcut.py` while the staged voice.zip exists. The script removes only that ZIP on success. Delete abandoned staging files manually. WhatsApp and Files control their own copies.

## Maintenance

State and originals live under ~/Documents/FamilyVoice, credentials under ~/Library/FamilyVoice. Use the main README commands from ~/Documents/family-voice. Back up to ~/Documents/backup.zip and move it somewhere protected before deleting the app. On a replacement phone restore before setup, then authenticate again. Reinstalling a-Shell can erase everything in its sandbox.

If Yoto rejects OPUS, check list for the pending ID. Check the bundled encoder with `ffmpeg -version`, then use `python3 voice.py conversion 3` for ID 3. Run the printed command after checking its paths. Listen to the resulting fallback MP3. Run `python3 voice.py converted 3` and then `python3 voice.py sync`. The app deletes the fallback on success and keeps the original. If interrupted after uploading, try sync first. WebAssembly codec availability and memory vary by build. This fallback requires real-device testing.

If a converted MP3 failed and the Yoto diagnostic mentions loudnorm, use `python3 voice.py converted 2 --no-loudnorm` once with the relevant ID. This sends the retained fallback MP3 as a fresh upload and requests no server normalization from the first check. Subsequent syncs remember that choice for this upload. It does not change the default for other recordings. Run `python3 voice.py sync` to publish a successful result. Check playback volume before sharing with children.

## Remove test recordings

From ~/Documents/family-voice, run `python3 voice.py list` and identify each test by date and ID. To keep the physical link, first publish at least one recording you intend to keep. Example for IDs 2 and 3 only, substituting your actual IDs, one command at a time.

```sh
python3 voice.py purge 2 3
python3 voice.py purge 2 3 --confirm
python3 voice.py list
```

The first command previews. Confirmation permanently removes the selected archived originals, fallback MP3s and database rows after updating the dedicated playlist where needed. A SHA-256 fingerprint prevents byte-identical copies from returning even if renamed. A re-encoded copy can have a different fingerprint. The largest removed ID is reserved against accidental reuse. If a playlist update fails, files remain and selected notes can be excluded until you retry the same purge or include them again.

If you want **no tracks left** and a playlist exists, delete only the dedicated playlist in the Yoto app, then add `--playlist-deleted` to the confirmed command with every published ID selected. This verifies absence, retires the binding and requires linking again after the next playlist creation. Never use this option merely because a different account shows an empty library.

The app cannot erase other copies. Remove test.zip and other old exports, abandoned $SHORTCUTS/voice.zip, old backups, WhatsApp test messages and media as appropriate. Check Recently Deleted in Files. A backup from before cleanup may reintroduce deleted recordings. Check playback online after a refresh. Playlist removal does not guarantee deletion from Yoto storage, offline players, other participants' phones or OS backups.


## Notifications and listening order

Keep the existing Send to Yoto Shortcut with the **--inbox** URL. The final message contains counts only. You can also display it as an iOS banner.

1. Make a separate Apple Shortcut named exactly **YotoResult**. Add **Show Notification**. Long-press the notification text and choose **Shortcut Input** as the variable. If needed, enable receiving text in Details to expose the input. Turn off Play Sound if desired. This Shortcut must not open a-Shell or call itself.
2. Run the following in a-Shell, one line at a time. The test uses synthetic sound locally and opens the new Shortcut. Allow switching apps and notifications if prompted.

```sh
cd ~/Documents/family-voice
python3 voice.py preferences --order unheard --notifications on --silence on
python3 shortcut.py --test
```

Look for **Yoto test · Silence check passed** in a-Shell and as a banner. If unavailable, check Shortcuts notification permission and the exact Shortcut name. If the detector is unavailable, normal uploads continue. Turn off the banner with `python3 voice.py preferences --notifications off`. This opens Apple's Shortcuts app using its run-shortcut URL. Switching to Shortcuts occurs after processing. There is no background service. Detailed errors remain in a-Shell.

Use `python3 voice.py queue` to see recording IDs in priority order. After listening, use `python3 voice.py heard 3 --sync` with the correct ID. Undo using `python3 voice.py unheard 3 --sync`. Omit --sync to batch changes until your next import. When every recording is marked heard the newest comes first. A reordering can change chapter numbers. The player controls actual resume and offline cache. Silence screening and recovery are described in [README](README.md#silence-checks).
