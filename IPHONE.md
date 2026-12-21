# Set up Family Voice on your iPhone

[Home](README.md) · [Already installed? Send a message](#5-send-your-first-message) · [Troubleshooting](#troubleshooting)

You need WhatsApp, Apple Shortcuts, Files, Safari, the Yoto app, a parent account and a Make Your Own card. You can do everything on your phone. The first four steps are one-time setup.

## 1. Download Family Voice

1. Install the full [a-Shell](https://apps.apple.com/app/id1473805438) and open it once. This gives you a place to run the commands below.
2. In Safari, tap **[Download Family Voice ZIP](https://codeload.github.com/nritsche/family-voice/zip/refs/heads/main)**. Open **Files → Downloads** and tap the ZIP to unpack it.
3. Press and hold the extracted **family-voice-main** folder, choose **Rename**, and enter **family-voice**. Move the whole folder to **On My iPhone → a-Shell**. Open it and check that you see **voice.py** directly inside.
4. Go back to **On My iPhone → a-Shell**. Tap **… → New Folder** and name it **YotoInbox**. Leave it empty. It belongs beside **family-voice**.

In a-Shell, paste the command below and press **Return**. Do that for each command in this guide. Wait for the prompt ending in `$` before starting another command unless the app asks you a question.

```sh
python3 ~/Documents/family-voice/voice.py doctor
```

Check that Python, SQLite and secure connections (TLS) are available. If you see “No such file”, check the folder location before continuing.

## 2. Register with Yoto

Open the [Yoto developer dashboard](https://dashboard.yoto.dev/) in Safari. Sign in with the parent account that owns the card. Create an application and use these settings.

| Field | What to enter |
| --- | --- |
| Name | Family Voice |
| Description | Add family voice messages to my Make Your Own playlist |
| Application Type | **Public Client** |
| Allowed Callback URLs | Paste the exact address below |
| Scopes | **user:content:manage** and **offline_access** if shown |

```text
http://127.0.0.1:8787/callback
```

Leave optional logo, logout and privacy URLs blank. Save the application and copy its **Client ID**. You do not need a client secret.

## 3. Connect your account

Run this in a-Shell.

```sh
python3 ~/Documents/family-voice/voice.py setup
```

| Prompt | Your answer |
| --- | --- |
| Yoto playlist title | Any title, such as **Messages from home**. Keep your WhatsApp group name as it is. |
| Public Yoto client ID | Paste the ID from step 2. |
| Date order | Enter `dmy` for 21/12/2026, `mdy` for 12/21/2026 or `ymd` for 2026/12/21. |
| Exact sender | **Press Return on the first blank line to include everyone**, including future members. To limit senders, enter each exact WhatsApp name and optional nickname, then finish with a blank name. |

Next, generate a private sign-in link.

```sh
python3 ~/Documents/family-voice/voice.py auth
```

1. Copy the entire link printed by a-Shell into Safari. Sign in and approve access.
2. **Safari may say it cannot connect to 127.0.0.1. This is expected.** Leave this tab open.
3. Return to a-Shell and run the following command.

```sh
python3 ~/Documents/family-voice/voice.py finish
```

4. Switch back to the Safari tab. Tap the address bar, select all and copy the full address, including the long part after `?`. Keep it private.
5. Return to a-Shell. At **Paste full redirect URL**, paste once and press **Return**. The paste is invisible. Look for **Authenticated**. Copy some harmless text to replace the private address on your clipboard.

If interrupted, finish within 15 minutes or repeat from `auth`. A Yoto “Oops” page before the redirect is a different error. Check the client type, ID, permissions and exact callback address in step 2.

## 4. Create the Send to Yoto Shortcut

Open **Shortcuts**, tap **+** and name it **Send to Yoto**. Tap the **ⓘ** details button and enable **Show in Share Sheet**. Make sure the input includes **Files**. Choose **Stop and Respond** for no input if offered.

Add these three Apple actions in order. Search for each action by name.

1. **Save File** — Press and hold the input field and choose **Shortcut Input**. A tap may open a file picker. The action should read **Save Shortcut Input to YotoInbox**. Tap the arrow to expand settings, turn **Ask Where To Save** off, then tap the blue destination folder and select **On My iPhone → a-Shell → YotoInbox**. Leave **Subpath** empty and **Overwrite If File Exists** off. Skip **Set Name**. A fixed file such as `voice.zip` can import an old chat every time.
2. **URL** — Paste this whole line into the URL field.

   ```text
   ashell:python3%20~/Documents/family-voice/shortcut.py%20--inbox
   ```

3. **Open URLs** — Use the blue **URL** from the previous action. Save the Shortcut.

## 5. Send your first message

1. Start with a small trusted group and a spoken message you want to keep. **The export can include older audio too.** For a private preview, see below.
2. In WhatsApp, open the group, tap its name and choose **Export Chat → Attach Media → Send to Yoto**. Scroll down in the Share Sheet if needed.
3. Allow file access and opening a-Shell if asked. Keep a-Shell open and the phone unlocked until the summary appears. Check the new recording and track counts. The Shortcut removes its inbox copy after a successful import.
4. In the Yoto app, find your playlist under **Make Your Own**, check the audio and choose **Link to a Card**. Follow the prompts with your dedicated card. Linking can replace what was previously on that card.

**Next time, repeat steps 2 and 3 only.** New recordings go onto the same playlist. Re-exporting the same audio should add zero new tracks.

## Troubleshooting

| What happened | What to do |
| --- | --- |
| It asks where to save or keeps importing old audio | Recheck **Save File** in step 4. Long-press the input to select the variable. |
| Found two ZIPs | Move the extra ZIP out of YotoInbox. Leave only the desired export and run the resume command below. |
| No new tracks | Check the latest attachment time with the preview command. Identical audio, purged recordings and silent clips can be skipped. |
| Missing media | Export again with **Attach Media**. Move the previous copy out of the inbox first. |
| Transcoding pending | Run the sync command below later. No need to export again. |
| Shortcuts opens after importing | [Disable optional notifications](#notifications-and-listening-order) to stay in a-Shell. |
| No module named adapters | Check that you moved the entire folder. Use the full commands below even when the prompt says `[~group]`. |

**Preview without uploading** — Save one export manually to YotoInbox using **Save to Files** instead of **Send to Yoto**. Check dates and counts locally. Move the ZIP out afterwards or run the resume command to publish.

```sh
python3 ~/Documents/family-voice/shortcut.py --check
```

**Resume an import** with exactly one ZIP in YotoInbox.

```sh
python3 ~/Documents/family-voice/shortcut.py --inbox
```

**Retry publication** after an upload delay.

```sh
python3 ~/Documents/family-voice/voice.py sync
```

## Maintenance

State and originals live under ~/Documents/FamilyVoice, credentials under ~/Library/FamilyVoice. Use the [command reference](REFERENCE.md) from ~/Documents/family-voice. Back up to ~/Documents/backup.zip and move it somewhere protected before deleting the app. On a replacement phone restore before setup, then authenticate again. Reinstalling a-Shell can erase everything in its sandbox.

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
2. Enabling banners opens Shortcuts after each import. To keep a-Shell on screen, leave notifications off. To enable them, run these commands individually. The test uses synthetic sound locally and opens the new Shortcut. Allow switching apps and notifications if prompted.

```sh
cd ~/Documents/family-voice
python3 voice.py preferences --notifications on
python3 shortcut.py --test
```

Look for **Yoto test · Silence check passed** in a-Shell and as a banner. If unavailable, check Shortcuts notification permission and the exact Shortcut name. If the detector is unavailable, normal uploads continue. Turn off the banner with `python3 voice.py preferences --notifications off`. This opens Apple's Shortcuts app using its run-shortcut URL. Switching to Shortcuts occurs after processing. There is no background service. Detailed errors remain in a-Shell.

Use `python3 voice.py queue` to see recording IDs in priority order. After listening, use `python3 voice.py heard 3 --sync` with the correct ID. Undo using `python3 voice.py unheard 3 --sync`. Omit --sync to batch changes until your next import. When every recording is marked heard the newest comes first. A reordering can change chapter numbers. The player controls actual resume and offline cache. Silence screening and recovery are described in [the reference](REFERENCE.md#silence-checks).
