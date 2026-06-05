"""
Build script for Locky.

Produces two executables:
  dist/Locky.exe           – the main focus app (no UAC manifest)
  dist/Locky_Installer.exe – the one-time installer (requireAdministrator manifest)

After building, Locky_Installer.exe is also copied to web/dist/ so it
can be served by Netlify as a direct download.

Prerequisites:
  pip install pyinstaller
  (all other deps already in requirements.txt)

Usage:
  python build.py
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT    = Path(__file__).parent
DIST    = ROOT / "dist"
WEB_DIST = ROOT / "web" / "dist"

# ── Manifests ──────────────────────────────────────────────────────────
# Locky.exe:          asInvoker  (elevation happens via Task Scheduler)
# Locky_Installer.exe requireAdministrator (the one UAC prompt, ever)

APP_MANIFEST = ROOT / "locky_app.manifest"
INS_MANIFEST = ROOT / "locky_installer.manifest"

_APP_MANIFEST_XML = """\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3">
    <security>
      <requestedPrivileges>
        <requestedExecutionLevel level="asInvoker" uiAccess="false"/>
      </requestedPrivileges>
    </security>
  </trustInfo>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">
        true/PM
      </dpiAware>
    </windowsSettings>
  </application>
</assembly>
"""

_INS_MANIFEST_XML = """\
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3">
    <security>
      <requestedPrivileges>
        <requestedExecutionLevel level="requireAdministrator" uiAccess="false"/>
      </requestedPrivileges>
    </security>
  </trustInfo>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">
        true/PM
      </dpiAware>
    </windowsSettings>
  </application>
</assembly>
"""


def run(cmd: list[str]) -> None:
    print(f"\n▶ {' '.join(cmd)}\n")
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        print(f"\n✗ Command failed (exit {result.returncode})")
        sys.exit(result.returncode)


def build():
    # Write manifests
    APP_MANIFEST.write_text(_APP_MANIFEST_XML)
    INS_MANIFEST.write_text(_INS_MANIFEST_XML)

    # ── Step 1: Build Locky.exe ────────────────────────────────────────
    print("=" * 60)
    print("Step 1/2 — Building Locky.exe")
    print("=" * 60)
    # Common hidden imports needed for pywin32 + pystray + customtkinter
    _common = [
        "--collect-all", "customtkinter",       # CTk ships theme/asset files
        "--hidden-import", "pystray._win32",    # Windows tray backend
        "--hidden-import", "win32timezone",     # pywin32 quirk — always needed
        "--hidden-import", "win32gui",
        "--hidden-import", "win32process",
        "--hidden-import", "win32api",
        "--hidden-import", "win32con",
        "--hidden-import", "winreg",
    ]

    run([
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--noconsole",
        "--name", "Locky",
        "--manifest", str(APP_MANIFEST),
        *_common,
        "locky.py",
    ])

    locky_exe = DIST / "Locky.exe"
    if not locky_exe.exists():
        print("✗ Locky.exe not found after build")
        sys.exit(1)
    print(f"\n✓ Locky.exe → {locky_exe}  ({locky_exe.stat().st_size // 1024 // 1024} MB)")

    # ── Step 2: Build Locky_Installer.exe (bundles Locky.exe) ──────────
    print("\n" + "=" * 60)
    print("Step 2/2 — Building Locky_Installer.exe")
    print("=" * 60)

    # PyInstaller --add-data syntax: src;dest_dir  (Windows uses semicolon)
    bundled_exe = f"{locky_exe};."

    run([
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--noconsole",
        "--uac-admin",                    # requireAdministrator via PyInstaller flag
        "--name", "Locky_Installer",
        "--manifest", str(INS_MANIFEST),
        "--add-data", bundled_exe,        # bundle Locky.exe inside the installer
        *_common,
        "--hidden-import", "win32com.client",   # used to create Start Menu shortcut
        "--hidden-import", "win32com.shell",
        "installer.py",
    ])

    installer_exe = DIST / "Locky_Installer.exe"
    if not installer_exe.exists():
        print("✗ Locky_Installer.exe not found after build")
        sys.exit(1)
    mb = installer_exe.stat().st_size // 1024 // 1024
    print(f"\n✓ Locky_Installer.exe → {installer_exe}  ({mb} MB)")

    # ── Step 3: Copy installer to web/dist/ for Netlify ────────────────
    print("\n" + "=" * 60)
    print("Step 3 — Copying installer to web/dist/")
    print("=" * 60)
    WEB_DIST.mkdir(parents=True, exist_ok=True)
    dest = WEB_DIST / "Locky_Installer.exe"
    shutil.copy2(installer_exe, dest)
    print(f"✓ Copied to {dest}")

    # Clean up temp manifests
    APP_MANIFEST.unlink(missing_ok=True)
    INS_MANIFEST.unlink(missing_ok=True)

    print("\n" + "=" * 60)
    print("Build complete!")
    print("=" * 60)
    print(f"  Installer : {installer_exe}")
    print(f"  Web asset : {dest}")
    print()
    print("Next: deploy the  web/  folder to Netlify.")
    print("      The download button will serve  web/dist/Locky_Installer.exe")


if __name__ == "__main__":
    build()
