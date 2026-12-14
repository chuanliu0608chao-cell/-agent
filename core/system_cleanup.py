# -*- coding: utf-8 -*-
"""日常垃圾清理：临时文件、缩略图、浏览器缓存、传递优化缓存。

对应现场常用的「全面系统优化清理」里能安全自己做的那一部分。
不清理注册表，不清回收站，不粉碎文件，不恢复删除，不关启动项。
删除只发生在调用方给出的根目录里面，不跟随目录联接走出根目录。
"""
from __future__ import annotations

import os
import stat
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

MAX_FILES = 8000
_REPARSE = 0x400

CATEGORIES: List[Dict[str, Any]] = [
    {"id": "user_temp", "label": "用户临时文件", "depth": 6},
    {"id": "windows_temp", "label": "Windows 临时文件", "depth": 4},
    {"id": "thumbnail_cache", "label": "缩略图缓存", "depth": 0},
    {"id": "browser_cache", "label": "浏览器缓存", "depth": 5},
    {"id": "delivery_cache", "label": "传递优化缓存", "depth": 4},
]

_BY_ID = {row["id"]: row for row in CATEGORIES}
_ORDER = [row["id"] for row in CATEGORIES]


def _thumb_name(name: str) -> bool:
    low = name.lower()
    return low.startswith("thumbcache_") or low.startswith("iconcache_")


_NAME_OK = {
    "thumbnail_cache": _thumb_name,
}


def _parse_categories(value: Any) -> Optional[List[str]]:
    if value is None or value == "":
        return None
    if isinstance(value, (list, tuple)):
        items = [str(item).strip() for item in value if str(item).strip()]
    else:
        text = str(value).replace("，", ",")
        items = [part.strip() for part in text.split(",") if part.strip()]
    return items or None


def _selected(categories: Any) -> Tuple[List[str], str]:
    requested = _parse_categories(categories)
    if requested is None:
        return list(_ORDER), ""
    unknown = [item for item in requested if item not in _BY_ID]
    if unknown:
        return [], "不认识的清理项：" + ",".join(unknown)
    seen = []
    for item in requested:
        if item not in seen:
            seen.append(item)
    return seen, ""


def _fmt(size: int) -> str:
    value = float(max(0, int(size)))
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            if unit == "B":
                return "{} B".format(int(value))
            return "{:.1f} {}".format(value, unit)
        value /= 1024
    return "{} B".format(int(size))


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _contained(root: str, path: str) -> bool:
    """path 必须在 root 里面，不能等于 root，也不能经联接指到外面。"""
    try:
        root_real = os.path.realpath(root)
        path_real = os.path.realpath(path)
    except OSError:
        return False
    root_n = _norm(root_real)
    path_n = _norm(path_real)
    prefix = root_n if root_n.endswith(os.sep) else root_n + os.sep
    return path_n.startswith(prefix)


def _is_reparse(path: str) -> bool:
    if os.path.islink(path):
        return True
    try:
        info = os.lstat(path)
    except OSError:
        return True
    return bool(getattr(info, "st_file_attributes", 0) & _REPARSE)


def _browser_caches(local: str) -> List[str]:
    found: List[str] = []
    if not local:
        return found
    for vendor in ("Microsoft\\Edge", "Google\\Chrome"):
        user_data = os.path.join(local, vendor, "User Data")
        if not os.path.isdir(user_data):
            continue
        try:
            names = os.listdir(user_data)
        except OSError:
            continue
        for profile in names:
            if profile != "Default" and not profile.startswith("Profile "):
                continue
            base = os.path.join(user_data, profile)
            for sub in ("Cache", "Code Cache", "GPUCache"):
                candidate = os.path.join(base, sub)
                if os.path.isdir(candidate):
                    found.append(candidate)
    return found


def default_roots(environ: Optional[Dict[str, str]] = None) -> Dict[str, List[str]]:
    env = os.environ if environ is None else environ
    local = env.get("LOCALAPPDATA") or ""
    windir = env.get("SystemRoot") or env.get("WINDIR") or ""
    temp = env.get("TEMP") or env.get("TMP") or ""
    return {
        "user_temp": [temp] if temp else [],
        "windows_temp": [os.path.join(windir, "Temp")] if windir else [],
        "thumbnail_cache": [os.path.join(local, "Microsoft", "Windows", "Explorer")] if local else [],
        "browser_cache": _browser_caches(local),
        "delivery_cache": (
            [os.path.join(windir, "SoftwareDistribution", "DeliveryOptimization", "Cache")]
            if windir else []
        ),
    }


def _depth(root: str, dirpath: str) -> int:
    if _norm(dirpath) == _norm(root):
        return 0
    rel = os.path.relpath(dirpath, root)
    if rel in (".", ""):
        return 0
    return rel.count(os.sep) + 1


def _walk(root: str, *, max_depth: int, min_age: float, now: float,
          name_ok: Optional[Callable[[str], bool]]) -> Dict[str, Any]:
    files: List[Tuple[str, int]] = []
    skipped_recent = 0
    skipped_locked = 0
    truncated = False
    note = ""
    if not root or not os.path.isdir(root):
        return {"files": files, "skipped_recent": 0, "skipped_locked": 0,
                "truncated": False, "note": "目录不存在", "readable": False}
    if _is_reparse(root):
        return {"files": files, "skipped_recent": 0, "skipped_locked": 0,
                "truncated": False, "note": "根目录是联接，已跳过", "readable": False}
    try:
        os.listdir(root)
    except OSError:
        return {"files": files, "skipped_recent": 0, "skipped_locked": 0,
                "truncated": False, "note": "无法读取", "readable": False}

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        if not _contained(root, dirpath) and _norm(dirpath) != _norm(root):
            dirnames[:] = []
            continue
        depth = _depth(root, dirpath)
        kept = []
        for name in dirnames:
            child = os.path.join(dirpath, name)
            if _is_reparse(child) or not _contained(root, child):
                continue
            if _depth(root, child) > max_depth:
                continue
            kept.append(name)
        dirnames[:] = kept
        if depth > max_depth:
            continue
        for name in filenames:
            if name_ok is not None and not name_ok(name):
                continue
            full = os.path.join(dirpath, name)
            if _is_reparse(full) or not _contained(root, full):
                continue
            try:
                info = os.stat(full)
            except OSError:
                skipped_locked += 1
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            if now - info.st_mtime < min_age:
                skipped_recent += 1
                continue
            files.append((full, int(info.st_size)))
            if len(files) >= MAX_FILES:
                truncated = True
                note = "文件过多，只统计前 {} 个".format(MAX_FILES)
                return {"files": files, "skipped_recent": skipped_recent,
                        "skipped_locked": skipped_locked, "truncated": truncated,
                        "note": note, "readable": True}
    return {"files": files, "skipped_recent": skipped_recent,
            "skipped_locked": skipped_locked, "truncated": truncated,
            "note": note, "readable": True}


def _category_rows(selected: Sequence[str], roots: Dict[str, List[str]],
                   min_age: float, now: float) -> List[Dict[str, Any]]:
    rows = []
    for cat_id in selected:
        meta = _BY_ID[cat_id]
        paths = [p for p in (roots.get(cat_id) or []) if p]
        walked = []
        for path in paths:
            walked.append(_walk(
                path,
                max_depth=int(meta["depth"]),
                min_age=min_age,
                now=now,
                name_ok=_NAME_OK.get(cat_id),
            ))
        files: List[Tuple[str, int]] = []
        skipped_recent = 0
        skipped_locked = 0
        notes = []
        readable = False
        truncated = False
        for item in walked:
            files.extend(item["files"])
            skipped_recent += item["skipped_recent"]
            skipped_locked += item["skipped_locked"]
            truncated = truncated or item["truncated"]
            readable = readable or item["readable"]
            if item["note"]:
                notes.append(item["note"])
        if not paths:
            notes.append("目录不存在")
        rows.append({
            "id": cat_id,
            "label": meta["label"],
            "paths": paths,
            "files": len(files),
            "bytes": sum(size for _path, size in files),
            "samples": [os.path.basename(path) for path, _size in files[:3]],
            "skipped_recent": skipped_recent,
            "skipped_locked": skipped_locked,
            "truncated": truncated,
            "note": "；".join(dict.fromkeys(notes)),
            "_files": files,
            "_readable": readable,
        })
    return rows


def _public_row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in row.items() if not key.startswith("_")}


def scan(categories: Any = None, *, roots: Optional[Dict[str, List[str]]] = None,
         environ: Optional[Dict[str, str]] = None, min_age_seconds: float = 120,
         now: Optional[float] = None) -> Dict[str, Any]:
    """只统计，不删除。"""
    selected, error = _selected(categories)
    if error:
        return {"ok": False, "error": error, "categories": [], "total_files": 0, "total_bytes": 0}
    clock = time.time() if now is None else float(now)
    chosen = default_roots(environ) if roots is None else roots
    rows = _category_rows(selected, chosen, float(min_age_seconds), clock)
    total_files = sum(row["files"] for row in rows)
    total_bytes = sum(row["bytes"] for row in rows)
    summary = "可清理 {} 类，共 {} 个文件，约 {}。不清回收站，不改注册表，不关启动项。".format(
        sum(1 for row in rows if row["files"]), total_files, _fmt(total_bytes),
    )
    if total_files == 0:
        summary = "没有可清理的临时文件。不清回收站，不改注册表，不关启动项。"
    return {
        "ok": True,
        "summary": summary,
        "categories": [_public_row(row) for row in rows],
        "total_files": total_files,
        "total_bytes": total_bytes,
        "total_text": _fmt(total_bytes),
    }


def _delete_file(path: str) -> bool:
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def _prune_empty(root: str) -> None:
    if not os.path.isdir(root) or _is_reparse(root):
        return
    for dirpath, dirnames, filenames in os.walk(root, topdown=False, followlinks=False):
        if _norm(dirpath) == _norm(root):
            continue
        if _is_reparse(dirpath) or not _contained(root, dirpath):
            continue
        if filenames or dirnames:
            continue
        try:
            os.rmdir(dirpath)
        except OSError:
            pass


def apply(categories: Any = None, *, roots: Optional[Dict[str, List[str]]] = None,
          environ: Optional[Dict[str, str]] = None, min_age_seconds: float = 120,
          now: Optional[float] = None) -> Dict[str, Any]:
    """重新扫描后删除。不接受外部传入的文件列表。"""
    selected, error = _selected(categories)
    if error:
        return {"ok": False, "error": error, "deleted_files": 0, "freed_bytes": 0}
    clock = time.time() if now is None else float(now)
    chosen = default_roots(environ) if roots is None else roots
    rows = _category_rows(selected, chosen, float(min_age_seconds), clock)
    deleted = 0
    freed = 0
    skipped = 0
    touched = []
    for row in rows:
        roots_for_cat = list(row["paths"])
        for path, size in row["_files"]:
            if not any(_contained(root, path) for root in roots_for_cat):
                skipped += 1
                continue
            if _delete_file(path):
                deleted += 1
                freed += size
            else:
                skipped += 1
        for root in roots_for_cat:
            _prune_empty(root)
        touched.append(row["label"])
    summary = "已删除 {} 个文件，约 {}。跳过 {} 个。范围：{}。".format(
        deleted, _fmt(freed), skipped, "、".join(touched) or "无",
    )
    if deleted == 0:
        summary = "没有删掉文件。跳过 {} 个。不清回收站，不改注册表。".format(skipped)
    return {
        "ok": True,
        "summary": summary,
        "deleted_files": deleted,
        "freed_bytes": freed,
        "freed_text": _fmt(freed),
        "skipped": skipped,
        "categories": [_public_row(row) for row in rows],
    }
