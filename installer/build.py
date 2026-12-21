"""Builds dist/ScanRemoteSetup-<version>.exe.  python installer/build.py   (needs PyInstaller, Pillow, OpenCV)
1. the program folder (ScanRemote.exe + _internal) with PyInstaller, 2. payload.zip from it,
3. the one-file setup program around payload.zip."""
import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import product  # noqa: E402

WORK = ROOT / "build"
DIST = ROOT / "dist"
VERSION_FILE = ROOT / "installer" / "version_info.txt"


def pyinstaller(*args):
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--log-level", "WARN",
                    "--icon", str(ROOT / "scan.ico"), "--workpath", str(WORK / "work"), "--specpath", str(WORK),
                    "--paths", str(ROOT), *args], check=True, cwd=ROOT)


def version_file(description, filename):
    text = VERSION_FILE.read_text(encoding="utf-8").replace("1.0.0", product.VERSION) \
        .replace("(1, 0, 0, 0)", str(tuple(int(n) for n in product.VERSION.split(".")) + (0,)))
    text = text.replace("'FileDescription', 'Scan Remote'", f"'FileDescription', '{description}'") \
        .replace("'OriginalFilename', 'ScanRemote.exe'", f"'OriginalFilename', '{filename}'")
    out = WORK / f"version-{filename}.txt"
    out.write_text(text, encoding="utf-8")
    return out


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir()
    DIST.mkdir(exist_ok=True)
    data = [arg for name in ("page.html", "icon.png", "scan.ico", "wia_scan.ps1") for arg in ("--add-data", f"{ROOT / name};.")]
    skip = [arg for name in ("tkinter", "matplotlib", "scipy", "pandas", "torch", "IPython") for arg in ("--exclude-module", name)]
    pyinstaller("--name", "ScanRemote", "--version-file", str(version_file("Scan Remote", "ScanRemote.exe")),
                "--distpath", str(WORK / "app"), *data, *skip, str(ROOT / "scan_remote.py"))
    app = WORK / "app" / "ScanRemote"
    for unused in (app / "_internal" / "cv2").glob("opencv_videoio_ffmpeg*.dll"):     # video files: never used
        unused.unlink()
    payload = WORK / "payload.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_LZMA) as archive:
        for path in sorted(app.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(app).as_posix())
    name = f"ScanRemoteSetup-{product.VERSION}"
    pyinstaller("--onefile", "--name", name, "--version-file", str(version_file("Scan Remote Setup", name + ".exe")),
                "--distpath", str(DIST), "--add-data", f"{payload};.", "--add-data", f"{ROOT / 'scan.ico'};.",
                str(ROOT / "installer" / "setup.py"))
    setup = DIST / (name + ".exe")
    print(setup, f"{setup.stat().st_size / 1e6:.1f} MB", "sha256", hashlib.sha256(setup.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
