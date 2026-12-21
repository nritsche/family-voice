"""Private archive and import logic. Only content addresses become filenames."""

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import struct
import sys
import time
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

MIME = dict(
    opus="audio/ogg",
    ogg="audio/ogg",
    oga="audio/ogg",
    mp3="audio/mpeg",
    wav="audio/wav",
    aac="audio/aac",
    m4a="audio/mp4",
    flac="audio/flac",
    amr="audio/amr",
    webm="audio/webm",
)
HEADER = re.compile(
    r"^\[?(\d{1,4})[./年-]\s*(\d{1,2})[./月-]\s*(\d{1,4})[日.,، ]{0,8}\s{0,8}(\d{1,2})[:.](\d\d)(?:[:.](\d\d))?\s{0,8}([ap]\.?\s{0,4}m\.?)?\]?\s{0,8}(?:[-–]\s{0,8})?([^:]{1,160}):\s*(.*)$",
    re.I,
)
MEDIA = re.compile(r"(?:<[^:<>]{1,50}:\s*([^<>/\\]+)>|([^<>/\\]+?)\s*\([^()]+\))", re.I)


def clean(s: str) -> str:
    return unicodedata.normalize(
        "NFC", "".join(c for c in s if unicodedata.category(c) != "Cf")
    ).strip()


def parse(line: str, order: str):
    if len(line) > 2048 or ":" not in line:
        return
    m = HEADER.match(clean(line))
    if not m:
        return
    a, b, c, h, minute, s, ampm, name, body = m.groups()
    ref = MEDIA.fullmatch(body)
    if not ref:
        return
    file = (ref[1] or ref[2]).strip()
    ext = Path(file).suffix.lower()[1:]
    if ext not in MIME:
        return
    year, month, day = (
        (a, b, c)
        if len(a) == 4 or order == "ymd"
        else (c, a, b)
        if order == "mdy"
        else (c, b, a)
    )
    hour = int(h)
    if ampm:
        if not 1 <= hour <= 12:
            return
        hour = hour % 12 + 12 * (ampm.lower()[0] == "p")
    try:
        stamp = dt.datetime(
            int(year) + (2000 if len(year) == 2 else 0),
            int(month),
            int(day),
            hour,
            int(minute),
            int(s or 0),
        )
    except ValueError:
        return
    return stamp.isoformat(), name.strip(), file, ext


def inspect_zip(path: Path, limit: int):
    # Bound central directory allocation before ZipFile constructs objects.
    with path.open("rb") as f:
        size = f.seek(0, 2)
        if not 22 <= size <= limit + 8000000:
            raise ValueError()
        f.seek(-22, 2)
        sig, disk, start, n, total, length, offset, comment = struct.unpack(
            "<4s4H2IH", f.read()
        )
        if (
            sig != b"PK\x05\x06"
            or disk
            or start
            or comment
            or n != total
            or n > 20000
            or length > 4000000
            or offset + length + 22 != size
        ):
            raise ValueError()
        f.seek(offset)
        directory = f.read(length)
        if directory[-20:-16] == b"PK\x06\x07" or directory.count(b"PK\x01\x02") != n:
            raise ValueError()
    with zipfile.ZipFile(path) as z:
        names: dict[str, Any] = {}
        remaining = limit
        for item in z.infolist():
            p = Path(item.filename)
            remaining -= item.file_size
            if (
                remaining < 0
                or p.is_absolute()
                or ".." in p.parts
                or "\\" in item.filename
                or ":" in item.filename
                or item.orig_filename != item.filename
                or item.flag_bits & 1
                or item.compress_type not in (0, 8)
                or item.external_attr >> 28 == 10
                or item.file_size > max(1000000, item.compress_size * 200)
            ):
                raise ValueError()
            if item.is_dir():
                continue
            key = clean(p.name)
            if key in names:
                raise ValueError()
            names[key] = item
        return names


def copy_digest(src, out=None) -> str:
    sha = hashlib.sha256()
    while block := src.read(65536):
        sha.update(block)
        if out:
            out.write(block)
    return sha.hexdigest()


def connect(home: Path):
    db = sqlite3.connect(home / "state.sqlite", isolation_level=None)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY,sha TEXT UNIQUE,stamp TEXT,sender TEXT,ext TEXT,size INTEGER,heard INTEGER DEFAULT 0,excluded INTEGER DEFAULT 0,position INTEGER DEFAULT 0,upload TEXT,media TEXT,stage TEXT DEFAULT 'queued');
    CREATE TABLE IF NOT EXISTS removed(sha TEXT PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT);
    """)
    return db


def get(db, k, default=None):
    r = db.execute("select v from settings where k=?", (k,)).fetchone()
    return json.loads(r[0]) if r else default


def put(db, k, v):
    db.execute("insert or replace into settings values(?,?)", (k, json.dumps(v)))


def audio(folder, row):
    if not re.fullmatch("[a-f0-9]{64}", row["sha"]) or row["ext"] not in MIME:
        raise ValueError()
    return folder / (row["sha"] + "." + row["ext"])


def progress(message: str) -> None:
    """Keep live updates separate from the Shortcut's final stdout summary."""
    print(message, file=sys.stderr, flush=True)


def ingest(db, folder, path, cfg, dry=False, guard=lambda: None):
    progress("Checking ZIP (dry run)…" if dry else "Checking ZIP…")
    names = inspect_zip(path, cfg["zip_mb"] * 1000000)
    chats = [n for n in names if n.lower().endswith(".txt")]
    chat = "_chat.txt" if "_chat.txt" in names else chats[0] if len(chats) == 1 else ""
    if not chat or names[chat].file_size > 16000000:
        raise ValueError()
    counts = dict(new=0, duplicate=0, missing=0)
    seen: set[str] = set()
    hashes: set[str] = set()
    # Never recycle a removed ID in a later destructive command.
    highest = max(
        get(db, "last_removed_id", 0),
        db.execute("select coalesce(max(id),0) from notes").fetchone()[0],
    )
    used = db.execute("select coalesce(sum(size),0) from notes").fetchone()[0]
    tmp = folder / ".incoming"
    if not dry:
        tmp.unlink(missing_ok=True)
    with zipfile.ZipFile(path) as z, z.open(names[chat]) as lines:
        progress("Scanning chat…")
        last = time.monotonic()
        while raw := lines.readline(65537):
            if len(raw) > 65536:
                raise ValueError()
            if time.monotonic() - last >= 2:
                progress(
                    f"Chat scanned {lines.tell() * 100 // names[chat].file_size}% · {counts['new']} new · {counts['duplicate']} duplicates · {counts['missing']} missing"
                )
                last = time.monotonic()
            entry = parse(raw.decode("utf-8-sig"), cfg["order"])
            if not entry:
                continue
            stamp, sender, file, ext = entry
            if cfg.get("everyone") is not True and sender not in cfg["people"]:
                continue
            item = names.get(file)
            if not item or not item.file_size:
                counts["missing"] += 1
                continue
            if file in seen:
                counts["duplicate"] += 1
                continue
            seen.add(file)
            if len(seen) == 1 or item.file_size >= 5000000:
                progress(f"Checking recording {len(seen)} ({item.file_size:,} bytes)…")
            guard()
            if (
                not dry
                and shutil.disk_usage(folder).free
                < item.file_size + cfg["reserve_mb"] * 1000000
            ):
                raise OSError()
            try:
                with z.open(item) as src, open(os.devnull if dry else tmp, "wb") as out:
                    sha = copy_digest(src, out)
                if db.execute("select 1 from removed where sha=?", (sha,)).fetchone():
                    counts["ignored"] = counts.get("ignored", 0) + 1
                    continue
                known = db.execute("select * from notes where sha=?", (sha,)).fetchone()
                if known or sha in hashes:
                    if known and not dry and not audio(folder, known).exists():
                        tmp.replace(audio(folder, known))
                    counts["duplicate"] += 1
                    continue
                hashes.add(sha)
                used += item.file_size
                if used > cfg["archive_mb"] * 1000000:
                    raise OSError()
                if not dry:
                    tmp.replace(folder / (sha + "." + ext))
                    highest += 1
                    db.execute(
                        "insert into notes(id,sha,stamp,sender,ext,size) values(?,?,?,?,?,?)",
                        (highest, sha, stamp, sender, ext, item.file_size),
                    )
                counts["new"] += 1
            finally:
                if not dry:
                    tmp.unlink(missing_ok=True)
    progress(
        f"Scan complete · {counts['new']} new · {counts['duplicate']} duplicates · {counts['missing']} missing"
    )
    return counts


def ordered(db, priority):
    order = (
        "heard,case when heard=0 then stamp end,case when heard=0 then id end,stamp desc,id desc"
        if priority
        else "stamp,id"
    )
    return db.execute("select * from notes where excluded=0 order by " + order)


def observe(db, event):
    # Native stopped/paused also occur after skips. Keep position advisory.
    if not get(db, "card") or event.get("cardId") != get(db, "card"):
        return
    match = get(db, "published", {}).get(str(event.get("chapterKey")))
    if (
        not match
        or event.get("trackKey") != "01"
        or event.get("trackTitle") != match[1]
    ):
        return
    pos = event.get("position")
    if (
        event.get("playbackStatus") in ("playing", "paused")
        and type(pos) is int
        and 0 <= pos <= 3600
    ):
        db.execute("update notes set position=? where sha=?", (pos, match[0]))
