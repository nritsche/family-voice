"""Telegram bot: trusted family members send a voice note, it becomes their chapter on the card.

Usage: python3 bot.py   (reads TELEGRAM_BOT_TOKEN from .env next to this file, settings from family.json)
Polls Telegram (no server needed), converts each voice note to a loudness-evened MP3,
uploads it to Yoto and updates the card. On Cloud Run, webhook.py calls into this file instead of polling.
The admin (family.json "admin_telegram_id") can /add, /list and /remove family members from Telegram;
/add replies with a one-time invite link, so new members never need to share their Telegram number.
/icon Name builds that chapter's icon from a few button taps (see avatar.py) and puts it on the card.
"""
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

import avatar
from create_playlist import card_slots, post_card, save_family
from storage import load_json
from yoto_upload import sync_slot, upload_icon

HERE = os.path.dirname(os.path.abspath(__file__))
AUDIO_DIR = os.path.join(HERE, "audio")
ENV_FILE = os.path.join(HERE, ".env")
FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
INVITE_DAYS = 7
MAX_NAME = 30
MIN_SECONDS = 2


def load_token():
    # On Cloud Run the token comes from the service's environment; locally from .env.
    if os.environ.get("TELEGRAM_BOT_TOKEN"):
        return os.environ["TELEGRAM_BOT_TOKEN"]
    with open(ENV_FILE) as f:
        m = re.search(r"TELEGRAM_BOT_TOKEN=(\S+)", f.read())
    if not m:
        raise SystemExit(f"No TELEGRAM_BOT_TOKEN in {ENV_FILE}")
    return m.group(1).strip("\"'")


TOKEN = load_token()
API = f"https://api.telegram.org/bot{TOKEN}"


def log(msg):
    print(datetime.now().strftime("%H:%M:%S"), msg, flush=True)


def call(method, **params):
    data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(f"{API}/{method}", data=data, timeout=60) as resp:
        return json.load(resp)["result"]


def reply(chat_id, text):
    call("sendMessage", chat_id=chat_id, text=text)


def call_with_file(method, field, png, **params):
    # Photos have to go up as multipart form data; everything else here is a plain form post.
    boundary = secrets.token_hex(16)
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in params.items()]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="icon.png"\r\n'
                 f'Content-Type: image/png\r\n\r\n'.encode() + png + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(f"{API}/{method}", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)["result"]


def load_family():
    # Re-read on every message so edits to family.json take effect without a restart.
    return load_json("family.json")


def find_slot(family, user_id):
    for slot in family["slots"]:
        if user_id in slot["telegram_ids"]:
            return slot
    return None


def find_named(family, name):
    for slot in family["slots"]:
        if slot["name"].lower() == name.lower():
            return slot
    return None


def new_invite(family, slot):
    code = secrets.token_urlsafe(9)  # Telegram allows up to 64 of A-Z a-z 0-9 _ -
    family.setdefault("invites", {})[code] = {"chapter": slot["chapter"],
                                              "expires": time.time() + INVITE_DAYS * 86400}
    return f"https://t.me/{call('getMe')['username']}?start={code}"


def on_card(family, slot):
    return slot in card_slots(family)


def add_chapter(family, name):
    # Nothing goes on the card yet: the chapter appears with the person's first message (see publish).
    slot = {"chapter": max((s["chapter"] for s in family["slots"]), default=0) + 1, "name": name, "telegram_ids": [],
            "file": secrets.token_urlsafe(12) + ".mp3", "uploaded": {}}
    family["slots"].append(slot)
    return slot


def icon_png(choices, scale=20):
    img = avatar.from_choices(choices)
    buf = io.BytesIO()
    (avatar.enlarge(img, scale) if scale > 1 else img).save(buf, "PNG")
    return buf.getvalue()


def icon_screen(slot, choices):
    """Caption and buttons for the next icon question, or for the final "Use it"."""
    steps = avatar.steps(choices)
    data = lambda c: f"i|{slot['chapter']}|{c}"
    if len(choices) == len(steps):
        caption = f"Here's {slot['name']}'s icon. Use it?"
        rows = [[{"text": "Use it", "callback_data": f"iu|{slot['chapter']}|{choices}"}]]
    else:
        key, question, options = steps[len(choices)]
        if choices[:1] == "2" and key in avatar.STEP_KEYS:
            question = f"Person on the {'left' if len(choices) <= 5 else 'right'}: {question}"
        caption = f"Icon for {slot['name']}. {question}"
        buttons = [{"text": label, "callback_data": data(choices + code)} for code, label, _ in options]
        rows = [buttons[i:i + 3] for i in range(0, len(buttons), 3)]
    nav = [{"text": "Back", "callback_data": data(choices[:-1])}] if choices else []
    if len(choices) > 1:
        nav.append({"text": "Start over", "callback_data": data("")})
    if nav:
        rows.append(nav)
    return caption, json.dumps({"inline_keyboard": rows})


def handle_callback(query):
    """A tap on one of the /icon buttons. The button data carries every answer so far, so nothing is stored."""
    family = load_family()
    done = lambda text="": call("answerCallbackQuery", callback_query_id=query["id"], text=text)
    if query["from"]["id"] != family.get("admin_telegram_id") or "message" not in query:
        done()
        return
    kind, chapter, choices = (query.get("data", "").split("|") + ["", ""])[:3]
    slot = next((s for s in family["slots"] if str(s["chapter"]) == chapter), None)
    if (kind not in ("i", "iu") or not slot or not avatar.valid(choices)
            or (kind == "iu" and len(choices) != len(avatar.steps(choices)))):
        done("These buttons are out of date. Send /icon again.")
        return
    done()
    target = {"chat_id": query["message"]["chat"]["id"], "message_id": query["message"]["message_id"]}
    caption, markup = icon_screen(slot, choices)
    if kind == "i":
        media = json.dumps({"type": "photo", "media": "attach://p", "caption": caption})
        call_with_file("editMessageMedia", "p", icon_png(choices), media=media, reply_markup=markup, **target)
        return
    try:
        slot["icon"] = upload_icon(icon_png(choices, scale=1), name=f"chapter{slot['chapter']}")
        if on_card(family, slot):
            post_card(family)
    except (urllib.error.URLError, OSError, KeyError, RuntimeError, SystemExit) as e:
        log(f"icon for {slot['name']} failed: {e!r}")
        call("editMessageCaption", caption=f"Couldn't put {slot['name']}'s icon on the card, so nothing changed. "
                                           f"Tap Use it to try again. ({e!r})", reply_markup=markup, **target)
        return
    save_family(family)
    log(f"new icon for chapter {slot['chapter']} ({slot['name']})")
    if on_card(family, slot):
        done_text = (f"{slot['name']}'s icon is on the card. Refresh the playlist in the Yoto app; "
                     "the player shows it next time the card goes in.")
    else:
        done_text = f"{slot['name']}'s icon is saved. It goes on the card with their first message."
    call("editMessageCaption", caption=done_text, **target)


def handle_admin(chat_id, family, text):
    """Run an admin command. Returns False if the text isn't one, so it's handled as a normal message."""
    cmd, _, name = text.partition(" ")
    name = " ".join(name.split())
    if cmd == "/list":
        def line(s):
            return (s["name"] + ": "
                    + (", ".join(s.get("joined", {}).get(str(i), str(i)) for i in s["telegram_ids"]) or "nobody linked")
                    + ("" if s.get("icon") else " (no icon yet)"))
        shown = card_slots(family)
        lines = ["On the card:"] + [f"{place}. {line(s)}" for place, s in enumerate(shown, 1)]
        waiting = [s for s in family["slots"] if s not in shown]
        if waiting:
            lines += ["", "Waiting for a first message:"] + [f"- {line(s)}" for s in waiting]
        reply(chat_id, "\n".join(lines))
        return True
    if cmd not in ("/add", "/remove", "/icon"):
        if cmd.startswith("/") and cmd != "/start":
            reply(chat_id, "Commands:\n/add Name - add a chapter (or a new invite for an existing one)\n"
                           "/list - show chapters and who's linked\n/remove Name - unlink people from a chapter\n"
                           "/icon Name - make that chapter's icon")
            return True
        return False
    if not name or len(name) > MAX_NAME:
        reply(chat_id, f"Use it like this: {cmd} Grandma  (a name up to {MAX_NAME} characters)")
        return True

    slot = find_named(family, name)
    if cmd in ("/remove", "/icon") and not slot:
        reply(chat_id, f"There's no chapter called {name}. Send /list to see them.")
        return True
    if cmd == "/icon":
        caption, markup = icon_screen(slot, "")
        call_with_file("sendPhoto", "photo", icon_png(""), chat_id=chat_id, caption=caption, reply_markup=markup)
        return True
    if cmd == "/remove":
        slot["telegram_ids"] = []
        save_family(family)
        kept = " Their last message stays on the card." if on_card(family, slot) else ""
        reply(chat_id, f"Unlinked everyone from {slot['name']}.{kept} Send /add {slot['name']} for a new invite.")
        return True

    added = slot is None
    if added:
        slot = add_chapter(family, name)
    link = new_invite(family, slot)
    save_family(family)
    log(f"invite created for chapter {slot['chapter']} ({slot['name']}){' (new chapter)' if added else ''}")
    if added:
        reply(chat_id, f"Added {name}. Their chapter goes on the card when they send their first message.")
    reply(chat_id, f"Forward the next message to {slot['name']}. The link works once, for {INVITE_DAYS} days.")
    reply(chat_id, f"Hi {slot['name']}! Tap this link to send voice messages to {family['card_title']}:\n{link}\n\n"
                   f"It opens Telegram. Tap Start, then hold the mic button to record a message for "
                   f"{family['child_name']}.")
    return True


def handle_join(chat_id, user, family, code):
    who = f"{user.get('first_name', '?')} ({user['id']})"
    admin = family.get("admin_telegram_id")
    linked = find_slot(family, user["id"])
    if linked:
        # Don't use up the invite: it may have been meant for someone else.
        reply(chat_id, f"You're already linked as {linked['name']}, so I've left that as it is.")
        return
    invite = family.get("invites", {}).pop(code, None)
    slot = next((s for s in family["slots"] if invite and s["chapter"] == invite["chapter"]), None)
    if not slot or invite["expires"] < time.time():
        if invite:
            save_family(family)  # drop the expired code
        log(f"bad invite from {who}")
        reply(chat_id, "This invite link has expired or was already used. "
                       "Ask the person who sent it for a new one.")
        if admin:
            reply(admin, f"{who} tried an invite link that had expired or was already used.")
        return
    slot["telegram_ids"].append(user["id"])
    slot.setdefault("joined", {})[str(user["id"])] = user.get("first_name", "?")
    save_family(family)
    log(f"{who} joined as chapter {slot['chapter']} ({slot['name']})")
    reply(chat_id, f"Hi {slot['name']}! You're all set: your messages go on "
                   f"{family['card_title']}.\n\nTo send one, hold the mic button, talk, and let go. "
                   f"{family['child_name']} will hear it next time the card goes in.")
    if admin:
        reply(admin, f"{slot['name']}'s invite was used by Telegram user \"{user.get('first_name', '?')}\". "
                     f"If that's not them, send /remove {slot['name']}.")


def save_voice(file_id, slot):
    file_path = call("getFile", file_id=file_id)["file_path"]
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in")
        urllib.request.urlretrieve(f"https://api.telegram.org/file/bot{TOKEN}/{file_path}", src)
        # Write next to the target, then rename: the swap is atomic on the same disk.
        out = os.path.join(AUDIO_DIR, slot["file"] + ".tmp.mp3")
        subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-i", src,
                        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                        "-ac", "1", "-ar", "44100", "-codec:a", "libmp3lame", "-b:a", "128k", out],
                       check=True)
        os.replace(out, os.path.join(AUDIO_DIR, slot["file"]))


def publish(family, slot):
    # The card only changes once Yoto has the new audio, so a failure leaves the old message playing.
    sync_slot(slot)
    order = family.setdefault("card_order", [])
    if slot["chapter"] not in order:
        order.append(slot["chapter"])  # first message: join the end, so nobody else moves
    save_family(family)
    post_card(family)


def handle(message):
    chat_id = message["chat"]["id"]
    if message["chat"].get("type") != "private":
        return
    user = message["from"]
    family = load_family()
    text = (message.get("text") or "").strip()
    if text.startswith("/start "):
        handle_join(chat_id, user, family, text.split(" ", 1)[1].strip())
        return
    if user["id"] == family.get("admin_telegram_id") and text.startswith("/") and handle_admin(chat_id, family, text):
        return
    slot = find_slot(family, user["id"])
    who = f"{user.get('first_name', '?')} ({user['id']})"

    if not slot:
        log(f"refused {who}")
        reply(chat_id, "Hi! This is a private family bot, so I can't take messages from you yet.\n"
                       "If you're family, ask whoever set it up to send you an invite link.")
        return

    audio = message.get("voice") or message.get("audio")
    if not audio:
        reply(chat_id, f"Hi {slot['name']}! Send me a voice note (hold the mic button) and it'll go on "
                       f"{family['card_title']}.")
        return

    kept = " Your previous message is still on the card." if on_card(family, slot) else ""
    limit = family["max_seconds"]
    if audio.get("duration", 0) > limit:
        reply(chat_id, f"That one's a bit long. Please keep it under {limit // 60} minutes.{kept}")
        return
    if audio.get("duration") is not None and audio["duration"] < MIN_SECONDS:
        # A quick tap on the mic sends a near-silent note that would replace a real message.
        reply(chat_id, f"That one was too short, so I didn't use it.{kept}\n"
                       "To record, hold the mic button while you talk, then let go.")
        return

    try:
        save_voice(audio["file_id"], slot)
        publish(family, slot)
    except (subprocess.CalledProcessError, urllib.error.URLError, OSError, KeyError, RuntimeError, SystemExit) as e:
        log(f"failed for {who}: {e!r}")
        reply(chat_id, f"Sorry, something went wrong saving that. Could you try sending it again?{kept}")
        if family.get("admin_telegram_id"):
            # So the admin hears about it (e.g. an expired Yoto sign-in) before the child notices silence.
            reply(family["admin_telegram_id"], f"Heads up: {slot['name']}'s voice note failed: {e!r}")
        return
    log(f"saved {audio.get('duration', '?')}s from {who} -> chapter {slot['chapter']} ({slot['name']})")
    # The player only picks up card changes when the card is put back in.
    reply(chat_id, f"Got it! {family['child_name']} will hear it next time the card goes in.")


def main():
    os.makedirs(AUDIO_DIR, exist_ok=True)
    log("Bot running. Ctrl+C to stop.")
    offset = None
    while True:
        try:
            params = {"timeout": 50, "allowed_updates": json.dumps(["message", "callback_query"])}
            if offset is not None:
                params["offset"] = offset
            for update in call("getUpdates", **params):
                offset = update["update_id"] + 1
                try:
                    if "message" in update:
                        handle(update["message"])
                    elif "callback_query" in update:
                        handle_callback(update["callback_query"])
                except Exception as e:  # one bad message shouldn't stop the bot
                    log(f"error handling update {update['update_id']}: {e!r}")
        except OSError as e:  # covers URLError, ConnectionError and socket.timeout on Python 3.9
            log(f"network hiccup, retrying: {e!r}")
            time.sleep(5)


if __name__ == "__main__":
    main()
