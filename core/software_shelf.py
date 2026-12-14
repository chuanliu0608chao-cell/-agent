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

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config
from core.paths import software_repo_root

DEFAULT_ROOT = r"F:\收藏软件库"  # 历史兜底，实际取值见 get_root()
MAX_ENTRIES = 4000
CACHE_TTL = 120

INSTALLER_EXT = {".exe", ".msi", ".bat", ".cmd", ".lnk"}
ARCHIVE_EXT = {".zip", ".rar", ".7z", ".iso"}
DOC_EXT = {".pdf", ".txt", ".doc", ".docx", ".xls", ".xlsx"}

SKIP_DIRS = {"99-待整理", "node_modules", "__pycache__", ".git", "$recycle.bin", "system volume information"}
MAX_DEPTH = 3

# 软件管家默认展示这些分类。其余分类的文件仍留在硬盘上，搜索时还能找到。
CATEGORY_ROLE = {
    "01-系统安装": "keep",
    "02-打印扫描": "keep",
    "03-电脑运维": "keep",
    "04-办公软件": "keep",
    "05-远程协助": "keep",
    "06-行业软件": "keep",
    "07-国产系统": "keep",
    "13-优质软件": "keep",
    "08-手机平板": "extra",
    "09-影音图像": "extra",
    "10-下载云盘": "extra",
    "11-AI工具": "extra",
    "12-玩机工具": "extra",
    "80-业务资料": "docs",
    "90-敏感工具": "blocked",
    "00-索引": "meta",
    "99-待整理": "skip",
    "移动端应用": "extra",
    "未分类": "extra",
}

# 新电脑常要装的软件。客户机没有软件库时，只打开这些官网，不编造别的地址。
ESSENTIALS: List[Dict[str, Any]] = [
    {"id": "7zip", "name": "7-Zip", "why": "解压", "match": ["7-zip", "7z"], "url": "https://www.7-zip.org/download.html"},
    {"id": "chrome", "name": "Google Chrome", "why": "浏览器", "match": ["chrome"], "url": "https://www.google.com/chrome/"},
    {"id": "wechat", "name": "微信", "why": "沟通", "match": ["wechat", "微信"], "url": "https://pc.weixin.qq.com/"},
    {"id": "wps", "name": "WPS Office", "why": "文档表格", "match": ["wps"], "url": "https://www.wps.cn/"},
    {"id": "sogou", "name": "搜狗输入法", "why": "中文输入", "match": ["sogou", "搜狗输入法"], "url": "https://pinyin.sogou.com/"},
    {"id": "todesk", "name": "ToDesk", "why": "远程协助", "match": ["todesk"], "url": "https://www.todesk.com/"},
    {"id": "sunlogin", "name": "向日葵", "why": "远程协助，和 ToDesk 二选一", "match": ["向日葵", "sunlogin", "awesun"], "url": "https://sunlogin.oray.com/"},
    {"id": "everything", "name": "Everything", "why": "按文件名找文件", "match": ["everything"], "url": "https://www.voidtools.com/zh-cn/"},
]

_KIND_RANK = {"installer": 0, "archive": 1, "doc": 2, "other": 3}
_CACHE: Dict[str, Any] = {"at": 0.0, "root": "", "items": []}


def _program_bases() -> List[Path]:
    """程序自己带着的目录。U 盘启动器会把 PRINTER_AGENT_HOME 指到 PortableData。"""
    from core.paths import app_root

    bases = [app_root()]
    env = os.environ.get("PRINTER_AGENT_HOME", "").strip()
    if env:
        bases.append(Path(env).expanduser().parent)
    return bases


def carried_shelf() -> str:
    """跟程序走的软件库。开发目录旁边没有这份目录时返回空，继续用配置的 F: 库。"""
    seen = set()
    for base in _program_bases():
        for parts in (("tools", "收藏软件库"), ("收藏软件库",)):
            candidate = Path(base).joinpath(*parts)
            key = os.path.normcase(str(candidate))
            if key in seen:
                continue
            seen.add(key)
            try:
                if candidate.is_dir():
                    return str(candidate)
            except OSError:
                continue
    return ""


def get_root() -> str:
    carried = carried_shelf()
    if carried:
        return carried
    return software_repo_root()


def source_info() -> Dict[str, Any]:
    root = get_root()
    exists = os.path.isdir(root)
    carried = carried_shelf()
    same = False
    if carried and exists:
        try:
            same = os.path.normcase(os.path.abspath(carried)) == os.path.normcase(os.path.abspath(root))
        except OSError:
            same = False
    if same:
        mode, label = "usb", "U 盘软件库"
    elif exists:
        mode, label = "local", "本机软件库"
    else:
        mode, label = "network", "网络安装"
    return {"mode": mode, "label": label, "root": root, "exists": exists}


def _usage_file() -> Path:
    from core.paths import data_root
    return data_root() / "software_usage.json"


def _load_usage() -> Dict[str, Any]:
    path = _usage_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"items": {}}
    items = data.get("items") if isinstance(data, dict) else None
    return {"items": items if isinstance(items, dict) else {}}


def _save_usage(data: Dict[str, Any]) -> None:
    path = _usage_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(path))


def _usage_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def record_use(path: str) -> Dict[str, Any]:
    target = str(path or "").strip()
    if not target or not _inside_root(target, get_root()):
        return {"ok": False, "error": "只记录软件库内的文件"}
    data = _load_usage()
    previous = data["items"].get(_usage_key(target))
    row = previous if isinstance(previous, dict) else {}
    saved = {
        "count": int(row.get("count") or 0) + 1,
        "last": int(time.time()),
        "pinned": bool(row.get("pinned")),
    }
    data["items"][_usage_key(target)] = saved
    try:
        _save_usage(data)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "count": saved["count"], "pinned": saved["pinned"]}


def set_pinned(path: str, pinned: bool = True) -> Dict[str, Any]:
    target = str(path or "").strip()
    if not target or not _inside_root(target, get_root()):
        return {"ok": False, "error": "只能置顶软件库内的文件"}
    if pinned and not os.path.isfile(target):
        return {"ok": False, "error": "文件不存在"}
    data = _load_usage()
    key = _usage_key(target)
    previous = data["items"].get(key)
    row = previous if isinstance(previous, dict) else {}
    saved = {
        "count": int(row.get("count") or 0),
        "last": int(row.get("last") or 0),
        "pinned": bool(pinned),
    }
    data["items"][key] = saved
    try:
        _save_usage(data)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "path": target, "pinned": saved["pinned"], "count": saved["count"]}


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


_LEADING_CODE = re.compile(r"^(\d{2})[-_](.+)$")
_WATERMARK = re.compile(r"(?:[\[\(（【][^\]\)）】]{0,48}(?:微信公众号|公众号)[^\]\)）】]{0,24}[\]\)）】])")
_ARCH = re.compile(r"(?i)(?<![A-Za-z0-9])(x64|x86|win64|win32|amd64|arm64)(?![A-Za-z0-9])")
_VERSION = re.compile(r"(?i)v?(\d+(?:\.\d+){1,3})(?!\d)")
_BUILD = re.compile(r"(?:^|[^0-9.])(\d{3,6})(?![0-9.])")
_BITNESS = re.compile(r"(?<![A-Za-z0-9])(32|64)(?![A-Za-z0-9])")
_SETUPISH = re.compile(r"(?i)(?:^|[\s._\-])(setup|installer)(?:$|[\s._\-])")
_CN_PACK = re.compile(r"(安装包|安装程序|安装版|绿色版|便携版|免安装版|免安装)$")
_WINDOWS_IMAGE = re.compile(r"(?i)(?:consumer_editions|_dvd_|windows_\d+_)")
_HASH = re.compile(r"^[0-9a-f]{16,}$", re.I)
_DOC_TITLES = {"说明", "readme", "readme first", "read me"}
# 这些文件夹是分类桶，不是软件名。文件直接放在里面时，标题仍用文件名。
_GENERIC_PARENTS = {
    "tools", "src", "bin", "dist", "tool",
    "运行库", "装机工具", "维护脚本", "图文店工具", "打印软件",
    "驱动安装工具", "扫描与云打印", "维修资料", "云打印与共享",
    "网络共享修复工具", "虚拟打印与票据",
}


def category_label(name: str) -> str:
    """02-打印扫描 → 打印扫描。筛选仍用原来的文件夹名。"""
    text = str(name or "").strip()
    match = _LEADING_CODE.match(text)
    if match:
        return match.group(2).strip() or text
    return text or "未分类"


def _plain_parent(parent: str) -> str:
    text = str(parent or "").strip()
    if not text or _LEADING_CODE.match(text):
        return ""
    return text.replace("_", " ")


def _product_folder(parent: str) -> str:
    text = _plain_parent(parent)
    if text.lower() in _GENERIC_PARENTS:
        return ""
    return text


def _arch_token(stem: str) -> str:
    found = _ARCH.findall(stem)
    return found[-1].lower() if found else ""


def _version_token(stem: str) -> str:
    found = _VERSION.findall(stem)
    return found[0] if found else ""


def _build_token(stem: str) -> str:
    found = _BUILD.findall(stem)
    return found[-1] if found else ""


def _bitness(stem: str) -> str:
    if _arch_token(stem):
        return ""
    found = _BITNESS.search(stem)
    return found.group(1) if found else ""


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def _setupish(stem: str) -> bool:
    return bool(_SETUPISH.search(stem) or stem.lower().endswith("setup"))


def _tidy_stem(stem: str) -> str:
    value = _WATERMARK.sub(" ", stem).replace("_", " ")
    value = re.sub(r"(?i)\.(x64|x86|win64|win32|amd64)\b", r" \1", value)
    value = re.sub(r"(?i)-(?=(?:x64|x86|win64|win32|amd64|setup|installer|portable|windows)\b)", " ", value)
    value = re.sub(r"(?i)(x64|x86|win64|win32|amd64)-(?=\d)", r"\1 ", value)
    value = re.sub(r"(?<=\d)-(?=[A-Za-z])|(?<=[A-Za-z])-(?=[Vv]?\d)", " ", value)
    value = re.sub(r"\s+-\s*", " ", value)
    value = _CN_PACK.sub("", value)
    value = re.sub(
        r"(?i)(?<![A-Za-z0-9])(?:machine|inno|signed|releasemini)(?![A-Za-z0-9])",
        " ",
        value,
    )
    value = re.sub(r"\s+", " ", value).strip(" .-_[]【】")
    parts = value.split(" ", 1)
    if (
        len(parts) == 2
        and re.fullmatch(r"[A-Za-z0-9]{6,14}", parts[0])
        and re.search(r"\d", parts[0])
        and re.search(r"[A-Za-z]", parts[0])
        and re.search(r"[A-Za-z\u4e00-\u9fff]{2,}", parts[1])
    ):
        value = parts[1].strip()
    return value


def _dump_title(stem: str, product: str) -> str:
    low = stem.lower()
    bits = [product]
    if "zh-cn" in low or "zh_cn" in low or low.startswith("cn_") or "chinese" in low or "_chs" in low:
        bits.append("中文")
    elif low.startswith("en_") or low.startswith("en-") or "_enu" in low:
        bits.append("英文")
    version = re.search(r"(?i)(\d{2}h\d)", stem)
    if version:
        bits.append(version.group(1).upper())
    if re.search(r"(?i)sp1", stem):
        bits.append("SP1")
    arch = _arch_token(stem)
    if arch:
        bits.append(arch)
    return " ".join(bits)


def display_name(filename: str, parent: str = "") -> str:
    """软件管家标题。不改文件名；版本和 32/64 留着，避免两个安装包变成同一个名字。"""
    stem = os.path.splitext(os.path.basename(str(filename or "")))[0].strip()
    product = _product_folder(parent)
    if not stem:
        return product or str(filename or "")
    if product and _WINDOWS_IMAGE.search(stem):
        return _dump_title(stem, product)
    if product and (_HASH.match(stem.replace("-", "")) or stem.lower() in {"setup", "install", "installer"}):
        return product
    version = _version_token(stem)
    build = "" if version else _build_token(stem)
    bits = _bitness(stem)
    use_folder = product and (
        _setupish(stem)
        or (_has_cjk(product) and not _has_cjk(stem))
    )
    if use_folder:
        parts = [product]
        if version and version not in product:
            parts.append(version)
        elif build and build not in product:
            parts.append(build)
        if bits and bits not in " ".join(parts):
            parts.append(bits)
        return " ".join(parts).strip()
    title = _tidy_stem(stem)
    if title.lower() in _DOC_TITLES:
        label = product or _plain_parent(parent)
        if label:
            return "{} 说明".format(label)
    return title or product or stem


def _distinguish(stem: str, stems: List[str]) -> str:
    arch = _arch_token(stem)
    others = [other for other in stems if other != stem]
    if arch and any(_arch_token(other) != arch for other in others):
        return arch
    mine = re.findall(r"[A-Za-z0-9]{2,16}", stem)
    other_sets = [set(token.lower() for token in re.findall(r"[A-Za-z0-9]{2,16}", other)) for other in others]
    for token in mine:
        low = token.lower()
        if low in {"setup", "installer", "exe", "msi", "bat"}:
            continue
        if all(low not in group for group in other_sets):
            return token
    return stem[-8:]


def _disambiguate(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """同一文件夹里标题撞车时，补回文件名里不同的那一段。"""
    groups: Dict[tuple, List[Dict[str, Any]]] = {}
    for item in items:
        key = (os.path.normcase(os.path.dirname(str(item.get("path") or ""))), str(item.get("name") or ""))
        groups.setdefault(key, []).append(item)
    for group in groups.values():
        if len(group) < 2:
            continue
        stems = [os.path.splitext(str(item.get("file") or ""))[0] for item in group]
        exts = [os.path.splitext(str(item.get("file") or ""))[1].lstrip(".").lower() for item in group]
        if len(set(stems)) == 1 and len(set(exts)) == len(group):
            for item, ext in zip(group, exts):
                if ext and "({})".format(ext) not in str(item.get("name") or "").lower():
                    item["name"] = "{} ({})".format(item.get("name") or "", ext).strip()
            continue
        for item, stem in zip(group, stems):
            mark = _distinguish(stem, stems)
            if mark and mark.lower() not in str(item.get("name") or "").lower():
                item["name"] = "{} {}".format(item.get("name") or "", mark).strip()
    return items


def _make_item(root: str, full: str, filename: str, stat: os.stat_result) -> Dict[str, Any]:
    rel_file = os.path.relpath(full, root)
    parts = rel_file.split(os.sep)
    dirs = parts[:-1]
    category = dirs[0] if dirs else "未分类"
    parent = dirs[-1] if dirs else ""
    ext = os.path.splitext(filename)[1].lower()
    return {
        "name": display_name(filename, parent),
        "file": filename,
        "path": full,
        "rel": rel_file,
        "category": category,
        "category_label": category_label(category),
        "subcategory": parts[1] if len(dirs) > 1 else "",
        "ext": ext.lstrip("."),
        "kind": _kind(ext),
        "size": int(stat.st_size),
        "modified": int(stat.st_mtime),
    }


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

        for filename in files:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in INSTALLER_EXT and ext not in ARCHIVE_EXT and ext not in DOC_EXT:
                continue
            full = os.path.join(current, filename)
            try:
                stat = os.stat(full)
            except OSError:
                continue
            items.append(_make_item(root, full, filename, stat))
            if len(items) >= MAX_ENTRIES:
                return _disambiguate(items)
    return _disambiguate(items)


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


def _match_essential(spec: Dict[str, Any], items: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    keys = [str(key).lower() for key in spec.get("match") or [] if str(key).strip()]
    best: Optional[Dict[str, Any]] = None
    for item in items:
        if item.get("kind") not in {"installer", "archive"}:
            continue
        blob = "{} {} {}".format(item.get("name") or "", item.get("file") or "", item.get("rel") or "").lower()
        if not any(key in blob for key in keys):
            continue
        if item.get("kind") == "installer":
            return item
        best = best or item
    return best


def essentials(items: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    info = source_info()
    pool = items
    if pool is None:
        pool = _items() if info["exists"] else []
    rows = []
    for spec in ESSENTIALS:
        hit = _match_essential(spec, pool or [])
        rows.append({
            "id": spec["id"],
            "name": spec["name"],
            "why": spec["why"],
            "url": spec["url"],
            "local": bool(hit),
            "path": str((hit or {}).get("path") or ""),
        })
    return {
        "ok": True,
        "mode": info["mode"],
        "label": info["label"],
        "root": info["root"],
        "exists": info["exists"],
        "items": rows,
    }


def audit(categories: List[Dict[str, Any]], items: List[Dict[str, Any]]) -> Dict[str, Any]:
    from core.software_capabilities import ABSORBED_BY_TITLE, TOOLS

    present = [str(row.get("name") or "") for row in categories if row.get("name")]
    keep: List[str] = []
    extra: List[str] = []
    docs: List[str] = []
    for name in present:
        role = CATEGORY_ROLE.get(name, "keep")
        if role == "keep":
            keep.append(name)
        elif role == "extra":
            extra.append(name)
        elif role == "docs":
            docs.append(name)
    absorbed = []
    for tool in TOOLS:
        title = str(tool.get("title") or "")
        native = ABSORBED_BY_TITLE.get(title)
        if not native:
            continue
        found = False
        for item in items:
            if str(item.get("kind") or "") not in {"installer", "archive"}:
                continue
            blob = "{} {} {}".format(item.get("name") or "", item.get("file") or "", item.get("subcategory") or "").lower()
            if any(str(key).lower() in blob for key in tool.get("match") or []):
                found = True
                break
        absorbed.append({"title": title, "tool": native, "in_library": found})
    return {
        "keep": keep,
        "extra": extra,
        "docs": docs,
        "absorbed": absorbed,
        "note": (
            "没有删除任何文件。错误码查询和暂停更新已由智能体直接处理；"
            "影音、云盘、AI 客户端和玩机工具仍留在硬盘上，软件管家默认不把它们排在前面。"
            "驱动、办公、远程和现场还要用的安装包继续保留。"
        ),
    }


def overview(force: bool = False) -> Dict[str, Any]:
    info = source_info()
    root = info["root"]
    exists = bool(info["exists"])
    items = _items(force=force) if exists else []
    categories: Dict[str, int] = {}
    kinds: Dict[str, int] = {}
    for item in items:
        categories[item["category"]] = categories.get(item["category"], 0) + 1
        kinds[item["kind"]] = kinds.get(item["kind"], 0) + 1
    category_rows = [
        {
            "name": name,
            "label": category_label(name),
            "count": count,
            "role": CATEGORY_ROLE.get(name, "keep"),
        }
        for name, count in sorted(categories.items(), key=lambda x: x[0])
    ]
    pack = essentials(items)
    return {
        "ok": exists or info["mode"] == "network",
        "root": root,
        "exists": exists,
        "mode": info["mode"],
        "label": info["label"],
        "total": len(items),
        "categories": category_rows,
        "kinds": kinds,
        "essentials": pack["items"],
        "audit": audit(category_rows, items),
        "error": "" if exists else "这台电脑没有本地软件库，可从官网安装常用软件。",
    }


def _decorate(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    usage = _load_usage()["items"]
    out: List[Dict[str, Any]] = []
    for item in items:
        row = dict(_annotated(item))
        meta = usage.get(_usage_key(str(row.get("path") or "")))
        meta = meta if isinstance(meta, dict) else {}
        row["pinned"] = bool(meta.get("pinned"))
        row["use_count"] = int(meta.get("count") or 0)
        row["last_used"] = int(meta.get("last") or 0)
        out.append(row)
    return out


def _in_core(item: Dict[str, Any]) -> bool:
    if item.get("pinned") or int(item.get("use_count") or 0) > 0:
        return True
    role = CATEGORY_ROLE.get(str(item.get("category") or ""), "keep")
    if role in {"extra", "blocked", "meta", "skip", "docs"}:
        return False
    if item.get("absorbed"):
        return False
    return True


def _sort_key(item: Dict[str, Any]) -> tuple:
    return (
        0 if item.get("pinned") else 1,
        -int(item.get("use_count") or 0),
        _KIND_RANK.get(str(item.get("kind") or ""), 9),
        str(item.get("name") or ""),
    )


def _named_deep(root: str, query: str, limit: int, category: str, kind: str,
                seen: set) -> List[Dict[str, Any]]:
    """浅层目录扫不到的安装包，按文件名再往下找。打印驱动经常套了四五层。"""
    if limit <= 0 or len(query) < 2 or not os.path.isdir(root):
        return []
    allowed = INSTALLER_EXT | ARCHIVE_EXT | DOC_EXT
    bases = []
    printer = os.path.join(root, "02-打印扫描")
    if os.path.isdir(printer):
        bases.append(printer)
    bases.append(root)
    found: List[Dict[str, Any]] = []
    visited = 0
    seen_dirs = set()
    for base in bases:
        if len(found) >= limit or visited > 8000:
            break
        for current, dirs, files in os.walk(base):
            visited += 1
            key = os.path.normcase(current)
            if key in seen_dirs or visited > 8000:
                dirs[:] = []
                continue
            seen_dirs.add(key)
            rel = os.path.relpath(current, root)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith(".")]
            if depth >= 6:
                dirs[:] = []
            parts = [] if rel == "." else rel.split(os.sep)
            cat_name = parts[0] if parts else "未分类"
            if category and cat_name != category:
                if depth <= 1 and current != base:
                    dirs[:] = []
                if cat_name != category:
                    continue
            for filename in files:
                rel_file = os.path.relpath(os.path.join(current, filename), root)
                if query not in filename.lower() and query not in rel_file.lower():
                    continue
                ext = os.path.splitext(filename)[1].lower()
                if ext not in allowed:
                    continue
                item_kind = _kind(ext)
                if kind and item_kind != kind:
                    continue
                full = os.path.join(current, filename)
                if os.path.normcase(full) in seen:
                    continue
                try:
                    stat = os.stat(full)
                except OSError:
                    continue
                found.append(_make_item(root, full, filename, stat))
                seen.add(os.path.normcase(full))
                if len(found) >= limit:
                    return _disambiguate(found)
    return _disambiguate(found)


def search(query: str = "", category: str = "", kind: str = "", limit: int = 120,
           force: bool = False, scope: str = "") -> Dict[str, Any]:
    items = _items(force=force)
    q = str(query or "").strip().lower()
    cat = str(category or "").strip()
    kd = str(kind or "").strip()

    matched: List[Dict[str, Any]] = []
    for item in items:
        if cat and item["category"] != cat:
            continue
        if kd and item["kind"] != kd:
            continue
        if q:
            hay = "{} {} {} {} {} {}".format(
                item["name"],
                item.get("file") or "",
                item["rel"],
                item["category"],
                item.get("category_label") or "",
                item["subcategory"],
            ).lower()
            if q not in hay:
                continue
        matched.append(item)
    limit_n = max(1, min(500, int(limit or 120)))
    if q and len(matched) < min(8, limit_n):
        seen = {os.path.normcase(str(item.get("path") or "")) for item in matched}
        matched.extend(_named_deep(get_root(), q, min(8, limit_n) - len(matched), cat, kd, seen))
    decorated = _decorate(matched)
    if str(scope or "") == "core":
        decorated = [item for item in decorated if _in_core(item)]
    decorated.sort(key=_sort_key)
    out = decorated[:limit_n]
    return {
        "ok": True,
        "root": get_root(),
        "query": query,
        "scope": str(scope or ""),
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


def _nearby_note(path: str, root: str) -> str:
    """读取安装包旁边的说明.txt，给软件详情当简介。"""
    folder = path if os.path.isdir(path) else os.path.dirname(path)
    note = os.path.join(folder, "说明.txt")
    if not os.path.isfile(note) or not _inside_root(note, root):
        return ""
    try:
        with open(note, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read(4000)
    except OSError:
        return ""
    text = text.strip()
    if len(text) > 600:
        text = text[:600].rstrip() + "…"
    return text


def detail(path: str = "") -> Dict[str, Any]:
    """只读：返回软件库内一个文件旁的说明。"""
    root = get_root()
    target = str(path or "").strip()
    if not target or not _inside_root(target, root):
        return {"ok": False, "error": "只能查看软件库里的文件"}
    if not os.path.exists(target):
        return {"ok": False, "error": "文件不存在", "path": target}
    return {"ok": True, "path": target, "note": _nearby_note(target, root)}


def reveal(path: str = "", start_dir: Any = None, select_file: Any = None) -> Dict[str, Any]:
    """在资源管理器中打开软件库目录，或选中库内的一个文件。不启动安装包。"""
    root = get_root()
    if not root or not os.path.isdir(root):
        return {"ok": False, "error": "软件库目录不存在", "path": root}
    target = str(path or "").strip() or root
    if not _inside_root(target, root):
        return {"ok": False, "error": "只能打开软件库里的位置", "path": target}
    if not os.path.exists(target):
        return {"ok": False, "error": "路径不存在", "path": target}
    try:
        if os.path.isdir(target):
            opener = start_dir or getattr(os, "startfile", None)
            if opener is None:
                return {"ok": False, "error": "当前系统不能打开文件夹", "path": target}
            opener(target)
            kind = "dir"
        else:
            if select_file is not None:
                select_file(target)
            else:
                import subprocess
                subprocess.Popen(["explorer", "/select,", target])
            kind = "file"
    except OSError as exc:
        return {"ok": False, "error": "打开位置失败：{}".format(exc), "path": target}
    return {"ok": True, "path": target, "kind": kind}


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
    try:
        record_use(target)
    except Exception:
        pass
    return {
        "ok": True,
        "path": target,
        "name": display_name(os.path.basename(target), os.path.basename(os.path.dirname(target))),
        "kind": _kind(ext),
    }
