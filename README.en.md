<div align="center">

<img src="assets/cduo.png" width="80" alt="Cduo Logo">

# Cduo for Windows

A small Windows tool for switching Claude Desktop accounts, with encrypted export and import.

<p>
  <a href="./README.md">简体中文</a> · English
</p>

<p>
  <a href="https://github.com/bianslpely/cduo-win/releases/latest">
    <img src="https://img.shields.io/github/v/release/bianslpely/cduo-win?label=release&color=D97757" alt="Latest Release">
  </a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011%20(x64)-0078D6" alt="Platform">
  <img src="https://img.shields.io/badge/python-3.9%2B-3776AB" alt="Python">
  <a href="./LICENSE">
    <img src="https://img.shields.io/github/license/bianslpely/cduo-win?color=2DA44E" alt="License">
  </a>
</p>

</div>

This repo adapts [cccignore/cduo](https://github.com/cccignore/cduo) for Claude Desktop on Windows 10 and 11. It does two things: switch desktop accounts and move them between PCs as encrypted files. It does not track usage, touch Claude Code CLI logins, run background monitors, or make network calls.

<p align="center">
  <img src="docs/win-light.png" width="420" alt="Cduo Light Theme">
  <img src="docs/win-dark.png" width="420" alt="Cduo Dark Theme">
</p>

## What it does

When you switch, Cduo closes Claude Desktop, backs up the active login, writes the target snapshot, restarts Claude, and checks that the account matches. If writing fails halfway, it rolls back. A shared file lock keeps switch, restore, export, and import from stepping on each other.

The top-right recheck button reads local state only and does not block switching. Both the main window and the system tray separate three states: active when Claude is running and matched, configured when Claude is closed, and pending confirmation if launch did not confirm.

Exports include desktop login state and cookies only, never CLI credentials or usage history. Every export requires a passphrase of at least 6 characters and encrypts the `.json` bundle with AES-256-GCM. On import, files over 16 MB are rejected, and valid entries are re-encrypted with the destination PC's Windows key. Conflicting account names are renamed by default instead of overwriting existing accounts, and duplicate UUIDs stop the import. Accounts protected by Chromium app-bound encryption cannot be decrypted on another PC and need a manual sign-in there.

The installer blocks drive roots, shared parent directories like `D:\APP`, and unrelated non-empty folders. Uninstall deletes only files recorded in the manifest and leaves `~/.cduo` alone by default.

<p align="center">
  <img src="docs/win-export.png" width="380" alt="Encrypted Export Dialog">
  <img src="docs/win-import.png" width="420" alt="Import Accounts Dialog">
</p>

## Install

Download from the [latest Release](https://github.com/bianslpely/cduo-win/releases/latest). You do not need Python installed.

| File | What it is |
|---|---|
| `Cduo-Setup-0.7.1.exe` | GUI installer with folder picker, shortcuts, and optional autostart |
| `Cduo.exe` | Standalone portable executable |
| `SHA256SUMS.txt` | SHA-256 checksums for the downloads |

For a silent install that launches right after:

```powershell
.\Cduo-Setup-0.7.1.exe --silent --dir "D:\APP\Cduo" --launch
```

Check your download against `SHA256SUMS.txt`:

```powershell
Get-FileHash -Algorithm SHA256 .\Cduo-Setup-0.7.1.exe
Get-FileHash -Algorithm SHA256 .\Cduo.exe
```

To build from source on Windows 10/11, install Python 3.9+ along with `PyQt5`, `cryptography`, and `PyInstaller`, plus `Pillow` if you want to regenerate the icons.

```powershell
git clone https://github.com/bianslpely/cduo-win.git
cd cduo-win
powershell -ExecutionPolicy Bypass -File .\build_win.ps1 -WithSetup
```

Or run the PowerShell install script directly:

```powershell
powershell -ExecutionPolicy Bypass -File .\install_win.ps1 -InstallDir "D:\APP\Cduo" -Launch
```

## How to use it

Sign in to your first account in Claude Desktop, open Cduo, click Add Account, and capture the current login. Click Add Account again and pick the Desktop Login Wizard. Cduo backs up the first account, opens Claude signed out, and lets you sign in and save the second one. After that, switch from the card button or the tray menu. Do not click Log out inside Claude Desktop when changing accounts, or the server may invalidate your saved session.

To move accounts to another Windows PC, click Export Accounts at the bottom or open a card's `⋯` menu. Pick valid snapshots, set a passphrase of at least 6 characters, and save the `.json` file. Send the passphrase through a different channel than the file. On the other PC, launch Claude Desktop once first so it creates its local encryption key, then import the `.json` file in Cduo. Duplicate names get renamed automatically unless you explicitly choose overwrite.

## CLI

Use `Cduo.exe --cli <command>` with the packaged build, or `python cduo <command>` from source. Available commands:

```powershell
cduo status [--json] [--cached]
cduo switch [name] [--no-relaunch]
cduo add <name> [--label "Display Name"]
cduo capture <name>
cduo desktop-login <name>
cduo restore [name|latest]
cduo rename <name> <label>
cduo remove <name> [--force]
cduo doctor

# CLI export/import forbids --password; pass via env var or hidden prompt
$env:CDUO_PASS = "your-passphrase"
cduo export-account [names...] -o accounts.json --password-env CDUO_PASS
cduo import-account accounts.json --password-env CDUO_PASS [--overwrite]
```

Old commands `login`, `login-desktop`, `ping`, `sync`, `pin-org`, `agents`, `resume`, `export`, `setup`, and `config` exit with code 2.

## Upgrade and uninstall

From `0.7.0-win`, run `Cduo-Setup-0.7.1.exe` directly. It asks the running instance to quit cleanly and keeps `~/.cduo`. From `0.6.0-win` or earlier, quit the old version from the tray first, because the legacy uninstall script force-kills processes and runs a delayed folder deletion. The installer also checks for and removes leftover `CduoTick` scheduled tasks.

To remove Cduo, uninstall it from Windows Settings or run `uninstall.ps1` inside the install folder. Your `~/.cduo` data stays intact by default.

## Compatibility and tests

Cduo looks for MSIX data in `%LOCALAPPDATA%\Claude-Data\claude_*`, older MSIX folders, and Squirrel data in `%APPDATA%\Claude`, and supports both `Network\Cookies` and root `Cookies`. Desktop processes are matched by full executable path so Claude Code CLI processes stay running. Local files live under `%USERPROFILE%\.cduo\`.

Run the test suite:

```powershell
python tests/test_core.py
python tests/test_multi.py
python tests/test_resume.py
python tests/test_windows.py
python tests/test_gui_contracts.py
```

## Notes and license

Adapted from [cccignore/cduo](https://github.com/cccignore/cduo), whose original macOS scripts remain in this repo. This is an independent open-source project with no affiliation with Anthropic, and it sends no data externally. Only use it with accounts you own, and store exported bundles and passphrases separately. Major Claude Desktop updates can change internal files, so Cduo checks file structure and creates a backup before every switch; use Backup & Restore if anything goes wrong.

Licensed under [MIT](./LICENSE).
