# Family Voice for Yoto

Turn WhatsApp voice notes into chapters on a Yoto Make Your Own card. Grandma can send a bedtime story or a birthday greeting in the family group she already uses. Only the person managing the card needs to set anything up.

**[Set up on iPhone →](IPHONE.md)** · [Download ZIP](https://codeload.github.com/nritsche/family-voice/zip/refs/heads/main) · [Linux and Raspberry Pi](LINUX.md)

## How it works

1. **Family members send voice notes** in your existing WhatsApp group.
2. **You choose when to update the card.** Tap the group name → **Export Chat** → **Attach Media** → **Send to Yoto**.
3. **Family Voice updates one playlist.** Link it to your card once in the Yoto app. Each recording gets a chapter with a sender name, date and pixel icon.

Your iPhone runs the import while a-Shell is open. You need internet access for Yoto, a free Yoto developer registration and a one-time Shortcut setup. No server, second number, WhatsApp bot or paid subscription is required.

## Before you share a chat

- **Choose a group whose audio is safe for your child.** Ask participants first. The Shortcut can publish every matching audio attachment, including music. It cannot verify the group. You can limit senders during setup.
- **The export stays on your phone** when you use the local inbox. Yoto receives selected audio and playlist details, including display names. Protect the original recordings and any backups.
- **Repeat exports are fine.** Identical audio is skipped. Deleting a message in WhatsApp leaves its archived copy and playlist entry intact. [Remove a recording](IPHONE.md#remove-test-recordings).
- **Listening status is manual.** Oldest unheard comes first by default. Once you mark everything heard, newest comes first. The player controls resume and caching.

## Help and project status

[Fix a stuck import](IPHONE.md#troubleshooting) · [Back up your recordings](IPHONE.md#maintenance) · [Commands and settings](REFERENCE.md) · [Device checklist](HARDWARE.md)

Independent community project, unaffiliated with Yoto or WhatsApp. An iPhone user has tested the Share Sheet, real Yoto uploads, playlist updates and the local silence and notification self-test. Physical player behavior and Raspberry Pi 1 compatibility still need verification. Automated tests use synthetic data and mocked APIs.

For help, share the step that failed and a redacted error. Keep chat exports, recordings, names, sign-in links and credentials private.

[MIT license](LICENSE) · Based on [vidhimehta/family-voice-card](https://github.com/vidhimehta/family-voice-card) · [Development](AGENTS.md) · [Design and upstream credits](PLAN.md)

[![CI](https://github.com/nritsche/family-voice/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/nritsche/family-voice/actions/workflows/check.yml)
![Local statement coverage](https://img.shields.io/badge/coverage-86%25-brightgreen)
