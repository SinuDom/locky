"""
Process blocker + Chrome policy enforcer.

Strategy:
  - On start(), take a snapshot of currently-running windowed PIDs.
    Those processes are allowed to keep running for the session.
  - Every 2 s, kill any NEW windowed process not in the whitelist.
  - Chrome URL policy is written to HKLM registry so Chrome blocks
    every site except the user's allowlist.  Policies are re-applied
    every 30 s in case they are externally deleted.
"""

import os
import time
import threading
from typing import List, Set

import psutil
import winreg
import win32gui
import win32process

import config as cfg

_CHROME_KEY       = r"SOFTWARE\Policies\Google\Chrome"
_BLOCKLIST_KEY    = _CHROME_KEY + r"\URLBlocklist"
_ALLOWLIST_KEY    = _CHROME_KEY + r"\URLAllowlist"
_HKLM             = winreg.HKEY_LOCAL_MACHINE
_KEY_FLAGS        = winreg.KEY_ALL_ACCESS | winreg.KEY_WOW64_64KEY


class Blocker:
    def __init__(self, allowed_apps: List[str], allowed_urls: List[str]):
        self._allowed_apps = {a.lower() for a in allowed_apps}
        self._allowed_urls = list(allowed_urls)
        self._system       = cfg.SYSTEM_PROCESSES
        self._own_pid      = os.getpid()
        self._snapshot:    Set[int] = set()
        self._running      = False
        self._thread:      threading.Thread | None = None

    # ── Public API ──────────────────────────────────────────────────

    def start(self, snapshot_pids: Set[int]) -> None:
        """Begin blocking. snapshot_pids = PIDs of already-open apps."""
        self._snapshot = set(snapshot_pids)
        self._snapshot.add(self._own_pid)
        self._running = True
        self._apply_chrome_policies()
        self._close_chrome()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Remove all blocking and clean up."""
        self._running = False
        self._remove_chrome_policies()

    # ── Chrome registry policies ────────────────────────────────────

    def _apply_chrome_policies(self) -> None:
        try:
            _ensure_key(_CHROME_KEY)

            # Block everything
            _ensure_key(_BLOCKLIST_KEY)
            _set_value(_BLOCKLIST_KEY, "1", "*")

            # Allow the user's whitelist (clear first, then repopulate)
            _delete_all_values(_ALLOWLIST_KEY)
            _ensure_key(_ALLOWLIST_KEY)

            entries: list[str] = []
            for url in self._allowed_urls:
                url = url.strip().rstrip("/")
                if not url:
                    continue
                entries.append(url)
                if not url.startswith("*."):
                    entries.append(f"*.{url}")

            for i, url in enumerate(entries, 1):
                _set_value(_ALLOWLIST_KEY, str(i), url)

        except Exception as e:
            print(f"[Blocker] Chrome policy write failed: {e}")

    def _remove_chrome_policies(self) -> None:
        _delete_key(_BLOCKLIST_KEY)
        _delete_key(_ALLOWLIST_KEY)

    def _close_chrome(self) -> None:
        """Close Chrome so it picks up new policies on next open."""
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                if (proc.info["name"] or "").lower() == "chrome.exe":
                    proc.terminate()
            except Exception:
                pass

    # ── Process monitoring ──────────────────────────────────────────

    def _get_visible_pids(self) -> Set[int]:
        """Return PIDs of processes that own at least one visible titled window."""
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

    def _kill_unauthorized(self) -> None:
        visible = self._get_visible_pids()
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pid  = proc.info["pid"]
                name = (proc.info["name"] or "").lower()

                if pid == self._own_pid:        continue
                if name in self._system:        continue
                if name in self._allowed_apps:  continue
                if pid  in self._snapshot:      continue  # was open before session
                if pid  not in visible:         continue  # background, leave alone

                proc.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pass

    def _loop(self) -> None:
        tick = 0
        while self._running:
            self._kill_unauthorized()
            if tick % 15 == 0:          # re-apply Chrome policies every 30 s
                self._apply_chrome_policies()
            tick += 1
            time.sleep(2)


# ── Registry helpers ─────────────────────────────────────────────────

def _ensure_key(path: str) -> None:
    k = winreg.CreateKeyEx(_HKLM, path, 0, _KEY_FLAGS)
    winreg.CloseKey(k)


def _set_value(path: str, name: str, value: str) -> None:
    k = winreg.OpenKey(_HKLM, path, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY)
    winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    winreg.CloseKey(k)


def _delete_all_values(path: str) -> None:
    try:
        k = winreg.OpenKey(_HKLM, path, 0, _KEY_FLAGS)
        while True:
            try:
                name, _, _ = winreg.EnumValue(k, 0)
                winreg.DeleteValue(k, name)
            except OSError:
                break
        winreg.CloseKey(k)
    except FileNotFoundError:
        pass


def _delete_key(path: str) -> None:
    try:
        _delete_all_values(path)
        parent, _, child = path.rpartition("\\")
        k = winreg.OpenKey(_HKLM, parent, 0, _KEY_FLAGS)
        winreg.DeleteKey(k, child)
        winreg.CloseKey(k)
    except Exception:
        pass
