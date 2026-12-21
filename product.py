"""What the installed program is called and where it lives; used by the setup program and by the app
(for --uninstall). Standard library only. Everything is per user: no administrator rights needed."""
import ctypes
import os
import subprocess
import sys
import tempfile
import winreg
from pathlib import Path

NAME = "Scan Remote"
PUBLISHER = "Spiders Tech"
VERSION = "1.0.0"
WEBSITE = "https://s-tech.pm"
EXE = "ScanRemote.exe"
KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SpidersTech.ScanRemote"
NO_WINDOW = 0x08000000


def known_folder(csidl):
    buffer = ctypes.create_unicode_buffer(600)
    ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buffer)
    return Path(buffer.value)


def default_folder():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Programs" / PUBLISHER / NAME


def data_folder():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / PUBLISHER / NAME


def start_shortcut():
    return known_folder(0x02) / f"{NAME}.lnk"            # Start menu, Programs


def desktop_shortcut():
    return known_folder(0x10) / f"{NAME}.lnk"


def make_shortcut(link, target):
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:SR_LINK); $s.TargetPath = $env:SR_TARGET; "
              "$s.WorkingDirectory = (Split-Path -Parent $env:SR_TARGET); $s.IconLocation = $env:SR_TARGET + ',0'; "
              "$s.Description = 'Scan on this PC or from the phone'; $s.Save()")
    env = dict(os.environ, SR_LINK=str(link), SR_TARGET=str(target))
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], env=env,
                   creationflags=NO_WINDOW, check=True, timeout=60)


def register(folder, size_kb):
    """The entry under Settings > Apps > Installed apps."""
    exe = Path(folder) / EXE
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        for name, value in (("DisplayName", NAME), ("DisplayVersion", VERSION), ("Publisher", PUBLISHER),
                            ("InstallLocation", str(folder)), ("DisplayIcon", str(exe)), ("URLInfoAbout", WEBSITE),
                            ("UninstallString", f'"{exe}" --uninstall'),
                            ("QuietUninstallString", f'"{exe}" --uninstall --silent')):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name, value in (("NoModify", 1), ("NoRepair", 1), ("EstimatedSize", int(size_kb))):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)


def installed_folder():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return Path(winreg.QueryValueEx(key, "InstallLocation")[0])
    except OSError:
        return None


def ask(text, buttons=0x24):                             # yes/no with a question mark; returns True for yes
    return ctypes.windll.user32.MessageBoxW(None, text, f"{NAME} - {PUBLISHER}", buttons | 0x40000) == 6


def tell(text):
    ctypes.windll.user32.MessageBoxW(None, text, f"{NAME} - {PUBLISHER}", 0x40 | 0x40000)


def others_running():
    """Other copies of the program besides this one."""
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {EXE}", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    pids = [int(line.split('","')[1]) for line in out.splitlines() if line.lower().startswith(f'"{EXE.lower()}"')]
    mine = {os.getpid(), os.getppid()}
    return [p for p in pids if p not in mine]


def uninstall(silent=False):
    """Run from the installed program itself (ScanRemote.exe --uninstall). Scans are never touched."""
    folder = Path(sys.executable).resolve().parent
    if not getattr(sys, "frozen", False) or not (folder / "_internal").is_dir() or len(folder.parts) < 3:
        return 1                                         # only ever removes a real installed program folder
    if others_running():
        if not silent:
            tell(f"{NAME} is still open. Close it, then uninstall again.")
        return 2
    if not silent and not ask(f"Remove {NAME} from this PC?\n\nYour scans are kept."):
        return 0
    keep_settings = silent or not ask("Also remove your Scan Remote settings (save folder, log)?")
    for link in (start_shortcut(), desktop_shortcut()):
        try:
            link.unlink()
        except OSError:
            pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY)
    except OSError:
        pass
    doomed = [folder] + ([] if keep_settings else [data_folder()])
    parents = {str(p.parent) for p in doomed if p.parent.name == PUBLISHER}
    # the program cannot delete its own running files: a small hidden command does it a moment later
    command = "ping -n 4 127.0.0.1 >nul" + "".join(f' & rmdir /s /q "{p}"' for p in doomed) \
              + "".join(f' & rmdir "{p}" 2>nul' for p in parents)          # the Spiders Tech folder, only if empty
    subprocess.Popen(f'cmd /c "{command}"', cwd=tempfile.gettempdir(), creationflags=NO_WINDOW, close_fds=True)   # as one string: cmd's own quoting
    if not silent:
        tell(f"{NAME} was removed.")
    return 0
