"""Read and write the bot's state (family.json, Yoto tokens, last Telegram update) locally or in Cloud Storage.

Set STATE_BUCKET to use the cloud bucket; otherwise files live next to this script.
Local tools must use the bucket once the cloud bot is live: Yoto refresh tokens are single-use,
so a stale local copy stops working after the cloud bot refreshes.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
BUCKET = os.environ.get("STATE_BUCKET")


def _blob(name):
    from google.cloud import storage  # only needed in cloud mode
    return storage.Client().bucket(BUCKET).blob(name)


def load_json(name, default=None):
    if BUCKET:
        blob = _blob(name)
        return json.loads(blob.download_as_text()) if blob.exists() else default
    path = os.path.join(HERE, name)
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return json.load(f)


def save_json(name, data):
    if BUCKET:
        _blob(name).upload_from_string(json.dumps(data, indent=2), content_type="application/json")
        return
    # Write then rename, so a reader never sees a half-written file.
    path = os.path.join(HERE, name)
    with open(path + ".tmp", "w") as f:
        json.dump(data, f, indent=2)
    if name.startswith("."):
        os.chmod(path + ".tmp", 0o600)
    os.replace(path + ".tmp", path)
