"""Build the Yoto card from family.json: one chapter per family member who has sent a message.

The bot calls post_card() after every voice note. You can also run it by hand to re-send the card,
for example if a save in the Yoto app has overwritten the chapters:

    python3 create_playlist.py          (add STATE_BUCKET=<bucket> in front if the bot runs on Cloud Run)

The first post creates the playlist in your Yoto library and saves its id as family.json "card_id";
after that, every post updates the same playlist in place.
Body shape per https://yoto.dev/myo/uploading-to-cards
"""
import json
import urllib.error
import urllib.request

from storage import load_json, save_json
from yoto_auth import get_access_token

# Built-in icon from Yoto's streaming example, for chapters without their own (slot "icon").
ICON = "yoto:#ZuVmuvnoFiI4el6pBPvq0ofcgQ18HjrCmdPEE7GCnP8"


def save_family(family):
    save_json("family.json", family)


def make_track(slot):
    t = slot["uploaded"]["track"]
    return {"key": "01", "title": f"Message from {slot['name']}", "display": {"icon16x16": slot.get("icon", ICON)},
            "type": "audio", "trackUrl": f"yoto:#{t['sha']}", "format": t["format"],
            "duration": t["duration"], "fileSize": t["fileSize"], "channels": t["channels"]}


def card_slots(family):
    """The chapters on the card, in order. The bot adds someone to "card_order" with their first message,
    so nobody appears before they've recorded anything."""
    by_chapter = {s["chapter"]: s for s in family["slots"]}
    return [by_chapter[c] for c in family.get("card_order", []) if c in by_chapter]


def build_body(family):
    chapters = []
    # Numbered by place on the card, which can differ from a slot's own "chapter" id.
    for place, slot in enumerate(card_slots(family), 1):
        chapters.append({
            "key": f"{place:02d}",
            "title": slot["name"],
            "overlayLabel": str(place),
            "display": {"icon16x16": slot.get("icon", ICON)},
            "tracks": [make_track(slot)],
        })
    tracks = [s["uploaded"]["track"] for s in card_slots(family)]
    size = sum(t["fileSize"] or 0 for t in tracks)
    body = {
        "title": family["card_title"],
        "metadata": {
            "description": "Voice messages from family, one chapter per person",
            "media": {"duration": sum(t["duration"] or 0 for t in tracks), "fileSize": size,
                      "readableFileSize": round(size / 1024 / 1024, 1)},
        },
        "content": {"chapters": chapters},
    }
    if family.get("card_id"):
        body["cardId"] = family["card_id"]
    return body


def current_cover(family):
    """The cover art set in the Yoto app. Posting the card replaces everything, so it has to be carried over."""
    req = urllib.request.Request("https://api.yotoplay.com/content/mine", headers={
        "Authorization": f"Bearer {get_access_token()}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            cards = json.load(resp)["cards"]
    except urllib.error.HTTPError as e:
        # Fail rather than post without it: a missing cover is worse than a retried voice note.
        raise RuntimeError(f"Couldn't read the card's cover from Yoto: {e.code}")
    card = next((c for c in cards if c.get("cardId") == family["card_id"]), {})
    return card.get("metadata", {}).get("cover")


def post_card(family):
    body = build_body(family)
    if family.get("card_id"):
        cover = current_cover(family)
        if cover:
            body["metadata"]["cover"] = cover
    req = urllib.request.Request(
        "https://api.yotoplay.com/content",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {get_access_token()}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            card = json.load(resp)["card"]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Yoto API error {e.code}: {e.read().decode()}")
    if not family.get("card_id"):
        # First post: Yoto just created the playlist. Remember it so later posts update it instead.
        family["card_id"] = card["cardId"]
        save_family(family)
    return card


if __name__ == "__main__":
    family = load_json("family.json")
    if not card_slots(family):
        raise SystemExit("Nobody has sent a message yet, so there's nothing to put on the card.")
    try:
        card = post_card(family)
    except RuntimeError as e:
        raise SystemExit(str(e))
    print("Card synced:", card["title"], "| cardId:", card["cardId"], "|", len(card_slots(family)), "chapters")
