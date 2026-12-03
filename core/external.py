# -*- coding: utf-8 -*-
"""外部程序登记与启动（v3.2）。

边界：
- 只登记本机已存在的 exe / bat / cmd / com，不内置任何下载或静默安装；
- 参数用列表传递，不经过 shell 拼接；
- 启动是显式动作，每次都要用户确认；提权启动走 Start-Process -Verb RunAs；
- 外部程序的执行结果不受本工具控制，因此不纳入修复白名单。
"""
import os
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import config as app_config
from app_log import get_logger

ALLOWED_EXT = {".exe", ".bat", ".cmd", ".com"}

logger = get_logger("external")


def _split_args(text: str) -> List[str]:
    args: List[str] = []
    cur = ""
    quote = ""
    for ch in text or "":
        if quote:
            if ch == quote:
                quote = ""
            else:
                cur += ch
        elif ch in ("\"", "'"):
            quote = ch
        elif ch.isspace():
            if cur:
                args.append(cur)
                cur = ""
        else:
            cur += ch
    if cur:
        args.append(cur)
    return args


def _normalize(tool: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(tool.get("id") or ""),
        "name": str(tool.get("name") or Path(str(tool.get("path") or "")).stem),
        "path": str(tool.get("path") or ""),
        "args": str(tool.get("args") or ""),
        "note": str(tool.get("note") or ""),
        "working_dir": str(tool.get("working_dir") or ""),
        "requires_elevation": bool(tool.get("requires_elevation")),
    }


def list_tools() -> List[Dict[str, Any]]:
    cfg = app_config.load_config()
    raw = cfg.get("external_tools")
    if not isinstance(raw, list):
        return []
    tools = []
    for item in raw:
        if isinstance(item, dict) and item.get("path"):
            tools.append(_normalize(item))
    return tools


def _save_tools(tools: List[Dict[str, Any]]) -> None:
    cfg = app_config.load_config()
    cfg["external_tools"] = tools
    app_config.save_config(cfg)


def add_tool(name: str, path: str, args: str = "", note: str = "",
             requires_elevation: bool = False, working_dir: str = "") -> Tuple[Optional[Dict], str]:
    raw = (path or "").strip().strip('"')
    if not raw:
        return None, "请选择程序路径"
    full = os.path.abspath(os.path.expandvars(raw))
    if not os.path.isfile(full):
        return None, "文件不存在：{}".format(full)
    if Path(full).suffix.lower() not in ALLOWED_EXT:
        return None, "只允许登记 exe / bat / cmd / com 文件"

    tools = list_tools()
    for tool in tools:
        if os.path.normcase(tool["path"]) == os.path.normcase(full):
            return None, "该程序已在列表中"

    tool = _normalize({
        "id": uuid.uuid4().hex[:10],
        "name": (name or Path(full).stem)[:64],
        "path": full,
        "args": (args or "").strip(),
        "note": (note or "").strip(),
        "working_dir": (working_dir or "").strip(),
        "requires_elevation": requires_elevation,
    })
    tools.append(tool)
    _save_tools(tools)
    logger.info("登记外部程序: %s -> %s", tool["name"], tool["path"])
    return tool, ""


def remove_tool(tool_id: str) -> bool:
    tools = list_tools()
    remain = [t for t in tools if t["id"] != tool_id]
    if len(remain) == len(tools):
        return False
    _save_tools(remain)
    logger.info("移除外部程序: %s", tool_id)
    return True


def get_tool(tool_id: str) -> Optional[Dict[str, Any]]:
    for tool in list_tools():
        if tool["id"] == tool_id:
            return tool
    return None


def _command(path: str, args: List[str]) -> List[str]:
    if Path(path).suffix.lower() in (".bat", ".cmd"):
        return ["cmd.exe", "/c", path] + args
    return [path] + args


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _launch_elevated(path: str, args: List[str], cwd: str) -> Dict[str, Any]:
    arg_part = ""
    if args:
        arg_part = " -ArgumentList @({})".format(",".join(_ps_quote(a) for a in args))
    ps = ("$p = Start-Process -FilePath {} -WorkingDirectory {}{} -Verb RunAs -PassThru; "
          "if ($p) {{ $p.Id }}").format(_ps_quote(path), _ps_quote(cwd), arg_part)
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, text=True, timeout=30,
                       creationflags=0x08000000)
        return {"ok": True, "message": "已请求管理员权限启动，请在 UAC 弹窗中确认"}
    except Exception as exc:
        logger.exception("提权启动外部程序失败")
        return {"ok": False, "error": str(exc)}


def launch_tool(tool_id: str) -> Dict[str, Any]:
    tool = get_tool(tool_id)
    if not tool:
        return {"ok": False, "error": "工具不存在或已被移除"}
    path = tool["path"]
    if not os.path.isfile(path):
        return {"ok": False, "error": "文件不存在或已移动：{}".format(path)}

    args = _split_args(tool.get("args", ""))
    cwd = tool.get("working_dir") or str(Path(path).parent)
    if not os.path.isdir(cwd):
        cwd = str(Path(path).parent)

    if tool.get("requires_elevation"):
        return _launch_elevated(path, args, cwd)

    try:
        subprocess.Popen(_command(path, args), cwd=cwd, close_fds=True)
        logger.info("启动外部程序: %s %s", path, args)
        return {"ok": True, "message": "已启动：{}".format(tool["name"])}
    except Exception as exc:
        logger.exception("启动外部程序失败")
        return {"ok": False, "error": str(exc)}
# ------------------------------------------------------------------ 推荐外部工具目录
# 只读目录：登记「本工具建议配合使用的外部程序」，供用户在「外部工具」页
# 手动添加本机已存在的 exe（遵守 add_tool 的既有边界：不内置下载、不静默安装）。
# 来源为对照文档《全网扫描与开源候选对照》P2 项；许可与定位如实标注，
# AGPL / GPL 项目只推荐客户自行部署，本项目不内嵌、不分发其二进制。
RECOMMENDED_TOOLS: List[Dict[str, Any]] = [
    {
        "key": "dismpp",
        "name": "Dism++",
        "purpose": "磁盘清理 / 组件存储 / 启动项 / 功能开关；系统体检页可引导客户自行使用。",
        "license": "MIT",
        "homepage": "https://github.com/Chuyu-Team/Dism-Multi-language",
        "candidate_names": ["Dism++.exe", "Dism++.x64.exe", "Dism++.x86.exe"],
        "requires_elevation": True,
        "note": "不拷代码，仅作外部工具登记。",
    },
    {
        "key": "driverstoreexplorer",
        "name": "DriverStore Explorer (RAPR)",
        "purpose": "驱动存储管理：按设备找驱动、卸载旧驱动；驱动残留清理可对照其枚举方式。",
        "license": "GPL-2.0",
        "homepage": "https://github.com/lostindark/DriverStoreExplorer",
        "candidate_names": ["RAPR.exe", "DriverStoreExplorer.exe"],
        "requires_elevation": True,
        "note": "GPL 项目，仅推荐客户部署，本项目不内嵌。",
    },
    {
        "key": "wumgr",
        "name": "Windows Update Manager (wumgr)",
        "purpose": "Windows 更新暂停 / 恢复 / 组件重置；本项目已有同类动作，可作外部备选。",
        "license": "GPL-3.0",
        "homepage": "https://github.com/DavidXanatos/wumgr",
        "candidate_names": ["wumgr.exe"],
        "requires_elevation": True,
        "note": "项目 2021 后停更；GPL 项目仅推荐不内嵌。",
    },
    {
        "key": "rustdesk",
        "name": "RustDesk",
        "purpose": "远程运维（RDP 替代）；可登记为外部工具推荐给客户，本项目不内嵌。",
        "license": "AGPL-3.0",
        "homepage": "https://github.com/rustdesk/rustdesk",
        "candidate_names": ["rustdesk.exe"],
        "requires_elevation": False,
        "note": "AGPL 强传染，本项目绝不内嵌 / 不分发其二进制，仅登记已安装实例。",
    },
]


def _find_local(candidate_names: List[str]) -> str:
    """在本机常见安装目录查找候选 exe，返回首个命中路径；找不到返回空串。

    只查常见目录及一层子目录，不做全盘扫描（性能与权限考虑）。
    """
    dirs: List[str] = []
    for base in (os.environ.get("PROGRAMFILES", ""),
                 os.environ.get("PROGRAMFILES(X86)", ""),
                 os.path.expandvars(r"%LOCALAPPDATA%\Programs"),
                 os.environ.get("USERPROFILE", "")):
        if base:
            dirs.append(base)
    for name in candidate_names or []:
        for d in dirs:
            full = os.path.join(d, name)
            if os.path.isfile(full):
                return full
            try:
                for entry in os.listdir(d):
                    sub = os.path.join(d, entry, name)
                    if os.path.isfile(sub):
                        return sub
            except OSError:
                continue
    return ""


def recommended_tools() -> List[Dict[str, Any]]:
    """返回推荐外部工具目录，附带本机是否已安装的探测结果。

    每项增加 local_path（命中路径或空串）与 installed（bool）字段，
    供前端高亮「本机已有、可直接添加」的条目。
    """
    out: List[Dict[str, Any]] = []
    for tool in RECOMMENDED_TOOLS:
        local = _find_local(tool.get("candidate_names") or [])
        item = dict(tool)
        item["local_path"] = local
        item["installed"] = bool(local)
        out.append(item)
    return out
