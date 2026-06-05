"""
Locky – entry point.

Admin elevation is handled ONCE at install time by Locky_Installer.exe.
The installer registers a Task Scheduler task (RunLevel=HighestAvailable)
that starts Locky elevated at every logon — no UAC dialog after that.

If this process is not elevated (e.g. user ran locky.exe directly),
we trigger that same task via 'schtasks /run', which starts an elevated
copy without a UAC prompt, and then we exit.
"""

import ctypes
import os
import subprocess
import sys
import threading
from datetime import datetime
from typing import Optional, Set

from PIL import Image, ImageDraw
import pystray

import config as cfg
from blocker import Blocker
from ui_window import LockyWindow

TASK_NAME = "LockySelfFocus"


# ── Elevation helpers ─────────────────────────────────────────────────

def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _launch_via_task() -> bool:
    """Ask Task Scheduler to run the already-elevated task. No UAC needed."""
    result = subprocess.run(
        ["schtasks", "/run", "/tn", TASK_NAME],
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return result.returncode == 0


# ── Tray icon ─────────────────────────────────────────────────────────

def _make_icon(active: bool = False) -> Image.Image:
    sz  = 64
    img = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    d   = ImageDraw.Draw(img)
    col = "#DC2626" if active else "#2563EB"

    d.rounded_rectangle([10, 30, 54, 58], radius=7, fill=col)
    for t in range(6):
        d.arc([17 + t, 10 + t, 47 - t, 38 - t], start=180, end=0, fill=col, width=1)
    kx, ky = 32, 44
    d.ellipse([kx - 5, ky - 6, kx + 5, ky + 4], fill="white")
    d.rectangle([kx - 2, ky, kx + 2, ky + 8],   fill="white")
    return img


# ── Windowed-PID snapshot ─────────────────────────────────────────────

def _windowed_pids() -> Set[int]:
    import win32gui, win32process
    pids: Set[int] = set()

    def cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd):
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                pids.add(pid)
            except Exception:
                pass

    win32gui.EnumWindows(cb, None)
    return pids


# ── App ───────────────────────────────────────────────────────────────

class App:
    def __init__(self):
        self._config:  dict                  = cfg.load()
        self._blocker: Optional[Blocker]     = None
        self._window:  Optional[LockyWindow] = None
        self._icon:    Optional[pystray.Icon] = None

    def run(self) -> None:
        resuming = cfg.is_session_active(self._config)
        if resuming:
            self._begin_blocking(snapshot=_windowed_pids())

        self._window = LockyWindow(
            on_start  = self._on_start,
            on_unlock = self._on_unlock,
            config    = self._config,
        )
        self._window.withdraw()

        if resuming:
            end = cfg.get_session_end(self._config)
            self._window.after(0, lambda: self._window.show_locked(end))
            self._window.after(0, self._window.deiconify)

        threading.Thread(target=self._run_tray, daemon=True).start()
        self._window.mainloop()

    # ── Tray ─────────────────────────────────────────────────────────

    def _run_tray(self) -> None:
        active = cfg.is_session_active(self._config)
        self._icon = pystray.Icon(
            "Locky",
            icon  = _make_icon(active),
            title = "Locky – Click to open",
            menu  = pystray.Menu(
                pystray.MenuItem("Open Locky", self._tray_open, default=True),
                pystray.MenuItem(
                    "Quit",
                    self._tray_quit,
                    enabled=lambda _: not cfg.is_session_active(self._config),
                ),
            ),
        )
        self._icon.run()

    def _tray_open(self, icon, item) -> None:
        if self._window:
            self._window.after(0, self._window.deiconify)
            self._window.after(0, self._window.lift)
            self._window.after(0, self._window.focus_force)

    def _tray_quit(self, icon, item) -> None:
        if cfg.is_session_active(self._config):
            return
        if self._icon:
            self._icon.stop()
        if self._window:
            self._window.after(0, self._window.destroy)

    # ── Session callbacks ─────────────────────────────────────────────

    def _on_start(self, duration_seconds: int) -> None:
        cfg.start_session(self._config, duration_seconds)
        snapshot = _windowed_pids()
        snapshot.add(os.getpid())
        self._begin_blocking(snapshot)
        end = cfg.get_session_end(self._config)
        self._window.show_locked(end)
        if self._icon:
            self._icon.icon  = _make_icon(active=True)
            self._icon.title = "Locky – Focus active"

    def _on_unlock(self) -> None:
        if self._blocker:
            self._blocker.stop()
            self._blocker = None
        cfg.end_session(self._config)
        self._window.show_setup()
        if self._icon:
            self._icon.icon  = _make_icon(active=False)
            self._icon.title = "Locky – Click to open"

    def _begin_blocking(self, snapshot: Set[int]) -> None:
        self._blocker = Blocker(
            list(self._config.get("allowed_apps", [])),
            list(self._config.get("allowed_urls", [])),
        )
        self._blocker.start(snapshot)


# ── Entry point ───────────────────────────────────────────────────────

def main() -> None:
    if not _is_admin():
        # Elevation is handled by the Task Scheduler task created at install.
        # Start that task (no UAC prompt) and exit this non-elevated copy.
        if _launch_via_task():
            sys.exit(0)

        # Task not found — installer hasn't been run yet.
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(
            "Locky – Not Installed",
            "Please run Locky_Installer.exe first to set up the application.\n\n"
            "Download it from the Locky website.",
        )
        root.destroy()
        sys.exit(1)

    App().run()


if __name__ == "__main__":
    main()
