# -*- coding: utf-8 -*-
"""驱动库：外部目录扫描、按诊断结果推荐、厂商/驱动站链接。

安全边界：
- 只启动用户点选的 exe/msi，不做静默安装；
- 不自动解压压缩包、不自动下载驱动；
- 官网与驱动站只用固定 https 链接，页面显式点击才打开。
"""
import os
import re
import subprocess
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config
from app_log import get_logger

logger = get_logger("driver_library")

DEFAULT_ROOT = r"F:\U盘\打印相关\驱动和工具"

FILE_KINDS = {
    ".exe": "installer", ".msi": "installer",
    ".zip": "archive", ".rar": "archive", ".7z": "archive", ".iso": "archive",
    ".inf": "inf", ".cab": "inf",
    ".pdf": "doc", ".txt": "doc", ".doc": "doc", ".docx": "doc",
    ".mp4": "video", ".avi": "video", ".mkv": "video",
}
SKIP_NAMES = {"thumbs.db", "desktop.ini", "~$"}

# 厂商官网驱动页（只收录确定可用的入口）
BRAND_LINKS = {
    "惠普": "https://support.hp.com/cn-zh/drivers",
    "佳能": "https://www.canon.com.cn/supports/download/",
    "爱普生": "https://www.epson.com.cn/tech_support/",
    "兄弟": "https://www.brother.cn/support",
    "联想": "https://support.lenovo.com.cn/",
    "奔图": "https://www.pantum.cn/",
    "京瓷": "https://www.kyocera.com.cn/",
    "柯美": "https://www.konicaminolta.com.cn/",
    "夏普": "https://www.sharp.cn/",
    "施乐": "https://www.fujifilm.com/fbcn/zh",
    "东芝": "https://www.toshiba-tec.com.cn/",
    "得力": "https://www.deli.com.cn/",
    "斑马": "https://www.zebra.com/cn/zh/support-downloads.html",
    "TSC": "https://www.tscprinters.com/cn/",
    "佳博": "https://www.gainscha.com/",
    "芯烨": "https://www.xprinter.net/",
    "立象": "https://www.argox.com/",
    "得实": "https://www.dascom.cn/",
    "博思得": "https://www.postek.com.cn/",
}

PORTAL_LINKS = {
    "驱动天空": "https://www.drvsky.com/",
    "打印机驱动网": "https://www.dyjqd.com/",
}

BRAND_ALIASES = {
    "hp": "惠普", "hewlett": "惠普",
    "canon": "佳能",
    "epson": "爱普生",
    "brother": "兄弟",
    "pantum": "奔图",
    "lenovo": "联想",
    "kyocera": "京瓷",
    "konica": "柯美", "minolta": "柯美",
    "xerox": "施乐", "fuji": "施乐",
    "zebra": "斑马",
    "tsc": "TSC",
    "gainscha": "佳博",
    "xprinter": "芯烨",
    "argox": "立象",
    "dascom": "得实",
    "postek": "博思得",
    "toshiba": "东芝",
    "deli": "得力",
}

GENERIC_TOKENS = {
    "driver", "printer", "series", "class", "print", "windows", "win10", "win11",
    "x64", "x86", "setup", "install", "soft", "软件", "驱动", "打印", "安装",
}


# ------------------------------------------------------------------ 配置
def get_root() -> str:
    cfg = app_config.load_config()
    section = cfg.get("driver_library")
    if isinstance(section, dict) and section.get("root"):
        return str(section["root"])
    return DEFAULT_ROOT


def set_root(path: str) -> None:
    cfg = app_config.load_config()
    section = cfg.get("driver_library")
    if not isinstance(section, dict):
        section = {}
        cfg["driver_library"] = section
    section["root"] = str(path or "").strip()
    app_config.save_config(cfg)


# ------------------------------------------------------------------ 扫描
def scan(root: Optional[str] = None, max_files: int = 2500,
         max_depth: int = 4) -> Dict[str, Any]:
    base = Path(root or get_root())
    if not base.is_dir():
        return {"root": str(base), "items": [], "error": "驱动库目录不存在：{}".format(base)}

    items: List[Dict[str, Any]] = []
    truncated = False
    for current, dirs, files in os.walk(base):
        rel = Path(current).relative_to(base)
        if len(rel.parts) >= max_depth:
            dirs[:] = []
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))

        for name in sorted(files):
            low = name.lower()
            if low in SKIP_NAMES or low.startswith("~$"):
                continue
            full = Path(current) / name
            ext = full.suffix.lower()
            try:
                size = full.stat().st_size
            except Exception:
                size = 0
            parts = rel.parts
            items.append({
                "name": name,
                "path": str(full),
                "rel": str(rel / name) if rel.parts else name,
                "category": parts[0] if len(parts) >= 1 else "",
                "brand": parts[1] if len(parts) >= 2 else "",
                "kind": FILE_KINDS.get(ext, "other"),
                "ext": ext,
                "size": size,
            })
            if len(items) >= max_files:
                truncated = True
                break
        if truncated:
            break

    return {"root": str(base), "items": items, "truncated": truncated}


# ------------------------------------------------------------------ 操作
def open_path(path: str, select: bool = False) -> bool:
    target = Path(path)
    if not target.exists():
        return False
    try:
        if target.is_dir():
            os.startfile(str(target))
        elif select:
            subprocess.Popen(["explorer", "/select,", str(target)], close_fds=True)
        else:
            os.startfile(str(target))
        return True
    except Exception:
        logger.exception("打开路径失败: %s", path)
        return False


def launch_installer(path: str) -> Dict[str, Any]:
    target = Path(path)
    if not target.is_file():
        return {"ok": False, "error": "文件不存在：{}".format(path)}
    if target.suffix.lower() not in (".exe", ".msi"):
        return {"ok": False, "error": "只允许启动 exe / msi 安装程序"}
    try:
        if target.suffix.lower() == ".msi":
            os.startfile(str(target))
        else:
            subprocess.Popen([str(target)], cwd=str(target.parent), close_fds=True)
        logger.info("启动驱动安装程序: %s", path)
        return {"ok": True, "message": "已启动安装程序：{}".format(target.name)}
    except Exception as exc:
        logger.exception("启动安装程序失败")
        return {"ok": False, "error": str(exc)}


def open_url(url: str) -> bool:
    if not str(url).lower().startswith(("https://", "http://")):
        return False
    try:
        webbrowser.open(url)
        return True
    except Exception:
        logger.exception("打开链接失败: %s", url)
        return False


def brand_link(brand: str) -> str:
    text = str(brand or "")
    for key, url in BRAND_LINKS.items():
        if key in text:
            return url
    return ""


def brand_links() -> Dict[str, str]:
    return dict(BRAND_LINKS)


def portals() -> Dict[str, str]:
    return dict(PORTAL_LINKS)


# ------------------------------------------------------------------ 推荐
def _tokens(text: str) -> List[str]:
    value = str(text or "").lower()
    for alias, cn in BRAND_ALIASES.items():
        if alias in value:
            value += " " + cn.lower()
    parts = re.split(r"[^0-9a-z\u4e00-\u9fff]+", value)
    return [p for p in parts if len(p) >= 2 and p not in GENERIC_TOKENS]


def recommend(printers: List[Dict], drivers: List[Dict], items: List[Dict],
              limit: int = 8) -> List[Dict[str, Any]]:
    targets: List[str] = []
    for printer in printers or []:
        if isinstance(printer, dict):
            for key in ("Name", "DriverName", "name", "driver"):
                if printer.get(key):
                    targets.append(str(printer[key]))
    for driver in drivers or []:
        if isinstance(driver, dict):
            for key in ("Name", "Manufacturer", "name"):
                if driver.get(key):
                    targets.append(str(driver[key]))

    tokens = set()
    for target in targets:
        tokens.update(_tokens(target))
    if not tokens:
        return []

    scored = []
    for item in items:
        hay = "{} {}".format(item.get("rel", ""), item.get("name", "")).lower()
        score = 0
        for token in tokens:
            if len(token) >= 2 and token in hay:
                score += 1
        if score:
            scored.append((score, item))

    scored.sort(key=lambda pair: (-pair[0], pair[1].get("rel", "")))
    strong = [item for score, item in scored if score >= 2]
    weak = [item for score, item in scored]
    return (strong or weak)[:limit]