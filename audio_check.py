"""Conservative local silence screening. No conversion, no saved PCM or audio logs."""

import os
import re
import sys
import tempfile
from pathlib import Path


def mobile():
    return "SHORTCUTS" in os.environ or sys.platform == "ios"


def _measure(args):
    if mobile():
        # a-Shell maps os.system to ios_system. Only allow fixed options and
        # app-generated absolute paths, never names from the WhatsApp ZIP.
        if not all(re.fullmatch(r"[a-zA-Z0-9_./:=,-]+", arg) for arg in args):
            return False
        return os.system(" ".join(args)) == 0
    import subprocess

    try:
        return (
            subprocess.run(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
            ).returncode
            == 0
        )
    except subprocess.TimeoutExpired:
        return False


def silent(path: Path) -> bool | None:
    """True only for a complete decode with a cumulative peak <= -80 dBFS."""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "peak.txt"
            if not re.fullmatch(r"[a-zA-Z0-9_./-]+", str(report)):
                return None
            filters = (
                "astats=metadata=1:reset=0:measure_perchannel=none:measure_overall=Peak_level,"
                "ametadata=mode=print:key=lavfi.astats.Overall.Peak_level:file="
                + str(report)
            )
            args = [
                "ffmpeg",
                "-v",
                "quiet",
                "-nostats",
                "-nostdin",
                "-xerror",
                "-threads",
                "1",
                "-filter_threads",
                "1",
                "-format_whitelist",
                "ogg,mp3,wav,aac,mov,flac,amr,matroska,webm",
                "-protocol_whitelist",
                "file",
                "-i",
                str(path.resolve()),
                "-map",
                "0:a:0",
                "-t",
                "301",
                "-vn",
                "-af",
                filters,
                "-f",
                "null",
                "-",
            ]
            if not _measure(args):
                return None
            # Ignore a capped analysis. Never decide from a silent introduction.
            with report.open("rb") as f:
                f.seek(max(0, report.stat().st_size - 1024))
                tail = f.read(1024)
            match = re.search(
                rb"pts_time:([0-9.]+)\s+lavfi\.astats\.Overall\.Peak_level=(-inf|-?[0-9.]+)\s*\Z",
                tail,
            )
            if not match or float(match[1]) >= 300:
                return None
            return float(match[2]) <= -80
    except (OSError, ValueError, NotImplementedError):
        return None


def self_test():
    """Test the local decoder and filter without touching any recordings."""
    import wave

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "test.wav"
        for frame, expected in [(b"\x00\x00" * 2, True), (b"\x00\x10\x00\xf0", False)]:
            with wave.open(str(path), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", ""))
                stream.writeframes(frame * 4000)
            if silent(path) is not expected:
                return False
    return True
