import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

import adapters
import core
import portable
import voice
import yoto


def line(name="a.opus", day=20, sender="Grandpa"):
    return f"\u200e[\u200f{day}/12/2026, 20:38:05] {sender}: \u200e<attached: {name}>\n"


class Family(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "data"
        self.folder = self.home / "audio"
        self.folder.mkdir(parents=True)
        self.db = core.connect(self.home)
        self.addCleanup(self.db.close)
        self.cfg = dict(
            group="Group",
            people={"Grandpa": "Pop"},
            zip_mb=8,
            archive_mb=8,
            reserve_mb=0,
            order="dmy",
            priority=False,
            loudnorm=True,
            archive="audio",
            client="test",
            pi=False,
        )
        yoto.save(self.home / "config.json", self.cfg)
        self.path = self.root / "voice.zip"
        self.client = yoto.Client(self.root, "test")
        self.cards = []
        self.posts = 0
        self.puts = 0
        self.make()

    def make(self, chat=line(), **files):
        with zipfile.ZipFile(self.path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("_chat.txt", chat)
            for name, data in (files or {"a.opus": b"synthetic"}).items():
                z.writestr(name, data)

    def ingest(self, **kw):
        return core.ingest(self.db, self.folder, self.path, self.cfg, **kw)

    def rows(self):
        return list(core.ordered(self.db, self.cfg["priority"]))

    def test_dates(self):
        for s, order in [
            (line(), "dmy"),
            ("[12/20/26, 8:38:05\u202fP.M.] Grandpa: <adjunto: a.opus>", "mdy"),
            ("2026年12月20日 20:38:05 - Grandpa: a.opus (fichier joint)", "ymd"),
            ("20.12.26, 20.38.05 - Grandpa: <Anhang: a.opus>", "dmy"),
        ]:
            self.assertEqual(
                core.parse(s, order),
                ("2026-12-20T20:38:05", "Grandpa", "a.opus", "opus"),
            )
        for s in [
            line(day=32),
            line("a.jpg"),
            line().replace("<attached: a.opus>", "normal text"),
        ]:
            self.assertIsNone(core.parse(s, "dmy"))

    def test_partial(self):
        self.make(
            line()
            + line("b.mp3")
            + line("missing.m4a")
            + line("c.ogg", sender="Other"),
            **{"a.opus": "A", "b.mp3": "A", "c.ogg": "B"},
        )
        self.assertEqual(self.ingest(dry=True), dict(new=1, missing=1, duplicate=1))
        self.assertFalse(self.rows())
        self.ingest()
        self.make(line("d.ogg", 18), **{"d.ogg": "D"})
        self.ingest()
        self.assertEqual([r["ext"] for r in self.rows()], ["ogg", "opus"])

    def test_hostile(self):
        for file in (
            "../a.opus",
            "/a.opus",
            "..\\a.opus",
            "x:a.opus",
            "nested/_chat.txt",
        ):
            self.make(**{file: "x"})
            with self.assertRaises(ValueError):
                self.ingest()
        self.make(**{"a.opus": b"x" * 2000000})
        with self.assertRaises(ValueError):
            self.ingest()
        self.path.write_bytes(b"bad")
        with self.assertRaises(ValueError):
            self.ingest()

    def test_interruption(self):
        self.make(line() + line("b.ogg"), **{"a.opus": "A", "b.ogg": "B"})
        with patch("core.copy_digest", side_effect=[("a" * 64), OSError()]):
            with self.assertRaises(OSError):
                self.ingest()
        self.assertEqual(len(self.rows()), 1)

    def test_resume_import(self):
        self.make(line() + line("b.ogg"), **{"a.opus": "A", "b.ogg": "B"})
        from unittest.mock import Mock

        with self.assertRaises(OSError):
            self.ingest(guard=Mock(side_effect=[None, OSError()]))
        self.assertEqual(self.ingest()["duplicate"], 1)
        self.assertEqual(len(self.rows()), 2)

    def test_auth(self):
        query = parse_qs(urlsplit(self.client.begin()).query)
        self.assertEqual(query["code_challenge_method"], ["S256"])
        with self.assertRaises(yoto.Stop):
            self.client.finish(yoto.CALLBACK + "?code=no")
        with patch(
            "yoto.send",
            side_effect=[
                dict(access_token="A", refresh_token="R", expires_in=1),
                dict(access_token="B", refresh_token="S"),
            ],
        ) as send:
            self.client.finish(yoto.CALLBACK + "?code=C&state=" + query["state"][0])
            self.assertEqual(self.client.token(), "B")
            self.assertIn(b"refresh_token=R", send.call_args.args[2])
            self.assertEqual(json.loads(self.client.tokens.read_text())["refresh"], "S")
            self.assertEqual(self.client.tokens.stat().st_mode & 0o777, 0o600)

    def api(self, path, body=None):
        if path == "/content/mine":
            return dict(cards=self.cards)
        if path.endswith("uploadUrl"):
            return dict(upload=dict(uploadUrl="https://example.invalid", uploadId="u"))
        if "transcoded" in path:
            self.assertIn("loudnorm=true", path)
            return dict(
                transcode=dict(
                    transcodedSha256="media",
                    transcodedInfo=dict(
                        fileSize=80, duration=15, format="mp3", channels=1
                    ),
                )
            )
        if "displayIcons" in path:
            self.assertTrue(body.startswith(b"\x89PNG"))
            return dict(displayIcon=dict(mediaId="pixel"))
        self.assertEqual(path, "/content")
        self.assertEqual(body.get("cardId"), "ours" if self.cards else None)
        self.posts += 1
        self.cards = [dict(body, cardId="ours")]
        return dict(card=self.cards[0])

    def run_sync(self):
        with (
            patch.object(self.client, "call", side_effect=self.api),
            patch("yoto.send") as send,
        ):
            result = yoto.sync(self.db, self.folder, self.client, self.cfg)
            self.puts += send.call_count
            return result

    def test_sync(self):
        self.ingest()
        self.run_sync()
        self.run_sync()
        self.assertEqual((self.posts, self.puts), (1, 1))
        self.make(line("b.ogg"), **{"b.ogg": "B"})
        self.ingest()
        self.run_sync()
        self.assertEqual((self.posts, self.puts), (2, 2))
        self.cards[0]["cardId"] = "other"
        with self.assertRaises(yoto.Stop):
            self.run_sync()
        self.assertEqual(self.posts, 2)

    def test_reconcile(self):
        self.ingest()
        original = self.api

        def fail(path, body=None):
            data = original(path, body)
            if path == "/content":
                raise URLError("lost")
            return data

        with patch.object(self, "api", side_effect=fail):
            with self.assertRaises(URLError):
                self.run_sync()
        self.run_sync()
        self.assertEqual(len(self.cards), 1)
        self.assertEqual(core.get(self.db, "card"), "ours")

    def test_pending(self):
        self.ingest()
        with (
            patch.object(
                self.client,
                "call",
                side_effect=[self.api("uploadUrl"), URLError("lost")],
            ),
            patch("yoto.send"),
        ):
            with self.assertRaises(URLError):
                yoto.sync(self.db, self.folder, self.client, self.cfg)
        self.run_sync()
        self.assertEqual(self.puts, 0)

    def test_observe(self):
        self.ingest()
        self.run_sync()
        title = core.get(self.db, "published")["01"][1]
        event = dict(
            chapterKey="01",
            trackKey="01",
            trackTitle=title,
            cardId="ours",
            position=7,
            playbackStatus="playing",
        )
        core.observe(self.db, event)
        core.observe(self.db, dict(event, position=15, playbackStatus="stopped"))
        core.observe(self.db, dict(event, position=2, cardId="other"))
        row = self.rows()[0]
        self.assertEqual((row["position"], row["heard"]), (7, 0))

    def test_capacity(self):
        for n in range(103):
            media = dict(
                duration=3601 if n == 0 else 10,
                fileSize=100000000,
                trackUrl="yoto:#x",
                channels=1,
                format="mp3",
            )
            self.db.execute(
                "insert into notes(sha,stamp,sender,size,media) values(?,?,?,?,?)",
                (str(n), str(n).zfill(3), "Grandpa", 100, json.dumps(media)),
            )
        self.assertEqual(self.run_sync(), dict(tracks=5, held=98))
        self.db.execute(
            "update notes set media=replace(media,'100000000','10'),heard=id<4"
        )
        self.cfg["priority"] = True
        self.assertEqual(self.run_sync(), dict(tracks=100, held=3))
        self.assertEqual([r["id"] for r in self.rows()][-3:], [3, 2, 1])
        self.assertEqual(core.get(self.db, "published")["01"][0], "3")

    def test_backup(self):
        self.ingest()
        self.client.tokens.write_text("secret")
        dest = self.root / "backup.zip"
        portable.backup(self.home, self.db, self.folder, dest)
        self.assertNotIn(b"secret", dest.read_bytes())
        out = self.root / "new"
        portable.restore(out, dest)
        with self.assertRaises(FileExistsError):
            portable.restore(out, dest)
        self.assertEqual(next((out / "audio").iterdir()).read_bytes(), b"synthetic")

    def test_ios(self):
        with (
            patch.dict(os.environ, SHORTCUTS=str(self.root)),
            patch("adapters.sync", side_effect=[OSError(), {}]),
        ):
            with self.assertRaises(OSError):
                adapters.ios(self.db, self.folder, self.client, self.cfg)
            self.assertTrue(self.path.exists())
            self.assertEqual(
                adapters.ios(self.db, self.folder, self.client, self.cfg)["duplicate"],
                1,
            )
            self.assertFalse(self.path.exists())

    def test_cli(self):
        with (
            patch.dict(
                os.environ,
                VOICE_HOME=str(self.home),
                VOICE_PRIVATE=str(self.root / "private"),
            ),
            patch("builtins.print"),
        ):
            for args in [
                ["doctor"],
                ["import", str(self.path), "--local"],
                ["status"],
                ["list"],
                ["heard", "1"],
                ["exclude", "1"],
                ["include", "1"],
            ]:
                with patch("sys.argv", ["voice"] + args):
                    voice.main()
        self.assertTrue(self.rows()[0]["heard"])

    def test_defer(self):
        with patch("os.getloadavg", return_value=(5, 5, 5)):
            with self.assertRaises(yoto.Stop):
                adapters.linux(self.folder, self.cfg)

    def test_transport(self):
        from unittest.mock import MagicMock

        reply = MagicMock()
        reply.__enter__.return_value.read.return_value = b'{"ok":1}'
        with patch("yoto.request.build_opener") as opener, patch("time.sleep"):
            call = opener.return_value.open
            call.side_effect = [URLError("lost"), reply]
            self.assertEqual(yoto.send("https://example.invalid"), {"ok": 1})
            self.assertEqual(call.call_count, 2)
            call.side_effect = URLError("lost")
            with self.assertRaises(URLError):
                yoto.send("https://example.invalid", "POST")
            self.assertEqual(call.call_count, 3)
        with self.assertRaises(yoto.Stop):
            yoto.send("http://example.invalid")

    def test_conversion(self):
        import shutil
        import wave

        if not shutil.which("ffmpeg"):
            self.skipTest("optional ffmpeg")
        path = self.root / "tone.wav"
        with wave.open(str(path), "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", ""))
            w.writeframes(b"\0" * 32000)
        with patch("adapters.linux"):
            self.assertGreater(
                adapters.ffmpeg(path, self.folder, dict(local_normalize=True))
                .stat()
                .st_size,
                0,
            )

    def test_monitor(self):
        from unittest.mock import Mock

        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            self.skipTest("optional MQTT")
        with (
            patch.object(mqtt.Client, "connect"),
            patch.object(mqtt.Client, "loop", return_value=1),
            patch.object(self.client, "token", return_value="test"),
        ):
            with self.assertRaisesRegex(yoto.Stop, "disconnected"):
                adapters.listen(self.db, self.client, "fake", Mock())

    def test_limits(self):
        self.cfg["archive_mb"] = 0
        with self.assertRaises(OSError):
            self.ingest()
        self.assertFalse(self.rows())
        self.assertFalse(list(self.folder.iterdir()))

    def test_shortcut(self):
        import shortcut

        with (
            patch.dict(
                os.environ,
                SHORTCUTS=str(self.root),
                VOICE_HOME=str(self.home),
                VOICE_PRIVATE=str(self.root / "private"),
            ),
            patch("sys.argv", []),
            patch("shortcut.print", create=True),
            patch("adapters.sync", return_value=dict(tracks=1, held=0)),
        ):
            shortcut.run()
            result = self.root / "voice-result.txt"
            self.assertIn("1 new", result.read_text())
            self.assertFalse(self.path.exists())
            shortcut.run()
            self.assertIn("failed", result.read_text())

    def test_create_guard(self):
        self.ingest()
        core.put(self.db, "creating", True)
        with self.assertRaises(yoto.Stop):
            self.run_sync()
        self.assertEqual(self.posts, 0)

    def test_setup(self):
        home = self.root / "mobile"
        with (
            patch.dict(
                os.environ,
                VOICE_HOME=str(home),
                VOICE_PRIVATE=str(self.root / "private"),
            ),
            patch("sys.argv", ["voice", "setup"]),
            patch(
                "builtins.input",
                side_effect=["Group", "test", "mdy", "Grandpa", "Pop", ""],
            ),
        ):
            voice.main()
        self.assertEqual(
            json.loads((home / "config.json").read_text())["people"], {"Grandpa": "Pop"}
        )

    def test_unauthorized(self):
        from email.message import Message
        from urllib.error import HTTPError

        with (
            patch.object(self.client, "token", side_effect=["first", "second"]),
            patch(
                "yoto.send",
                side_effect=[
                    HTTPError("https://example.invalid", 401, "", Message(), None),
                    dict(cards=[]),
                ],
            ) as send,
        ):
            self.assertEqual(self.client.call("/content/mine"), dict(cards=[]))
            self.assertEqual(send.call_args.args[3]["Authorization"], "Bearer second")

    def test_bad_crc(self):
        with zipfile.ZipFile(self.path, "w") as z:
            z.writestr("_chat.txt", line())
            z.writestr("a.opus", "synthetic")
        self.path.write_bytes(
            self.path.read_bytes().replace(b"synthetic", b"corrupted")
        )
        with self.assertRaises(zipfile.BadZipFile):
            self.ingest()
        self.assertFalse(self.rows())
        self.assertFalse(list(self.folder.iterdir()))

    def test_empty_selection_safe(self):
        self.ingest()
        self.run_sync()
        self.db.execute("update notes set excluded=1")
        with self.assertRaises(yoto.Stop):
            self.run_sync()
        self.assertEqual(self.posts, 1)

    def test_everyone(self):
        cfg = self.root / "everyone.json"
        with patch("builtins.input", side_effect=["My playlist", "test", "dmy", ""]):
            voice.setup(self.root, cfg)
        self.cfg = json.loads(cfg.read_text())
        self.make(
            line() + line("b.ogg", sender="New member"), **{"a.opus": "A", "b.ogg": "B"}
        )
        self.assertEqual(self.ingest()["new"], 2)
        self.run_sync()
        self.assertEqual(self.cards[0]["title"], "My playlist")

    def test_progress(self):
        import io

        with patch("sys.stderr", new_callable=io.StringIO) as log:
            self.ingest()
            self.run_sync()
            self.run_sync()
        text = log.getvalue()
        for stage in [
            "Checking ZIP",
            "Scanning chat",
            "Recording 1/1",
            "Uploading 9 bytes",
            "transcoding",
            "Creating playlist",
            "Sync complete",
        ]:
            self.assertIn(stage, text)
        self.assertEqual(text.count("Uploading 9 bytes"), 1)
        for private in ["Grandpa", "a.opus", "https://", "Pop", "synthetic"]:
            self.assertNotIn(private, text)

    def test_partial_publish(self):
        self.ingest()
        self.run_sync()
        self.make(line("b.ogg", 18), **{"b.ogg": "B"})
        self.ingest()
        original = self.api

        def pending(path, body=None):
            if "transcoded" in path:
                return {}
            return original(path, body)

        with (
            patch.object(self, "api", side_effect=pending),
            patch("yoto.time.sleep") as sleep,
        ):
            self.assertEqual(self.run_sync(), dict(tracks=1, held=0, pending=1))
            self.assertEqual(sleep.call_count, 29)
            sleep.reset_mock()
            self.assertEqual(self.run_sync()["pending"], 1)
            sleep.assert_not_called()
        self.assertEqual(self.posts, 1)
        self.assertEqual(self.run_sync()["tracks"], 2)
        self.assertEqual(self.puts, 2)
        self.assertEqual(self.posts, 2)

    def test_first_publish_with_pending(self):
        self.make(line() + line("b.ogg", 18), **{"a.opus": "A", "b.ogg": "B"})
        self.ingest()
        self.db.execute(
            "update notes set upload='waiting',stage='transcoding' where id=2"
        )
        original = self.api

        def pending(path, body=None):
            if "/waiting/" in path:
                return {}
            return original(path, body)

        with patch.object(self, "api", side_effect=pending):
            self.assertEqual(self.run_sync(), dict(tracks=1, held=0, pending=1))
        self.assertEqual(core.get(self.db, "card"), "ours")
        self.assertEqual(self.run_sync()["tracks"], 2)
        self.assertEqual(self.puts, 1)

    def test_recover_deleted(self):
        self.ingest()
        self.run_sync()
        old = core.get(self.db, "marker")
        self.make(line("b.ogg", 18), **{"b.ogg": "B"})
        self.ingest()
        self.db.execute(
            "update notes set upload='waiting', stage='transcoding' where id=2"
        )
        self.cards = []
        original = self.api

        def pending(path, body=None):
            if "/waiting/" in path:
                return {}
            return original(path, body)

        with (
            patch.object(self.client, "call", side_effect=pending),
            patch("yoto.send") as send,
        ):
            voice.forget_deleted_playlist(self.db, self.client)
            self.assertEqual(
                yoto.sync(self.db, self.folder, self.client, self.cfg)["pending"], 1
            )
            send.assert_not_called()
        self.assertNotEqual(core.get(self.db, "marker"), old)
        self.assertEqual(self.posts, 2)
        self.assertEqual(len(core.get(self.db, "published")), 1)
        self.assertEqual(
            self.db.execute("select upload from notes where id=2").fetchone()[0],
            "waiting",
        )

    def test_recovery_refuses_existing_or_ambiguous(self):
        self.ingest()
        self.run_sync()
        before = list(self.db.execute("select * from settings"))
        cards: list | None
        for cards in [
            [dict(cardId="ours")],
            [dict(self.cards[0], cardId="another")],
            None,
            [{}],
        ]:
            with patch.object(self.client, "call", return_value=dict(cards=cards)):
                with self.assertRaises(yoto.Stop):
                    voice.forget_deleted_playlist(self.db, self.client)
            self.assertEqual(before, list(self.db.execute("select * from settings")))

    def test_existing_upload_fallback(self):
        from email.message import Message
        from urllib.error import HTTPError

        self.ingest()
        self.db.execute("update notes set upload='existing',stage='transcoding'")
        original = self.api
        checks = []

        def check(path, body=None):
            if "/existing/" in path:
                checks.append(path)
                if path.endswith("true"):
                    raise HTTPError("https://example.invalid", 404, "", Message(), None)
                return original(path.replace("false", "true"))
            return original(path, body)

        with patch.object(self, "api", side_effect=check):
            self.assertEqual(self.run_sync()["tracks"], 1)
            self.run_sync()
        self.assertEqual(
            checks,
            [
                "/media/upload/existing/transcoded?loudnorm=" + mode
                for mode in ("true", "false")
            ],
        )
        self.assertEqual(self.puts, 0)
        self.assertEqual(self.posts, 1)

    def test_sanitized_transcode_status(self):
        self.assertEqual(
            yoto.transcode_summary({}, {"status": "FAILED", "message": "secret"}),
            "status failed · no audio hash",
        )
        self.assertEqual(
            yoto.transcode_summary({"error": "secret"}, {}), "service reported an error"
        )
        self.assertEqual(
            yoto.transcode_summary({}, {"state": "private"}), "no audio hash"
        )

    def test_explicit_error_retains_upload_and_playlist(self):
        import io

        self.ingest()
        self.run_sync()
        self.make(line("b.ogg", 18), **{"b.ogg": "B"})
        self.ingest()
        self.db.execute(
            "update notes set upload='waiting',stage='transcoding' where id=2"
        )
        original = self.api

        def failed(path, body=None):
            if "/waiting/" in path:
                return dict(
                    transcode=dict(
                        error=dict(
                            message="private too short https://secret.invalid", code=422
                        )
                    )
                )
            return original(path, body)

        with (
            patch.object(self, "api", side_effect=failed),
            patch("sys.stderr", new_callable=io.StringIO) as log,
        ):
            self.assertEqual(
                self.run_sync(), dict(tracks=1, held=0, pending=0, errors=1)
            )
        self.assertIn("duration · code 422", log.getvalue())
        self.assertNotIn("private", log.getvalue())
        self.assertNotIn("secret", log.getvalue())
        self.assertEqual(
            tuple(
                self.db.execute("select stage,upload from notes where id=2").fetchone()
            ),
            ("error", "waiting"),
        )
        self.assertEqual(self.posts, 1)
        self.assertEqual(self.run_sync()["tracks"], 2)
        self.assertEqual(self.puts, 1)

    def test_error_shapes(self):
        self.assertIsNone(yoto.transcode_error({}, {"status": "processing"}))
        self.assertEqual(
            yoto.transcode_error({"error": True}, {}), "service error · unclassified"
        )
        self.assertEqual(
            yoto.transcode_error({"errors": ["UNSUPPORTED_CODEC"]}, {}),
            "service error · audio format · filtered terms: unsupported codec",
        )
        self.assertEqual(
            yoto.transcode_error({}, {"status": "failed", "message": "NoSuchKey"}),
            "service error · missing or expired",
        )

    def test_error_evidence(self):
        for message, label, fragment in [
            ("Task timed out after 30 seconds", "timeout", "after 30 seconds"),
            ("Request timeout after 30s", "timeout", "after 30 s"),
            (
                "Could not determine duration",
                "duration unreadable",
                "not determine duration",
            ),
            (
                "Minimum duration is 15 seconds",
                "duration",
                "minimum duration is 15 seconds",
            ),
            ("retry in 5 seconds", "unclassified", "retry in 5 seconds"),
            (
                "ffprobe failed to read audio duration",
                "media processor",
                "audio duration",
            ),
        ]:
            result = yoto.transcode_error({"error": message}, {})
            self.assertIn("service error · " + label + " ·", result)
            self.assertIn(fragment, result)

    def test_error_evidence_privacy(self):
        text = "https://invalid.example/path?secret=1234 Bearer private_token /folder/recording.mp3 987654321 chat@example.com"
        self.assertEqual(yoto.error_evidence(text.lower()), "")

    def test_converted_no_normalization_resume(self):
        self.ingest()
        self.db.execute("update notes set upload='old',stage='error'")
        row = self.rows()[0]
        output = self.folder / (row["sha"] + ".fallback.mp3")
        output.write_bytes(b"synthetic mp3")
        with (
            patch.dict(
                os.environ,
                VOICE_HOME=str(self.home),
                VOICE_PRIVATE=str(self.root / "private"),
            ),
            patch("sys.argv", ["voice.py", "converted", "1", "--no-loudnorm"]),
            patch(
                "yoto.Client.call",
                side_effect=[self.api("uploadUrl"), URLError("lost")],
            ) as call,
            patch("yoto.send") as send,
        ):
            with self.assertRaises(URLError):
                voice.main()
            self.assertTrue(call.call_args.args[0].endswith("loudnorm=false"))
            send.assert_called_once()
        original = self.api

        def resume(path, body=None):
            if "transcoded" in path:
                self.assertEqual(path, "/media/upload/u/transcoded?loudnorm=false")
                return original(path.replace("false", "true"))
            return original(path, body)

        with patch.object(self, "api", side_effect=resume):
            self.assertEqual(self.run_sync()["tracks"], 1)
        self.assertEqual(self.puts, 0)
        self.assertTrue(self.cfg["loudnorm"])

    def test_ffmpeg_metadata_is_not_format_failure(self):
        msg = (
            "Non-zero exit code from ffmpeg data duration codec mp3 format mp3 "
            + ("stream input " * 45)
            + "Error initializing filter loudnorm"
        )
        label = yoto.transcode_error({"error": msg}, {})
        self.assertIn("loudnorm filter error", label)
        self.assertIn("non zero exit code", label)
        self.assertIn("initializing filter loudnorm", label)

    def remove_ids(self, *ids, confirm=True, deleted=False):
        from argparse import Namespace

        with patch.object(self.client, "call", side_effect=self.api):
            voice.purge(
                self.db,
                self.folder,
                self.client,
                self.cfg,
                lambda: None,
                Namespace(ids=ids, confirm=confirm, playlist_deleted=deleted),
            )

    def test_purge_and_reimport(self):
        self.make(line() + line("b.ogg", 18), **{"a.opus": "A", "b.ogg": "B"})
        self.ingest()
        self.run_sync()
        row = self.db.execute("select * from notes where id=2").fetchone()
        fallback = self.folder / (row["sha"] + ".fallback.mp3")
        fallback.write_bytes(b"mp3")
        self.remove_ids(2, confirm=False)
        self.assertEqual(len(self.rows()), 2)
        with self.assertRaises(yoto.Stop):
            self.remove_ids(2, 99)
        self.remove_ids(2)
        self.assertEqual(self.posts, 2)
        self.assertFalse(fallback.exists())
        self.assertFalse(core.audio(self.folder, row).exists())
        self.assertIsNone(core.get(self.db, "normalize:2"))
        self.assertEqual(len(core.get(self.db, "published")), 1)
        self.make(
            line("renamed.mp3") + line("c.opus"), **{"renamed.mp3": "B", "c.opus": "C"}
        )
        self.assertEqual(self.ingest()["ignored"], 1)
        self.assertEqual([r["id"] for r in self.rows()], [1, 3])
        self.assertFalse(core.audio(self.folder, row).exists())

    def test_last_purge_requires_verified_deletion(self):
        self.ingest()
        self.run_sync()
        with self.assertRaises(yoto.Stop):
            self.remove_ids(1)
        with self.assertRaises(yoto.Stop):
            self.remove_ids(1, deleted=True)
        self.assertEqual(len(self.rows()), 1)
        self.cards = []
        self.remove_ids(1, deleted=True)
        self.assertFalse(self.rows())
        self.assertFalse(core.get(self.db, "card"))
        self.assertEqual(self.ingest()["ignored"], 1)

    def test_failed_purge_keeps_archive(self):
        self.make(line() + line("b.ogg", 18), **{"a.opus": "A", "b.ogg": "B"})
        self.ingest()
        self.run_sync()
        self.cards[0]["cardId"] = "other"
        with self.assertRaises(yoto.Stop):
            self.remove_ids(1)
        self.assertEqual(len(list(self.folder.iterdir())), 2)
        self.assertEqual(self.db.execute("select count(*) from notes").fetchone()[0], 2)

    def test_local_purge(self):
        self.ingest()
        self.remove_ids(1)
        self.assertFalse(self.rows())
        self.assertEqual(self.posts, 0)

    def test_purge_does_not_publish_staged_audio(self):
        self.make(line() + line("b.ogg", 18), **{"a.opus": "A", "b.ogg": "B"})
        self.ingest()
        self.run_sync()
        self.make(line("c.opus"), **{"c.opus": "C"})
        self.ingest()
        with self.assertRaisesRegex(yoto.Stop, "queued"):
            self.remove_ids(1)
        self.assertEqual(self.posts, 1)
        self.assertEqual(len(self.rows()), 3)

    def test_check_voice_copies(self):
        import io

        import shortcut

        self.ingest()
        self.remove_ids(1)
        self.make(line("b.ogg"), **{"b.ogg": "B"})
        self.ingest()
        self.path = self.root / "voice-2.zip"
        self.make(
            line() + line("b.ogg") + line("c.opus"),
            **{"a.opus": "synthetic", "b.ogg": "B", "c.opus": "C", "no.ogg": "?"},
        )
        with (
            patch.dict(os.environ, VOICE_HOME=str(self.home)),
            patch("sys.stdout", new_callable=io.StringIO) as log,
        ):
            shortcut.documents_mode(self.root, True)
        self.assertIn(
            "new 1 · already archived 1 · previously purged 1", log.getvalue()
        )
        self.assertIn("unmatched 1", log.getvalue())
        self.assertNotIn("Grandpa", log.getvalue())
        self.assertEqual(len(self.rows()), 1)
        self.assertTrue(self.path.exists())

    def test_url_inbox(self):
        import shortcut

        folder = self.root / "YotoInbox"
        folder.mkdir()
        with (
            patch.dict(
                os.environ,
                VOICE_HOME=str(self.home),
                VOICE_PRIVATE=str(self.root / "private"),
            ),
            patch("voice.sync", return_value={"tracks": 1}) as sync,
        ):
            with self.assertRaises(yoto.Stop):
                shortcut.documents_mode(self.root, False)
            self.path = folder / "Example group.zip"
            self.make(line("new.opus"), **{"new.opus": "new"})
            extra = folder / "second.zip"
            extra.write_bytes(b"bad")
            with self.assertRaises(yoto.Stop):
                shortcut.documents_mode(self.root, False)
            extra.unlink()
            shortcut.documents_mode(self.root, False)
            sync.assert_called_once()
            self.assertFalse(self.path.exists())
            self.assertTrue((self.root / "voice.zip").exists())
            self.make("unparsed")
            with self.assertRaises(yoto.Stop):
                shortcut.documents_mode(self.root, False)
            self.assertTrue(self.path.exists())
