"""
Registers Locky as a Windows Task Scheduler task so it:
  - Starts automatically at logon (with highest privilege).
  - Restarts automatically if the process is killed (up to 9999 times,
    1-minute cooldown between attempts).

This makes it very hard to permanently disable by killing the process —
it simply comes back within a minute.
"""

import os
import subprocess
import sys
from pathlib import Path

TASK_NAME = "LockySelfFocus"


def _exe_and_args() -> tuple[str, str]:
    """Return (executable_path, arguments) for the scheduled task."""
    if getattr(sys, "frozen", False):
        # PyInstaller bundle — the exe is self-contained
        return sys.executable, ""
    script = Path(__file__).with_name("locky.py").resolve()
    return sys.executable, f'"{script}"'


def register_startup() -> None:
    exe, args = _exe_and_args()
    args_xml = f"<Arguments>{args}</Arguments>" if args else ""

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
      <Command>"{exe}"</Command>
      {args_xml}
    </Exec>
  </Actions>
</Task>"""

    tmp = Path(os.environ.get("TEMP", ".")) / "locky_task.xml"
    tmp.write_text(xml, encoding="utf-16")
    try:
        subprocess.run(
            ["schtasks", "/Create", "/TN", TASK_NAME, "/XML", str(tmp), "/F"],
            capture_output=True, check=False,
        )
    finally:
        tmp.unlink(missing_ok=True)


def unregister_startup() -> None:
    subprocess.run(
        ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
        capture_output=True, check=False,
    )


def is_registered() -> bool:
    result = subprocess.run(
        ["schtasks", "/Query", "/TN", TASK_NAME],
        capture_output=True, check=False,
    )
    return result.returncode == 0
