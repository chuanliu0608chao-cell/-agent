# -*- coding: utf-8 -*-
"""离线软件库：扫描 F:\\收藏软件库（或用户指定目录），供界面浏览和 Agent 调用。

设计目标（参考 ToolKnit 的“一个界面装下所有工具”）：
- 按目录分类展示，不要求安装；
- 搜索按名称、路径、分类匹配；
- 启动安装包/工具前必须由用户确认，Agent 调用时同样走确认；
- 只允许启动软件库目录内的可执行文件，拒绝目录穿越和外部路径。

边界：
- 只扫描目录，不执行、不修改文件；
- 不遍历 99-待整理 / 回收站等隔离区；
- 单次最多返回 4000 个条目，避免超大目录卡死界面。
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config

DEFAULT_ROOT = r"F:\收藏软件库"
MAX_ENTRIES = 4000
CACHE_TTL = 120

INSTALLER_EXT = {".exe", ".msi", ".bat", ".cmd", ".lnk"}
ARCHIVE_EXT = {".zip", ".rar", ".7z", ".iso"}
DOC_EXT = {".pdf", ".txt", ".doc", ".docx", ".xls", ".xlsx"}

SKIP_DIRS = {"99-待整理", "node_modules", "__pycache__", ".git", "$recycle.bin", "system volume information"}
MAX_DEPTH = 3

_CACHE: Dict[str, Any] = {"at": 0.0, "root": "", "items": []}


def get_root() -> str:
    cfg = app_config.load_config()
    section = cfg.get("software_repo")
    if isinstance(section, dict) and section.get("root"):
        return str(section["root"])
    return DEFAULT_ROOT


def set_root(path: str) -> Dict[str, Any]:
    target = str(Path(path).expanduser())
    if not target or not os.path.isdir(target):
        return {"ok": False, "error": "目录不存在：{}".format(path)}
    cfg = app_config.load_config()
    cfg["software_repo"] = {"root": target}
    app_config.save_config(cfg)
    clear_cache()
    return {"ok": True, "root": target}


def _kind(ext: str) -> str:
    if ext in INSTALLER_EXT:
        return "installer"
    if ext in ARCHIVE_EXT:
        return "archive"
    if ext in DOC_EXT:
        return "doc"
    return "other"


def _clean_name(filename: str) -> str:
    stem = os.path.splitext(filename)[0]
    return stem.replace("_", " ").strip() or filename


def _scan(root: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    root_path = Path(root)
    if not root_path.is_dir():
        return items

    for current, dirs, files in os.walk(root, topdown=True):
        rel = os.path.relpath(current, root)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = [
            d for d in dirs
            if d.lower() not in SKIP_DIRS and not d.startswith(".")
        ]
        if depth >= MAX_DEPTH:
            dirs[:] = []

        parts = [] if rel == "." else rel.split(os.sep)
        category = parts[0] if parts else "未分类"
        subcategory = parts[1] if len(parts) > 1 else ""

        for filename in files:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in INSTALLER_EXT and ext not in ARCHIVE_EXT and ext not in DOC_EXT:
                continue
            full = os.path.join(current, filename)
            try:
                stat = os.stat(full)
            except OSError:
                continue
            items.append({
                "name": _clean_name(filename),
                "file": filename,
                "path": full,
                "rel": os.path.relpath(full, root),
                "category": category,
                "subcategory": subcategory,
                "ext": ext.lstrip("."),
                "kind": _kind(ext),
                "size": int(stat.st_size),
                "modified": int(stat.st_mtime),
            })
            if len(items) >= MAX_ENTRIES:
                return items
    return items


def clear_cache() -> None:
    _CACHE["at"] = 0.0
    _CACHE["root"] = ""
    _CACHE["items"] = []


def _items(force: bool = False) -> List[Dict[str, Any]]:
    root = get_root()
    now = time.time()
    if (
        not force
        and _CACHE["items"]
        and _CACHE["root"] == root
        and now - float(_CACHE["at"] or 0) < CACHE_TTL
    ):
        return _CACHE["items"]
    items = _scan(root)
    _CACHE.update({"at": now, "root": root, "items": items})
    return items


def overview(force: bool = False) -> Dict[str, Any]:
    root = get_root()
    exists = os.path.isdir(root)
    items = _items(force=force) if exists else []
    categories: Dict[str, int] = {}
    kinds: Dict[str, int] = {}
    for item in items:
        categories[item["category"]] = categories.get(item["category"], 0) + 1
        kinds[item["kind"]] = kinds.get(item["kind"], 0) + 1
    return {
        "ok": exists,
        "root": root,
        "exists": exists,
        "total": len(items),
        "categories": [
            {"name": name, "count": count}
            for name, count in sorted(categories.items(), key=lambda x: x[0])
        ],
        "kinds": kinds,
        "error": "" if exists else "软件库目录不存在：{}".format(root),
    }


def search(query: str = "", category: str = "", kind: str = "", limit: int = 120,
           force: bool = False) -> Dict[str, Any]:
    items = _items(force=force)
    q = str(query or "").strip().lower()
    cat = str(category or "").strip()
    kd = str(kind or "").strip()

    out: List[Dict[str, Any]] = []
    for item in items:
        if cat and item["category"] != cat:
            continue
        if kd and item["kind"] != kd:
            continue
        if q:
            hay = "{} {} {} {}".format(item["name"], item["rel"], item["category"], item["subcategory"]).lower()
            if q not in hay:
                continue
        out.append(_annotated(item))
        if len(out) >= max(1, min(500, int(limit or 120))):
            break
    return {
        "ok": True,
        "root": get_root(),
        "query": query,
        "total": len(out),
        "items": out,
    }


def agent_catalog(query: str = "", limit: int = 12) -> str:
    """按用户诉求返回「能力目录 + 实时路径」，给智能体看。

    路径取自全库扫描结果（不按诉求过滤，否则口语诉求会过滤掉真实条目），
    由能力目录按 match 关键字附上真实路径。
    """
    from core import software_capabilities
    items = [_annotated(it) for it in _items()]
    return software_capabilities.guide_text(query=query, items=items, limit=limit)


def _inside_root(path: str, root: str) -> bool:
    try:
        target = os.path.realpath(path)
        base = os.path.realpath(root)
        return os.path.commonpath([target, base]) == base
    except (ValueError, OSError):
        return False


def _annotated(item: Dict[str, Any]) -> Dict[str, Any]:
    """给条目补上能力目录里的「能干什么/怎么打开/注意什么」。"""
    try:
        from core import software_capabilities
        return software_capabilities.annotate(item)
    except Exception:
        return item


def launch(path: str) -> Dict[str, Any]:
    root = get_root()
    target = str(path or "").strip()
    if not target:
        return {"ok": False, "error": "路径为空"}
    try:
        from core import software_capabilities
        reason = software_capabilities.launch_block_reason(target)
        if reason:
            return {"ok": False, "error": reason}
    except Exception:
        pass
    if not os.path.isfile(target):
        return {"ok": False, "error": "文件不存在：{}".format(target)}
    if not _inside_root(target, root):
        return {"ok": False, "error": "只允许启动软件库目录内的文件"}
    ext = os.path.splitext(target)[1].lower()
    if ext not in INSTALLER_EXT:
        return {"ok": False, "error": "只能启动 exe/msi/bat/cmd/lnk，当前是 {}".format(ext or "未知")}
    try:
        os.startfile(target)  # type: ignore[attr-defined]
    except Exception as exc:
        return {"ok": False, "error": "启动失败：{}".format(exc)}
    return {
        "ok": True,
        "path": target,
        "name": _clean_name(os.path.basename(target)),
        "kind": _kind(ext),
    }
