"""Public client PKCE and MYO, adapted from vidhimehta/family-voice-card."""

import base64
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path
from urllib import error, parse, request

from audio_check import silent
from avatar import icon
from core import MIME, audio, copy_digest, get, ordered, progress, put

API = "https://api.yotoplay.com"
LOGIN = "https://login.yotoplay.com"
CALLBACK = "http://127.0.0.1:8787/callback"


class Stop(Exception):
    pass


class TranscodeError(Stop):
    """The service explicitly reported an error. Retain the checkpoint."""


class Pending(Stop):
    """Yoto has not supplied playable media yet."""


def save(path: Path, data):
    temp = path.with_suffix(".tmp")
    with temp.open("w") as f:
        os.chmod(temp, 0o600)
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    temp.replace(path)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def send(url, method="GET", data=None, headers=None):
    if not url.startswith("https://"):
        raise Stop("Invalid endpoint")
    for attempt in range(3):
        try:
            if hasattr(data, "seek"):
                data.seek(0)
            req = request.Request(url, data, headers or {}, method=method)
            with request.build_opener(NoRedirect).open(req, timeout=45) as response:
                if method == "PUT":
                    return {}
                return json.loads(response.read(8000000) or b"{}")
        except error.HTTPError as e:
            if (
                method == "POST"
                or e.code not in (429, 500, 502, 503, 504)
                or attempt == 2
            ):
                raise
            delay = e.headers.get("Retry-After", "")
            if delay:
                if not delay.isdigit() or int(delay) > 30:
                    raise
                time.sleep(int(delay))
                continue
        except OSError:
            if method == "POST" or attempt == 2:
                raise
        time.sleep(2**attempt)
    raise Stop("Network unavailable")


# Expose only diagnostic vocabulary and bounded measurements. Never echo a
# response, signed URL, file path, token, or arbitrary server-provided value.
_TERMS = frozenset(
    """
audio stream file duration length too short long shorter longer than at least
minimum maximum min max required must be less greater more exceed exceeds
below above allowed limit input output has is was of or and not valid invalid
could cannot unable determine detect read find calculate parse get failed
missing unknown undefined null zero negative empty no data error unsupported
format codec mp3 opus ogg wav sample rate channels bitrate mono stereo
timeout timed out after within waiting retry try again later processing
queued pending progress in ready expired denied unauthorized forbidden
download upload uploaded object found access request signed signature
decode decoding encode encoding conversion convert transcode transcoding
ffprobe ffmpeg loudness loudnorm normalization silence silent size small large
seconds second secs sec s ms milliseconds minutes mins bytes kb mb hz expected actual
received got detected media corrupt truncated end exit status code server
service internal unavailable exception failure bad metadata probe range
between equal to a an for the this by on with from start time elapsed
non exit filter filters initializing option options parameter value setting
measured threshold offset inf nan infinity out of range argument conversion
""".split()
)


def error_evidence(detail: str) -> str:
    """A filtered excerpt, not a quotation or an inferred minimum."""
    text = re.sub(
        r"\S*(?:/|@|[?&=])\S*",
        " … ",
        detail[:4096] + " … " + detail[-4096:] if len(detail) > 8192 else detail,
    )
    text = re.sub(r"\b(?:bearer|token|secret|password)\b[\s:]+\S+", " … ", text)
    text = re.sub(r"(?<=\d)(?=(?:ms|s|sec|secs|seconds|kb|mb|hz)\b)", " ", text)
    words = []
    for token in re.finditer(r"[a-z0-9]+(?:\.[0-9]+)?|[<>]=?|…", text):
        word = token.group()
        if word in _TERMS or word in {"<", ">", "<=", ">="}:
            words.append(word)
        elif re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,3})?", word) and re.match(
            r"\s*(?:milliseconds?|ms|seconds?|secs?|s|minutes?|mins?|bytes?|kb|mb|hz)\b",
            text[token.end() :],
        ):
            words.append(word)
        elif words and words[-1] != "…":
            words.append("…")
    if len(words) > 60:
        words = words[:24] + ["…"] + words[-35:]
    return " ".join(words).rstrip(" …")


def transcode_error(reply, transcode):
    """Map known service signals to fixed labels. Never echo remote text."""
    if transcode.get("transcodedSha256"):
        return None
    for source in (transcode, reply):
        status = str(source.get("status") or source.get("state") or "").lower()
        problem = source.get("error") or source.get("errors")
        if not problem and status not in {
            "failed",
            "error",
            "rejected",
            "invalid",
            "cancelled",
            "canceled",
        }:
            continue
        detail = " ".join(
            str(v)
            for v in (
                problem,
                source.get("code"),
                source.get("message"),
                source.get("errorCode"),
                source.get("errorMessage"),
            )
            if v is not None
        ).lower()
        detail = detail.replace("_", " ").replace("-", " ")
        category = "unclassified"
        for label, terms in (
            (
                "loudnorm filter error",
                (
                    "error initializing filter loudnorm",
                    "error initializing filter 'loudnorm'",
                    "error applying option",
                    "error setting option measured",
                ),
            )
            if "loudnorm" in detail
            else ("filter error", ("error initializing filter",)),
            (
                "FFmpeg failure",
                (
                    "non zero exit code from ffmpeg",
                    "nonzero exit code from ffmpeg",
                    "ffmpeg exited with code",
                ),
            ),
            ("timeout", ("timeout", "timed out", "time out")),
            (
                "duration unreadable",
                (
                    "determine duration",
                    "read duration",
                    "detect duration",
                    "get duration",
                    "duration unknown",
                    "duration unavailable",
                ),
            ),
            (
                "duration",
                (
                    "too short",
                    "too long",
                    "minimum length",
                    "minlength",
                    "minimum duration",
                    "maximum duration",
                ),
            ),
            (
                "file size",
                (
                    "too small",
                    "too large",
                    "file size",
                    "filesize",
                    "bytes",
                    "empty file",
                ),
            ),
            (
                "missing or expired",
                ("expired", "not found", "notfound", "nosuchkey", "does not exist"),
            ),
            (
                "permission",
                ("forbidden", "denied", "unauthoriz", "unauthoris", "permission"),
            ),
            ("rate limit", ("throttl", "rate limit", "too many requests")),
            (
                "audio format",
                (
                    "unsupported",
                    "unknown codec",
                    "invalid data",
                    "invalid format",
                    "decode",
                    "no audio stream",
                    "mime",
                ),
            ),
            ("normalization", ("loudnorm", "loudness", "normaliz")),
            ("media processor", ("ffmpeg", "ffprobe", "mediaconvert")),
            ("duration mentioned", ("duration",)),
            (
                "still processing",
                ("in progress", "not ready", "pending", "processing", "queued"),
            ),
        ):
            if any(term in detail for term in terms):
                category = label
                break
        fields = problem if isinstance(problem, dict) else {}
        code = (
            fields.get("statusCode")
            or fields.get("code")
            or source.get("statusCode")
            or source.get("code")
        )
        suffix = (
            f" · code {code}"
            if str(code)
            in {
                "400",
                "401",
                "403",
                "404",
                "408",
                "409",
                "413",
                "415",
                "422",
                "429",
                "500",
                "502",
                "503",
                "504",
            }
            else ""
        )
        summary = f"service error · {category}{suffix}"
        evidence = error_evidence(detail)
        return summary + (f" · filtered terms: {evidence}" if evidence else "")
    return None


def transcode_summary(reply, transcode):
    """Report only known states. Arbitrary service messages may contain private URLs."""
    if transcode.get("transcodedSha256"):
        return "audio hash received"
    for source in (transcode, reply):
        status = str(source.get("status") or source.get("state") or "").lower()
        if status in {
            "failed",
            "error",
            "rejected",
            "invalid",
            "cancelled",
            "processing",
            "pending",
            "queued",
            "running",
            "completed",
            "complete",
            "success",
            "transcoding",
            "in_progress",
        }:
            return f"status {status} · no audio hash"
        if source.get("error") or source.get("errors"):
            return "service reported an error"
    return "no audio hash" if transcode else "no transcode data"


class Client:
    def __init__(self, private: Path, client: str):
        self.client = client
        self.pending = private / "pending"
        self.tokens = private / "tokens"

    def begin(self, monitor=False):
        verifier = secrets.token_urlsafe(48)
        state = secrets.token_urlsafe(32)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        save(self.pending, dict(state=state, verifier=verifier, time=time.time()))
        return (
            LOGIN
            + "/authorize?"
            + parse.urlencode(
                dict(
                    client_id=self.client,
                    redirect_uri=CALLBACK,
                    response_type="code",
                    audience=API,
                    scope="user:content:manage offline_access"
                    + (" family:devices:control" if monitor else ""),
                    state=state,
                    code_challenge=challenge,
                    code_challenge_method="S256",
                )
            )
        )

    def finish(self, url):
        pending = json.loads(self.pending.read_text())
        query = parse.parse_qs(parse.urlsplit(url).query)
        if (
            url.split("?")[0] != CALLBACK
            or time.time() - pending["time"] > 900
            or query.get("state") != [pending["state"]]
            or len(query.get("code", [])) != 1
        ):
            raise Stop("Invalid or expired callback")
        self.exchange(
            grant_type="authorization_code",
            code=query["code"][0],
            code_verifier=pending["verifier"],
            redirect_uri=CALLBACK,
        )
        self.pending.unlink()

    def exchange(self, **fields):
        data = parse.urlencode(dict(client_id=self.client, **fields)).encode()
        result = send(
            LOGIN + "/oauth/token",
            "POST",
            data,
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        token = result["access_token"]
        save(
            self.tokens,
            dict(
                access=token,
                refresh=result.get("refresh_token") or fields.get("refresh_token"),
                expires=time.time() + int(result.get("expires_in", 3600)),
            ),
        )
        return token

    def token(self, force=False):
        if not self.tokens.exists():
            raise Stop("Run auth first")
        saved = json.loads(self.tokens.read_text())
        if not force and saved["expires"] > time.time() + 60:
            return saved["access"]
        if not saved.get("refresh"):
            raise Stop("Run auth again")
        return self.exchange(grant_type="refresh_token", refresh_token=saved["refresh"])

    def call(self, path, body=None):
        png = isinstance(body, bytes)
        data = None if body is None else body if png else json.dumps(body).encode()
        for retry in (False, True):
            token = self.token(retry)
            try:
                return send(
                    API + path,
                    "POST" if data is not None else "GET",
                    data,
                    {
                        "Authorization": "Bearer " + token,
                        "Content-Type": "image/png" if png else "application/json",
                    },
                )
            except error.HTTPError as e:
                if retry or e.code != 401:
                    raise

    def upload(self, db, row, path, normalize):
        upload = row["upload"]
        mode_key = f"normalize:{row['id']}"
        if upload:
            normalize = get(db, mode_key, normalize)
        if not upload:
            progress("Requesting upload link…")
            info = self.call("/media/transcode/audio/uploadUrl")["upload"]
            progress(f"Uploading {path.stat().st_size:,} bytes…")
            with path.open("rb") as f:
                send(
                    info["uploadUrl"],
                    "PUT",
                    f,
                    {
                        "Content-Type": MIME[path.suffix[1:]],
                        "Content-Length": str(path.stat().st_size),
                    },
                )
            upload = info["uploadId"]
            # Atomically pair the upload ID and its first-request option across restarts.
            db.execute("savepoint upload_mode")
            try:
                db.execute(
                    "update notes set upload=?,stage='transcoding' where id=?",
                    (upload, row["id"]),
                )
                put(db, mode_key, normalize)
            except Exception:
                db.execute("rollback to upload_mode")
                raise
            finally:
                db.execute("release upload_mode")
        progress("Server normalization " + ("on" if normalize else "off"))
        attempts = 1 if row["upload"] else 30
        # After the normal polling window, check the documented non-normalized
        # variant once using the same upload. Never PUT again on resume.
        endpoint = (
            "/media/upload/" + parse.quote(upload, safe="") + "/transcoded?loudnorm="
        )
        failures = []
        for poll in range(attempts + int(bool(normalize))):
            fallback = poll == attempts
            if fallback:
                progress("Checking existing upload without loudness normalization…")
            elif poll % 5 == 0 or poll == attempts - 1:
                progress(f"Checking Yoto transcoding ({poll + 1}/{attempts})…")
            mode = "true" if normalize and not fallback else "false"
            try:
                reply = self.call(endpoint + mode)
                t = reply.get("transcode") or {}
                issue = transcode_error(reply, t)
                reason = issue or transcode_summary(reply, t)
            except error.HTTPError as e:
                if e.code != 404:
                    raise
                issue = None
                t = {}
                reason = "HTTP 404 · upload result not found"
            if poll >= attempts - 1:
                progress(f"Yoto loudnorm={mode} · {reason}")
                if issue:
                    failures.append(issue)
            if t.get("transcodedSha256"):
                m = t["transcodedInfo"]
                media = {
                    k: m[k] for k in ("duration", "fileSize", "format", "channels")
                }
                if not (media["duration"] > 0 and media["fileSize"] > 0):
                    raise Stop("Incomplete media")
                media["trackUrl"] = "yoto:#" + t["transcodedSha256"]
                db.execute(
                    "update notes set media=?,stage='ready' where id=?",
                    (json.dumps(media), row["id"]),
                )
                return media
            if poll + 1 < attempts:
                time.sleep(2)
        if failures:
            db.execute("update notes set stage='error' where id=?", (row["id"],))
            raise TranscodeError(
                f"Recording ID {row['id']} · {failures[-1]} · existing upload retained"
            )
        if row["stage"] == "error":
            db.execute("update notes set stage='transcoding' where id=?", (row["id"],))
        raise Pending("Transcoding pending. Retry sync or inspect status")


def publish(db, client, cfg, chapters, mapping, size, duration):
    marker = get(db, "marker")
    if not marker:
        marker = "Family voice " + secrets.token_hex(16)
        put(db, "marker", marker)
    card = get(db, "card")
    progress("Checking playlist identity…")
    cards = client.call("/content/mine")["cards"]
    matches = [
        c for c in cards if (c.get("metadata") or {}).get("description") == marker
    ]
    if len(matches) > 1 or (card and (not matches or matches[0]["cardId"] != card)):
        raise Stop("Dedicated playlist identity mismatch")
    if not matches and get(db, "creating"):
        raise Stop("Uncertain creation. Check Yoto library before retry-create")
    meta = dict(
        description=marker,
        media=dict(
            fileSize=size, duration=duration, readableFileSize=round(size / 1048576, 1)
        ),
    )
    body = dict(
        title=cfg["group"],
        metadata=meta,
        content=dict(chapters=chapters, config=dict(autoadvance="next")),
    )
    if matches:
        card = matches[0]["cardId"]
        put(db, "card", card)
        body["cardId"] = card
        if cover := matches[0]["metadata"].get("cover"):
            meta["cover"] = cover
    if not chapters:
        if card:
            raise Stop(
                "No playable messages. Unlink card manually or restore a recording"
            )
        return
    fingerprint = hashlib.sha256(
        json.dumps([cfg["group"], body["content"]], sort_keys=True).encode()
    ).hexdigest()
    if not card or get(db, "version") != fingerprint:
        if not card:
            put(db, "creating", True)
        progress("Updating playlist…" if card else "Creating playlist…")
        result = client.call("/content", body)["card"]["cardId"]
        if not result or (card and result != card):
            raise Stop("Unexpected playlist response")
        put(db, "card", result)
        put(db, "creating", False)
        put(db, "published", mapping)
        put(db, "version", fingerprint)


def sync(db, folder, client, cfg, guard=lambda: None, convert=None):
    chapters: list = []
    mapping = {}
    size = duration = held = pending = errors = skipped = 0
    warned = False
    published = {entry[0] for entry in get(db, "published", {}).values()}
    total = db.execute("select count(*) from notes where excluded=0").fetchone()[0]
    progress(f"Preparing {total} recordings for Yoto…")
    for number, row in enumerate(ordered(db, cfg["priority"]), 1):
        guard()
        if row["stage"] == "silent":
            continue
        if row["size"] > 100000000 or len(chapters) >= 100 or size >= 500000000:
            held += 1
            continue
        if row["media"]:
            media = json.loads(row["media"])
        else:
            progress(f"Recording {number}/{total} · verifying archive…")
            path = audio(folder, row)
            with path.open("rb") as f:
                if copy_digest(f) != row["sha"]:
                    raise Stop("Archive checksum mismatch")
            if (
                cfg.get("silence_check", True)
                and not cfg.get("pi")
                and row["stage"] in ("queued", "error")
                and row["sha"] not in published
                and row["size"] <= 2_000_000
                and not get(db, "force:" + row["sha"], False)
            ):
                quiet = silent(path)
                if quiet:
                    db.execute(
                        "update notes set stage='silent' where id=?", (row["id"],)
                    )
                    progress(f"Recording ID {row['id']} appears silent · kept locally")
                    skipped += 1
                    continue
                if quiet is None and not warned:
                    progress(
                        "Silence check inconclusive · continuing normal processing"
                    )
                    warned = True
            if convert and not row["upload"]:
                progress("Converting audio…")
                path = convert(path)
            if path.stat().st_size > 100000000:
                held += 1
                continue
            try:
                media = client.upload(db, row, path, cfg["loudnorm"])
            except TranscodeError as exc:
                if row["sha"] in published:
                    raise
                errors += 1
                progress(str(exc))
                continue
            except Pending:
                if row["sha"] in published:
                    raise Stop(
                        "Previously published recording pending. Keeping playlist unchanged."
                    )
                pending += 1
                progress(f"Recording ID {row['id']} still pending · continuing")
                continue
        if (
            media["duration"] > 3600
            or media["fileSize"] > 100000000
            or size + media["fileSize"] > 500000000
        ):
            held += 1
            continue
        size += media["fileSize"]
        duration += media["duration"]
        sender = row["sender"]
        title = (
            (cfg["people"].get(sender) or sender)
            + " · "
            + row["stamp"].replace("T", " ")
            + " #"
            + str(row["id"])
        )
        png = icon(sender, cfg.get("avatars", {}).get(sender))
        key = "icon:" + hashlib.sha256(png).hexdigest()
        ref = get(db, key)
        if not ref:
            progress("Uploading pixel icon…")
            ref = (
                "yoto:#"
                + client.call(
                    "/media/displayIcons/user/me/upload?autoConvert=false&filename=voice",
                    png,
                )["displayIcon"]["mediaId"]
            )
            put(db, key, ref)
        display = dict(icon16x16=ref)
        number = len(chapters) + 1
        chapter = f"{number:02d}"
        track = dict(key="01", title=title, type="audio", display=display, **media)
        chapters.append(
            dict(
                key=chapter,
                title=title,
                overlayLabel=str(number),
                display=display,
                tracks=[track],
            )
        )
        mapping[chapter] = [row["sha"], title]
    if errors and not chapters:
        raise Stop(
            "No ready tracks. Yoto reported a transcode error. Playlist unchanged."
        )
    if pending and not chapters:
        raise Stop("No ready tracks yet. Retry sync later. Playlist unchanged.")
    if chapters or get(db, "card"):
        publish(db, client, cfg, chapters, mapping, size, duration)
    result = dict(tracks=len(chapters), held=held)
    if errors:
        result.update(errors=errors, pending=pending)
    elif pending:
        result["pending"] = pending
    if skipped:
        result["silent"] = skipped
    progress(
        f"Sync complete · {len(chapters)} tracks · {held} held · {pending} pending · {errors} errors"
    )
    return result
