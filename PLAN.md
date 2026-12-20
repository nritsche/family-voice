# Implementation and issue queue

Base [vidhimehta/family-voice-card](https://github.com/vidhimehta/family-voice-card) at 83a54f0 (MIT). Replace Telegram polling, cloud storage, webhook, latest-per-person slots and Pillow. Adapt its PKCE parameters, upload sequence, card builder and pixel art.

1. Bound ZIP work, parse exports, archive by digest, persist atomic checkpoints.
2. Authenticate across app switches, transcode sequentially and reconcile one marked playlist.
3. Add CLI, restore, iOS handoff, optional Linux controls and playback observations.
4. Exercise synthetic failure paths and package with checks.
5. Open acceptance issues in HARDWARE.md after local validation. GitHub fork API returned 403 so backlog lives here.

## Release checklist

- [x] Run synthetic tests, Ruff, mypy, dependency audit and user-unit syntax validation locally.
- [ ] Create the hosted fork under the owner's GitHub account. Import the bundle with git clone, rename its local origin to bundle, add the new fork as origin and push main normally. Stop if branch protections reject it.
- [ ] Enable Actions on the fork. After the first successful checks, require pull requests and the verify and audit jobs for main. Do not push further work directly to main.
- [ ] Track the remaining acceptance items in HARDWARE.md. No live credentials or devices were used for this build.
