"""ScanRemote: scan on this PC or from the phone. A small web page that drives the PC's scanner through
Windows Image Acquisition (wia_scan.ps1).

    scan_remote.py --window    own window on this PC (the Start menu shortcut); closing it stops ScanRemote
    scan_remote.py             server only, with a console ("Start ScanRemote.bat")

Only Python's standard library and Pillow are used."""
import datetime as dt
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from PIL import Image

import geometry
import product
import qr
import straighten

PORT = int(os.environ.get("SCANREMOTE_PORT", 8790))
VERSION = product.VERSION
FROZEN = getattr(sys, "frozen", False)                # installed program (built with PyInstaller), not the script
HERE = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parent)   # page, icons, wia_scan.ps1
if FROZEN:                                            # installed: the program folder is not for writing
    DATA = product.data_folder()
else:
    DATA = HERE / "data"                              # settings, window profile, log (kept next to the script)
CONFIG = DATA / "config.json"
DPIS = (100, 150, 200, 300, 400, 600, 1200)          # what the Brother DCP-J100 accepts
MODES = {"color": 1, "gray": 2, "bw": 4}
FORMATS = ("jpg", "png", "pdf")
BROWSERS = (r"C:\Program Files\Google\Chrome\Application\chrome.exe",       # Chrome first; Edge only if Chrome is gone
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")
NO_WINDOW = 0x08000000                                # helper processes must not flash a console
ERRORS = {                                            # WIA error codes, in plain words
    "80210001": "The scanner reported a general error. Turn it off and on, then try again.",
    "80210002": "Paper jam.",
    "80210003": "No paper in the feeder.",
    "80210004": "Problem with the paper in the feeder.",
    "80210005": "The scanner is offline. Check that it is on and the USB cable is plugged in.",
    "80210006": "The scanner is busy (another program is scanning, or it is still finishing).",
    "80210007": "The scanner is warming up. Try again in a moment.",
    "80210008": "The scanner needs attention. Look at its display.",
    "80210009": "The scanner is locked by another program.",
    "8021000A": "Communication with the scanner failed. Check the USB cable.",
    "80210015": "No scanner found. Check that it is on and connected.",
    "80210016": "The scanner cover is open.",
    "80210017": "The scanner lamp is off.",
    "80210064": "The scan was cancelled on the scanner.",
    "80070057": "The scanner refused one of the settings.",
}


def powershell(*args, timeout=600):
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", *map(str, args)],
                          capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)


def default_folder():
    out = powershell("-Command", "[Environment]::GetFolderPath('MyPictures')", timeout=30).stdout.strip()
    return Path(out or Path.home() / "Pictures") / "Scans"


def load_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(**changes):
    config = load_config()
    config.update(changes)
    DATA.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(config, indent=2), encoding="utf-8")


busy = threading.Lock()
state = {"job": "", "log": [], "pages": [], "folder": None, "bed": None}   # bed: glass size, 1/1000 inch   # pages: images of a multi-page PDF in progress


def scans():
    if state["folder"] is None:
        state["folder"] = Path(load_config().get("folder") or default_folder())
    return state["folder"]


def note(kind, text):
    entry = {"time": dt.datetime.now().strftime("%H:%M:%S"), "kind": kind, "text": text}
    state["log"].insert(0, entry)
    del state["log"][40:]
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        with open(DATA / "scanremote.log", "a", encoding="utf-8") as log:
            log.write(f"{dt.date.today()} {entry['time']} {kind} {text}\n")
    except OSError:
        pass
    print(entry["time"], kind, text, flush=True)


def wia(*args, timeout=600):
    try:
        run = powershell("-File", HERE / "wia_scan.ps1", *args, timeout=timeout)
        lines = [l for l in run.stdout.splitlines() if l.strip().startswith("{")]
        result = json.loads(lines[-1]) if lines else {"ok": False, "hresult": "",
                                                       "error": (run.stderr or run.stdout or "no answer").strip()[:300]}
    except subprocess.TimeoutExpired:
        result = {"ok": False, "hresult": "", "error": "The scanner did not answer in time."}
    if not result.get("ok"):
        code = str(result.get("hresult", "")).upper()
        result["message"] = ERRORS.get(code, result.get("error") or "Unknown error") + (f" (code {code})" if code else "")
    return result


def new_name(ext):
    folder = scans()
    folder.mkdir(parents=True, exist_ok=True)
    stem = "Scan " + dt.date.today().isoformat()                 # Scan 2026-12-21 1, Scan 2026-12-21 2, ...
    taken = [p.stem[len(stem) + 1:] for p in folder.iterdir() if p.stem.startswith(stem + " ")]
    n = max([int(t) for t in taken if t.isdigit()], default=0) + 1   # one count per day, whatever the file type
    return folder / f"{stem} {n}.{ext}"


def area_args(crop):
    """crop: {x, y, w, h} as parts of the glass (0-1), or None for all of it."""
    if not crop:
        return []
    x, y, w, h = (min(1.0, max(0.0, float(crop[k]))) for k in ("x", "y", "w", "h"))
    if w < 0.02 or h < 0.02:
        raise ValueError("The selected area is too small.")
    return ["-Left", round(x * 10000), "-Top", round(y * 10000), "-Width", round(min(w, 1 - x) * 10000),
            "-Height", round(min(h, 1 - y) * 10000)]


def glass_pixels(dpi):
    """Size of the whole glass at this resolution, as the scanner counts it."""
    if not state["bed"]:
        result = wia("-Check", timeout=60)
        if result.get("ok") and result.get("bedW") and result.get("bedH"):
            state["bed"] = (int(result["bedW"]), int(result["bedH"]))
    if not state["bed"]:
        return None
    return state["bed"][0] * dpi // 1000, state["bed"][1] * dpi // 1000


def scan(dpi, mode, fmt, multi, preview, crop=None, level=False, tilt=None, quarter=0, auto=False):
    """One pass of the scanner. Returns a dict for the page. A preview is always the whole glass.
    tilt (degrees, from the preview) + crop + quarter turns are applied together, see geometry.py;
    level means: no tilt was chosen on a preview, find it on the scan itself;
    auto means: no preview was made, find the paper on the scan itself and cut the rest away."""
    if dpi not in DPIS or mode not in MODES or fmt not in FORMATS or quarter not in (0, 1, 2, 3):
        return {"ok": False, "message": "Unknown setting."}
    if tilt is not None and not -45 <= tilt <= 45:
        return {"ok": False, "message": "Unknown setting."}
    if not busy.acquire(blocking=False):
        return {"ok": False, "message": "A scan is already running."}
    try:
        plan, area = None, []
        if not preview and tilt:                      # straightened: scan the tilted box around the wanted area
            glass = glass_pixels(dpi)
            if glass:
                plan = geometry.plan(glass, crop, tilt)
                left, top, right, bottom = plan["box"]
                x0, y0 = left * 10000 // glass[0], top * 10000 // glass[1]
                area = ["-Left", x0, "-Top", y0, "-Width", min(10000 - x0, -(-(right - left) * 10000 // glass[0]) + 2),
                        "-Height", min(10000 - y0, -(-(bottom - top) * 10000 // glass[1]) + 2)]
        elif not preview:
            area = area_args(crop)
        state["job"] = "Preview" if preview else f"Scanning at {dpi} dpi"
        with tempfile.TemporaryDirectory(prefix="scanremote-") as temp:
            raw = Path(temp) / "scan.bmp"
            result = wia("-Dpi", 100 if preview else dpi, "-Intent", MODES[mode], "-Out", raw, *area)
            if not result.get("ok"):
                note("error", result["message"])
                return {"ok": False, "message": result["message"]}
            image = Image.open(io.BytesIO(raw.read_bytes()))   # from memory: the temp file must not stay open
            image.load()
        image.info["dpi"] = (100 if preview else dpi,) * 2
        if preview:
            state["preview"] = image
            note("ok", "Preview ready")
            return {"ok": True, "preview": True}
        turned, cropped = 0.0, False
        if tilt:
            state["job"] = "Straightening"
            if plan is None:                          # glass size unknown: the whole glass was scanned
                plan = geometry.plan(image.size, crop, tilt)
                origin = (0, 0)
            else:
                origin = (int(result.get("x") or 0), int(result.get("y") or 0))
            image, turned = geometry.cut(image, origin, plan, tilt), round(tilt, 1)
        elif auto and tilt is None and not crop:      # no preview: find the paper (and its tilt) on the scan itself
            state["job"] = "Finding the paper"
            found = (straighten.angle(image) or 0.0) if level else 0.0
            box = straighten.content_box(image, found)
            if box or found:
                image, turned = geometry.cut(image, (0, 0), geometry.plan(image.size, box, found), found), round(found, 1)
            cropped = bool(box)
        elif level and tilt is None:                  # no preview adjustment: find the tilt on the scan itself
            state["job"] = "Straightening"
            image, turned = straighten.fix(image)
        image = geometry.quarters(image, quarter)
        image.info["dpi"] = (dpi, dpi)
        how = f" (straightened by {abs(turned)}\u00b0)" if turned else (" (already straight, or no clear lines)" if level and tilt is None else "")
        how += " (cropped to the paper)" if cropped else (" (paper not found, whole glass kept)" if auto and tilt is None and not crop else "")
        if fmt == "pdf" and multi:
            state["pages"].append(image)
            note("ok", f"Page {len(state['pages'])} added to the PDF (not saved yet){how}")
            return {"ok": True, "pages": len(state["pages"]), "turned": turned, "cropped": cropped}
        path = save([image], fmt, dpi)
        note("ok", f"Saved {path.name}{how}")
        return {"ok": True, "file": path.name, "turned": turned, "cropped": cropped}
    except Exception as error:                        # never leave the page without an answer
        note("error", f"{type(error).__name__}: {error}")
        return {"ok": False, "message": f"{type(error).__name__}: {error}"}
    finally:
        state["job"] = ""
        busy.release()


def save(images, fmt, dpi):
    path = new_name(fmt)
    first = images[0]
    if fmt == "jpg":
        first.convert("L" if first.mode in ("1", "L") else "RGB").save(path, "JPEG", quality=92, dpi=(dpi, dpi))
    elif fmt == "png":
        first.save(path, "PNG", dpi=(dpi, dpi))
    else:
        pages = [p if p.mode in ("1", "L", "RGB") else p.convert("RGB") for p in images]
        pages[0].save(path, "PDF", resolution=dpi, save_all=True, append_images=pages[1:])
    return path


def finish_pdf():
    if not state["pages"]:
        return {"ok": False, "message": "No pages yet."}
    try:
        path = save(state["pages"], "pdf", state["pages"][0].info.get("dpi", (200, 200))[0])
    except OSError as error:                          # the pages stay, so nothing scanned is lost
        note("error", f"Could not save the PDF: {error}")
        return {"ok": False, "message": f"Could not save the PDF: {error}"}
    count, state["pages"] = len(state["pages"]), []
    note("ok", f"Saved {path.name} ({count} pages)")
    return {"ok": True, "file": path.name}


def pick_folder():
    """Windows' own folder dialog, on this PC. Returns the new folder or an error."""
    script = ("Add-Type -AssemblyName System.Windows.Forms;"
              "$owner = New-Object System.Windows.Forms.Form -Property @{TopMost=$true;ShowInTaskbar=$false;Opacity=0};"
              "$owner.Show();"
              "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
              "$d.Description = 'Save scans to';"
              f"$d.SelectedPath = '{str(scans()).replace(chr(39), chr(39) * 2)}';"
              "if ($d.ShowDialog($owner) -eq 'OK') { [Console]::OutputEncoding = [Text.Encoding]::UTF8; $d.SelectedPath };"
              "$owner.Close()")
    try:
        run = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script], capture_output=True,
                             encoding="utf-8", timeout=600, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return {"ok": False, "message": "The folder window was left open too long."}
    chosen = run.stdout.strip()
    if not chosen:
        return {"ok": True, "folder": str(scans()), "changed": False}
    return set_folder(chosen)


def set_folder(text):
    folder = Path(text)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".scanremote-write-test"
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as error:
        return {"ok": False, "message": f"Cannot save in that folder: {error}"}
    state["folder"] = folder
    save_config(folder=str(folder))
    note("ok", f"Scans are now saved in {folder}")
    return {"ok": True, "folder": str(folder), "changed": True}


def recent():
    folder = scans()
    if not folder.is_dir():
        return []
    files = [p for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".pdf") and p.is_file()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"name": p.name, "size": p.stat().st_size,
             "time": dt.datetime.fromtimestamp(p.stat().st_mtime).strftime("%d %b %H:%M")} for p in files[:30]]


def jpeg_bytes(image, side):
    image = image.convert("L" if image.mode in ("1", "L") else "RGB")
    image.thumbnail((side, side))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=80)
    return out.getvalue()


def addresses():
    found = []
    try:                                              # the address used to reach the router comes first
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))           # sends nothing
            found.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            if info[4][0] not in found:
                found.append(info[4][0])
    except OSError:
        pass
    return [a for a in found if not a.startswith("127.")]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def local(self):
        """True for the window on this PC. Folder changes are allowed only from here."""
        return self.client_address[0] in ("127.0.0.1", "::1")

    def send(self, body, kind="application/json", code=200, extra=()):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in extra:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if url.path == "/":
            return self.send((HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
        if url.path in ("/favicon.ico", "/icon.png"):
            name = "scan.ico" if url.path.endswith(".ico") else "icon.png"
            return self.send((HERE / name).read_bytes(), "image/x-icon" if name.endswith(".ico") else "image/png")
        if url.path == "/api/state":
            return self.send({"job": state["job"], "log": state["log"], "pages": len(state["pages"]),
                              "files": recent(), "folder": str(scans()), "local": self.local(), "app": "ScanRemote",
                              "straighten": straighten.AVAILABLE})
        if url.path == "/api/check":
            if busy.locked():
                return self.send({"ok": True, "name": "", "busy": True})
            result = wia("-Check", timeout=60)
            if result.get("bedW") and result.get("bedH"):
                state["bed"] = (int(result["bedW"]), int(result["bedH"]))
            note("ok" if result.get("ok") else "error",
                 "Scanner ready: " + result.get("name", "") if result.get("ok") else result["message"])
            return self.send(result)
        if url.path == "/api/remote":
            found = [f"http://{a}:{PORT}" for a in addresses()]
            if not found:
                return self.send({"ok": False, "message": "This PC has no network address. Is it connected to Wi-Fi or the router?"})
            pick = query.get("url", [found[0]])[0]
            pick = pick if pick in found else found[0]
            return self.send({"ok": True, "url": pick, "all": found, "svg": qr.svg(pick)})
        if url.path == "/preview.jpg" and state.get("preview") is not None:
            try:                                      # as it will be saved: straightened, then rotated
                tilt = max(-45.0, min(45.0, float(query.get("tilt", ["0"])[0])))
                quarter = int(query.get("q", ["0"])[0]) % 4
            except ValueError:
                tilt, quarter = 0.0, 0
            return self.send(jpeg_bytes(geometry.view(state["preview"], tilt, quarter), 1600), "image/jpeg")
        if url.path == "/api/autocrop":
            if state.get("preview") is None:
                return self.send({"ok": False, "message": "Make a preview first."})
            try:
                tilt = max(-45.0, min(45.0, float(query.get("tilt", ["0"])[0])))
            except ValueError:
                tilt = 0.0
            return self.send({"ok": True, "crop": straighten.content_box(state["preview"], tilt)})
        if url.path == "/api/tilt":
            if state.get("preview") is None:
                return self.send({"ok": False, "message": "Make a preview first."})
            found = straighten.angle(state["preview"])
            return self.send({"ok": True, "tilt": round(found, 1) if found else 0.0, "found": bool(found)})
        if url.path.startswith("/file/"):
            path = scans() / Path(unquote(url.path[6:])).name       # the name only: nothing outside the folder
            if not path.is_file():
                return self.send({"ok": False}, code=404)
            if "thumb" in query and path.suffix.lower() != ".pdf":
                return self.send(jpeg_bytes(Image.open(path), 1600 if query["thumb"][0] == "big" else 240), "image/jpeg")
            kind = {".pdf": "application/pdf", ".png": "image/png"}.get(path.suffix.lower(), "image/jpeg")
            extra = [("Content-Disposition", f'attachment; filename="{path.name}"')] if "download" in query else []
            return self.send(path.read_bytes(), kind, extra=extra)
        self.send({"ok": False}, code=404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:                            # a garbled request must not start a scan with defaults
            return self.send({"ok": False, "message": "The request could not be read."}, code=400)
        if self.path == "/api/scan":
            return self.send(scan(int(data.get("dpi", 200)), data.get("mode", "color"), data.get("format", "jpg"),
                                  bool(data.get("multi")), bool(data.get("preview")),
                                  data.get("crop") if isinstance(data.get("crop"), dict) else None,
                                  bool(data.get("straighten")) and straighten.AVAILABLE,
                                  float(data["tilt"]) if isinstance(data.get("tilt"), (int, float)) else None,
                                  data.get("quarter") if isinstance(data.get("quarter"), int) else 0,
                                  bool(data.get("autocrop")) and straighten.AVAILABLE))
        if self.path == "/api/pdf/finish":
            return self.send(finish_pdf())
        if self.path == "/api/pdf/discard":
            count, state["pages"] = len(state["pages"]), []
            note("ok", f"Discarded {count} unsaved PDF pages")
            return self.send({"ok": True})
        if self.path in ("/api/folder/pick", "/api/folder/reset", "/api/folder/open"):
            if not self.local():
                return self.send({"ok": False, "message": "The save folder can only be changed on the PC."}, code=403)
            if self.path.endswith("pick"):
                return self.send(pick_folder())
            if self.path.endswith("reset"):
                return self.send(set_folder(default_folder()))
            scans().mkdir(parents=True, exist_ok=True)
            os.startfile(scans())
            return self.send({"ok": True})
        self.send({"ok": False}, code=404)


def already_running():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/state", timeout=3) as reply:
            return json.load(reply).get("app") == "ScanRemote"
    except (OSError, ValueError):
        return False


def window():
    """The page in its own window (Chrome app mode, own profile, so closing it is noticed). Blocks until closed."""
    browser = next((p for p in BROWSERS if Path(p).is_file()), None)
    address = f"http://127.0.0.1:{PORT}/"
    if not browser:
        os.startfile(address)                         # neither found: the default browser, and keep serving
        threading.Event().wait()
    DATA.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([browser, "--app=" + address, "--user-data-dir=" + str(DATA / "chrome-window"), "--no-first-run",
                      "--no-default-browser-check", "--window-size=1200,840"]).wait()


if __name__ == "__main__":
    if "--uninstall" in sys.argv:
        sys.exit(product.uninstall("--silent" in sys.argv))
    as_window = (FROZEN or "--window" in sys.argv) and "--server" not in sys.argv   # installed: always a window
    if as_window and already_running():               # a second click on the shortcut: just another window
        window()
        sys.exit(0)
    try:
        server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    except OSError as error:
        sys.exit(f"Cannot start on port {PORT}: {error}. Is ScanRemote already running?")
    print("ScanRemote is running. Scans are saved in:", scans())
    print("On the phone (same Wi-Fi) open one of:")
    for address in addresses():
        print(f"   http://{address}:{PORT}")
    try:
        if as_window:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            window()
        else:
            print("Close this window to stop it.\n", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
