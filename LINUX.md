# Linux and optional Raspberry Pi

Use a normal unprivileged user. No Docker, listener port, remote ingestion, cron job, boot service or DNS changes. Transfer an export through existing trusted private storage. A Pi deployment replaces the iPhone as the single writer. Stop using the iPhone Shortcut before migrating via backup. Keep the inactive backup safe.

## Before installation

On a Pi-hole host, first run these read-only checks during representative traffic. Repeat at peak. If tools are missing use the Pi-hole dashboard and an existing LAN DNS client. Avoid installing diagnostic packages on a busy resolver.

```sh
uname -m
cat /etc/os-release
cat /proc/device-tree/model
python3 -c 'import sys,sqlite3,ssl,fcntl; print(sys.version,sqlite3.sqlite_version,ssl.OPENSSL_VERSION)'
free -m
df -h "$HOME"
uptime
vmstat 2 6
pihole status
dig @127.0.0.1 example.org +tries=1 +time=2 +stats
systemctl --user status
cat /sys/fs/cgroup/cgroup.controllers
```

Record DNS response codes and latency over at least 20 queries on the LAN, free memory, swap activity, load and FTL health. Keep query logs private. Stop if anything is unknown or unhealthy. Require maintained Linux with Python 3.10+, working TLS trust, at least 96 MiB MemAvailable, no swap pressure, one-minute load ≤0.75, sufficient disk for export, archive and backup plus reserve, and functioning CPU/memory cgroups for the unit. Do not upgrade the OS or change boot settings for this project. ARMv6 on a Pi 1 is unconfirmed. The core uses only system Python and its bundled modules. No native wheels are required. If the checks fail, keep using the phone.

## Staging and manual use

After baseline checks, unpack the source as ~/family-voice. Do not activate any service yet.

```sh
cd ~/family-voice
python3 voice.py doctor
python3 voice.py setup
```

For a migration, replace setup with `python3 voice.py restore /private/path/backup.zip`. State defaults to ~/.local/share/familyvoice, credentials to ~/.config/familyvoice. VOICE_HOME and VOICE_PRIVATE can override these for CLI use. Keep them separate. Edit config.json in the data directory. Set pi to true, convert to false, reserve_mb to at least 300 and adjust archive_mb and zip_mb to fit actual disk. Check space for the staged ZIP separately. Run `python3 voice.py preflight` repeatedly under typical load. It checks memory, one-minute load and free space above reserve plus 100 MB. The operator must also check DNS performance and cgroup enforcement. Failed preflight must halt installation.

Use the same public client and redirect described in [iPhone setup](IPHONE.md). Run auth on the Pi, open the URL in a trusted browser, paste the full failed loopback URL at the Pi's finish prompt over your existing private terminal. No port forwarding is required.

```sh
python3 voice.py auth
python3 voice.py finish
nice -n 19 ionice -c 3 python3 voice.py import /private/path/export.zip --dry-run
nice -n 19 ionice -c 3 python3 voice.py import /private/path/export.zip --local
python3 voice.py list
```

Run only one job. Monitor FTL, memory and the same DNS sample before, during and after a tiny trial. Stop immediately for timeouts, failures, swap activity or sustained latency regression. Check archive and backup disk budgets before each batch. Pi mode rechecks resources between files and tracks. Long individual transfers may continue until their timeout. Never run conversion on an unverified Pi. Remove the manually supplied export after successful sync and backup.

## Optional systemd user unit

Only after adequate headroom has been established and both memory and CPU controllers are available to the user manager, install the one-shot **sync** unit. It publishes locally queued files. Keep the default paths and use system Python. Validate with the target's systemd first.

```sh
systemd-analyze --user verify deploy/familyvoice.service
mkdir -p ~/.config/systemd/user
install -m 0644 deploy/familyvoice.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user show familyvoice.service -p CPUQuotaPerSecUSec -p MemoryHigh -p MemoryMax -p TasksMax
```

Verify 20% of one CPU, 56/80 MiB soft/hard memory limits and eight tasks. If delegation is absent or uncertain, remove the unit. When safe, run `systemctl --user start familyvoice.service` once. Check `systemctl --user status familyvoice.service` and DNS performance. It exits after sync. No enable or linger step. Repeat a failed run after the cause clears. A busy host may never qualify.

## Optional features on suitable Linux machines

- Conversion requires an OS-provided FFmpeg for the actual architecture. Set convert to true only where needed. Optional local_normalize uses dynaudnorm. Set loudnorm to false to avoid double processing. Conversion defers below 180 MiB available or above 0.35 load. Originals remain intact. Conversion is sequential and single-threaded with a ten-minute timeout. Use the iPhone fallback or a stronger Linux machine if unsupported.
- Manual corrections need no MQTT permissions. For optional position observation on a verified Linux machine install pure-Python paho-mqtt 2.1.0 in a private virtual environment. Check SSL, WebSockets and compatibility locally before use. Add family:devices:control to your own client and repeat `python3 voice.py auth --monitor` and finish. This broad scope permits control and makes the app unverified. Use only on a trusted device. Run `python3 voice.py listen DEVICE_ID` in the environment with your own player ID. It requests [event reports](https://yoto.dev/players-mqtt/connecting-to-players/) over outbound WSS and holds the single-writer lock for up to four minutes of observation. No automatic reconnect. Alternatively pipe a finite series of one-line events JSON payloads from a trusted source into `python3 voice.py observe`. Only matching card, chapter, track and title update position. No heard inference. Reauthorize without --monitor and revoke the earlier grant when finished.

## Rollback

Stop the job with Ctrl-C or `systemctl --user stop familyvoice.service`. If installed, remove only ~/.config/systemd/user/familyvoice.service and run `systemctl --user daemon-reload`. Check baseline DNS and FTL health again. Create and verify a protected backup. Revoke Yoto authorization in the account, remove the project's credential directory, then remove the code directory and optional dedicated virtual environment. After verifying migration, remove the state folder, any custom archive and temporary ZIPs if no longer needed. Unlink or remove the dedicated playlist separately in Yoto if desired. Pi-hole needs no configuration rollback.
