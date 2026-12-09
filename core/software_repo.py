# -*- coding: utf-8 -*-
"""软件仓库（software_repo）：U 盘软件目录索引。

用户的 U 盘结构：

    F:\\收藏软件库\\
        01-系统安装\\...
        02-打印扫描\\...
        ...
        11-AI工具\\...
        12-玩机工具\\...

本模块只在需要时扫描一次，生成索引缓存（%LOCALAPPDATA%\\PrinterAgent\\software_index.json），
界面与 Agent 都读索引，不复制、不移动 U 盘里的任何文件。

安全边界：
- 启动安装包 = 用户显式点击/Agent 调用 + 二次确认，UAC 由系统负责；
- 不静默卸载、不写注册表；卸载交给 core.cleanup 的厂商清理档案；
- 未识别的扩展名只打开所在目录。
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

# 可被识别的条目
_ALLOWED_EXT = {
    ".exe", ".msi", ".bat", ".cmd", ".ps1", ".reg",
    ".7z", ".zip", ".rar", ".iso", ".wcs", ".cab",
}
_ARCHIVE_EXT = {".7z", ".zip", ".rar", ".iso", ".cab"}
_SCRIPT_EXT = {".bat", ".cmd", ".ps1", ".reg"}
_SKIP_EXT = {
    ".ini", ".json", ".txt", ".md", ".png", ".jpg", ".jpeg", ".gif", ".bmp",
    ".mp4", ".avi", ".mkv", ".url", ".lnk", ".log", ".db", ".chm", ".pdf", ".htm", ".html",
}
_SKIP_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}

INDEX_FILE = os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
    "PrinterAgent", "software_index.json")
CACHE_TTL = 300  # 秒

# 常见安装包的静默参数（尽力而为，仅 Agent 显式要求 silent 时使用）
_SILENT_RULES = [
    ("7z", ["/S"]),
    ("winrar", ["/S"]),
    ("chrome", ["--silent", "--do-not-launch-chrome"]),
    ("edge", ["--silent", "--do-not-launch-chrome"]),
    ("firefox", ["-ms"]),
    ("todesk", ["/S"]),
    ("向日葵", ["/S"]),
    ("awe", ["/S"]),
]


# ------------------------------------------------------------------ 路径
def repo_root() -> str:
    try:
        from config import load_config
        cfg = load_config() or {}
        node = cfg.get("software_repo") if isinstance(cfg.get("software_repo"), dict) else {}
        root = str(node.get("root") or "").strip()
        if root:
            return root
    except Exception:
        pass
    return r"F:\收藏软件库"


def set_repo_root(path: str) -> None:
    try:
        from config import load_config, save_config
        cfg = load_config()
        cfg.setdefault("software_repo", {})["root"] = path
        save_config(cfg)
    except Exception:
        pass


def _natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


# ------------------------------------------------------------------ 分类与条目
def _classify(item: Dict[str, Any]) -> Dict[str, Any]:
    ext = str(item.get("ext") or "").lower()
    if ext in _ARCHIVE_EXT:
        item["kind"] = "archive"
        item["icon"] = "file"
        item["desc"] = "压缩包 · 需解压后使用"
    elif ext in _SCRIPT_EXT:
        item["kind"] = "script"
        item["icon"] = "tool"
        item["desc"] = "脚本 / 注册表文件"
    elif ext == ".msi":
        item["kind"] = "installer"
        item["icon"] = "download"
        item["desc"] = "MSI 安装包"
    elif ext == ".exe":
        item["kind"] = "installer"
        item["icon"] = "download"
        item["desc"] = "安装包 / 可执行程序"
    else:
        item["kind"] = "file"
        item["icon"] = "file"
    return item


def _annotated(item: Dict[str, Any]) -> Dict[str, Any]:
    """给条目补上能力目录里的「能干什么/怎么打开/注意什么」。"""
    try:
        from core.software_capabilities import annotate
        return annotate(item)
    except Exception:
        return item


def _find_main_exe(directory: str, max_depth: int = 2) -> Optional[str]:
    from core.toolshelf import _find_exe
    return _find_exe(directory, max_depth=max_depth)


# 分类目录里不参与软件索引的目录（索引/待整理不是软件分类）
_SKIP_CATEGORIES = {"00-索引", "99-待整理"}
# 卸载程序不是可安装的软件
_NOISE_PREFIX = ("unins", "uninstall")


def _scan_category(path: str, category: str) -> List[Dict[str, Any]]:
    """扫描一个分类下的安装/绿色软件。

    仓库允许「分类\\子类\\软件\\文件」两级嵌套（如
    03-电脑运维\\解压工具\\7-Zip\\7z2501-x64.exe），因此最多下钻到
    分类下第三层目录，把文件名和所在软件目录名都收进索引，便于搜索。
    """
    items: List[Dict[str, Any]] = []
    base_depth = os.path.abspath(path).rstrip(os.sep).count(os.sep)

    for cur, dirs, files in os.walk(path):
        depth = os.path.abspath(cur).rstrip(os.sep).count(os.sep) - base_depth
        dirs[:] = sorted(
            [d for d in dirs if not d.startswith(".") and d.lower() not in _SKIP_NAMES],
            key=_natural_key)
        if depth >= 3:
            dirs[:] = []  # 只下钻到「分类\子类\软件」层，再深就不扫

        folder = os.path.basename(cur) if depth >= 1 else ""
        for name in sorted(files, key=_natural_key):
            low = name.lower()
            if low in _SKIP_NAMES or low.startswith(".") or low.startswith(_NOISE_PREFIX):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in _ALLOWED_EXT or ext in _SKIP_EXT:
                continue
            try:
                st = os.stat(os.path.join(cur, name))
            except OSError:
                continue
            item = {
                "name": os.path.splitext(name)[0],
                "filename": name,
                "path": os.path.join(cur, name),
                "category": category,
                "folder": folder,
                "ext": ext,
                "size": st.st_size,
                "mtime": int(st.st_mtime),
            }
            items.append(_annotated(_classify(item)))
    return items


def scan(force: bool = False) -> Dict[str, Any]:
    """扫描 U 盘软件仓库。优先用缓存（5 分钟 / 根目录 mtime 未变）。"""
    root = repo_root()
    empty = {"root": root, "exists": False, "categories": [], "total": 0,
             "scanned_at": 0, "cached": False}

    if not os.path.isdir(root):
        return dict(empty, error="仓库目录不存在：{}".format(root))

    try:
        root_mtime = int(os.stat(root).st_mtime)
    except OSError:
        root_mtime = 0

    if not force:
        cached = _load_cache()
        if (cached and cached.get("root") == root
                and cached.get("root_mtime") == root_mtime
                and time.time() - float(cached.get("scanned_at") or 0) < CACHE_TTL):
            cached["cached"] = True
            return cached

    categories: List[Dict[str, Any]] = []
    total = 0
    try:
        dirs = [e for e in os.scandir(root)
                if e.is_dir() and e.name not in _SKIP_CATEGORIES]
    except OSError:
        dirs = []
    for entry in sorted(dirs, key=lambda e: _natural_key(e.name)):
        items = _scan_category(entry.path, entry.name)
        if not items:
            continue
        total += len(items)
        categories.append({"name": entry.name, "items": items})

    data = {
        "root": root,
        "exists": True,
        "root_mtime": root_mtime,
        "categories": categories,
        "total": total,
        "scanned_at": time.time(),
        "cached": False,
    }
    _save_cache(data)
    return data


def _load_cache() -> Optional[Dict[str, Any]]:
    try:
        with open(INDEX_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _save_cache(data: Dict[str, Any]) -> None:
    try:
        os.makedirs(os.path.dirname(INDEX_FILE), exist_ok=True)
        with open(INDEX_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass


# ------------------------------------------------------------------ 查询
def all_items() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for cat in scan().get("categories") or []:
        out.extend(cat.get("items") or [])
    return out


def search(query: str, limit: int = 40) -> List[Dict[str, Any]]:
    q = (query or "").strip().lower()
    if not q:
        return []
    hits = []
    for item in all_items():
        blob = "{} {} {} {}".format(item.get("name", ""), item.get("filename", ""),
                                    item.get("folder", ""), item.get("category", "")).lower()
        if q in blob:
            hits.append(item)
    hits.sort(key=lambda x: (0 if x.get("kind") == "installer" else 1, x.get("name", "").lower()))
    return hits[:limit]


def resolve(query: str) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """把名称/路径解析成唯一条目；歧义时返回候选列表。"""
    q = (query or "").strip()
    if not q:
        return None, []

    items = all_items()
    # 1) 精确路径
    norm = os.path.normcase(os.path.abspath(q)) if os.path.isabs(q) else ""
    for it in items:
        if norm and os.path.normcase(os.path.abspath(it.get("path", ""))) == norm:
            return it, []

    low = q.lower()
    # 2) 精确文件名 / 去扩展名
    exact = [it for it in items
             if low in (str(it.get("name", "")).lower(), str(it.get("filename", "")).lower())]
    if len(exact) == 1:
        return exact[0], []
    if len(exact) > 1:
        return None, exact

    # 3) 模糊
    hits = search(q, limit=12)
    if len(hits) == 1:
        return hits[0], []
    return None, hits


# ------------------------------------------------------------------ 启动
def _kind_of(path: str) -> str:
    if os.path.isdir(path):
        return "folder"
    ext = os.path.splitext(path)[1].lower()
    if ext in _ARCHIVE_EXT:
        return "archive"
    if ext == ".msi":
        return "installer"
    if ext == ".exe":
        return "installer"
    if ext in _SCRIPT_EXT:
        return "script"
    return "file"


def silent_args(path: str) -> Optional[List[str]]:
    name = os.path.basename(path).lower()
    ext = os.path.splitext(name)[1]
    if ext == ".msi":
        return ["/qn", "/norestart"]
    for key, args in _SILENT_RULES:
        if key in name:
            return list(args)
    return None


def launch(path: str, silent: bool = False) -> Dict[str, Any]:
    """启动安装包 / 绿色程序 / 打开目录。返回 {ok, message}。"""
    if not path:
        return {"ok": False, "message": "路径为空"}
    try:
        from core.software_capabilities import launch_block_reason
        reason = launch_block_reason(path)
        if reason:
            return {"ok": False, "message": reason}
    except Exception:
        pass
    kind = _kind_of(path)

    if kind == "archive":
        _open_dir(os.path.dirname(path))
        return {"ok": True, "message": "这是压缩包，已打开所在目录，请先解压。"}

    if kind == "folder":
        exe = _find_main_exe(path, max_depth=2)
        if exe:
            return _spawn(exe, [])
        _open_dir(path)
        return {"ok": True, "message": "已打开目录。"}

    args: List[str] = []
    if silent:
        args = silent_args(path) or []

    if os.path.splitext(path)[1].lower() == ".msi":
        cmd = ["msiexec", "/i", path] + args
        return _spawn(cmd[0], cmd[1:])

    if os.path.splitext(path)[1].lower() == ".exe":
        return _spawn(path, args)

    # .bat/.cmd/.ps1/.reg 交给系统关联
    try:
        os.startfile(path)  # noqa: S606 - 用户显式操作自己机器上的文件
        return {"ok": True, "message": "已启动：{}".format(os.path.basename(path))}
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


def _spawn(exe: str, args: List[str]) -> Dict[str, Any]:
    import subprocess
    try:
        subprocess.Popen([exe] + list(args), cwd=os.path.dirname(exe),
                         creationflags=0x08000000)
        return {"ok": True, "message": "已启动：{}".format(os.path.basename(exe))}
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


def _open_dir(path: str) -> None:
    try:
        if path and os.path.isdir(path):
            os.startfile(path)  # noqa: S606
    except Exception:
        pass


# ------------------------------------------------------------------ 给界面/Agent 的摘要
def summary_for_agent(query: str = "", category: str = "", limit: int = 20) -> str:
    data = scan()
    if not data.get("exists"):
        return data.get("error") or "软件仓库目录不可用。"

    if query:
        items = search(query, limit=limit)
        title = "搜索「{}」".format(query)
    elif category:
        items = []
        for cat in data.get("categories") or []:
            if cat.get("name") == category:
                items = list(cat.get("items") or [])[:limit]
                break
        title = "分类「{}」".format(category)
    else:
        cats = data.get("categories") or []
        lines = ["软件仓库：{}（共 {} 个条目）".format(data.get("root"), data.get("total", 0)), ""]
        for cat in cats:
            lines.append("· {}（{} 项）".format(cat["name"], len(cat.get("items") or [])))
        lines.append("")
        lines.append("用 software_search 查具体软件，software_install 安装。")
        return "\n".join(lines)

    if not items:
        return "{}：没有匹配条目。".format(title)

    lines = ["{}：{} 项".format(title, len(items)), ""]
    for it in items:
        lines.append("· {} [{}] {}".format(
            it.get("name", "?"), it.get("category", ""), it.get("kind", "")))
        lines.append("    {}".format(it.get("path", "")))
        ability = it.get("ability") or ""
        if ability:
            lines.append("    能力：{}".format(ability))
            invoke = it.get("invoke") or ""
            if invoke:
                lines.append("    打开：{}".format(invoke))
    return "\n".join(lines)


def agent_catalog(query: str = "", limit: int = 12) -> str:
    """按用户诉求返回「能力目录 + 实时路径」，给智能体看。"""
    from core.software_capabilities import guide_text
    return guide_text(query=query, items=all_items(), limit=limit)
