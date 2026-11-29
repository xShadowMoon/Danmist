# Danmist Guide (English)

[Back to README](../../README.en.md) · [Contributing](../../CONTRIBUTING.md)

---

## Running from Source (Windows / macOS / Linux)

Requires Python 3.11+:

```sh
git clone https://github.com/xShadowMoon/Danmist.git
cd Danmist
pip install -r requirements.txt
cp config.example.json config.json   # set "room" to your live room ID
python server.py                     # open http://127.0.0.1:8373
```

Run simulated demo mode without connecting to a live room:

```sh
python server.py --demo --port 8375
```

---

## Configuration (`config.json`)

All fields except `room` are optional; CLI flags override `config.json` (`python server.py --help`).

| Key | Description |
| --- | --- |
| `room` | Target live room ID. |
| `anchor_name` | Streamer display name for room switcher. |
| `port`, `host` | Bind address, default `127.0.0.1:8373`. |
| `open` | Desktop open mode: `app` (native WebView2 window) or `web` (browser). |
| `close` | Close button behavior: `ask`, `tray`, or `quit`. |
| `lan` | Set `true` to allow devices on the same Wi-Fi to connect. |
| `login_file` | Bilibili cookie file for room connection, default `data/bili-login.json`. |
| `open_live` | Optional Bilibili OpenLive credentials (`access_key_id`, `access_key_secret`, `app_id`, `auth_code`) for official cookie-free room connection. |
| `public_url` | Public URL if hosted behind a reverse proxy or tunnel. |
| `discord_webhook` | Optional Discord webhook for disconnect alerts and daily health summaries. |
| `update_check` | Daily GitHub release version check, default `true`. |
| `ai_voice` | Optional local GPT-SoVITS TTS configuration (`url: "http://127.0.0.1:9880"`). |
| `brand` | Optional `{"name", "short", "medal"}` branding overrides. |
| `pack` | Optional external asset/extension directory overriding `static/`. |

---

## Testing & Building Windows Packages

```sh
# Offline unit tests (300+ tests)
python -m unittest discover -s tests

# Frontend JS syntax check
node --check static/app/*.js

# Headless browser UI checks
python tests/run_ui.py
```

Build portable zip and Windows installer (on Windows):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build-windows.ps1 -Version 0.9.19
powershell -ExecutionPolicy Bypass -File scripts\build-installer.ps1 -Version 0.9.19
```

---

## FAQ & Privacy

- **Masked viewer names (`*`)**: Log in via the QR avatar button next to the chat input (secondary account recommended), or configure `open_live` with a Bilibili OpenLive `auth_code`.
- **Stuck in click-through game overlay mode**: Press **`Ctrl+Alt+T`** globally or right-click the system tray icon to toggle click-through off.
- **Privacy**: All archives, viewer notes, settings, and cookies stay strictly inside local `data/`. Zero telemetry or third-party uploads.
