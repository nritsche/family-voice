"""Run from a-Shell Execute Command, in its default Shortcuts directory."""

import contextlib
import io
import json
import os
import re
import sqlite3
import sys
import zipfile
from pathlib import Path

import core
import voice


def run():
    os.environ.setdefault("SHORTCUTS", str(Path.cwd()))
    result = Path(os.environ["SHORTCUTS"]) / "voice-result.txt"
    result.write_text("Incomplete. Run the Shortcut again with the same export.")
    sys.argv = ["voice.py", "ios"]
    try:
        summary_text = summary(voice.main(brief=True))
    except voice.Stop as e:
        summary_text = str(e)
    except Exception as e:
        summary_text = (
            "Import failed ("
            + type(e).__name__
            + "). Check setup and retry the same file."
        )
    result.write_text(summary_text)
    print(summary_text)


def inspect_export(path, cfg, db=None):
    """Report counts only. Unreferenced files must never bypass sender checks."""
    names = core.inspect_zip(path, cfg["zip_mb"] * 1000000)
    chats = [n for n in names if n.lower().endswith(".txt")]
    chat = "_chat.txt" if "_chat.txt" in names else chats[0] if len(chats) == 1 else ""
    if not chat or names[chat].file_size > 16000000:
        raise voice.Stop("No unique supported WhatsApp chat.")
    files = {n for n in names if Path(n).suffix.lower()[1:] in core.MIME}
    linked = set()
    allowed = set()
    missing = set()
    latest = ""
    with zipfile.ZipFile(path) as z, z.open(names[chat]) as lines:
        while raw := lines.readline(65537):
            if len(raw) > 65536:
                raise ValueError()
            entry = core.parse(raw.decode("utf-8-sig"), cfg["order"])
            if not entry:
                continue
            stamp, sender, file, _ = entry
            if file not in files or not names[file].file_size:
                missing.add(file)
                continue
            linked.add(file)
            if cfg.get("everyone") is True or sender in cfg["people"]:
                allowed.add(file)
                latest = max(latest, stamp)
        print(
            f"Audio files {len(files)} · unmatched {len(files - linked)} · missing {len(missing)} · sender filtered {len(linked - allowed)}"
        )
        if latest:
            print("Latest eligible attachment (local time)", latest)
        if db is not None:
            seen = set()
            removed = known = new = 0
            for name in allowed:
                with z.open(names[name]) as f:
                    sha = core.copy_digest(f)
                if sha in seen:
                    continue
                seen.add(sha)
                if db.execute("select 1 from removed where sha=?", (sha,)).fetchone():
                    removed += 1
                elif db.execute("select 1 from notes where sha=?", (sha,)).fetchone():
                    known += 1
                else:
                    new += 1
            print(
                f"Distinct recordings · new {new} · already archived {known} · previously purged {removed}"
            )
    return len(allowed), len(files - linked) + len(missing)


def summary(counts, retained=False):
    """Do not put names, dates, filenames or raw exceptions on a lock screen."""
    warnings = (
        any(counts.get(k) for k in ("pending", "errors", "held", "missing")) or retained
    )
    parts = ["Yoto needs attention" if warnings else "Yoto synced"]
    parts.append(f"{counts['new']} new" if counts["new"] else "No new messages")
    n = counts.get("tracks")
    if n is not None:
        parts.append(f"{n} track" + ("" if n == 1 else "s"))
    for key, label in (
        ("silent", "silent kept locally"),
        ("pending", "pending"),
        ("errors", "failed"),
        ("held", "held"),
        ("missing", "missing"),
    ):
        if counts.get(key):
            parts.append(f"{counts[key]} {label}")
    if retained:
        parts.append("Check inbox ZIP")
    return " · ".join(parts)


def notify(message):
    """Ask Apple's Shortcuts app to display a banner via the user's YotoResult shortcut."""
    import shlex
    from urllib.parse import quote

    if not (os.environ.get("SHORTCUTS") or sys.platform == "ios"):
        return False
    url = "shortcuts://run-shortcut?name=YotoResult&input=text&text=" + quote(
        message, safe=""
    )
    try:
        return os.system("open " + shlex.quote(url)) == 0
    except (OSError, NotImplementedError):
        return False


def inbox_run(documents):
    home = Path(
        os.environ.get("VOICE_HOME", str(documents / "FamilyVoice"))
    ).expanduser()
    enabled = False
    try:
        enabled = (
            json.loads((home / "config.json").read_text()).get("notifications") is True
        )
        message = documents_mode(documents, False)
        ok = True
    except Exception as exc:
        ok = False
        message = "Yoto import failed · Check a-Shell"
        print(
            str(exc) if isinstance(exc, voice.Stop) else type(exc).__name__,
            file=sys.stderr,
        )
    print(message, flush=True)
    if enabled and not notify(message):
        print("Notification unavailable. Check YotoResult in Shortcuts.")
    return ok


def documents_mode(documents, check):
    home = Path(
        os.environ.get("VOICE_HOME", str(documents / "FamilyVoice"))
    ).expanduser()
    cfg = json.loads((home / "config.json").read_text())
    folder = documents / "YotoInbox"
    if folder.is_symlink():
        raise voice.Stop("Use a local YotoInbox folder.")
    exports = (
        [
            p
            for p in folder.iterdir()
            if p.suffix.lower() == ".zip" and p.is_file() and not p.is_symlink()
        ]
        if folder.exists()
        else []
    )
    if check:
        # Never scan unrelated ZIPs or print arbitrary filenames.
        old = sorted(
            p
            for p in documents.iterdir()
            if re.fullmatch(r"voice(?:[- ]\d+| \(\d+\))?(?:\.zip){1,2}", p.name, re.I)
            and not p.is_symlink()
            and p.is_file()
        )
        if not old and not exports:
            raise voice.Stop(
                "No voice ZIP in a-Shell or YotoInbox. Check Save File destination."
            )
        with contextlib.closing(
            sqlite3.connect(
                (home / "state.sqlite").resolve().as_uri() + "?mode=ro", uri=True
            )
        ) as db:
            for i, path in enumerate(old + exports, 1):
                print(
                    path.name if path.parent == documents else "Inbox ZIP " + str(i),
                    path.stat().st_size,
                    "bytes",
                    flush=True,
                )
                try:
                    inspect_export(path, cfg, db)
                except (ValueError, zipfile.BadZipFile, voice.Stop):
                    print("Unsupported or incomplete export.")
        return
    if len(exports) != 1:
        raise voice.Stop(
            f"Found {len(exports)} ZIPs. Leave exactly one export in a-Shell/YotoInbox."
        )
    path = exports[0]

    def identity():
        st = path.stat()
        return st.st_ino, st.st_mtime_ns, st.st_size

    before = identity()
    with contextlib.redirect_stdout(io.StringIO()):
        allowed, unresolved = inspect_export(path, cfg)
    if not allowed:
        raise voice.Stop("No eligible audio. Kept ZIP for inspection.")
    if identity() != before:
        raise voice.Stop("Export changed. Retry.")
    old_args = sys.argv
    try:
        sys.argv = ["voice.py", "import", str(path)]
        counts = voice.main(brief=True)
    finally:
        sys.argv = old_args
    if unresolved or identity() != before:
        return summary(counts, True)
    path.unlink()
    return summary(counts)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        run()
    elif sys.argv[1:] == ["--test"]:
        from audio_check import self_test

        ok = self_test()
        message = "Yoto test · " + (
            "Silence check passed" if ok else "Silence check unavailable"
        )
        print(message, flush=True)
        if not notify(message):
            print("Notification unavailable. Check a-Shell and YotoResult.")
    elif sys.argv[1:] == ["--inbox"]:
        sys.exit(0 if inbox_run(Path(__file__).resolve().parent.parent) else 1)
    elif sys.argv[1:] == ["--check"]:
        try:
            documents_mode(
                Path(__file__).resolve().parent.parent, sys.argv[1] == "--check"
            )
        except voice.Stop as e:
            sys.exit(str(e))
        except Exception as e:
            sys.exit(f"Check setup and export ({type(e).__name__}).")
    else:
        sys.exit("Use --check, --test or --inbox")
