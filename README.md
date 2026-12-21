# Windows Scan and Remote Scan

A small scan app for Windows that you can also drive from your phone. It talks to the scanner
directly (through WIA), so it does not need the Windows Scan app.

- Scan to JPEG, PNG or PDF (also several pages in one PDF), in colour, greyscale or black and white
- Preview, then straighten, rotate and crop on the preview; the saved scan is what the preview shows
- Automatic straighten and automatic crop to the paper
- Choose the folder the scans are saved in
- **Remote** button: shows a QR code; scan it with a phone on the same network to use the scanner from there
- Scanner errors are shown in plain words

## Needs

- Windows 10 or 11 with a flatbed scanner that has a WIA driver
- Python 3.10 or newer: `pip install -r requirements.txt`
  (OpenCV and NumPy are optional; without them Straighten and Auto crop are hidden)
- Chrome or Edge for the app window

## Start

- `powershell -ExecutionPolicy Bypass -File make_shortcut.ps1` adds **Scan Remote** to the Start menu.
  It opens the app in its own window; closing the window stops the app.
- `Start ScanRemote.bat` runs only the server with a console; open `http://127.0.0.1:8790/` yourself.
- Another port: set the environment variable `SCANREMOTE_PORT`.

## Installer

`python installer/build.py` (needs PyInstaller) builds `dist/ScanRemoteSetup-<version>.exe`: one setup file with
Python and all libraries inside. It installs for the current user without administrator rights, adds Start menu and
desktop shortcuts and an entry under Installed apps. Uninstall from there, or with `ScanRemote.exe --uninstall`.
`ScanRemoteSetup.exe --silent [--dir=PATH] [--no-desktop]` installs without a window.
The installed program keeps its settings in `%LOCALAPPDATA%\Spiders Tech\Scan Remote`.

## Good to know

- The page is served to the whole local network without a password, so use it on a network you trust.
  Changing the save folder is only possible on the PC itself.
- Scans are named `Scan 2026-12-21 1`, `Scan 2026-12-21 2`, ... and saved in `Pictures\Scans` unless you choose another folder.
- Settings and the log are kept in `data/`.
- Tested with a Brother DCP-J100.

## Licence

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 Spiders Tech.
