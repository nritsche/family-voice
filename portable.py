"""Trusted personal backup, restore only into an empty installation."""

import json
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from core import audio, copy_digest, inspect_zip


def backup(home, db, folder, dest):
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        snapshot = Path(tmp) / "state.sqlite"
        target = sqlite3.connect(snapshot)
        db.backup(target)
        target.close()
        with zipfile.ZipFile(dest, "x") as z:
            z.write(snapshot, snapshot.name)
            z.write(home / "config.json", "config.json")
            for row in db.execute("select * from notes"):
                src = audio(folder, row)
                with src.open("rb") as f, z.open(src.name, "w") as out:
                    if copy_digest(f, out) != row["sha"]:
                        raise ValueError()


def restore(home, src):
    if home.exists():
        raise FileExistsError()
    names = inspect_zip(src, 4000000000)
    with tempfile.TemporaryDirectory(dir=home.parent) as tmp, zipfile.ZipFile(src) as z:
        stage = Path(tmp) / "family"
        folder = stage / "audio"
        folder.mkdir(parents=True)

        def extract(path):
            with z.open(names[path.name]) as f, path.open("xb") as out:
                return copy_digest(f, out)

        extract(stage / "config.json")
        cfg = json.loads((stage / "config.json").read_text())
        cfg["archive"] = "audio"
        (stage / "config.json").write_text(json.dumps(cfg))
        extract(stage / "state.sqlite")
        db = sqlite3.connect(stage / "state.sqlite")
        db.row_factory = sqlite3.Row
        try:
            db.execute("pragma trusted_schema=off")
            if db.execute("pragma integrity_check").fetchone()[0] != "ok":
                raise ValueError()
            for row in db.execute("select * from notes"):
                if extract(audio(folder, row)) != row["sha"]:
                    raise ValueError()
        finally:
            db.close()
        stage.rename(home)
