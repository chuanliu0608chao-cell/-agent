# -*- coding: utf-8 -*-
"""云打印方案库：扫描外部方案目录，提供打开与启动入口。

只启动用户点选的 exe，不静默安装、不自动下载。
"""
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config
from app_log import get_logger

logger = get_logger("cloud_print")

DEFAULT_SUBPATH = os.path.join("02-打印扫描", "扫描与云打印", "云打印方案（不常用）")
DEFAULT_ROOT = r"F:\收藏软件库\02-打印扫描\扫描与云打印\云打印方案（不常用）"  # 历史兜底
KIND_EXT = {
    ".exe": "installer", ".msi": "installer", ".bat": "script", ".cmd": "script",
    ".pdf": "doc", ".txt": "doc", ".md": "doc",
    ".zip": "archive", ".rar": "archive", ".7z": "archive",
}


def get_root() -> str:
    cfg = app_config.load_config()
    section = cfg.get("cloud_print")
    if isinstance(section, dict) and section.get("root"):
        return str(section["root"])
    from core.paths import software_repo_root
    return os.path.join(software_repo_root(), DEFAULT_SUBPATH)


def set_root(path: str) -> None:
    cfg = app_config.load_config()
    section = cfg.get("cloud_print")
    if not isinstance(section, dict):
        section = {}
        cfg["cloud_print"] = section
    section["root"] = str(path or "").strip()
    app_config.save_config(cfg)


def scan(root: Optional[str] = None, max_items: int = 300) -> Dict[str, Any]:
    base = Path(root or get_root())
    if not base.is_dir():
        return {"root": str(base), "items": [], "error": "云打印方案目录不存在：{}".format(base)}

    items: List[Dict[str, Any]] = []
    for current, dirs, files in os.walk(base):
        rel = Path(current).relative_to(base)
        if len(rel.parts) >= 3:
            dirs[:] = []
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))

        if rel.parts:
            items.append({
                "name": rel.parts[-1],
                "path": current,
                "rel": str(rel),
                "kind": "dir",
                "ext": "",
                "size": 0,
            })
        for name in sorted(files):
            if name.lower() in ("thumbs.db", "desktop.ini") or name.startswith("~$"):
                continue
            full = Path(current) / name
            ext = full.suffix.lower()
            try:
                size = full.stat().st_size
            except Exception:
                size = 0
            items.append({
                "name": name,
                "path": str(full),
                "rel": str(rel / name) if rel.parts else name,
                "kind": KIND_EXT.get(ext, "other"),
                "ext": ext,
                "size": size,
            })
            if len(items) >= max_items:
                return {"root": str(base), "items": items, "truncated": True}
    return {"root": str(base), "items": items, "truncated": False}


def open_path(path: str) -> bool:
    target = Path(path)
    if not target.exists():
        return False
    try:
        os.startfile(str(target))
        return True
    except Exception:
        logger.exception("打开云打印方案失败: %s", path)
        return False


def launch(path: str) -> Dict[str, Any]:
    target = Path(path)
    if not target.is_file():
        return {"ok": False, "error": "文件不存在：{}".format(path)}
    ext = target.suffix.lower()
    if ext not in (".exe", ".msi", ".bat", ".cmd"):
        return {"ok": False, "error": "只允许启动 exe / msi / bat / cmd"}
    try:
        if ext in (".bat", ".cmd"):
            subprocess.Popen(["cmd.exe", "/c", str(target)], cwd=str(target.parent),
                             close_fds=True)
        else:
            os.startfile(str(target))
        logger.info("启动云打印方案: %s", path)
        return {"ok": True, "message": "已启动：{}".format(target.name)}
    except Exception as exc:
        logger.exception("启动云打印方案失败")
        return {"ok": False, "error": str(exc)}