"""Family Voice CLI."""

import argparse
import contextlib
import fcntl
import json
import os
import sqlite3
import ssl
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError

from adapters import ffmpeg, ios, linux, listen
from core import audio, clean, connect, get, ingest, observe, ordered, put
from portable import backup, restore
from yoto import Client, Stop, save, sync


def setup(home, config):
    if config.exists():
        raise Stop("Already configured")
    group = input("Yoto playlist title: ").strip()
    client = input("Public Yoto client ID: ").strip()
    order = input("Date order [dmy/mdy/ymd]: ").strip() or "dmy"
    people = {}
    while name := input(
        "Exact sender (blank for everyone if none entered, otherwise finish): "
    ).strip():
        people[clean(name)] = input("Display alias (optional): ").strip()
    if (
        len(group) > 140
        or not group
        or not client
        or order not in ("dmy", "mdy", "ymd")
    ):
        raise Stop("Incomplete setup")
    save(
        config,
        dict(
            group=group,
            client=client,
            order=order,
            people=people,
            everyone=not people,
            priority=True,
            archive="audio",
            archive_mb=2000,
            reserve_mb=300,
            zip_mb=1500,
            loudnorm=True,
            pi=False,
        ),
    )


def forget_deleted_playlist(db, client):
    """Only retire the binding after explicit deletion and a library check."""
    card = get(db, "card")
    marker = get(db, "marker")
    if not card or not marker or get(db, "creating"):
        raise Stop("No confirmed playlist binding. Run sync instead.")
    cards = client.call("/content/mine")["cards"]
    if not isinstance(cards, list) or any(
        not c.get("cardId")
        or c["cardId"] == card
        or (c.get("metadata") or {}).get("description") == marker
        for c in cards
    ):
        raise Stop("Cannot confirm deletion. Check the Yoto library. Nothing changed.")
    # Single atomic statement. A fresh marker prevents adoption of an old copy.
    db.execute(
        "delete from settings where k in ('card','marker','version','published')"
    )
    print(
        "Cleared deleted playlist binding.",
        flush=True,
    )


def purge(db, folder, client, cfg, guard, args):
    """Preview by default. Keep files until playlist removal is confirmed."""
    ids = set(args.ids)
    selected = [r for r in db.execute("select * from notes") if r["id"] in ids]
    if len(selected) != len(ids) or not selected:
        raise Stop("Unknown recording ID. Run list first.")
    if not args.confirm:
        for row in selected:
            print(
                row["id"],
                row["stamp"],
                cfg["people"].get(row["sender"]) or row["sender"],
                row["stage"],
            )
        print("Preview only. Check IDs before repeating with --confirm.")
        return
    guard()
    if get(db, "creating"):
        raise Stop("Resolve the pending playlist creation with sync first.")
    if get(db, "card") and get(db, "published") is None:
        raise Stop("Check playlist state with sync first.")
    published = {entry[0] for entry in get(db, "published", {}).values()}
    targets = {r["sha"] for r in selected}
    if args.playlist_deleted:
        if published - targets:
            raise Stop(
                "Other published tracks exist. Use normal playlist recovery first."
            )
        forget_deleted_playlist(db, client)
    elif published & targets:
        if not published - targets:
            raise Stop(
                "Keep one published message or delete the dedicated playlist in Yoto and use --playlist-deleted."
            )
        # Do not publish locally staged material during a deletion.
        active = {
            r[0]
            for r in db.execute(
                "select sha from notes where excluded=0 and stage!='silent'"
            )
        }
        if active - targets != published - targets:
            raise Stop("Other playlist changes are queued. Review list and sync first.")
        # Exclusion is durable so a failed update can be resumed safely.
        with db:
            db.execute("begin immediate")
            db.executemany(
                "update notes set excluded=1 where id=?", [(n,) for n in ids]
            )
        sync(db, folder, client, cfg, guard)
        if any(m[0] in targets for m in get(db, "published", {}).values()):
            raise Stop("Playlist removal unconfirmed. Archive retained.")
    db.execute("pragma secure_delete=on")
    with db:
        db.execute("begin immediate")
        put(db, "last_removed_id", max(get(db, "last_removed_id", 0), max(ids)))
        for row in selected:
            path = audio(folder, row)
            db.execute("insert into removed values(?)", (row["sha"],))
            db.execute("delete from settings where k=?", (f"normalize:{row['id']}",))
            db.execute("delete from settings where k=?", ("force:" + row["sha"],))
            db.execute("delete from notes where id=?", (row["id"],))
            (folder / (row["sha"] + ".fallback.mp3")).unlink(missing_ok=True)
            path.unlink(missing_ok=True)
    print(f"Removed {len(ids)} recordings. Matching audio will be ignored on import.")


def main(brief=False):
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in "setup doctor finish sync recover-deleted list status ios preflight observe retry-create".split():
        sub.add_parser(cmd)
    sub.add_parser("queue")
    sub.add_parser("force-audio").add_argument("id", type=int)
    prefs = sub.add_parser("preferences")
    prefs.add_argument("--order", choices=("unheard", "chronological"))
    prefs.add_argument("--notifications", choices=("on", "off"))
    prefs.add_argument("--silence", choices=("on", "off"))
    removal = sub.add_parser("purge")
    removal.add_argument("ids", nargs="+", type=int)
    removal.add_argument("--confirm", action="store_true")
    removal.add_argument("--playlist-deleted", action="store_true")
    sub.add_parser("auth").add_argument("--monitor", action="store_true")
    sub.add_parser("listen").add_argument("device")
    for cmd in ("import", "restore", "backup"):
        p = sub.add_parser(cmd)
        p.add_argument("file", type=Path)
        if cmd == "import":
            p.add_argument("--dry-run", action="store_true")
            p.add_argument("--local", action="store_true")
    for cmd in (
        "heard",
        "unheard",
        "exclude",
        "include",
        "retry",
        "conversion",
        "converted",
    ):
        action = sub.add_parser(cmd)
        action.add_argument("id", type=int)
        if cmd in ("heard", "unheard"):
            action.add_argument("--sync", action="store_true")
        if cmd == "converted":
            action.add_argument(
                "--no-loudnorm",
                action="store_true",
                help="Disable server normalization for this upload only",
            )
    args = parser.parse_args()
    cmd = args.cmd
    base = Path.home()
    mobile = "SHORTCUTS" in os.environ or sys.platform == "ios"
    if mobile and base.name == "Documents":
        base = base.parent
    home = (
        Path(
            os.environ.get(
                "VOICE_HOME",
                str(
                    base
                    / (
                        "Documents/FamilyVoice"
                        if mobile
                        else ".local/share/familyvoice"
                    )
                ),
            )
        )
        .expanduser()
        .resolve()
    )
    private = (
        Path(
            os.environ.get(
                "VOICE_PRIVATE",
                str(
                    base / ("Library/FamilyVoice" if mobile else ".config/familyvoice")
                ),
            )
        )
        .expanduser()
        .resolve()
    )
    home.parent.mkdir(parents=True, exist_ok=True)
    private.mkdir(parents=True, exist_ok=True, mode=0o700)
    if cmd == "doctor":
        print(
            sys.version.split()[0],
            "SQLite",
            sqlite3.sqlite_version,
            "TLS",
            ssl.OPENSSL_VERSION,
            "certificates",
            len(ssl.create_default_context().get_ca_certs()),
            "Shortcut",
            bool(os.getenv("SHORTCUTS")),
            "configured",
            (home / "config.json").exists(),
        )
        return
    with (home.parent / ("." + home.name + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if cmd == "restore":
            restore(home, args.file)
            print("Restored. Authenticate before syncing.")
            return
        home.mkdir(exist_ok=True)
        config = home / "config.json"
        if cmd == "setup":
            return setup(home, config)
        cfg = json.loads(config.read_text())
        if cmd == "preferences":
            if args.order:
                cfg["priority"] = args.order == "unheard"
            if args.notifications:
                cfg["notifications"] = args.notifications == "on"
            if args.silence:
                cfg["silence_check"] = args.silence == "on"
            if args.order or args.notifications or args.silence:
                save(config, cfg)
            print(
                "Order",
                "unheard first" if cfg["priority"] else "chronological",
                "· iOS notifications",
                "on" if cfg.get("notifications") else "off",
                "· silence check",
                "on" if cfg.get("silence_check", True) and not cfg["pi"] else "off",
            )
            return
        client = Client(private, cfg["client"])
        if cmd == "auth":
            print(client.begin(args.monitor))
            return
        if cmd == "finish":
            import getpass

            client.finish(getpass.getpass("Paste full redirect URL: ").strip())
            print("Authenticated")
            return
        folder = home / Path(cfg["archive"]).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        if cmd == "preflight":
            if not cfg.get("pi"):
                raise Stop("Enable pi in configuration first")
            linux(folder, cfg)
            print("Headroom OK at this instant")
            return

        def guard():
            if cfg["pi"]:
                linux(folder, cfg)

        def convert(path):
            return ffmpeg(path, folder, cfg)

        with contextlib.closing(connect(home)) as db:

            def publish_changes():
                try:
                    return sync(
                        db,
                        folder,
                        client,
                        cfg,
                        guard,
                        convert if cfg.get("convert") else None,
                    )
                finally:
                    (folder / ".converted.mp3").unlink(missing_ok=True)

            if cmd == "force-audio":
                row = db.execute(
                    "select * from notes where id=?", (args.id,)
                ).fetchone()
                if not row or row["stage"] != "silent":
                    raise Stop("Choose an ID marked silent")
                with db:
                    db.execute("begin immediate")
                    put(db, "force:" + row["sha"], True)
                    db.execute(
                        "update notes set stage='queued',excluded=0,upload=null where id=?",
                        (args.id,),
                    )
                print("Silence check bypassed for this ID. Run sync.")
            elif cmd == "queue":
                for row in ordered(db, cfg["priority"]):
                    if row["stage"] != "silent":
                        print(
                            row["id"],
                            row["stamp"],
                            cfg["people"].get(row["sender"]) or row["sender"],
                            "heard" if row["heard"] else "unheard",
                            row["stage"],
                        )
            elif cmd == "purge":
                purge(db, folder, client, cfg, guard, args)
            elif cmd == "status":
                print(
                    "Linked playlist ID",
                    get(db, "card", "none"),
                    "published",
                    len(get(db, "published", {})),
                    "pending create",
                    get(db, "creating", False),
                )
                for r in db.execute(
                    "select stage,count(*),sum(size) from notes group by stage"
                ):
                    print(*r)
            elif cmd == "list":
                published = {m[0] for m in get(db, "published", {}).values()}
                for r in db.execute("select * from notes order by stamp,id"):
                    print(
                        r["id"],
                        r["stamp"],
                        cfg["people"].get(r["sender"]) or r["sender"],
                        r["stage"],
                        "heard" if r["heard"] else "unheard",
                        r["position"],
                        "excluded"
                        if r["excluded"]
                        else "published"
                        if r["sha"] in published
                        else "local",
                    )
            elif cmd in ("conversion", "converted"):
                import shlex

                guard()
                row = db.execute(
                    "select * from notes where id=?", (args.id,)
                ).fetchone()
                if not row or row["media"]:
                    raise Stop("Choose an unprocessed ID")
                path = audio(folder, row)
                output = folder / (row["sha"] + ".fallback.mp3")
                if cmd == "conversion":
                    print(
                        shlex.join(
                            [
                                "ffmpeg",
                                "-v",
                                "error",
                                "-i",
                                str(path),
                                "-vn",
                                "-ac",
                                "1",
                                "-b:a",
                                "96k",
                                str(output),
                            ]
                        )
                    )
                    return
                if not 0 < output.stat().st_size <= 100000000:
                    raise Stop("Check converted file")
                client.upload(
                    db,
                    dict(row, upload=None),
                    output,
                    cfg["loudnorm"] and not args.no_loudnorm,
                )
                output.unlink()
                print("Converted track ready. Run sync.")
            elif cmd == "backup":
                guard()
                backup(home, db, folder, args.file)
                print("Backup complete")
            elif cmd == "listen":
                listen(db, client, args.device, guard)
            elif cmd == "observe":
                for line in sys.stdin:
                    observe(db, json.loads(line))
            elif cmd == "retry-create":
                if (
                    get(db, "card")
                    or input("Confirmed no playlist exists? Type ABSENT: ") != "ABSENT"
                ):
                    raise Stop("Cancelled")
                put(db, "creating", False)
            elif cmd == "ios":
                counts = ios(db, folder, client, cfg)
                if brief:
                    return counts
                print("Done. " + " · ".join(f"{n} {k}" for k, n in counts.items()))
            elif cmd in ("import", "sync", "recover-deleted"):
                guard()
                if cmd == "recover-deleted":
                    forget_deleted_playlist(db, client)
                counts = {}
                if cmd == "import":
                    counts = ingest(db, folder, args.file, cfg, args.dry_run, guard)
                    if not brief:
                        print(counts)
                    if args.dry_run or args.local:
                        return
                result = publish_changes()
                if brief:
                    return {**counts, **result}
                print(result)
            else:
                change = {
                    "heard": "heard=1",
                    "unheard": "heard=0",
                    "exclude": "excluded=1",
                    "include": "excluded=0",
                    "retry": "upload=null,media=null,stage='queued'",
                }[cmd]
                if not db.execute(
                    "update notes set " + change + " where id=?", (args.id,)
                ).rowcount:
                    raise Stop("Unknown ID")
                if getattr(args, "sync", False):
                    guard()
                    print(publish_changes())
                else:
                    print("Saved. Run sync to publish.")


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        sys.exit(str(e))
    except HTTPError as e:
        sys.exit(f"HTTP {e.code}. Check authorization and retry.")
    except URLError:
        sys.exit("Network failure. Retry later.")
    except BlockingIOError:
        sys.exit("Already running")
    except Exception as e:
        sys.exit(
            "Failed ("
            + type(e).__name__
            + "). Check setup, input and free space. Retry with same file."
        )
