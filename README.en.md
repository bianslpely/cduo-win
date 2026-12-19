<div align="center">

<img src="assets/cduo.png" width="84" alt="Cduo Logo">

# Cduo for Windows

**Streamlined, reliable Claude Desktop multi-account switcher with encrypted cross-PC export & import**

<p>
  <a href="./README.md">简体中文</a> · <strong>English</strong>
</p>

<p>
  <a href="https://github.com/bianslpely/cduo-win/releases/latest">
    <img src="https://img.shields.io/github/v/release/bianslpely/cduo-win?label=release&color=D97757" alt="Latest Release">
  </a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011%20(x64)-0078D6" alt="Platform">
  <img src="https://img.shields.io/badge/python-3.9%2B%20(from%20source)-3776AB" alt="Python">
  <a href="./LICENSE">
    <img src="https://img.shields.io/github/license/bianslpely/cduo-win?color=2DA44E" alt="License">
  </a>
</p>

</div>

> Adapted and rebuilt for Windows from [cccignore/cduo](https://github.com/cccignore/cduo). `v0.7.1-win` focuses strictly on reliable **Claude Desktop switching and encrypted export/import**—no usage stats, no 5h/7d gauges, no CLI/OAuth polling, no auto-switch, no prewarming, and no session sync. Zero network calls, zero CLI credential coupling, and no background monitoring tasks.

<p align="center">
  <img src="docs/win-light.png" width="420" alt="Cduo Light Theme">
  <img src="docs/win-dark.png" width="420" alt="Cduo Dark Theme">
</p>

---

## Key Features

- **One-click desktop switching**: Clean account cards and system tray quick-switch. Gracefully closes Claude Desktop, backs up the active login, writes the target snapshot, relaunches, and verifies the post-launch account identity.
- **Honest local detection**: Top-right **Recheck** button runs locally and asynchronously without network access or blocking switches. Cards and tray consistently distinguish **Active** (running & matched), **Configured** (Claude closed), and **Pending confirmation**.
- **Concurrency & rollback safety**:
  - Unified identity resolution (rejects ambiguous duplicate UUIDs and prevents false `already_active` when tokens are missing);
  - Shared non-blocking file lock (`~/.cduo/.switch.lock`) across switch, restore, login prep, export, and import;
  - Pre-validates backup `config.json` readability, protects the source backup from pruning until after post-launch verification, and performs symmetric rollback on failure;
  - Prevents destroying active `QThread` workers on exit and uses newline-framed single-instance `QUIT` / `SHOW` IPC.
- **Encrypted cross-PC export & import (`.json`)**:
  - Exports desktop session state and `Cookies` only (`cduo-account-bundle-v1`), excluding CLI credentials and usage data;
  - **Mandatory passphrase (≥ 6 chars)** encrypted with PBKDF2-HMAC-SHA256 (200,000 iterations) + AES-256-GCM; plaintext export is disallowed;
  - Enforces a 16 MB import size limit and re-encrypts tokens and cookies with the destination machine's Claude Desktop `Local State` / Windows DPAPI key;
  - **Non-destructive by default** in both GUI and CLI (auto-renames on name conflict), rejects duplicate UUIDs, and rolls back on failure;
  - Explicitly rejects Chromium App-Bound Encryption (`v20`) blobs with guidance to sign in via the Desktop Login Wizard.
- **Safe install & uninstall**: Blocks drive roots, shared parent directories (e.g., `D:\APP`), and non-empty unrelated folders. Uninstall removes only allowlisted entries from `install_manifest.json` while preserving `~/.cduo` user data by default.

<p align="center">
  <img src="docs/win-export.png" width="380" alt="Encrypted Export Dialog">
  <img src="docs/win-import.png" width="420" alt="Import Accounts Dialog">
</p>

---

## Installation

### Option 1: Prebuilt Installer (Recommended, No Python Required)

Download from the [latest Release](https://github.com/bianslpely/cduo-win/releases/latest):

| File | Description |
|---|---|
| **`Cduo-Setup-0.7.1.exe`** | 4-step GUI setup wizard (custom folder, desktop/Start Menu shortcuts, optional autostart) |
| **`Cduo.exe`** | Standalone single-file portable executable |
| **`SHA256SUMS.txt`** | SHA-256 checksums for verifying downloads |

Silent installation:

```powershell
.\Cduo-Setup-0.7.1.exe --silent --dir "D:\APP\Cduo" --launch
```

Verify checksums:

```powershell
Get-FileHash -Algorithm SHA256 .\Cduo-Setup-0.7.1.exe
Get-FileHash -Algorithm SHA256 .\Cduo.exe
```

### Option 2: Build from Source

Requirements: Windows 10/11 (x64), Python 3.9+, plus `PyQt5`, `cryptography`, and `PyInstaller` (`Pillow` for regenerating icons).

```powershell
git clone https://github.com/bianslpely/cduo-win.git
cd cduo-win

# Build standalone Cduo.exe and GUI installer Cduo-Setup-0.7.1.exe
powershell -ExecutionPolicy Bypass -File .\build_win.ps1 -WithSetup

# Or install directly to a custom directory
powershell -ExecutionPolicy Bypass -File .\install_win.ps1 -InstallDir "D:\APP\Cduo" -Launch
```

---

## Usage

### 1. Add & Switch Accounts

1. Sign in to your first account in Claude Desktop, open Cduo, click **Add Account**, and capture the current desktop session.
2. Click **Add Account** again and use the **Desktop Login Wizard** (backs up the active login, then opens Claude Desktop signed out) to sign in to your second account and save its snapshot.
3. Click **Switch** on any healthy card—or right-click the system tray icon—to switch instantly.

> **Tip**: Always switch via Cduo instead of clicking **Log out** inside Claude Desktop, so existing sessions remain valid.

### 2. Encrypted Export & Import (Cross-PC)

- **Export**: Click **Export Accounts** at the bottom (or `⋯ → Export this account (.json)…` on a card), select valid snapshots, set a **passphrase of at least 6 characters**, and save the `.json` bundle.
- **Share**: Send the encrypted `.json` file and share the passphrase separately via a secure channel.
- **Import**: On the target PC, **launch Claude Desktop at least once** to initialize `Local State`, then click **Import Accounts** in Cduo, pick the `.json` file, and enter the passphrase. Existing accounts with the same name are preserved by default via automatic renaming.

### 3. CLI Reference (Optional)

Run `Cduo.exe --cli <command>` (frozen binary) or `python cduo <command>` (from source). Only the following commands remain active in `v0.7.1-win`:

```powershell
cduo status [--json] [--cached]               # Local-only account & snapshot detection
cduo switch [name] [--no-relaunch]            # Switch Claude Desktop account
cduo add <name> [--label "Display Name"]      # Register a desktop account
cduo capture <name>                           # Strictly capture current desktop login
cduo desktop-login <name>                     # Back up current & open Claude sign-in
cduo restore [name|latest]                    # List or restore desktop backups
cduo rename <name> <label>                    # Update display label
cduo remove <name> [--force]                  # Archive snapshot to ~/.cduo/removed/ & remove
cduo doctor                                   # Local environment & snapshot diagnostics

# Encrypted export / import (CLI --password flag is disabled; use env var or hidden prompt)
$env:CDUO_PASS = "your-passphrase"
cduo export-account [names...] -o accounts.json --password-env CDUO_PASS
cduo import-account accounts.json --password-env CDUO_PASS [--overwrite]
```

Deprecated commands explicitly rejected with exit code `2`: `login`, `login-desktop`, `ping`, `sync`, `pin-org`, `agents`, `resume`, `export`, `setup`, `config`.

---

## Upgrade & Uninstall

- **Upgrading from `0.7.0-win`**: Run `Cduo-Setup-0.7.1.exe` directly. It sends a graceful `QUIT` IPC request to the running instance and keeps `~/.cduo` intact.
- **Upgrading from `0.6.0-win` or earlier**: Legacy `uninstall.ps1` force-kills processes and performs delayed recursive folder deletion. Quit the old version from the tray first, keep `~/.cduo`, and then install the new version; legacy `CduoTick` scheduled tasks are checked and cleaned automatically.
- **Uninstall**: Use Windows **Settings → Apps → Installed apps**, or run `uninstall.ps1` inside the install folder. Only allowlisted files are removed; `~/.cduo` user data is kept by default.

---

## Compatibility & Testing

- Supports MSIX (`%LOCALAPPDATA%\Claude-Data\claude_*`), legacy MSIX, and Squirrel (`%APPDATA%\Claude`) Claude Desktop data layouts, handling both `Network\Cookies` and root `Cookies`.
- Matches desktop `claude.exe` by full executable path so embedded/standalone `claude-code` CLI processes are never terminated during switches.
- All user state stays under `%USERPROFILE%\.cduo\` (`config.json`, `desktop\`, `backup\`, `removed\`, `logs\`).
- Run the test suite:

```powershell
python tests/test_core.py
python tests/test_multi.py
python tests/test_resume.py
python tests/test_windows.py
python tests/test_gui_contracts.py
```

---

## Credits & Disclaimer

- **Upstream**: Built upon [cccignore/cduo](https://github.com/cccignore/cduo) (upstream macOS scripts remain in the repo for reference).
- **Privacy**: Cduo is an independent open-source tool not affiliated with Anthropic. All file operations remain local with zero telemetry or outbound requests. Use it only with accounts you own, and protect exported bundles and passphrases carefully.
- **Note**: Major Claude Desktop updates may change undocumented local storage formats. Cduo verifies structure and creates backups before every switch; use **Backup & Restore** if an update causes unexpected behavior.

## License

[MIT](./LICENSE)
