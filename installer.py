"""
Locky Installer

Built with PyInstaller --uac-admin so Windows shows ONE UAC prompt.
After that, the registered Task Scheduler task runs Locky elevated
at every logon — no further UAC dialogs.

What this installer does:
  1. Copies Locky.exe to %ProgramFiles%/Locky/
  2. Registers a Task Scheduler task (RunLevel=HighestAvailable, restarts on failure)
  3. Creates a Start Menu shortcut that triggers the task (no UAC)
  4. Optionally launches Locky immediately via the task

Bundled file: Locky.exe  (added via PyInstaller --add-data in build.py)
"""

import os
import sys
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Optional

import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox

# ── Paths ─────────────────────────────────────────────────────────────

TASK_NAME   = "LockySelfFocus"
INSTALL_DIR = Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "Locky"
START_MENU  = (
    Path(os.environ["APPDATA"])
    / "Microsoft" / "Windows" / "Start Menu" / "Programs"
)

# Location of Locky.exe that was bundled into this installer by PyInstaller
_MEIPASS    = Path(getattr(sys, "_MEIPASS", Path(__file__).parent / "dist"))
BUNDLED_EXE = _MEIPASS / "Locky.exe"

# ── Palette (matches main app) ────────────────────────────────────────

BG     = "#FFFFFF"
BG2    = "#F5F5F7"
TXT    = "#111111"
TXT2   = "#8E8E93"
ACCENT = "#2563EB"
ACC_H  = "#1D4ED8"
GREEN  = "#16A34A"
BORDER = "#E5E7EB"
DANGER = "#DC2626"

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")


# ── Install logic ─────────────────────────────────────────────────────

def _install(log) -> None:
    """Run all install steps. Calls log(msg, ok=True/False) for progress."""

    # 1 ── Copy exe ─────────────────────────────────────────────────────
    log("Creating install directory…")
    INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    dest = INSTALL_DIR / "Locky.exe"
    shutil.copy2(BUNDLED_EXE, dest)
    log(f"Copied to  {dest}", ok=True)

    # 2 ── Scheduled task ───────────────────────────────────────────────
    log("Registering startup task…")
    xml = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.3" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled></LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>9999</Count>
    </RestartOnFailure>
  </Settings>
  <Actions>
    <Exec>
      <Command>"{dest}"</Command>
    </Exec>
  </Actions>
</Task>"""

    tmp = Path(os.environ.get("TEMP", ".")) / "locky_task.xml"
    tmp.write_text(xml, encoding="utf-16")
    r = subprocess.run(
        ["schtasks", "/Create", "/TN", TASK_NAME, "/XML", str(tmp), "/F"],
        capture_output=True,
    )
    tmp.unlink(missing_ok=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode(errors="ignore") or "schtasks failed")
    log("Startup task registered", ok=True)

    # 3 ── Start Menu shortcut ──────────────────────────────────────────
    log("Creating Start Menu shortcut…")
    _create_shortcut(dest)
    log("Start Menu shortcut created", ok=True)


def _create_shortcut(target_exe: Path) -> None:
    lnk_path = str(START_MENU / "Locky.lnk")
    # Use a tiny VBS one-liner so no CMD/PS window flashes on click
    vbs = (
        f'Set ws=CreateObject("WScript.Shell"):'
        f'ws.Run "schtasks /run /tn {TASK_NAME}",0,False'
    )
    # Write a launcher .vbs alongside the exe
    vbs_path = INSTALL_DIR / "launch.vbs"
    vbs_path.write_text(
        f'Set ws = CreateObject("WScript.Shell")\n'
        f'ws.Run "schtasks /run /tn {TASK_NAME}", 0, False\n',
        encoding="utf-8",
    )

    try:
        import win32com.client  # type: ignore
        shell    = win32com.client.Dispatch("WScript.Shell")
        shortcut = shell.CreateShortcut(lnk_path)
        shortcut.TargetPath      = str(vbs_path)
        shortcut.WorkingDirectory = str(INSTALL_DIR)
        shortcut.Description      = "Locky – Focus Assistant"
        shortcut.IconLocation     = f"{target_exe},0"
        shortcut.save()
    except Exception:
        # Fallback: shortcut points directly to the exe
        try:
            import win32com.client  # type: ignore
            shell    = win32com.client.Dispatch("WScript.Shell")
            shortcut = shell.CreateShortcut(lnk_path)
            shortcut.TargetPath      = str(target_exe)
            shortcut.WorkingDirectory = str(INSTALL_DIR)
            shortcut.Description      = "Locky – Focus Assistant"
            shortcut.save()
        except Exception:
            pass


# ── Installer UI ──────────────────────────────────────────────────────

class InstallerWindow(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Locky Installer")
        self.geometry("460x480")
        self.resizable(False, False)
        self.configure(fg_color=BG)

        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"+{(sw - 460)//2}+{(sh - 480)//2}")

        self._steps: list[tuple[ctk.CTkLabel, ctk.CTkLabel]] = []
        self._build()

    def _build(self):
        # ── Header ────────────────────────────────────────────────────
        ctk.CTkLabel(self, text="Locky",
                     font=("Segoe UI", 28, "bold"), text_color=TXT
                     ).pack(pady=(40, 0))
        ctk.CTkLabel(self, text="Deep focus. Zero distractions.",
                     font=("Segoe UI", 13), text_color=TXT2
                     ).pack(pady=(4, 28))

        # ── Install path display ──────────────────────────────────────
        path_card = ctk.CTkFrame(self, fg_color=BG2, corner_radius=12)
        path_card.pack(padx=40, fill="x")
        ctk.CTkLabel(path_card, text="Install location",
                     font=("Segoe UI", 11), text_color=TXT2, anchor="w"
                     ).pack(padx=16, pady=(12, 2), fill="x")
        ctk.CTkLabel(path_card, text=str(INSTALL_DIR),
                     font=("Segoe UI", 12, "bold"), text_color=TXT, anchor="w"
                     ).pack(padx=16, pady=(0, 12), fill="x")

        # ── Progress steps ────────────────────────────────────────────
        step_labels = [
            "Copy application files",
            "Register startup task",
            "Create Start Menu shortcut",
        ]
        steps_card = ctk.CTkFrame(self, fg_color=BG2, corner_radius=12)
        steps_card.pack(padx=40, pady=20, fill="x")

        for label in step_labels:
            row = ctk.CTkFrame(steps_card, fg_color=BG2)
            row.pack(fill="x", padx=16, pady=6)
            dot = ctk.CTkLabel(row, text="○", font=("Segoe UI", 14),
                               text_color=TXT2, width=24)
            dot.pack(side="left")
            lbl = ctk.CTkLabel(row, text=label, font=("Segoe UI", 13),
                               text_color=TXT2, anchor="w")
            lbl.pack(side="left", padx=8)
            self._steps.append((dot, lbl))

        ctk.CTkFrame(steps_card, fg_color=BG2, height=8).pack()  # bottom padding

        # ── Status line ───────────────────────────────────────────────
        self._status = ctk.CTkLabel(self, text="",
                                     font=("Segoe UI", 11), text_color=TXT2)
        self._status.pack(pady=(0, 8))

        # ── Action button ─────────────────────────────────────────────
        self._btn = ctk.CTkButton(
            self, text="Install", height=50, corner_radius=14,
            font=("Segoe UI", 15, "bold"),
            fg_color=ACCENT, hover_color=ACC_H, text_color="white",
            command=self._start_install,
        )
        self._btn.pack(padx=40, fill="x")

    # ── Install flow ──────────────────────────────────────────────────

    def _start_install(self):
        self._btn.configure(state="disabled", text="Installing…")
        self._status.configure(text="")
        for dot, lbl in self._steps:
            dot.configure(text="○", text_color=TXT2)
            lbl.configure(text_color=TXT2)
        threading.Thread(target=self._run_install, daemon=True).start()

    def _run_install(self):
        step_idx = 0
        step_msgs = {
            "Creating install directory…": 0,
            "Registering startup task…":   1,
            "Creating Start Menu shortcut…": 2,
        }

        def log(msg: str, ok: bool = False):
            nonlocal step_idx

            if msg in step_msgs:
                idx = step_msgs[msg]
                self.after(0, lambda i=idx: (
                    self._steps[i][0].configure(text="…", text_color=ACCENT),
                    self._steps[i][1].configure(text_color=TXT),
                ))
                self.after(0, lambda m=msg: self._status.configure(text=m))
            elif ok:
                idx = step_idx
                step_idx = min(step_idx + 1, len(self._steps) - 1)
                self.after(0, lambda i=idx: (
                    self._steps[i][0].configure(text="✓", text_color=GREEN),
                    self._steps[i][1].configure(text_color=TXT),
                ))

        try:
            _install(log)
            self.after(0, self._on_success)
        except Exception as e:
            self.after(0, lambda: self._on_error(str(e)))

    def _on_success(self):
        self._status.configure(text="")
        self._btn.configure(
            text="Launch Locky",
            state="normal",
            fg_color=GREEN,
            hover_color="#15803D",
            command=self._launch_and_close,
        )

    def _on_error(self, msg: str):
        self._status.configure(text=f"Error: {msg}", text_color=DANGER)
        self._btn.configure(state="normal", text="Retry")

    def _launch_and_close(self):
        subprocess.run(
            ["schtasks", "/run", "/tn", TASK_NAME],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.destroy()


# ── Entry point ───────────────────────────────────────────────────────

def main():
    if not BUNDLED_EXE.exists():
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk(); root.withdraw()
        messagebox.showerror(
            "Locky Installer",
            f"Bundled Locky.exe not found at:\n{BUNDLED_EXE}\n\n"
            "Please use the official Locky_Installer.exe download.",
        )
        root.destroy()
        sys.exit(1)

    app = InstallerWindow()
    app.mainloop()


if __name__ == "__main__":
    main()
