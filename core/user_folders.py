# -*- coding: utf-8 -*-
"""把当前用户的桌面、文档、下载等默认位置改到其他盘。

只改当前用户的「用户壳文件夹」注册表，并可选地把原目录复制过去。
不删除原文件夹：确认新位置能用之后，再由用户自己删，避免搬迁失败把文件弄丢。
"""
from __future__ import annotations

import os
import subprocess
from typing import Any, Callable, Dict, List, Optional

FOLDER_SPECS: List[Dict[str, str]] = [
    {"id": "desktop", "label": "桌面", "value": "Desktop"},
    {"id": "documents", "label": "文档", "value": "Personal"},
    {"id": "downloads", "label": "下载", "value": "{374DE290-123F-4565-9164-39C4925E467B}"},
    {"id": "pictures", "label": "图片", "value": "My Pictures"},
    {"id": "music", "label": "音乐", "value": "My Music"},
    {"id": "videos", "label": "视频", "value": "My Video"},
]

_ALIAS = {
    "桌面": "desktop",
    "文档": "documents",
    "下载": "downloads",
    "图片": "pictures",
    "音乐": "music",
    "视频": "videos",
}

_USER_SHELL = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
_SHELL = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders"


def _system_drive() -> str:
    windir = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    return os.path.splitdrive(str(windir))[0].upper() or "C:"


def _spec_map() -> Dict[str, Dict[str, str]]:
    return {row["id"]: row for row in FOLDER_SPECS}


class WinReg:
    """读写当前用户的壳文件夹。测试可以换成内存实现。"""

    def read(self) -> Dict[str, str]:
        import winreg

        values: Dict[str, str] = {}
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _USER_SHELL, 0, winreg.KEY_READ)
        except OSError:
            return values
        with key:
            index = 0
            while True:
                try:
                    name, raw, _typ = winreg.EnumValue(key, index)
                except OSError:
                    break
                values[str(name)] = os.path.expandvars(str(raw or ""))
                index += 1
        return values

    def write(self, name: str, path: str) -> None:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _USER_SHELL, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_EXPAND_SZ, path)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _SHELL, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, path)


def _drive_letter(drive: str) -> str:
    text = str(drive or "").strip().rstrip(":\\/").upper()
    if len(text) != 1 or text < "A" or text > "Z":
        return ""
    return text


def _parse_folders(folders: Any) -> Optional[List[str]]:
    if folders is None or folders == "" or folders == []:
        return [row["id"] for row in FOLDER_SPECS]
    if isinstance(folders, str):
        parts = [part.strip() for part in folders.replace("，", ",").split(",") if part.strip()]
    else:
        try:
            parts = [str(part).strip() for part in folders if str(part).strip()]
        except TypeError:
            return None
    known = _spec_map()
    chosen: List[str] = []
    for part in parts:
        folder_id = _ALIAS.get(part, part.lower())
        if folder_id not in known:
            return None
        if folder_id not in chosen:
            chosen.append(folder_id)
    return chosen or [row["id"] for row in FOLDER_SPECS]


def _robocopy(src: str, dst: str) -> Dict[str, Any]:
    os.makedirs(dst, exist_ok=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["robocopy", src, dst, "/E", "/COPY:DAT", "/XJ", "/R:1", "/W:1", "/NFL", "/NDL", "/NJH", "/NJS", "/NP"],
            capture_output=True,
            text=True,
            timeout=3600,
            creationflags=flags,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    # robocopy 用 0–7 表示复制成功（含有无关文件被跳过）
    if proc.returncode >= 8:
        err = (proc.stderr or proc.stdout or "").strip()
        return {"ok": False, "code": proc.returncode, "error": err[-400:] or "复制失败"}
    return {"ok": True, "code": proc.returncode}


def _nested(left: str, right: str) -> bool:
    try:
        a = os.path.normcase(os.path.abspath(left))
        b = os.path.normcase(os.path.abspath(right))
        return os.path.commonpath([a, b]) in {a, b} and a != b
    except (ValueError, OSError):
        return False


def status(reg: Optional[WinReg] = None) -> Dict[str, Any]:
    """只读：当前这几个用户文件夹指向哪里。"""
    store = reg or WinReg()
    try:
        current = store.read()
    except Exception as exc:
        return {"ok": False, "error": "读不到用户文件夹位置：{}".format(exc), "folders": []}
    rows = []
    for spec in FOLDER_SPECS:
        path = str(current.get(spec["value"]) or "")
        drive = os.path.splitdrive(path)[0].upper()
        rows.append({
            "id": spec["id"],
            "label": spec["label"],
            "path": path,
            "drive": drive,
            "on_system_drive": bool(drive) and drive == _system_drive(),
        })
    return {
        "ok": True,
        "system_drive": _system_drive(),
        "folders": rows,
        "note": "改位置会复制文件并更新当前用户的默认路径，不删除原文件夹。",
    }


def relocate(
    drive: str = "D",
    folders: Any = None,
    move_files: bool = True,
    reg: Optional[WinReg] = None,
    drive_ready: Optional[Callable[[str], bool]] = None,
    copy_tree: Optional[Callable[[str, str], Dict[str, Any]]] = None,
    dest_root: str = "",
) -> Dict[str, Any]:
    """把选定的用户文件夹默认位置改到目标盘的「用户文件」目录。"""
    letter = _drive_letter(drive)
    if not letter:
        return {"ok": False, "error": "盘符不正确，例如 D"}
    if letter + ":" == _system_drive():
        return {"ok": False, "error": "不能改到系统盘 {}".format(_system_drive())}
    ready = drive_ready or (lambda item: os.path.isdir(item + ":\\"))
    if not ready(letter):
        return {"ok": False, "error": "{}: 不存在，先确认这块盘可用".format(letter)}
    chosen = _parse_folders(folders)
    if chosen is None:
        return {"ok": False, "error": "文件夹只能是 desktop/documents/downloads/pictures/music/videos"}

    store = reg or WinReg()
    try:
        current = store.read()
    except Exception as exc:
        return {"ok": False, "error": "读不到当前位置：{}".format(exc)}

    base = str(dest_root or os.path.join(letter + ":\\", "用户文件"))
    copier = copy_tree or _robocopy
    specs = _spec_map()
    done: List[Dict[str, Any]] = []
    for folder_id in chosen:
        spec = specs[folder_id]
        src = str(current.get(spec["value"]) or "")
        dest = os.path.join(base, spec["label"])
        if src and os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dest)):
            done.append({"id": folder_id, "label": spec["label"], "skipped": True, "path": dest, "reason": "已经在目标位置"})
            continue
        if src and (_nested(src, dest) or _nested(dest, src)):
            return {"ok": False, "error": "「{}」的原位置和目标位置嵌套，已停止".format(spec["label"]), "done": done}
        try:
            os.makedirs(dest, exist_ok=True)
        except OSError as exc:
            return {"ok": False, "error": "建不了目录 {}：{}".format(dest, exc), "done": done}
        copied = False
        if move_files and src and os.path.isdir(src):
            result = copier(src, dest)
            if not result.get("ok"):
                return {
                    "ok": False,
                    "error": "复制「{}」失败：{}".format(spec["label"], result.get("error") or "未知错误"),
                    "done": done,
                }
            copied = True
        try:
            store.write(spec["value"], dest)
        except Exception as exc:
            return {"ok": False, "error": "写入「{}」的位置失败：{}".format(spec["label"], exc), "done": done}
        done.append({
            "id": folder_id,
            "label": spec["label"],
            "from": src,
            "path": dest,
            "copied": copied,
            "skipped": False,
        })
    return {
        "ok": True,
        "drive": letter,
        "dest_root": base,
        "folders": done,
        "note": "原文件夹还在。注销一次或重启资源管理器后，新文件会进新位置。确认正常后再手动删除原目录，才能腾出系统盘。",
    }
