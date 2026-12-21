"""Run from a-Shell Execute Command, in its default Shortcuts directory."""

import contextlib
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
    from contextlib import redirect_stdout
    from io import StringIO

    out = StringIO()
    try:
        with redirect_stdout(out):
            voice.main()
        summary = out.getvalue().strip()
    except voice.Stop as e:
        summary = str(e)
    except Exception as e:
        summary = (
            "Import failed ("
            + type(e).__name__
            + "). Check setup and retry the same file."
        )
    result.write_text(summary)
    print(summary)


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
    allowed, unresolved = inspect_export(path, cfg)
    if not allowed:
        raise voice.Stop("No eligible audio. Kept ZIP for inspection.")
    if identity() != before:
        raise voice.Stop("Export changed. Retry.")
    old_args = sys.argv
    try:
        sys.argv = ["voice.py", "import", str(path)]
        voice.main()
    finally:
        sys.argv = old_args
    if unresolved or identity() != before:
        print("ZIP retained. Review unmatched media or changes before the next export.")
    else:
        path.unlink()
        print("Done. Removed staged ZIP.")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        run()
    elif sys.argv[1:] in (["--check"], ["--inbox"]):
        try:
            documents_mode(
                Path(__file__).resolve().parent.parent, sys.argv[1] == "--check"
            )
        except voice.Stop as e:
            sys.exit(str(e))
        except Exception as e:
            sys.exit(f"Check setup and export ({type(e).__name__}).")
    else:
        sys.exit("Use --check or --inbox")
