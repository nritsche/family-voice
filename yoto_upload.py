"""Upload a family member's MP3 (and chapter icons) to Yoto, so the card plays Yoto's own copy.

Flow per https://yoto.dev/myo/uploading-to-cards: get an upload URL, PUT the file, poll until transcoded.
Each slot remembers the hash of the file it last uploaded, so unchanged files aren't sent again.
"""
import hashlib
import json
import os
import time
import urllib.request

from yoto_auth import get_access_token

HERE = os.path.dirname(os.path.abspath(__file__))
AUDIO_DIR = os.path.join(HERE, "audio")
API = "https://api.yotoplay.com"
# The doc's sample gives up after ~15s; a 3-minute voice note may take longer, so allow 2 minutes.
TRANSCODE_WAIT_SECONDS = 120


def _get(path):
    req = urllib.request.Request(API + path, headers={
        "Authorization": f"Bearer {get_access_token()}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def upload_file(path, content_type="audio/mpeg", loudnorm=False):
    """Upload one MP3 and return what a card track needs: sha, duration, fileSize, channels, format."""
    upload = _get("/media/transcode/audio/uploadUrl")["upload"]
    if not upload.get("uploadUrl"):
        raise RuntimeError(f"Yoto didn't return an upload URL: {upload}")
    with open(path, "rb") as f:
        req = urllib.request.Request(upload["uploadUrl"], data=f.read(), method="PUT",
                                     headers={"Content-Type": content_type})
    urllib.request.urlopen(req, timeout=60).close()

    # Default loudnorm=false: the bot already evens out the volume.
    deadline = time.time() + TRANSCODE_WAIT_SECONDS
    while time.time() < deadline:
        transcode = _get(f"/media/upload/{upload['uploadId']}/transcoded?loudnorm={str(loudnorm).lower()}").get("transcode", {})
        if transcode.get("transcodedSha256"):
            info = transcode.get("transcodedInfo", {})
            return {
                "sha": transcode["transcodedSha256"],
                "duration": info.get("duration"),
                "fileSize": info.get("fileSize"),
                "channels": info.get("channels"),
                "format": info.get("format"),
            }
        time.sleep(2)
    raise RuntimeError(f"Yoto didn't finish transcoding within {TRANSCODE_WAIT_SECONDS}s")


def sync_slot(slot):
    """Upload the slot's file if it changed since the last upload. Returns True if it uploaded."""
    with open(os.path.join(AUDIO_DIR, slot["file"]), "rb") as f:
        source_sha = hashlib.sha256(f.read()).hexdigest()
    if slot.get("uploaded", {}).get("source_sha256") == source_sha:
        return False
    slot["uploaded"] = {"source_sha256": source_sha, "track": upload_file(os.path.join(AUDIO_DIR, slot["file"]))}
    return True


def upload_icon(png, name="icon"):
    """Upload a 16x16 RGBA PNG as a custom icon and return the reference a card uses."""
    # autoConvert=false: the icon is already drawn at 16x16; Yoto rejects PNGs without an alpha channel.
    req = urllib.request.Request(f"{API}/media/displayIcons/user/me/upload?autoConvert=false&filename={name}",
                                 data=png, method="POST",
                                 headers={"Authorization": f"Bearer {get_access_token()}", "Content-Type": "image/png"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return "yoto:#" + json.load(resp)["displayIcon"]["mediaId"]
