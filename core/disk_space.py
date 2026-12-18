# -*- coding: utf-8 -*-
"""看几个固定位置占了多少空间。不返回用户文件名，不删除文件。"""
from __future__ import annotations

import os
import shutil
from typing import Any, Dict, List, Optional, Sequence, Tuple

_REPARSE = 0x400
_MAX_FILES = 8000


def _is_reparse(path: str) -> bool:
    if os.path.islink(path):
        return True
    try:
        info = os.lstat(path)
    except OSError:
        return True
    return bool(getattr(info, "st_file_attributes", 0) & _REPARSE)


def _fmt(size: int) -> str:
    value = float(max(0, int(size)))
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            if unit == "B":
                return "{} B".format(int(value))
            return "{:.1f} {}".format(value, unit)
        value /= 1024.0
    return "{} B".format(int(size))


def folder_bytes(root: str, max_files: int = _MAX_FILES) -> Dict[str, Any]:
    if not root or not os.path.isdir(root) or _is_reparse(root):
        return {"bytes": 0, "files": 0, "truncated": False, "present": False}
    total = 0
    files = 0
    truncated = False
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        kept = []
        for name in dirnames:
            child = os.path.join(dirpath, name)
            if not _is_reparse(child):
                kept.append(name)
        dirnames[:] = kept
        for name in filenames:
            full = os.path.join(dirpath, name)
            if _is_reparse(full):
                continue
            try:
                total += os.path.getsize(full)
            except OSError:
                continue
            files += 1
            if files >= max_files:
                truncated = True
                return {"bytes": total, "files": files, "truncated": True, "present": True}
    return {"bytes": total, "files": files, "truncated": truncated, "present": True}


def default_targets(environ: Optional[Dict[str, str]] = None) -> List[Tuple[str, str]]:
    env = os.environ if environ is None else environ
    home = env.get("USERPROFILE") or ""
    windir = env.get("SystemRoot") or env.get("WINDIR") or ""
    temp = env.get("TEMP") or env.get("TMP") or ""
    return [
        ("用户临时文件", temp),
        ("Windows 临时文件", os.path.join(windir, "Temp") if windir else ""),
        ("下载", os.path.join(home, "Downloads") if home else ""),
        ("桌面", os.path.join(home, "Desktop") if home else ""),
        ("Windows 更新缓存", os.path.join(windir, "SoftwareDistribution", "Download") if windir else ""),
    ]


def report(environ: Optional[Dict[str, str]] = None,
           targets: Optional[Sequence[Tuple[str, str]]] = None,
           volume: str = "") -> Dict[str, Any]:
    chosen = list(targets) if targets is not None else default_targets(environ)
    rows = []
    for label, path in chosen:
        measured = folder_bytes(path)
        rows.append({
            "label": label,
            "bytes": measured["bytes"],
            "text": _fmt(measured["bytes"]),
            "files": measured["files"],
            "truncated": measured["truncated"],
            "present": measured["present"],
        })
    rows.sort(key=lambda item: item["bytes"], reverse=True)
    drive = volume
    if not drive:
        windir = (environ or os.environ).get("SystemRoot") or os.environ.get("SystemRoot") or ""
        drive = os.path.splitdrive(windir)[0] or "C:"
    free = total = 0
    try:
        usage = shutil.disk_usage(drive + "\\")
        free, total = int(usage.free), int(usage.total)
    except OSError:
        pass
    top = "、".join(
        "{} {}".format(row["label"], row["text"])
        for row in rows if row["bytes"] > 0
    ) or "这几处都很小"
    return {
        "ok": True,
        "drive": drive,
        "free_bytes": free,
        "free_text": _fmt(free),
        "total_bytes": total,
        "total_text": _fmt(total),
        "folders": rows,
        "summary": "{} 剩余 {}。占用：{}。这里只看临时文件、桌面、下载和更新缓存。".format(
            drive, _fmt(free), top,
        ),
    }


def volumes() -> List[Dict[str, Any]]:
    """本机固定盘和可移动盘的容量。不读网络盘，不写磁盘。"""
    if os.name != "nt":
        return []
    import ctypes

    kernel = ctypes.windll.kernel32
    kernel.GetLogicalDriveStringsW.restype = ctypes.c_uint
    needed = int(kernel.GetLogicalDriveStringsW(0, None) or 0)
    if needed <= 0:
        return []
    buf = ctypes.create_unicode_buffer(needed)
    written = int(kernel.GetLogicalDriveStringsW(needed, buf) or 0)
    if written <= 0:
        return []
    raw = ctypes.wstring_at(ctypes.addressof(buf), written)
    letters = [item for item in raw.split("\x00") if item]
    kinds = {2: "removable", 3: "fixed"}
    rows: List[Dict[str, Any]] = []
    for letter in letters:
        kind = kinds.get(int(kernel.GetDriveTypeW(letter) or 0))
        if not kind:
            continue
        try:
            usage = shutil.disk_usage(letter)
        except OSError:
            continue
        total = int(usage.total)
        free = int(usage.free)
        used = max(0, total - free)
        percent = int(round(used * 100 / total)) if total else 0
        rows.append({
            "letter": letter.rstrip("\\"),
            "kind": kind,
            "total_bytes": total,
            "free_bytes": free,
            "used_bytes": used,
            "used_percent": percent,
            "total_text": _fmt(total),
            "free_text": _fmt(free),
            "used_text": _fmt(used),
        })
    rows.sort(key=lambda item: (0 if item["kind"] == "fixed" else 1, item["letter"]))
    return rows


def layout() -> Dict[str, Any]:
    """容量条和磁盘健康。只读，对应现场先看盘再决定清不清理。"""
    rows = volumes()
    health: Dict[str, Any] = {"ok": False, "disks": [], "source": ""}
    try:
        from core.checkup_collect import collect_disk_health
        found = collect_disk_health()
        if isinstance(found, dict):
            health = found
    except Exception as exc:
        health = {"ok": False, "disks": [], "source": "", "error": str(exc)}
    disks = health.get("disks") if isinstance(health.get("disks"), list) else []
    return {
        "ok": True,
        "volumes": rows,
        "disks": disks,
        "health_ok": bool(health.get("ok")),
        "source": str(health.get("source") or ""),
        "note": "只读。扫描不改磁盘。不格式化，不调整分区，不克隆整盘。",
    }
