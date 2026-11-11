# Family Voice Card

Family members send a voice note on Telegram, and it shows up as their own chapter on a child's Yoto **Make Your Own** card. Grandparents far away record a goodnight message from their phone, and the child plays it by putting the card in the player.

> An independent, third-party project that uses the [Yoto Developer API](https://yoto.dev). Not affiliated with, or endorsed by, Yoto.

> **Shared as-is, with no support.** This is how I built it for my own family. It isn't a maintained project, and I can't answer questions or review issues and pull requests. You're welcome to fork it and make it your own.

```mermaid
flowchart LR
    A[Family member<br/>records a voice note] --> B[Telegram bot]
    B --> C[Even out the volume<br/>ffmpeg loudnorm]
    C --> D[Upload to Yoto<br/>and update the playlist]
    D --> E[Child re-inserts the card<br/>and hears the new message]
```

## What it does

- **One chapter per person.** Each person's newest message replaces their previous one, so the card always has the latest from everyone.
- **Invite-only.** Unknown Telegram users are turned away. The admin sends `/add Name` and gets a one-time invite link (valid 7 days) to forward, so nobody has to share their phone number.
- **Chapters appear with the first message.** People who haven't recorded anything stay off the card, and new people join at the end, so nobody else's chapter number changes.
- **Pixel-art icons.** `/icon Name` builds a 16x16 avatar for the player screen from a few button taps (hair, face, skin, top, background; one person or two).
- **Safety rails.** Notes under 2 seconds (accidental taps) are refused, so they don't wipe a real message, and there's a length limit (3 minutes by default). If something fails, the admin gets a message.
- **Cheap to host.** It runs on Google Cloud Run, which scales to zero between messages, or on a laptop while you try it out.

## Admin commands

Only the admin (`admin_telegram_id` in `family.json`) can use these. Everyone else just sends voice notes.

| Command | What it does |
|---|---|
| `/add Name` | Adds a chapter for Name and replies with an invite to forward. On an existing name, it makes a fresh invite. |
| `/list` | Shows who's on the card, who's linked, and who hasn't sent a first message yet. |
| `/remove Name` | Unlinks everyone from that chapter. Their last message stays on the card. |
| `/icon Name` | Builds that chapter's icon and puts it on the card. |

## What you need

- A Yoto player and a blank **Make Your Own** card.
- A Yoto developer **public client ID** from [dashboard.yoto.dev](https://dashboard.yoto.dev/). Create a public client and register `http://127.0.0.1:8787/callback` as a redirect URL. That's what the one-time sign-in uses ([docs](https://yoto.dev/authentication/headless-cli-auth)).
- A Telegram bot token. Message [@BotFather](https://t.me/BotFather), send `/newbot`, and keep the token it gives you.
- Python 3.9+ and `ffmpeg` on your computer (for example `brew install ffmpeg`).
- For the cloud setup: a Google Cloud project with billing turned on, and the [`gcloud` CLI](https://cloud.google.com/sdk/docs/install).

## Setup

Both paths start the same way.

### 1. Configure

```sh
git clone <this repo> && cd family-voice-card
pip install pillow
cp family.example.json family.json
cp .env.example .env
```

Fill in `.env`:

- `TELEGRAM_BOT_TOKEN`: the BotFather token.
- `WEBHOOK_SECRET`: any long random string, for example from `openssl rand -hex 32`. Only the cloud setup uses it.
- `STATE_BUCKET`: the Cloud Storage bucket name you'll create in step 3. Only the cloud setup uses it.

Fill in `family.json`:

| Field | Meaning |
|---|---|
| `yoto_client_id` | Your Yoto public client ID. |
| `card_title` | Playlist name, as it appears in the Yoto app and in the bot's messages. |
| `child_name` | Used in the bot's replies ("Sam will hear it next time the card goes in"). |
| `admin_telegram_id` | Your numeric Telegram user ID (see below). |
| `max_seconds` | Longest note accepted. |
| `slots`, `card_order` | Leave empty. The bot fills these in. |

**Finding your Telegram ID:** send your new bot any message, then run:

```sh
curl -s "https://api.telegram.org/bot<TOKEN>/getUpdates"
```

Look for `"from":{"id":...}`. This only works while no webhook is set, so do it before the cloud setup.

### 2. Sign in to Yoto (once)

```sh
python3 yoto_auth.py
```

A browser opens and you sign in with your Yoto account. The tokens are saved to `.tokens.json`, which is gitignored. Treat this file like a password: it gives full access to your Yoto library.

### 3a. Run in the cloud (recommended)

The bot runs as a single small Cloud Run service. Telegram pushes each message to it (a webhook), and the service keeps its state (`family.json`, the Yoto tokens, the last message handled) in a private Cloud Storage bucket.

```sh
set -a; source .env; set +a
export PROJECT_ID=<your-project-id> REGION=<a region near you, e.g. europe-west1> SERVICE=family-voice-bot

gcloud config set project $PROJECT_ID
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com storage.googleapis.com

# Private bucket for the bot's state
gcloud storage buckets create gs://$STATE_BUCKET --location=$REGION \
  --uniform-bucket-level-access --public-access-prevention
PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')
gcloud storage buckets add-iam-policy-binding gs://$STATE_BUCKET \
  --member=serviceAccount:$PROJECT_NUMBER-compute@developer.gserviceaccount.com \
  --role=roles/storage.objectAdmin

# Move the state into the bucket. From now on the bucket is the only copy (see "Things to know").
gcloud storage cp family.json .tokens.json gs://$STATE_BUCKET/
rm .tokens.json

# Deploy. One instance handling one request at a time, so two notes never refresh the Yoto sign-in at once.
gcloud run deploy $SERVICE --source . --region $REGION --allow-unauthenticated \
  --max-instances 1 --concurrency 1 --memory 512Mi --timeout 120 \
  --set-env-vars "TELEGRAM_BOT_TOKEN=$TELEGRAM_BOT_TOKEN,WEBHOOK_SECRET=$WEBHOOK_SECRET,STATE_BUCKET=$STATE_BUCKET"

# Point Telegram at the service
URL=$(gcloud run services describe $SERVICE --region $REGION --format='value(status.url)')
curl -s "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/setWebhook" \
  --data-urlencode "url=$URL" \
  --data-urlencode "secret_token=$WEBHOOK_SECRET" \
  --data-urlencode 'allowed_updates=["message","callback_query"]'
```

`--allow-unauthenticated` is needed because Telegram can't sign in to Google. The service rejects any request that doesn't carry your `WEBHOOK_SECRET` header.

**Recommended housekeeping:**

- **Budget alert:** in the Cloud console, go to Billing > Budgets & alerts. One family's use should cost very little, but an alert means you'll hear about it if that ever changes.
- **Image cleanup:** each deploy stores a container image. To keep only the latest two:
  ```sh
  cat > /tmp/cleanup.json <<'EOF'
  [{"name": "keep-latest-2", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 2}},
   {"name": "delete-older", "action": {"type": "Delete"}, "condition": {"olderThan": "1d"}}]
  EOF
  gcloud artifacts repositories set-cleanup-policies cloud-run-source-deploy \
    --location=$REGION --policy=/tmp/cleanup.json --no-dry-run
  ```

**Updating the code:** run `gcloud run deploy $SERVICE --source . --region $REGION` again. Environment variables carry over.

**Logs:** `gcloud run services logs read $SERVICE --region $REGION --limit 50`

### 3b. Or run on your laptop

```sh
python3 bot.py
```

The bot polls Telegram and keeps its state in local files. Messages only get through while it's running and the laptop is awake. That's fine for trying it out, but it's the reason the cloud path exists.

Polling and webhooks don't mix. If you've set a webhook before, clear it first with `curl "https://api.telegram.org/bot<TOKEN>/deleteWebhook"`. To move to the cloud later, stop `bot.py` and follow step 3a. It copies your local `family.json` and `.tokens.json` into the bucket.

### 4. First message and linking the card

1. In your bot's chat, send `/add Mum` (or any name), then tap the invite link it gives you. You're now linked to that chapter.
2. Send a voice note. The bot creates the playlist in your Yoto library, named after `card_title`.
3. In the Yoto app, find the playlist and link it to your blank Make Your Own card.
4. `/add` the rest of the family and forward each person their invite.

**Optional:** to show the commands as a menu in your chat only:

```sh
curl -s "https://api.telegram.org/bot<TOKEN>/setMyCommands" \
  --data-urlencode 'commands=[{"command":"add","description":"Add a person or make a new invite"},{"command":"list","description":"Who is on the card"},{"command":"remove","description":"Unlink a person"},{"command":"icon","description":"Make a chapter icon"}]' \
  --data-urlencode 'scope={"type":"chat","chat_id":<YOUR_TELEGRAM_ID>}'
```

## Things to know

- **Re-insert the card to hear new messages.** The player keeps a copy of the card and picks up changes when the card goes back in, not when it's tapped while still in the slot. The Yoto app needs a refresh of the playlist to show changes.
- **In the Yoto app, edit only the cover art.** Saving the playlist in the app writes back the app's copy of the chapters, which can wipe messages that arrived since it last refreshed. The bot keeps your cover each time it updates the card. If an app save does overwrite chapters, re-send the card from the bot's copy:
  ```sh
  python3 create_playlist.py   # laptop
  ```
  On Cloud Run, the bot re-sends the whole card with the next voice note anyway.
- **Yoto refresh tokens are single-use.** Once the bot is in the cloud, don't keep or use a local `.tokens.json`. If a local tool refreshes with it, the cloud bot is left holding a used token and loses its Yoto sign-in. Run local tools against the bucket instead: `pip install google-cloud-storage`, `gcloud auth application-default login`, then prefix commands with `STATE_BUCKET=<bucket>`.
- **Editing the cloud `family.json` by hand:** download it with `gcloud storage cp`, edit it, and upload it with `--if-generation-match` so you don't overwrite a change the bot made in between.
- **"Read timeout" in the logs is normal.** After an idle spell, the first message has to wait for the service to start, and Telegram may give up and re-send it. The bot recognises the repeat and skips it.
- **Volume levelling happens in the bot.** In testing, Yoto's own `loudnorm` option made no audible difference, so the bot runs ffmpeg `loudnorm` itself.
- **`/remove` doesn't delete a chapter.** It unlinks the people, and their last message stays on the card. There's no delete command yet.
- **Not yet tested:** a message arriving while the player is offline or asleep.

## Privacy

- The bot stores each linked person's Telegram user ID and first name, plus the latest voice note per person. Nothing else.
- Audio is uploaded to *your* Yoto account. With Cloud Run, state lives in *your* private bucket. Apart from Telegram and Yoto themselves, no other service is involved.
- Only people holding an invite can send messages, and the admin is told whenever an invite is used. If a link reaches the wrong person, `/remove Name` cuts them off.
- Never commit `.env`, `family.json` or `.tokens.json`. The included `.gitignore` keeps them out.

## Files

| File | Role |
|---|---|
| `bot.py` | Telegram logic: invites, admin commands, voice notes, `/icon` buttons. Run it directly to poll (laptop path). |
| `webhook.py` | Cloud Run entry point: checks the secret header, skips repeated updates, hands each update to `bot.py`. |
| `create_playlist.py` | Builds the card from `family.json` and posts it to Yoto, keeping the cover art. Run it directly to re-send the card. |
| `yoto_upload.py` | Uploads audio and icons to Yoto and waits for transcoding. |
| `yoto_auth.py` | Yoto sign-in (OAuth with PKCE, loopback redirect) and token refresh. |
| `avatar.py` | Draws the 16x16 pixel-art icons. |
| `storage.py` | Reads and writes state as local files, or in Cloud Storage when `STATE_BUCKET` is set. |

## License

MIT. See [LICENSE](LICENSE).
