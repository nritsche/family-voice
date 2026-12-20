"""One-shot execution adapters."""

import os
import shutil
import sys
from pathlib import Path

from core import ingest
from yoto import Stop, sync


def ios(db, folder, client, cfg):
    inbox = Path(os.environ["SHORTCUTS"]) / "voice.zip"
    counts = ingest(db, folder, inbox, cfg)
    result = sync(db, folder, client, cfg)
    inbox.unlink()
    return {**counts, **result}


def linux(folder, cfg, heavy=False):
    if sys.platform != "linux":
        raise Stop("Linux only")
    fields = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, val = line.split(":")
        fields[key] = int(val.split()[0])
    if (
        fields["MemAvailable"] < (180 if heavy else 96) * 1024
        or os.getloadavg()[0] > (0.35 if heavy else 0.75)
        or shutil.disk_usage(folder).free < (cfg["reserve_mb"] + 100) * 1000000
    ):
        raise Stop("Deferred for memory, load or disk headroom")


def ffmpeg(path, folder, cfg):
    import subprocess

    linux(folder, cfg, True)
    result = folder / ".converted.mp3"
    args = [
        "ffmpeg",
        "-v",
        "quiet",
        "-nostdin",
        "-y",
        "-threads",
        "1",
        "-format_whitelist",
        "ogg,mp3,wav,aac,mov,flac,amr,matroska,webm",
        "-protocol_whitelist",
        "file",
        "-i",
        str(path),
        "-vn",
        "-ar",
        "24000",
        "-filter_threads",
        "1",
        "-threads",
        "1",
        "-ac",
        "1",
        "-b:a",
        "96k",
        "-t",
        "3602",
    ]
    if cfg.get("local_normalize"):
        args += ["-af", "dynaudnorm=f=150:g=7"]
    subprocess.run(args + [str(result)], check=True, timeout=600)
    return result


def listen(db, client, device, guard):
    """Bounded Linux observation window. Never issue playback commands."""
    import json
    import re
    import ssl
    import time

    import paho.mqtt.client as mqtt

    from core import observe

    if sys.platform != "linux" or not re.fullmatch(r"[a-zA-Z0-9_-]+", device):
        raise Stop("Check Linux and device ID")
    guard()
    broker = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="DASH" + device,
        transport="websockets",
    )
    context = ssl.create_default_context()
    context.set_alpn_protocols(["x-amzn-mqtt-ca"])
    broker.tls_set_context(context)
    broker.ws_set_options(path="/mqtt")
    broker.username_pw_set(
        device + "?x-amz-customauthorizer-name=PublicJWTAuthorizer", client.token()
    )
    topic = f"device/{device}/data/events"

    def connected(conn, userdata, flags, reason, properties):
        if reason.is_failure:
            raise Stop("MQTT denied")
        conn.subscribe(topic)
        conn.publish(f"device/{device}/command/events/request", "{}", qos=1)

    def message(conn, userdata, msg):
        if msg.topic == topic and not msg.retain and len(msg.payload) < 65536:
            event = json.loads(msg.payload)
            if isinstance(event, dict):
                observe(db, event)

    broker.on_connect = connected
    broker.on_message = message
    broker.connect("aqrphjqbp3u2z-ats.iot.eu-west-2.amazonaws.com", 443, 300)
    until = time.monotonic() + 240
    try:
        while time.monotonic() < until:
            guard()
            if broker.loop(timeout=2) != mqtt.MQTT_ERR_SUCCESS:
                raise Stop("MQTT disconnected")
    finally:
        broker.disconnect()
