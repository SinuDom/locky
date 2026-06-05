"""
Locky – main UI window.

Three screens share the same CTk window; only one is pack'd at a time.
  Setup    → set duration, open settings, start session
  Locked   → animated countdown + 5-minute hold-to-unlock button
  Settings → scrollable whitelist editor for apps and URLs
"""

import ctypes
import time
from datetime import datetime
from typing import Callable, Optional

import customtkinter as ctk
import tkinter as tk

# ── Palette ──────────────────────────────────────────────────────────
BG       = "#FFFFFF"
BG2      = "#F5F5F7"
TXT      = "#111111"
TXT2     = "#8E8E93"
ACCENT   = "#2563EB"
ACC_H    = "#1D4ED8"
ACC_LITE = "#DBEAFE"
DANGER   = "#DC2626"
BORDER   = "#E5E7EB"

WIN_W, WIN_H = 440, 560

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")


# ── Helpers ───────────────────────────────────────────────────────────

def _lbutton_held() -> bool:
    """True if the left mouse button is physically down (OS-level check)."""
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)


def _lerp_hex(t: float) -> str:
    """Interpolate TXT (#111111) → BG (#FFFFFF). t=0 dark, t=1 white."""
    t = max(0.0, min(1.0, t))
    v = int(0x11 + (0xFF - 0x11) * t)
    return f"#{v:02x}{v:02x}{v:02x}"


# ── CountdownCanvas ───────────────────────────────────────────────────

class CountdownCanvas(tk.Canvas):
    """
    Animated HH : MM : SS display.
    Changed digit-pairs slide up/fade out while the new pair
    slides in from below — a flip-board feel.
    """

    _FP   = ("Segoe UI", 74)   # digit pair
    _FC   = ("Segoe UI", 56)   # colon
    _FL   = ("Segoe UI", 10)   # sub-label
    _H    = 168
    _SLIP = 56                  # animation travel (px)

    def __init__(self, parent):
        w = WIN_W - 60
        super().__init__(parent, width=w, height=self._H,
                         bg=BG, highlightthickness=0)
        self._prev       = (-1, -1, -1)
        self._items:     dict[str, int]  = {}
        self._animating: dict[str, bool] = {}
        self._cx         = w // 2
        self._cy         = self._H // 2 - 10
        self._build()

    def _build(self) -> None:
        cx, cy = self._cx, self._cy
        g = {
            "hh": cx - 135, "c1": cx - 67,
            "mm": cx,        "c2": cx + 67,
            "ss": cx + 135,
        }
        lbl_y = cy + 52
        for key in ("hh", "mm", "ss"):
            x = g[key]
            self._items[key] = self.create_text(
                x, cy, text="00", font=self._FP, fill=TXT, anchor="center"
            )
            self._animating[key] = False
            self.create_text(x, lbl_y,
                             text={"hh": "HRS", "mm": "MIN", "ss": "SEC"}[key],
                             font=self._FL, fill=TXT2, anchor="center")
        for key in ("c1", "c2"):
            self._items[key] = self.create_text(
                g[key], cy - 4, text=":", font=self._FC, fill=TXT2, anchor="center"
            )

    def tick(self, h: int, m: int, s: int) -> None:
        if (h, m, s) == self._prev:
            return
        ph, pm, ps = self._prev
        self._prev = (h, m, s)
        new = {"hh": f"{h:02d}", "mm": f"{m:02d}", "ss": f"{s:02d}"}
        old = {
            "hh": f"{ph:02d}" if ph >= 0 else "00",
            "mm": f"{pm:02d}" if pm >= 0 else "00",
            "ss": f"{ps:02d}" if ps >= 0 else "00",
        }
        for key in ("hh", "mm", "ss"):
            if new[key] != old[key]:
                self._animate(key, new[key])

    def _animate(self, key: str, new_text: str) -> None:
        if self._animating[key]:
            self.itemconfig(self._items[key], text=new_text)
            return

        self._animating[key] = True
        item   = self._items[key]
        cx, cy = self.coords(item)

        ghost = self.create_text(cx, cy, text=self.itemcget(item, "text"),
                                  font=self._FP, fill=TXT, anchor="center")
        self.tag_raise(ghost)

        self.itemconfig(item, text=new_text, fill=BG)
        self.coords(item, cx, cy + self._SLIP)
        self.tag_raise(item)

        STEPS, DT = 10, 16

        def step(n: int) -> None:
            t    = n / STEPS
            ease = t * (2 - t)

            self.coords(ghost, cx, cy - ease * self._SLIP)
            self.itemconfig(ghost, fill=_lerp_hex(ease))

            self.coords(item, cx, cy + (1 - ease) * self._SLIP)
            self.itemconfig(item, fill=_lerp_hex(1 - ease))

            if n < STEPS:
                self.after(DT, lambda: step(n + 1))
            else:
                self.delete(ghost)
                self.coords(item, cx, cy)
                self.itemconfig(item, fill=TXT)
                self._animating[key] = False

        step(0)


# ── HoldButton ────────────────────────────────────────────────────────

class HoldButton(tk.Canvas):
    """
    Large circle the user must press-and-hold for HOLD_SEC continuous seconds.
    A clockwise arc fills as they hold; releasing resets to zero.
    """

    HOLD_SEC = 300   # 5 minutes
    R        = 92
    STROKE   = 11

    def __init__(self, parent, on_unlock: Callable):
        size = self.R * 2 + 24
        super().__init__(parent, width=size, height=size,
                         bg=BG, highlightthickness=0)
        self._on_unlock = on_unlock
        self._holding   = False
        self._fired     = False
        self._t0:       Optional[float] = None
        self._progress  = 0.0
        self._arc_id:   Optional[int]  = None
        cx = cy          = self.R + 12
        self._cx, self._cy = cx, cy

        self.create_oval(cx - self.R, cy - self.R,
                         cx + self.R, cy + self.R,
                         fill=BG2, outline=BORDER, width=2)

        self._lbl_top = self.create_text(
            cx, cy - 20, text="HOLD",
            font=("Segoe UI", 15, "bold"), fill=TXT, anchor="center")
        self._lbl_mid = self.create_text(
            cx, cy + 10, text="5:00",
            font=("Segoe UI", 26, "bold"), fill=TXT, anchor="center")
        self._lbl_bot = self.create_text(
            cx, cy + 38, text="to unlock",
            font=("Segoe UI", 11), fill=TXT2, anchor="center")

        self.bind("<ButtonPress-1>",   self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._tick()

    def _on_press(self, e: tk.Event) -> None:
        if self._fired:
            return
        dx, dy = e.x - self._cx, e.y - self._cy
        if dx * dx + dy * dy <= self.R ** 2:
            self._holding = True
            self._t0      = time.monotonic()

    def _on_release(self, e: tk.Event) -> None:
        self._holding = False
        self._t0      = None

    def reset_state(self) -> None:
        self._holding  = False
        self._fired    = False
        self._t0       = None
        self._progress = 0.0
        self._redraw()

    def _tick(self) -> None:
        if self._holding:
            if not _lbutton_held():
                self._holding  = False
                self._t0       = None
                self._progress = 0.0
            else:
                elapsed        = time.monotonic() - (self._t0 or time.monotonic())
                self._progress = min(elapsed / self.HOLD_SEC, 1.0)
                if self._progress >= 1.0 and not self._fired:
                    self._fired = True
                    self._redraw()
                    self.after(0, self._on_unlock)
                    return
        else:
            self._progress = 0.0

        self._redraw()
        self.after(80, self._tick)

    def _redraw(self) -> None:
        if self._arc_id:
            self.delete(self._arc_id)
            self._arc_id = None

        p = self._progress
        if p > 0:
            r     = self.R - self.STROKE // 2
            cx, cy = self._cx, self._cy
            color = DANGER if p > 0.85 else ACCENT
            self._arc_id = self.create_arc(
                cx - r, cy - r, cx + r, cy + r,
                start=90, extent=-(p * 360),
                style=tk.ARC, outline=color, width=self.STROKE,
            )

        remaining = self.HOLD_SEC * (1.0 - p)
        m = int(remaining) // 60
        s = int(remaining) % 60
        self.itemconfig(self._lbl_mid, text=f"{m}:{s:02d}")

        if self._fired:
            self.itemconfig(self._lbl_top, text="UNLOCKED", fill=ACCENT)
            self.itemconfig(self._lbl_mid,               fill=ACCENT)
        elif self._holding:
            self.itemconfig(self._lbl_top, text="HOLDING...", fill=ACCENT)
            self.itemconfig(self._lbl_mid,                    fill=ACCENT)
        else:
            self.itemconfig(self._lbl_top, text="HOLD", fill=TXT)
            self.itemconfig(self._lbl_mid,              fill=TXT)


# ── Spinner ───────────────────────────────────────────────────────────

class Spinner(ctk.CTkFrame):
    def __init__(self, parent, var: tk.IntVar, lo: int, hi: int, label: str, **kw):
        super().__init__(parent, fg_color=BG2, corner_radius=14, **kw)
        self._var, self._lo, self._hi = var, lo, hi

        _b = dict(width=52, height=34, corner_radius=10,
                  font=("Segoe UI", 12), fg_color=BG,
                  hover_color=ACC_LITE, text_color=TXT,
                  border_width=1, border_color=BORDER)

        ctk.CTkButton(self, text="▲", **_b, command=self._inc).pack(padx=14, pady=(14, 0))
        ctk.CTkLabel(self, textvariable=var,
                     font=("Segoe UI", 38, "bold"),
                     text_color=TXT, width=70).pack()
        ctk.CTkLabel(self, text=label,
                     font=("Segoe UI", 10), text_color=TXT2).pack()
        ctk.CTkButton(self, text="▼", **_b, command=self._dec).pack(padx=14, pady=(0, 14))

    def _inc(self): self._var.set(min(self._var.get() + 1, self._hi))
    def _dec(self): self._var.set(max(self._var.get() - 1, self._lo))


# ── Main Window ───────────────────────────────────────────────────────

class LockyWindow(ctk.CTk):
    """
    Three-screen focus app.  Exactly one screen is pack'd at any time;
    the others are hidden with pack_forget.
    """

    def __init__(
        self,
        on_start:  Callable[[int], None],
        on_unlock: Callable,
        config:    dict,
    ):
        super().__init__()
        self._on_start  = on_start
        self._on_unlock = on_unlock
        self._cfg       = config

        self.title("Locky")
        self.geometry(f"{WIN_W}x{WIN_H}")
        self.resizable(False, False)
        self.configure(fg_color=BG)
        self.protocol("WM_DELETE_WINDOW", self.withdraw)

        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"+{(sw - WIN_W)//2}+{(sh - WIN_H)//2}")

        self._session_end: Optional[datetime] = None
        self._tick_id:     Optional[str]      = None
        self._countdown:   Optional[CountdownCanvas] = None
        self._hold_btn:    Optional[HoldButton]      = None
        self._hint_lbl:    Optional[ctk.CTkLabel]    = None
        self._start_btn:   Optional[ctk.CTkButton]   = None

        # Settings list storage
        self._apps_frame: Optional[ctk.CTkFrame] = None
        self._urls_frame: Optional[ctk.CTkFrame] = None
        self._app_vars:   list[tk.StringVar] = []
        self._url_vars:   list[tk.StringVar] = []

        # Build all three screens (not yet shown)
        self._f_setup    = self._build_setup()
        self._f_locked   = self._build_locked()
        self._f_settings = self._build_settings()

        # Show setup by default
        self._f_setup.pack(fill="both", expand=True)

    # ── Screen builders ───────────────────────────────────────────────

    def _build_setup(self) -> ctk.CTkFrame:
        f = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)

        ctk.CTkLabel(f, text="Locky",
                     font=("Segoe UI", 26, "bold"), text_color=TXT
                     ).pack(pady=(46, 0))
        ctk.CTkLabel(f, text="Deep focus, zero distractions.",
                     font=("Segoe UI", 13), text_color=TXT2
                     ).pack(pady=(4, 32))

        card = ctk.CTkFrame(f, fg_color=BG2, corner_radius=18)
        card.pack(padx=44, fill="x")

        ctk.CTkLabel(card, text="Set focus duration",
                     font=("Segoe UI", 12), text_color=TXT2
                     ).pack(pady=(18, 12))

        row = ctk.CTkFrame(card, fg_color=BG2)
        row.pack(pady=(0, 18))

        self._hrs = tk.IntVar(value=1)
        self._mns = tk.IntVar(value=0)

        Spinner(row, self._hrs, 0, 23, "HRS").pack(side="left", padx=14)
        ctk.CTkLabel(row, text=":", font=("Segoe UI", 42),
                     text_color=TXT2, width=22).pack(side="left")
        Spinner(row, self._mns, 0, 59, "MIN").pack(side="left", padx=14)

        ctk.CTkFrame(f, fg_color=BORDER, height=1).pack(padx=44, pady=28, fill="x")

        self._start_btn = ctk.CTkButton(
            f, text="Start Focus", height=50, corner_radius=14,
            font=("Segoe UI", 15, "bold"),
            fg_color=ACCENT, hover_color=ACC_H, text_color="white",
            command=self._start_clicked,
        )
        self._start_btn.pack(padx=44, fill="x")

        ctk.CTkButton(
            f, text="Settings", height=40, corner_radius=14,
            font=("Segoe UI", 13), fg_color=BG2,
            hover_color=BORDER, text_color=TXT2,
            command=self.show_settings,
        ).pack(padx=44, pady=10, fill="x")

        return f

    def _build_locked(self) -> ctk.CTkFrame:
        f = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)

        ctk.CTkLabel(f, text="FOCUS MODE",
                     font=("Segoe UI", 11, "bold"), text_color=ACCENT
                     ).pack(pady=(34, 0))

        self._countdown = CountdownCanvas(f)
        self._countdown.pack(padx=30, pady=(8, 0))

        self._hint_lbl = ctk.CTkLabel(
            f, text="", font=("Segoe UI", 11), text_color=TXT2
        )
        self._hint_lbl.pack(pady=(4, 6))

        self._hold_btn = HoldButton(f, on_unlock=self._unlock_fired)
        self._hold_btn.pack()

        ctk.CTkLabel(
            f, text="Hold continuously for 5 minutes to unlock",
            font=("Segoe UI", 10), text_color=TXT2,
        ).pack(pady=(6, 0))

        return f

    def _build_settings(self) -> ctk.CTkFrame:
        f = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)

        # ── Header ────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(f, fg_color=BG)
        hdr.pack(padx=30, pady=(28, 8), fill="x")

        ctk.CTkButton(
            hdr, text="← Back", width=72, height=30, corner_radius=8,
            font=("Segoe UI", 12), fg_color=BG2, hover_color=BORDER,
            text_color=TXT, command=self.show_setup,
        ).pack(side="left")
        ctk.CTkLabel(hdr, text="Settings",
                     font=("Segoe UI", 16, "bold"), text_color=TXT
                     ).pack(side="left", padx=14)

        # ── Save button (packed before scroll so it anchors to bottom) ─
        ctk.CTkButton(
            f, text="Save", height=46, corner_radius=14,
            font=("Segoe UI", 14, "bold"),
            fg_color=ACCENT, hover_color=ACC_H, text_color="white",
            command=self._save_settings,
        ).pack(side="bottom", padx=30, pady=16, fill="x")

        # ── Scrollable body ───────────────────────────────────────────
        scroll = ctk.CTkScrollableFrame(f, fg_color=BG, corner_radius=0)
        scroll.pack(padx=30, fill="both", expand=True)

        # Apps
        ctk.CTkLabel(scroll, text="Allowed Apps",
                     font=("Segoe UI", 13, "bold"), text_color=TXT,
                     anchor="w").pack(fill="x", pady=(4, 2))
        ctk.CTkLabel(scroll,
                     text="Apps not on this list will be blocked from opening.",
                     font=("Segoe UI", 11), text_color=TXT2,
                     anchor="w").pack(fill="x", pady=(0, 8))

        self._apps_frame = ctk.CTkFrame(scroll, fg_color=BG2, corner_radius=10)
        self._apps_frame.pack(fill="x")

        ctk.CTkButton(
            scroll, text="+ Add App", height=32, corner_radius=8,
            font=("Segoe UI", 12), fg_color=BG2, hover_color=BORDER,
            text_color=ACCENT, border_width=1, border_color=ACCENT,
            command=lambda: self._add_row(self._apps_frame, self._app_vars, ""),
        ).pack(anchor="w", pady=(8, 0))

        ctk.CTkFrame(scroll, fg_color=BORDER, height=1).pack(fill="x", pady=20)

        # URLs
        ctk.CTkLabel(scroll, text="Allowed Websites  (Chrome only)",
                     font=("Segoe UI", 13, "bold"), text_color=TXT,
                     anchor="w").pack(fill="x", pady=(0, 2))
        ctk.CTkLabel(scroll,
                     text="Only these domains will load in Chrome during focus.",
                     font=("Segoe UI", 11), text_color=TXT2,
                     anchor="w").pack(fill="x", pady=(0, 8))

        self._urls_frame = ctk.CTkFrame(scroll, fg_color=BG2, corner_radius=10)
        self._urls_frame.pack(fill="x")

        ctk.CTkButton(
            scroll, text="+ Add Website", height=32, corner_radius=8,
            font=("Segoe UI", 12), fg_color=BG2, hover_color=BORDER,
            text_color=ACCENT, border_width=1, border_color=ACCENT,
            command=lambda: self._add_row(self._urls_frame, self._url_vars, ""),
        ).pack(anchor="w", pady=(8, 0))

        return f

    def _add_row(
        self,
        container: ctk.CTkFrame,
        var_list:  list[tk.StringVar],
        value:     str,
    ) -> tk.StringVar:
        var = tk.StringVar(value=value)
        var_list.append(var)
        row = ctk.CTkFrame(container, fg_color=BG2)
        row.pack(fill="x", padx=10, pady=4)
        ctk.CTkEntry(
            row, textvariable=var, font=("Segoe UI", 12),
            fg_color="white", border_color=BORDER, height=34, corner_radius=6,
        ).pack(side="left", fill="x", expand=True)

        def _remove():
            try:
                var_list.remove(var)
            except ValueError:
                pass
            row.destroy()

        ctk.CTkButton(
            row, text="✕", width=30, height=34, corner_radius=6,
            font=("Segoe UI", 13), fg_color=BG2,
            hover_color="#FEE2E2", text_color=DANGER,
            command=_remove,
        ).pack(side="left", padx=(6, 0))
        return var

    def _populate_lists(self) -> None:
        for frame, vlist, key in [
            (self._apps_frame, self._app_vars, "allowed_apps"),
            (self._urls_frame, self._url_vars, "allowed_urls"),
        ]:
            if frame is None:
                continue
            for w in frame.winfo_children():
                w.destroy()
            vlist.clear()
            for val in self._cfg.get(key, []):
                self._add_row(frame, vlist, val)

    # ── Screen transitions ────────────────────────────────────────────

    def _hide_all(self) -> None:
        for f in (self._f_setup, self._f_locked, self._f_settings):
            f.pack_forget()

    def show_setup(self) -> None:
        self._stop_tick()
        self._hide_all()
        self._f_setup.pack(fill="both", expand=True)

    def show_locked(self, session_end: datetime) -> None:
        self._session_end = session_end
        if self._hold_btn:
            self._hold_btn.reset_state()
        self._update_hint()
        self._hide_all()
        self._f_locked.pack(fill="both", expand=True)
        self._start_tick()

    def show_settings(self) -> None:
        self._populate_lists()
        self._hide_all()
        self._f_settings.pack(fill="both", expand=True)

    # ── Countdown tick ────────────────────────────────────────────────

    def _start_tick(self) -> None:
        self._stop_tick()
        self._do_tick()

    def _stop_tick(self) -> None:
        if self._tick_id:
            self.after_cancel(self._tick_id)
            self._tick_id = None

    def _do_tick(self) -> None:
        if self._session_end is None:
            return
        remaining = max(0.0, (self._session_end - datetime.now()).total_seconds())
        h = int(remaining) // 3600
        m = (int(remaining) % 3600) // 60
        s = int(remaining) % 60
        if self._countdown:
            self._countdown.tick(h, m, s)
        if remaining <= 0:
            self._unlock_fired()
            return
        self._tick_id = self.after(250, self._do_tick)

    # ── Actions ───────────────────────────────────────────────────────

    def _start_clicked(self) -> None:
        total = self._hrs.get() * 3600 + self._mns.get() * 60
        if total < 60:
            if self._start_btn:
                self._start_btn.configure(fg_color=DANGER)
                self.after(500, lambda: self._start_btn.configure(fg_color=ACCENT))
            return
        self._on_start(total)

    def _unlock_fired(self) -> None:
        self._stop_tick()
        self._session_end = None
        self._on_unlock()

    def _update_hint(self) -> None:
        apps  = [a.replace(".exe", "") for a in self._cfg.get("allowed_apps", [])]
        urls  = self._cfg.get("allowed_urls", [])
        parts = apps + urls
        text  = "Allowed: " + "  ·  ".join(parts[:5]) if parts else ""
        if self._hint_lbl:
            self._hint_lbl.configure(text=text)

    def _save_settings(self) -> None:
        import config as cfg_mod
        self._cfg["allowed_apps"] = [
            v.get().strip() for v in self._app_vars if v.get().strip()
        ]
        self._cfg["allowed_urls"] = [
            v.get().strip() for v in self._url_vars if v.get().strip()
        ]
        cfg_mod.save(self._cfg)
        self.show_setup()
