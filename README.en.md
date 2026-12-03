<img src="static/art/icon-256.png" width="84" align="right" alt="Danmist">

# Danmist (雾幕)

[简体中文](README.md) | **English**

[![Release](https://img.shields.io/github/v/release/xShadowMoon/Danmist?label=Download)](https://github.com/xShadowMoon/Danmist/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A local-first live-stream danmaku workbench, jukebox, and OBS browser-source suite for **Bilibili Live** (and multi-platform) streamers.
Everything runs locally on your PC — no cloud server required, automatic local stream archiving, and zero telemetry.

![Main dashboard](docs/screenshots/01-dashboard.webp)

---

## Quick Start (Windows)

### Option 1: Installer (Recommended)

1. Download `Danmist-Setup-vX.Y.Z.exe` from [Releases](https://github.com/xShadowMoon/Danmist/releases/latest).
2. Double-click to install (defaults to `%LOCALAPPDATA%\Programs\Danmist`, no admin rights required; if Windows SmartScreen warns about an unsigned publisher, click **More info → Run anyway**).
3. Launch **Danmist**, select your platform and live room ID in the onboarding card, and you are ready to stream.

### Option 2: Portable Zip

1. Download `Danmist-vX.Y.Z-windows-x64.zip` (bundled with embedded Python — nothing else to install).
2. Extract to a dedicated folder (do not run from inside the zip archive).
3. Double-click `Danmist.exe` (or `start.bat`). Run `demo.bat` to preview with simulated live events.

> **Preventing masked viewer names on Bilibili**: click the avatar next to the chat input and scan the QR code with a Bilibili account (a secondary account is recommended), or configure Bilibili OpenLive (`auth_code`) in [the English guide](docs/en/guide.md).

---

## OBS Browser Sources

1. Click **OBS 弹幕** in the top bar to open the visual overlay configurator (`/obs-setup`).
2. Customize the style (6 built-in themes + 10 open-source fonts), size, and colors with live preview.
3. Copy the generated URL into an OBS **Browser** source (the same flow applies to `/obs-songs`, `/obs-music`, and `/obs-lyrics`).

---

## Key Features

- **Desktop Client Experience**: native `Danmist.exe` launcher with theme-synced dark titlebar, system tray, window pin, **transparent click-through floating danmaku overlay for gaming**, and global hotkeys (`Ctrl+Alt+P` popout, `Ctrl+Alt+T` click-through, `Ctrl+Alt+N` next song, `Ctrl+Alt+M` toggle TTS).
- **Live Monitoring & Moderation**: danmaku, Super Chat countdowns, gift/guard combos & rankings, viewer profiles/notes, moderator mute/unmute, keyword auto-replies, optional bot thank-you messages for gifts, custom emotes synced to OBS, and anti-spam scheduled announcements.
- **Songbook & Jukebox**: manage sing-along queues or let viewers auto-play songs via NetEase Cloud Music / QQ Music with built-in WebView2 login, song/artist/user blacklists, vote-to-skip, guard/gift priority queuing, and OBS toast notifications.
- **Text-to-Speech**: built-in Windows SAPI voices plus optional local GPT-SoVITS custom AI voices.
- **Archiving & Sharing**: automatic per-stream archives, revenue summaries, backup/restore, read-only public links, and revocable moderator links.

<details>
<summary>More screenshots</summary>

![Dark mode](docs/screenshots/02-dark.webp)
![Viewer card](docs/screenshots/03-viewer-card.webp)
![Stream history](docs/screenshots/04-history.webp)
![OBS setup](docs/screenshots/06-obs-setup.webp)
![OBS danmaku styles](docs/screenshots/07-obs-styles.webp)
![OBS song list styles](docs/screenshots/08-obs-songs.webp)

</details>

---

## Documentation

- [Configuration, Source Build, AI Voices & FAQ (English)](docs/en/guide.md)
- [中文进阶文档目录](docs/zh/configuration.md)
- [Contributing & Commit Guidelines](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

---

## Disclaimer & License

- Danmist is an unofficial third-party tool and is not affiliated with Bilibili. Using account logins or room management features is at your own risk.
- Released under the [MIT License](LICENSE). Bundled [`third_party/blivedm`](third_party/blivedm) retains its original MIT license by xfgryujk; fonts in `static/fonts/` use SIL OFL 1.1 (see [`static/fonts/LICENSES.txt`](static/fonts/LICENSES.txt)).
