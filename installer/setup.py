"""Setup program for Scan Remote (Spiders Tech). Built by build.py into one file that carries the program
as payload.zip. Installs for the current user only, no administrator rights:
copies the program, makes the shortcuts, adds the entry under Installed apps (with Uninstall).

    ScanRemoteSetup.exe                         the setup window
    ScanRemoteSetup.exe --silent [--dir=PATH] [--no-desktop]     no window, nothing started"""
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

import product

PAYLOAD = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "payload.zip"


def in_use(folder):
    exe = folder / product.EXE
    if not exe.exists():
        return False
    try:
        with open(exe, "r+b"):
            return False
    except OSError:
        return True


def install(folder, desktop, progress=lambda part: None):
    folder = Path(folder)
    if in_use(folder):
        raise RuntimeError(f"{product.NAME} is open. Close it and try again.")
    if folder.exists() and any(folder.iterdir()) and not (folder / product.EXE).exists():
        raise RuntimeError("That folder is not empty. Choose an empty or new folder.")
    folder.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(folder / "_internal", ignore_errors=True)          # an older version's files
    size = 0
    with zipfile.ZipFile(PAYLOAD) as payload:
        items = payload.infolist()
        total = sum(i.file_size for i in items) or 1
        for item in items:
            payload.extract(item, folder)
            size += item.file_size
            progress(size / total)
    exe = folder / product.EXE
    product.make_shortcut(product.start_shortcut(), exe)
    if desktop:
        product.make_shortcut(product.desktop_shortcut(), exe)
    product.register(folder, size // 1024)
    return exe


def silent(args):
    folder = next((a.split("=", 1)[1] for a in args if a.startswith("--dir=")), None) or product.installed_folder() \
        or product.default_folder()
    try:
        install(folder, "--no-desktop" not in args)
    except Exception as error:
        sys.exit(f"{type(error).__name__}: {error}")


def window():
    import tkinter as tk
    from tkinter import filedialog, ttk

    root = tk.Tk()
    root.title(f"{product.NAME} {product.VERSION} Setup - {product.PUBLISHER}")
    root.resizable(False, False)
    try:
        root.iconbitmap(default=str(PAYLOAD.parent / "scan.ico"))
    except tk.TclError:
        pass
    pad = ttk.Frame(root, padding=22)
    pad.grid()
    ttk.Label(pad, text=product.NAME, font=("Segoe UI", 20)).grid(sticky="w", columnspan=2)
    ttk.Label(pad, text=f"Version {product.VERSION}  ·  {product.PUBLISHER}", foreground="#555").grid(sticky="w", columnspan=2)
    ttk.Label(pad, text="Scan on this PC or from your phone.\nInstalls for your Windows account only; no administrator rights needed.",
              justify="left").grid(sticky="w", columnspan=2, pady=(14, 14))
    ttk.Label(pad, text="Install in:").grid(sticky="w", columnspan=2)
    where = tk.StringVar(value=str(product.installed_folder() or product.default_folder()))
    ttk.Entry(pad, textvariable=where, width=62).grid(row=4, column=0, sticky="we", pady=(2, 10))

    def browse():
        picked = filedialog.askdirectory(parent=root, title="Folder to install Scan Remote in")
        if picked:
            picked = Path(picked)
            where.set(str(picked if picked.name == product.NAME else picked / product.NAME))
    change = ttk.Button(pad, text="Change...", command=browse)
    change.grid(row=4, column=1, padx=(8, 0), pady=(2, 10))
    desktop = tk.BooleanVar(value=True)
    start = tk.BooleanVar(value=True)
    ttk.Checkbutton(pad, text="Shortcut on the desktop", variable=desktop).grid(sticky="w", columnspan=2)
    ttk.Checkbutton(pad, text="Start Scan Remote when setup is done", variable=start).grid(sticky="w", columnspan=2)
    bar = ttk.Progressbar(pad, length=470, maximum=1.0)
    bar.grid(columnspan=2, sticky="we", pady=(16, 6))
    message = ttk.Label(pad, text="", wraplength=470, justify="left")
    message.grid(columnspan=2, sticky="w")
    buttons = ttk.Frame(pad)
    buttons.grid(columnspan=2, sticky="e", pady=(14, 0))
    go = ttk.Button(buttons, text="Install")
    go.grid(row=0, column=0, padx=(0, 8))
    close = ttk.Button(buttons, text="Cancel", command=root.destroy)
    close.grid(row=0, column=1)

    def done(exe, error):
        if error:
            message.config(text=str(error), foreground="#b00020")
            go.config(state="normal")
            change.config(state="normal")
            return
        bar.config(value=1.0)
        message.config(text="Scan Remote is installed. You find it in the Start menu.", foreground="#1b6e2a")
        close.config(text="Finish")
        go.grid_remove()
        if start.get():
            subprocess.Popen([str(exe)], cwd=str(exe.parent))

    def work():
        try:
            exe, error = install(where.get().strip(), desktop.get(), lambda part: root.after(0, bar.config, {"value": part})), None
        except Exception as problem:
            exe, error = None, problem
        root.after(0, done, exe, error)

    def begin():
        go.config(state="disabled")
        change.config(state="disabled")
        message.config(text="Installing...", foreground="#333")
        threading.Thread(target=work, daemon=True).start()
    go.config(command=begin)
    root.mainloop()


if __name__ == "__main__":
    if "--silent" in sys.argv:
        silent(sys.argv[1:])
    else:
        window()
