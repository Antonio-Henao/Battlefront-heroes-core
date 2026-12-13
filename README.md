# Battlefront Heroes Core

An open-source, community-driven local server emulator for **Battlefront Heroes** (`v1.0.64`), built strictly for **video game preservation, interoperability research, and educational purposes**.

[![CI](https://github.com/Antonio-Henao/Battlefront-heroes-core/actions/workflows/ci.yml/badge.svg)](https://github.com/Antonio-Henao/Battlefront-heroes-core/actions/workflows/ci.yml)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows-lightgrey.svg)](#prerequisites)

---

## Legal Disclaimer

**Read this before using or contributing to this repository:**

- **Non-Profit Preservation & Education:** This project is an independent, non-commercial open-source preservation effort. It is not affiliated with, endorsed by, sponsored by, or associated with the original developers, publishers, or trademark holders of *Battlefront Heroes*.
- **Zero Copyrighted Material:** This repository contains **only** clean-room server emulation logic, protocol codecs, launchers, and automated tests written from scratch. It does **not** host, bundle, or distribute any original game assets, `.swf` binaries, `.pkg`/`.cfg` archives, images, sprites, audio files, decompiled proprietary source code, or the Adobe AIR SDK.
- **Bring Your Own Files:** To run the game locally, you must supply your own legally obtained copy of the original client files and place them in `./client_assets/` (which is ignored by Git).

---

## Architecture & Features

- **Zero-Dependency Local RPC Server (`server/`):** Pure Python 3.10+ standard-library HTTP/RPC server implementing the binary varint/UTF-8 protocol on `127.0.0.1`.
- **No External Database Required:** Player state is persisted locally as JSON (`./data/save.json`) with atomic writes and automatic rolling backups in `./data/backups/`.
- **Dynamic Game Data Loader (`game_data.py`):** Loads unit stats, building limits, campaign levels, and multiplayer maps at runtime from the user's own `xml.pkg` / `xml.cfg` inside `./client_assets/`.
- **Core Gameplay Emulation:** Base building (CC Lv.1–Lv.10), timers, workers, traps, heroes, research, spells, training & campaign missions, multiplayer matchmaking, replays, local bot clans, and global/clan chat.
- **Automated Verification (`tests/`):** Includes an end-to-end binary RPC protocol test suite and a stateful chaos fuzzer.

---

## Prerequisites

- **Python 3.10+** (standard library only — no `pip` packages or external database server required)
- **Adobe AIR SDK** (`adl.exe`) — only needed if launching the game client
- **Linux only:** `wine` (to run `adl.exe`; Windows runs it natively)
- **Your own legally obtained client files** for *Battlefront Heroes* (`v1.0.64`)

---

## Local Installation & Setup

### 1. Clone the repository

```bash
git clone https://github.com/Antonio-Henao/Battlefront-heroes-core.git
cd Battlefront-heroes-core
```

### 2. Configure local environment variables

Copy `.env.example` to `.env` and adjust the paths for your machine:

```bash
cp .env.example .env
```

Key variables in `.env`:
- `HOST` / `PORT`: Local bind address and port (default `127.0.0.1:8080`).
- `CLIENT_ASSETS_DIR`: Folder containing your client files (default `./client_assets`).
- `AIR_ADL_PATH`: Path to your local Adobe AIR SDK `adl.exe`.
- `SAVE_PATH` / `BACKUP_DIR`: Local JSON save and backup paths inside `./data/` (created automatically on first run — no database setup needed).

### 3. Provide your own client assets

If you have your own original `.apk` file, extract and locally patch it into `./client_assets/` in one command:

```bash
python3 scripts/setup_from_apk.py /path/to/game.apk
```

What this does locally on your own files (zero copyrighted assets are bundled in the repo):
- Extracts the AIR client layout (including `META-INF/AIR/extensions/`, `xml.pkg`, `xml.cfg`, and runtime files) into `./client_assets/`.
- Redirects the client's server endpoints inside `gosucc_android.swb` and `gosucc_loader_android.swf` to `http://127.0.0.1:8080` (override with `--url`) and writes `server_url.txt`.
- Patches `Page_login.getDeviceId()` to return a local device ID so the client connects straight to the local emulator without requiring Facebook or Google+ sign-in.
- Optional flags: `--strip-extensions` (removes `<extensions>` from `application.xml` if needed) and `--no-patch` (extract only).

Alternatively, place your legally obtained game files manually inside `./client_assets/`.

> Everything inside `client_assets/` and `data/` (except `.gitkeep`) is strictly ignored by `.gitignore` so copyrighted assets and personal saves are never committed.

### 4. Start the local server

**Server only (Linux / macOS / Windows):**
```bash
python3 rpc_codec.py --serve --host 127.0.0.1 --port 8080
```

Or using the helper launcher:
- **Linux:** `./scripts/play.sh --server-only` (or `./scripts/play.sh` to also launch the client via Wine)
- **Windows:** `scripts\play.bat --server-only` (or `scripts\play.bat` to also launch Adobe AIR)

Useful launcher flags:
- `--reset-save`: Backs up `./data/save.json` into `./data/backups/` and starts a fresh local save.
- `--skip-tutorial`: Skips the initial tutorial when creating a new save.

---

## Running Tests

Verify the local emulator and binary protocol codec anytime:

```bash
./scripts/qa_check.sh
```

For an extended fuzzing run (5,000 steps):

```bash
./scripts/qa_check.sh --deep
```

---

## Troubleshooting

- **Windows commands:** Use `python` instead of `python3`, and `copy .env.example .env` in Command Prompt (CMD) instead of `cp`.
- **`AIR_ADL_PATH` not found:** Verify that `AIR_ADL_PATH` in `.env` points directly to the `adl.exe` executable inside your Adobe AIR SDK (`.../bin/adl.exe`).
- **`Not supported native extensions profile` / mobile extension errors:** Re-run `setup_from_apk.py` with `--strip-extensions` to remove the `<extensions>` block from `META-INF/AIR/application.xml`.
- **Client won't launch on Linux:** Make sure `wine` is installed and available in your `PATH` (or use `./scripts/play.sh --server-only` to run only the RPC server).

---

## Project Structure

```text
battlefront-heroes-core/
├── .github/workflows/ci.yml  # Cross-platform GitHub Actions CI (Ubuntu/Windows)
├── .env.example          # Sample local configuration (no secrets)
├── .gitignore            # Blocks assets, binaries, .as, .env, saves, and logs
├── CONTRIBUTING.md       # Contribution and clean-room rules
├── LICENSE               # GNU General Public License v3.0
├── README.md             # Project documentation
├── rpc_codec.py          # CLI entry point for the local RPC server
├── game_data.py          # Runtime XML loader for user-supplied xml.pkg/xml.cfg
├── server/               # Clean-room Python emulator modules
├── scripts/              # Local launchers (Linux/Windows), APK extractor, and QA script
├── tests/                # End-to-end RPC protocol tests and chaos fuzzer
├── client_assets/        # Empty placeholder for user-supplied client files
└── data/                 # Empty placeholder for local JSON saves and backups
```

---

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) first—in particular our strict **zero copyrighted material** and **clean-room implementation** policy.

## License

This project is licensed under the **GNU General Public License v3.0** — see [LICENSE](LICENSE) for details.
