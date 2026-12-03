# -*- coding: utf-8 -*-
"""NAPS2 scanner tool integration (GPL-3.0, optional)."""
from __future__ import annotations
import os, shutil, subprocess, hashlib
from pathlib import Path
from typing import Any, Dict

_NAPS2_DIR = Path(__file__).resolve().parent.parent / "naps2"
_MSI = _NAPS2_DIR / "naps2-8.6.1-win-x64.msi"
_OCR_FAST = _NAPS2_DIR / "components" / "tesseract4" / "fast"
_INSTALL_DIR = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "NAPS2"
_LAUNCHER = _INSTALL_DIR / "NAPS2.exe"
_SHA256 = "db9768a748cc3de5b21a4fbab468deca900eec9acf7b2b52a8d257da996e9aa2"


def _available() -> bool:
    return _MSI.is_file() and _OCR_FAST.joinpath("chi_sim.traineddata").is_file()


def _installed() -> bool:
    return _LAUNCHER.is_file()


def _appdata_path() -> Path:
    appdata = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
    return Path(appdata) / "NAPS2"


def status() -> Dict[str, Any]:
    available = _available()
    installed = _installed()
    appdata = _appdata_path()
    ocr_fast = appdata / "components" / "tesseract4" / "fast"
    ocr_ok = (ocr_fast.joinpath("chi_sim.traineddata").is_file() and
              ocr_fast.joinpath("eng.traineddata").is_file())
    return {
        "available": available,
        "installed": installed,
        "launcher": str(_LAUNCHER) if installed else "",
        "ocr_ready": ocr_ok,
        "msi_sha256_valid": _msi_valid() if available else False,
    }


def _msi_valid() -> bool:
    try:
        h = hashlib.sha256(_MSI.read_bytes()).hexdigest()
        return h == _SHA256
    except Exception:
        return False


def install() -> Dict[str, Any]:
    """Install NAPS2 from bundled MSI, deploy OCR dictionaries."""
    if not _available():
        return {"ok": False, "error": "NAPS2 package missing"}
    if not _msi_valid():
        return {"ok": False, "error": "MSI SHA256 check failed"}
    if _installed():
        return {"ok": True, "message": "already installed", "launcher": str(_LAUNCHER)}
    cmd = ["msiexec", "/i", str(_MSI), "/qn", "/norestart", "ALLUSERS=1"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    if r.returncode != 0:
        return {"ok": False, "error": f"install failed exit={r.returncode}"}
    if not _LAUNCHER.is_file():
        return {"ok": False, "error": "NAPS2.exe not found after install"}
    _deploy_ocr()
    return {"ok": True, "message": "installed ok", "launcher": str(_LAUNCHER)}


def _deploy_ocr() -> None:
    if not _OCR_FAST.is_dir():
        return
    dst = _appdata_path() / "components" / "tesseract4" / "fast"
    dst.mkdir(parents=True, exist_ok=True)
    for f in _OCR_FAST.glob("*.traineddata"):
        shutil.copy2(f, dst / f.name)


def launch() -> Dict[str, Any]:
    if not _installed():
        return {"ok": False, "error": "not installed, call install() first"}
    try:
        subprocess.Popen([str(_LAUNCHER)], cwd=str(_INSTALL_DIR))
        return {"ok": True, "message": "launched"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def uninstall() -> Dict[str, Any]:
    if not _installed():
        return {"ok": True, "message": "not installed"}
    try:
        cmd = ["msiexec", "/x", str(_MSI), "/qn", "/norestart"]
        r = subprocess.run(cmd, capture_output=True, timeout=120)
        if r.returncode == 0 and not _LAUNCHER.is_file():
            return {"ok": True, "message": "uninstalled"}
        return {"ok": False, "error": f"uninstall failed exit={r.returncode}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}