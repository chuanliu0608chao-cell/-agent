# -*- coding: utf-8 -*-
"""工具架（toolshelf）：图吧工具箱式的分类工具目录。

目录约定（%LOCALAPPDATA%\\PrinterAgent\\toolshelf）：

    toolshelf/
        打印工具/
        网络工具/
        系统优化/
        系统维护/
        硬件检测/
        磁盘工具/
        我的工具/
            任意工具.exe          ← 放进来就会出现在界面上
            某工具目录/某工具.exe

设计参照用户提供的「图吧工具箱」：每个一级目录是一个分类，分类下的
可执行文件 / 工具目录直接出现在界面里，点一下即启动。

另外支持「外部工具源」（不复制文件，只索引）——来自配置
toolshelf.external_dirs，默认索引用户 U 盘里的调试软件目录和图吧工具箱。

安全边界（与主程序一致）：
- 本模块只负责启动本机已有程序，不传参、不注入、不提权；
- 改系统的动作仍必须走 core.toolbox / core.actions 的白名单 + Helper；
- 只执行 .exe/.bat/.cmd/.msc；压缩包只打开所在目录，不自动解压。
"""
from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Tuple

# ------------------------------------------------------------------ 常量
_EXEC_EXT = (".exe", ".bat", ".cmd", ".msc")
_ARCHIVE_EXT = (".7z", ".zip", ".rar", ".iso", ".tar", ".gz")
_SKIP_DIRS = {"__pycache__", ".git", "node_modules", "skin", "SkinEdit", "data", "List", "user"}

# 默认记忆用的外部工具源（存在才索引）
_DEFAULT_EXTERNAL = [
    ("调试软件", r"F:\50-系统工具\U盘\电脑相关\18.调试软件"),
    ("图吧工具箱", r"F:\50-系统工具\U盘\电脑相关\5.实用工具\图吧工具箱2021.04绿色版自动解压程序\tools"),
]

# 用户自建目录（首次运行自动创建）
SHELF_CATEGORIES = ["打印工具", "网络工具", "系统优化", "系统维护", "硬件检测", "磁盘工具", "我的工具"]

_CATEGORY_ICONS = {
    "打印工具": "printer",
    "网络工具": "network",
    "系统优化": "gauge",
    "系统维护": "repair",
    "硬件检测": "cpu",
    "磁盘工具": "disk",
    "调试软件": "gear",
    "图吧工具箱": "layers",
    "我的工具": "file",
}

_CATEGORY_DESC = {
    "打印工具": "Spooler / 队列 / 打印机对象 / 驱动",
    "网络工具": "连通性、Ping、网段扫描、IP 与共享修复",
    "系统优化": "Win10/11 一键优化（吸收优化脚本经验）",
    "系统维护": "时间同步、定时关机、蓝屏日志、运行库",
    "硬件检测": "CPU / 内存 / 显卡 / 温度检测工具",
    "磁盘工具": "分区、健康检测、数据恢复",
    "调试软件": "PuTTY、卸载工具、清理工具等",
    "图吧工具箱": "复用图吧工具箱的分类与工具",
    "我的工具": "把 exe 放进这个目录即自动出现",
}


def shelf_root() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PrinterAgent", "toolshelf")


def ensure_shelf() -> str:
    """创建工具架根目录与默认分类目录，返回根路径。"""
    root = shelf_root()
    os.makedirs(root, exist_ok=True)
    for cat in SHELF_CATEGORIES:
        d = os.path.join(root, cat)
        if not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
            try:
                with open(os.path.join(d, "把工具放这里.txt"), "w", encoding="utf-8") as f:
                    f.write("把 exe / 工具目录放进这个文件夹，重新打开工具箱即可看到。\n"
                            "本说明文件不会被当作工具。\n")
            except OSError:
                pass
    return root


# ------------------------------------------------------------------ 白名单动作索引
def action_index() -> Dict[str, Dict[str, Any]]:
    """core.actions + core.toolbox 的全部白名单动作（id -> 定义）。"""
    idx: Dict[str, Dict[str, Any]] = {}
    try:
        from core.actions import SAFE_ACTIONS, MEDIUM_ACTIONS, HIGH_ACTIONS
        for risk, group in (("low", SAFE_ACTIONS), ("medium", MEDIUM_ACTIONS), ("high", HIGH_ACTIONS)):
            for act in group:
                item = dict(act)
                item.setdefault("risk", risk)
                idx[act["id"]] = item
    except Exception:
        pass
    try:
        from core.toolbox import TOOL_ACTION_INDEX
        for aid, act in TOOL_ACTION_INDEX.items():
            idx.setdefault(aid, act)
    except Exception:
        pass
    return idx


_READONLY_META = {
    "bsod_logs": ("蓝屏 / 系统错误日志", "读取最近 72 小时系统级严重错误，判断崩溃原因", "alert"),
    "time_status": ("时间同步状态", "查看时间偏移与时间源，Kerberos 认证失败先查这个", "clock"),
    "antivirus_status": ("安全软件检测", "列出已安装的杀毒/安全软件，排查打印拦截", "shield"),
    "firewall_status": ("防火墙配置", "查看域/专用/公用三个 profile 的开关与默认动作", "shield"),
    "runtime_status": ("运行库 / .NET / DirectX", "检查 VC++ 运行库、.NET 4、DirectX 安装状态", "layers"),
}

_DIALOG_META = {
    "ip": ("IP 地址设置", "手动设置网卡静态 IP / DNS，或恢复 DHCP", "network"),
    "ping": ("Ping 连通性测试", "对主机或 IP 执行 ICMP ping", "pulse"),
    "scan": ("局域网网段扫描", "并发 ping 一个 /24 网段，找出存活设备", "search"),
}

# 内置能力 → 分类。ref 为动作 ID / 面板 key / 只读 key / dialog key
_BUILTIN: Dict[str, List[Tuple[str, str]]] = {
    "打印工具": [
        ("action", "restart_spooler"),
        ("action", "spooler_start"),
        ("action", "spooler_stop"),
        ("action", "purge_spool_files"),
        ("action", "clear_queue_and_restart"),
        ("action", "clear_queue"),
        ("action", "clear_printer_connections"),
        ("action", "clear_all_printers"),
        ("action", "restore_printers"),
        ("action", "remove_thirdparty_drivers"),
        ("panel", "printers"),
        ("panel", "devices"),
        ("panel", "services"),
    ],
    "网络工具": [
        ("dialog", "ip"),
        ("dialog", "ping"),
        ("dialog", "scan"),
        ("action", "fix_error_11b"),
        ("action", "fix_error_709"),
        ("action", "set_network_private"),
        ("action", "enable_firewall_rules"),
        ("action", "enable_discovery"),
        ("action", "lan_share_full_fix"),
        ("action", "clear_ghost_connections"),
        ("action", "set_rpc_auth_level"),
        ("panel", "network"),
        ("panel", "firewall"),
    ],
    "系统优化": [
        ("plan", "optim_plan"),
        ("action", "optim_disable_fast_boot"),
        ("action", "optim_visual_performance"),
        ("action", "optim_power_high_perf"),
        ("action", "optim_privacy_lockdown"),
        ("action", "optim_taskbar_news_off"),
        ("action", "optim_cleanup_sensor_store"),
        ("action", "optim_disable_search_index"),
        ("action", "optim_cleanup_uwp_bloatware"),
    ],
    "硬件检测": [
        ("panel", "devmgmt"),
    ],
    "磁盘工具": [
        ("panel", "diskmgmt"),
    ],
    "系统维护": [
        ("action", "ops_time_resync"),
        ("action", "ops_shutdown_schedule"),
        ("action", "ops_shutdown_cancel"),
        ("readonly", "bsod_logs"),
        ("readonly", "time_status"),
        ("readonly", "antivirus_status"),
        ("readonly", "firewall_status"),
        ("readonly", "runtime_status"),
        ("panel", "eventvwr"),
        ("panel", "diskmgmt"),
        ("panel", "compmgmt"),
    ],
}

# 一键计划要执行的顺序（与界面按钮文案保持一致）
OPTIM_PLAN = [
    "optim_disable_fast_boot",
    "optim_visual_performance",
    "optim_privacy_lockdown",
    "optim_taskbar_news_off",
    "optim_cleanup_sensor_store",
    "optim_power_high_perf",
]


# ------------------------------------------------------------------ 内置条目解析
def _builtin_item(kind: str, ref: str) -> Optional[Dict[str, Any]]:
    if kind == "action":
        act = action_index().get(ref)
        if not act:
            return None
        return {
            "kind": "action", "id": ref,
            "name": act.get("name") or ref,
            "desc": act.get("description") or "",
            "risk": act.get("risk") or "low",
            "icon": "tool" if act.get("risk") == "low" else "alert",
            "source": "builtin",
        }
    if kind == "panel":
        try:
            from core.toolbox import PANELS
        except Exception:
            return None
        item = PANELS.get(ref)
        if not item:
            return None
        return {
            "kind": "panel", "id": ref, "name": item[0],
            "desc": "打开系统面板", "risk": None,
            "icon": "folder" if False else "gear", "source": "builtin",
        }
    if kind == "readonly":
        meta = _READONLY_META.get(ref)
        if not meta:
            return None
        return {
            "kind": "readonly", "id": ref, "name": meta[0], "desc": meta[1],
            "risk": None, "icon": meta[2], "source": "builtin",
        }
    if kind == "dialog":
        meta = _DIALOG_META.get(ref)
        if not meta:
            return None
        return {
            "kind": "dialog", "id": ref, "name": meta[0], "desc": meta[1],
            "risk": None, "icon": meta[2], "source": "builtin",
        }
    if kind == "plan":
        return {
            "kind": "plan", "id": "optim_plan",
            "name": "一键应用全部低风险优化",
            "desc": "依次执行：快速启动 → 视觉性能 → 隐私 → 任务栏资讯 → 存储感知 → 高性能",
            "risk": "low", "icon": "gauge", "source": "builtin", "primary": True,
        }
    return None


# ------------------------------------------------------------------ 外部工具扫描
def _exe_priority(name: str) -> Tuple[int, str]:
    low = name.lower()
    rank = 5
    if any(k in low for k in ("启动", "launcher", "main", "app")):
        rank = 0
    elif any(k in low for k in ("unins", "卸载", "readme", "说明", "setup", "安装")):
        rank = 9
    return (rank, low)


def _find_exe(directory: str, max_depth: int = 2) -> Optional[str]:
    """在目录里找最像主程序的一个 exe（浅层优先，跳过卸载程序）。"""
    best: List[Tuple[int, int, str]] = []
    base_depth = directory.rstrip("\\/").count(os.sep)

    for cur, dirs, files in os.walk(directory):
        depth = cur.count(os.sep) - base_depth
        if depth > max_depth:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
        for fn in files:
            if not fn.lower().endswith(".exe"):
                continue
            pr, low = _exe_priority(fn)
            if pr >= 9:
                continue
            best.append((pr, depth, os.path.join(cur, fn)))
    if not best:
        return None
    best.sort(key=lambda x: (x[0], x[1], x[2].lower()))
    return best[0][2]


def _tool_item(path: str, name: str = "", desc: str = "", source: str = "shelf") -> Dict[str, Any]:
    return {
        "kind": "exe",
        "id": path,
        "name": name or os.path.splitext(os.path.basename(path))[0],
        "desc": desc or os.path.dirname(path),
        "risk": None,
        "icon": "tool",
        "source": source,
        "path": path,
      "sensitive": ("密码" in (name or os.path.basename(path))),
    }


def _scan_exec_dir(directory: str, source: str, folder_as_category: bool = False) -> List[Dict[str, Any]]:
    """扫描一个工具目录：根下的可执行文件 → 条目；子目录 → 工具或分类目录。"""
    items: List[Dict[str, Any]] = []
    try:
        entries = sorted(os.scandir(directory), key=lambda e: (not e.is_dir(), e.name.lower()))
    except OSError:
        return items

    for entry in entries:
        low = entry.name.lower()
        if entry.is_file():
            if low.endswith(_EXEC_EXT):
                items.append(_tool_item(entry.path, source=source))
            elif low.endswith(_ARCHIVE_EXT):
                items.append({
                    "kind": "archive", "id": entry.path, "name": os.path.splitext(entry.name)[0],
                    "desc": "压缩包：需手动解压后使用", "risk": None,
                    "icon": "file", "source": source, "path": entry.path,
                })
            continue
        if not entry.is_dir() or entry.name in _SKIP_DIRS or entry.name.startswith("."):
            continue
        if folder_as_category:
            # 图吧这类「分类目录」保持为目录条目，点开自己挑工具
            items.append({
                "kind": "folder", "id": entry.path, "name": entry.name,
                "desc": "分类目录：点击打开", "risk": None,
                "icon": "layers", "source": source, "path": entry.path,
            })
            continue
        exe = _find_exe(entry.path, max_depth=2)
        if exe:
            items.append(_tool_item(exe, name=entry.name, desc=entry.path, source=source))
        else:
            items.append({
                "kind": "folder", "id": entry.path, "name": entry.name,
                "desc": "目录：点击打开", "risk": None,
                "icon": "file", "source": source, "path": entry.path,
            })
    return items


def external_sources() -> List[Dict[str, str]]:
    """外部工具源（不复制文件）。优先读配置 toolshelf.external_dirs。"""
    cfg: Dict[str, Any] = {}
    try:
        from config import load_config
        cfg = load_config() or {}
    except Exception:
        cfg = {}

    ts = cfg.get("toolshelf") if isinstance(cfg.get("toolshelf"), dict) else {}
    raw = ts.get("external_dirs")
    sources: List[Dict[str, str]] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str) and os.path.isdir(item):
                sources.append({"name": os.path.basename(item.rstrip("\\/")) or "外部工具", "path": item})
            elif isinstance(item, dict) and item.get("path") and os.path.isdir(str(item["path"])):
                path = str(item["path"])
                sources.append({"name": str(item.get("name") or os.path.basename(path)), "path": path})
    if sources:
        return sources
    for name, path in _DEFAULT_EXTERNAL:
        if os.path.isdir(path):
            sources.append({"name": name, "path": path})
    return sources


# ------------------------------------------------------------------ 分类汇总
def categories() -> List[Dict[str, Any]]:
    """返回全部分类（含内置 + 工具架目录 + 外部工具源）。"""
    ensure_shelf()
    root = shelf_root()

    result: List[Dict[str, Any]] = []

    # 概览（页面特殊渲染）
    result.append({
        "key": "overview", "name": "概览", "icon": "dashboard",
        "desc": "本机状态与常用入口", "kind": "overview", "items": [],
    })

    # 软件仓库（U 盘分类目录索引，页面特殊渲染）
    result.append({
        "key": "software_repo", "name": "软件仓库", "icon": "download",
        "desc": "U 盘软件分类仓库（仅索引，不复制）", "kind": "repo", "items": [],
    })

    # 先按固定顺序收集工具架分类
    seen: Dict[str, Dict[str, Any]] = {}
    order: List[str] = list(SHELF_CATEGORIES)

    def _bucket(name: str) -> Dict[str, Any]:
        if name not in seen:
            seen[name] = {
                "key": name, "name": name,
                "icon": _CATEGORY_ICONS.get(name, "file"),
                "desc": _CATEGORY_DESC.get(name, ""),
                "kind": "tools", "items": [],
            }
        return seen[name]

    # 1) 内置能力
    for cat, refs in _BUILTIN.items():
        bucket = _bucket(cat)
        for kind, ref in refs:
            item = _builtin_item(kind, ref)
            if item:
                bucket["items"].append(item)

    # 2) 安全软件清理（厂商残留档案）
    try:
        from core.cleanup import list_profiles as _cleanup_profiles
        bucket = _bucket("系统维护")
        for prof in _cleanup_profiles():
            bucket["items"].append({
                "kind": "cleanup", "id": prof["id"],
                "name": "清理 {} 残留".format(prof["name"]),
                "desc": "先扫描，再备份启动项并清理服务/目录/计划任务",
                "risk": "high", "icon": "shield", "source": "builtin",
            })
    except Exception:
        pass

    # 3) 工具架物理目录
    try:
        entries = [e for e in os.scandir(root) if e.is_dir()]
    except OSError:
        entries = []
    for entry in sorted(entries, key=lambda e: e.name.lower()):
        if entry.name not in order:
            order.append(entry.name)
        bucket = _bucket(entry.name)
        bucket["items"].extend(_scan_exec_dir(entry.path, source="shelf"))

    # 3) 外部工具源
    for src in external_sources():
        name = src["name"]
        if name not in seen and name not in order:
            order.append(name)
        bucket = _bucket(name)
        folder_as_cat = name in ("图吧工具箱",)
        bucket["items"].extend(_scan_exec_dir(src["path"], source="external",
                                              folder_as_category=folder_as_cat))

    for name in order:
        bucket = seen.get(name)
        if bucket and bucket["items"]:
            result.append(bucket)

    # 兜底：把只有目录没条目的分类也展示出来（方便用户往里放东西）
    for name in order:
        bucket = seen.get(name)
        if bucket and not bucket["items"] and name in SHELF_CATEGORIES:
            result.append(bucket)

    return result


def category_names() -> List[str]:
    return [c["name"] for c in categories() if c["kind"] == "tools"]


# ------------------------------------------------------------------ 启动 / 打开
def launch(path: str) -> bool:
    """启动一个本机程序。只接受白名单扩展名，绝不自动传参。"""
    if not path or not os.path.exists(path):
        return False
    low = path.lower()
    try:
        if low.endswith(".exe"):
            subprocess.Popen([path], cwd=os.path.dirname(path), creationflags=0x08000000)
            return True
        if low.endswith((".bat", ".cmd", ".msc")):
            os.startfile(path)  # noqa: S606 - 用户显式点击自己机器上的文件
            return True
    except Exception:
        return False
    return False


def open_path(path: str) -> bool:
    """打开目录（或文件所在目录）。"""
    try:
        target = path if os.path.isdir(path) else os.path.dirname(path)
        if target and os.path.isdir(target):
            os.startfile(target)  # noqa: S606
            return True
    except Exception:
        return False
    return False


# ------------------------------------------------------------------ 导入工具
def import_files(paths: List[str], category: str) -> List[str]:
    """把选中的文件复制进工具架分类目录，返回复制后的路径。"""
    ensure_shelf()
    target_dir = os.path.join(shelf_root(), category)
    os.makedirs(target_dir, exist_ok=True)
    copied: List[str] = []
    for src in paths:
        if not os.path.isfile(src):
            continue
        dst = os.path.join(target_dir, os.path.basename(src))
        try:
            if os.path.abspath(src) != os.path.abspath(dst):
                shutil.copy2(src, dst)
            copied.append(dst)
        except OSError:
            continue
    return copied


# ------------------------------------------------------------------ 只读诊断聚合
def run_readonly(key: str) -> Tuple[str, str]:
    """执行一个只读诊断，返回 (标题, 纯文本结果)。"""
    from core import toolbox as tb

    if key == "bsod_logs":
        rows = tb.bsod_logs(72)
        if not rows:
            return ("蓝屏 / 系统错误日志", "最近 72 小时没有蓝屏或系统级严重错误。")
        lines = ["最近 72 小时共 {} 条严重错误：".format(len(rows)), ""]
        for ev in rows[:15]:
            lines.append("[{}] #{} {}".format(
                str(ev.get("TimeCreated", "?")).replace("T", " ")[:19],
                ev.get("Id", "?"), ev.get("ProviderName", "")))
            msg = str(ev.get("Message", "")).strip().replace("\r", " ")
            if msg:
                lines.append("    " + msg[:300])
        return ("蓝屏 / 系统错误日志", "\n".join(lines))

    if key == "time_status":
        data = tb.time_status()
        if not data:
            return ("时间同步状态", "无法读取时间同步状态（w32tm 未返回数据）。")
        lines = ["时间同步状态：", ""]
        for k, v in data.items():
            lines.append("  {}: {}".format(k, v))
        return ("时间同步状态", "\n".join(lines))

    if key == "antivirus_status":
        rows = tb.antivirus_status()
        if not rows:
            return ("安全软件检测", "未检测到任何安全软件（可能未安装防护）。")
        lines = ["已安装安全软件 {} 个：".format(len(rows)), ""]
        for av in rows:
            lines.append("  · {}   state={}".format(av.get("displayName", "?"),
                                                    av.get("productState", "?")))
        return ("安全软件检测", "\n".join(lines))

    if key == "firewall_status":
        data = tb.firewall_status()
        profiles = (data or {}).get("profiles") or []
        if not profiles:
            return ("防火墙配置", "无法读取防火墙配置。")
        lines = ["防火墙 Profile：", ""]
        for p in profiles:
            lines.append("  · {}: {}".format(p.get("Name", "?"),
                                             "已开启" if p.get("Enabled") else "已关闭"))
            lines.append("      入站默认={} 出站默认={}".format(
                p.get("DefaultInboundAction", "?"), p.get("DefaultOutboundAction", "?")))
        return ("防火墙配置", "\n".join(lines))

    if key == "runtime_status":
        data = tb.runtime_status() or {}
        vcs = data.get("vc_runtimes") or []
        lines = ["VC++ 运行库：{} 个".format(len(vcs))]
        for vc in vcs[:12]:
            lines.append("  · {}  v{}".format(vc.get("DisplayName", "?"),
                                              vc.get("DisplayVersion", "?")))
        lines.append("")
        lines.append(".NET Framework 4 Release: {}".format(data.get("net4_release") or "未安装"))
        dx = data.get("directx_version")
        if dx:
            lines.append("DirectX: {}".format(dx))
        return ("运行库 / .NET / DirectX", "\n".join(lines))

    return ("只读诊断", "未知诊断项：{}".format(key))
