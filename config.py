import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

CONFIG_DIR = Path(os.environ.get("APPDATA", Path.home())) / "Locky"
CONFIG_FILE = CONFIG_DIR / "config.json"

# Processes that are always allowed regardless of user whitelist.
# We only kill processes with visible windows, so most background services
# are already safe — this list covers ones that do have windows.
SYSTEM_PROCESSES: frozenset[str] = frozenset({
    "system", "registry", "idle",
    "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe",
    "services.exe", "lsass.exe", "lsm.exe",
    "svchost.exe", "fontdrvhost.exe", "dwm.exe",
    "explorer.exe", "sihost.exe", "taskhostw.exe",
    "textinputhost.exe", "shellexperiencehost.exe",
    "startmenuexperiencehost.exe", "searchindexer.exe",
    "runtimebroker.exe", "ctfmon.exe", "dllhost.exe",
    "conhost.exe", "applicationframehost.exe",
    "msmpeng.exe", "nissrv.exe", "spoolsv.exe",
    "wudfhost.exe", "audiodg.exe", "tabtip.exe",
    "securityhealthsystray.exe", "securityhealthservice.exe",
    "searchui.exe", "searchapp.exe", "msedgewebview2.exe",
    "smartscreen.exe", "unsecapp.exe", "wermgr.exe",
    "taskmgr.exe", "mmc.exe",
    # Python interpreter variants (for running Locky in dev mode)
    "python.exe", "pythonw.exe", "python3.exe",
    "python3.13.exe", "locky.exe",
})


def _defaults() -> dict:
    return {
        "allowed_apps": ["chrome.exe"],
        "allowed_urls": [],
        "session_end": None,
    }


def load() -> dict:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            for k, v in _defaults().items():
                data.setdefault(k, v)
            return data
        except Exception:
            pass
    return _defaults()


def save(config: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)


def get_session_end(config: dict) -> Optional[datetime]:
    se = config.get("session_end")
    if se:
        try:
            return datetime.fromisoformat(se)
        except Exception:
            pass
    return None


def is_session_active(config: dict) -> bool:
    end = get_session_end(config)
    return end is not None and end > datetime.now()


def start_session(config: dict, duration_seconds: int) -> datetime:
    end = datetime.now() + timedelta(seconds=duration_seconds)
    config["session_end"] = end.isoformat()
    save(config)
    return end


def end_session(config: dict) -> None:
    config["session_end"] = None
    save(config)
