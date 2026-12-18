# -*- coding: utf-8 -*-
"""AI 智能体：ReAct 循环 + 白名单工具调用。

安全约束（与产品既有安全基线一致，不退让）：
- 只读工具直接执行，不打断用户；
- 变更工具必须由 UI 弹窗确认，高风险动作还要输入 CONFIRM；
- 变更动作只允许白名单注册表里的 action_id，最终交给 core.elevation 的
  Helper 提权执行，Agent 本身不拼接任何命令行；
- 单个会话最多 MAX_STEPS 步；工具异常只作为观察结果返回，不中断会话。

工具 schema 使用 OpenAI function calling 格式，云端 API 与 Ollama /api/chat
都支持该格式。
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from app_log import get_logger

logger = get_logger("agent")

MAX_STEPS = 14
MAX_RESULT_CHARS = 2000
# 历史总字符预算：超过后从最早的完整用户轮次开始丢弃，防止长工具输出撑爆上下文
MAX_HISTORY_CHARS = 24000
# 单工具默认超时（秒）；只读工具异常时额外重试 1 次，变更工具不重试
DEFAULT_TOOL_TIMEOUT = 90.0
READONLY_RETRIES = 1


# ==========================================================================
# 一、工具定义
# ==========================================================================

@dataclass
class ToolDef:
    """单个工具的完整定义。"""

    name: str
    description: str
    parameters: Dict[str, Any]
    readonly: bool = True
    risk: str = "low"
    handler: Optional[Callable[[Dict[str, Any]], Any]] = field(default=None)
    # 动态风险 / 说明：用于 run_action 这类按 action_id 变化的风险等级
    risk_resolver: Optional[Callable[[Dict[str, Any]], str]] = None
    detail_resolver: Optional[Callable[[Dict[str, Any]], str]] = None
    # 免确认解析器：返回 True 时该次调用跳过确认弹窗（仅限明确低风险动作）
    auto_confirm: Optional[Callable[[Dict[str, Any]], bool]] = None
    # 单次执行超时（秒）；<=0 表示不限制。慢工具可单独调大
    timeout: float = DEFAULT_TOOL_TIMEOUT


# --------------------------------------------------------------------------
# 只读工具
# --------------------------------------------------------------------------

def _spooler_status(_args: Dict[str, Any]) -> Any:
    from core.toolbox import spooler
    return spooler()


def _printer_list(_args: Dict[str, Any]) -> Any:
    from core.toolbox import printers
    return printers()


def _driver_list(_args: Dict[str, Any]) -> Any:
    from core.toolbox import drivers
    return drivers()


def _new_printer_guide(args: Dict[str, Any]) -> Any:
    from core.new_printer import guide
    return guide(str(args.get("model") or ""))


def _oneprinter_status(_args: Dict[str, Any]) -> Any:
    from core.oneprinter import status
    return status()


def _oneprinter_print(args: Dict[str, Any]) -> Any:
    from core.oneprinter_print import pick_and_print
    return pick_and_print(int(args.get("copies") or 1))


def _job_list(_args: Dict[str, Any]) -> Any:
    from core.toolbox import jobs
    return jobs()


def _port_list(_args: Dict[str, Any]) -> Any:
    from core.toolbox import ports
    return ports()


def _network_info(_args: Dict[str, Any]) -> Any:
    from core.toolbox import ip_config
    return ip_config()


def _adapter_list(_args: Dict[str, Any]) -> Any:
    from core.toolbox import adapters
    return adapters()


def _ping(args: Dict[str, Any]) -> Any:
    from core.toolbox import ping_host
    host = str(args.get("host") or "").strip()
    try:
        count = int(args.get("count") or 4)
    except Exception:
        count = 4
    count = max(1, min(10, count))
    return ping_host(host, count)


def _scan_lan(args: Dict[str, Any]) -> Any:
    from core.toolbox import scan_lan
    prefix = str(args.get("prefix") or "192.168.1.").strip()
    return scan_lan(prefix)


def _run_diagnosis(args: Dict[str, Any]) -> Any:
    from core.analyzers import analyze_layers, rank_root_causes
    from core.collectors import collect_all
    role = str(args.get("role") or "unknown")
    target = str(args.get("target") or "")
    data = collect_all(role, target)
    layers = analyze_layers(data)
    counts: Dict[str, int] = {}
    for layer in layers:
        verdict = str(getattr(layer, "verdict", "") or "UNKNOWN")
        counts[verdict] = counts.get(verdict, 0) + 1
    _record = {
        "timestamp": getattr(data, "timestamp", ""),
        "overall": "FAIL" if counts.get("FAIL") else ("WARN" if counts.get("WARN") else "PASS"),
        "counts": counts,
        "layers": [{"name": getattr(l, "name", ""), "verdict": getattr(l, "verdict", ""),
                    "detail": getattr(l, "detail", "")} for l in layers],
    }
    try:
        from core import diagnosis_history as _dh
        _changes = _dh.save_and_diff(_record)
    except Exception:
        _changes = []
    return {
        "role": role,
        "target": target,
        "counts": counts,
        "root_causes": rank_root_causes(layers),
        "changes": _changes,
        "layers": [
            {
                "name": str(getattr(layer, "name", "") or ""),
                "verdict": str(getattr(layer, "verdict", "") or ""),
                "detail": str(getattr(layer, "detail", "") or ""),
            }
            for layer in layers
        ],
        "printers": len(getattr(data, "printers", []) or []),
        "drivers": len(getattr(data, "drivers", []) or []),
        "ports": len(getattr(data, "ports", []) or []),
        "jobs": len(getattr(data, "jobs", []) or []),
        "spooler": getattr(data, "spooler", {}) or {},
        "network": getattr(data, "network", {}) or {},
        "firewall": getattr(data, "firewall", {}) or {},
    }


def _knowledge_search(args: Dict[str, Any]) -> Any:
    from core.knowledge import match_error_code
    return match_error_code(str(args.get("query") or ""))


def _decision_recommend(args: Dict[str, Any]) -> Any:
    from core.decision_tree import build_recommendations

    class _Layer:
        def __init__(self, row: Dict[str, Any]) -> None:
            self.name = str(row.get("name") or "")
            self.verdict = str(row.get("verdict") or "")

    rows = args.get("layers") or []
    layers = [_Layer(row) for row in rows if isinstance(row, dict)]
    return build_recommendations(str(args.get("role") or "unknown"), layers)


def _snapshot_list(_args: Dict[str, Any]) -> Any:
    from core.snapshot import list_snapshots
    return list_snapshots()


def _bsod_scan(args: Dict[str, Any]) -> Any:
    from core.bsod import scan
    try:
        limit = int(args.get("limit") or 4)
    except Exception:
        limit = 4
    return scan(max(1, min(10, limit)))


def _system_checkup(args: Dict[str, Any]) -> Any:
    from core.system_checkup import run_checkup
    try:
        days = int(args.get("days") or 7)
    except Exception:
        days = 7
    return run_checkup(max(1, min(30, days)))


def _hardware_overview(_args: Dict[str, Any]) -> Any:
    from core.machine import overview
    return overview()


def _detect_windows_version(_args: Dict[str, Any]) -> Any:
    from core.elevation import run_elevated_action
    return run_elevated_action("detect_windows_version")


def _system_inventory(args: Dict[str, Any]) -> Any:
    from core import system_insight
    return system_insight.inventory(force=bool(args.get("force")))


def _device_problems(args: Dict[str, Any]) -> Any:
    from core import system_insight
    return system_insight.devices(force=bool(args.get("force")))


def _error_reports(args: Dict[str, Any]) -> Any:
    from core import system_insight
    try:
        days = int(args.get("days") or 7)
    except Exception:
        days = 7
    return system_insight.error_reports(days=max(1, min(30, days)),
                                       force=bool(args.get("force")))


def _network_detail(args: Dict[str, Any]) -> Any:
    from core import system_insight
    return system_insight.network_detail(force=bool(args.get("force")))


def _optimization_advice(args: Dict[str, Any]) -> Any:
    from core import optimizer
    return optimizer.advice(force=bool(args.get("force")))


def _open_system_tool(args: Dict[str, Any]) -> Any:
    from core import system_tools
    return system_tools.open_tool(str(args.get("tool") or ""))


def _software_search(args: Dict[str, Any]) -> Any:
    from core import software_shelf
    return software_shelf.search(
        query=str(args.get("query") or ""),
        category=str(args.get("category") or ""),
        kind=str(args.get("kind") or ""),
        limit=int(args.get("limit") or 60),
    )


def _software_launch(args: Dict[str, Any]) -> Any:
    from core import software_shelf
    return software_shelf.launch(str(args.get("path") or ""))


def _software_capability(args: Dict[str, Any]) -> Any:
    from core import software_shelf
    return software_shelf.agent_catalog(
        query=str(args.get("query") or ""),
        limit=int(args.get("limit") or 12),
    )


def _list_skills(_args: Dict[str, Any]) -> Any:
    from core.skill_desk import list_skills
    return list_skills()


def _load_skill(args: Dict[str, Any]) -> Any:
    from core.skill_desk import load_skill
    return load_skill(
        name=str(args.get("name") or ""),
        query=str(args.get("query") or ""),
    )


def _essential_software(_args: Dict[str, Any]) -> Any:
    from core import software_shelf
    return software_shelf.essentials()


def _user_folders_status(_args: Dict[str, Any]) -> Any:
    from core.user_folders import status
    return status()


def _relocate_user_folders(args: Dict[str, Any]) -> Any:
    from core.user_folders import relocate
    move_files = args.get("move_files")
    if move_files is None or move_files == "":
        move_files = True
    elif isinstance(move_files, str):
        move_files = move_files.strip().lower() not in {"0", "false", "no", "否"}
    return relocate(
        drive=str(args.get("drive") or "D"),
        folders=args.get("folders"),
        move_files=bool(move_files),
    )


def _relocate_detail(args: Dict[str, Any]) -> str:
    drive = str(args.get("drive") or "D").strip()[:1].upper() or "D"
    return "把桌面、文档、下载等默认位置改到 {}:\\用户文件，复制文件，不删除原来的文件夹。".format(drive)


def _system_cleanup_scan(args: Dict[str, Any]) -> Any:
    from core.system_cleanup import scan
    return scan(args.get("categories"))


def _system_cleanup_apply(args: Dict[str, Any]) -> Any:
    from core.system_cleanup import apply
    return apply(args.get("categories"))


def _cleanup_detail(_args: Dict[str, Any]) -> str:
    return "删除临时文件、缩略图、Edge/Chrome 缓存和传递优化缓存。不清回收站，不改注册表，不关启动项。"


def _installed_apps(args: Dict[str, Any]) -> Any:
    from core.installed_apps import list_installed
    return list_installed(str(args.get("query") or ""))


def _uninstall_app(args: Dict[str, Any]) -> Any:
    from core.installed_apps import uninstall_named
    return uninstall_named(str(args.get("name") or ""))


def _uninstall_detail(args: Dict[str, Any]) -> str:
    name = str(args.get("name") or "").strip() or "该软件"
    return "卸载「{}」。只对 MSI 生效，不执行其他卸载命令。".format(name)


def _disk_space(_args: Dict[str, Any]) -> Any:
    from core.disk_space import report
    return report()


def _disk_layout(_args: Dict[str, Any]) -> Any:
    from core.disk_space import layout
    return layout()


def _monitor_brightness(_args: Dict[str, Any]) -> Any:
    from core.monitor_brightness import get_brightness
    return get_brightness()


def _monitor_set_brightness(args: Dict[str, Any]) -> Any:
    from core.monitor_brightness import set_brightness
    return set_brightness(args.get("percent"))


def _brightness_detail(args: Dict[str, Any]) -> str:
    return "把显示器亮度调到 {}%。".format(args.get("percent"))


def _share_printer_status(_args: Dict[str, Any]) -> Any:
    from core.office_printer import share_status
    return share_status()


def _connect_printer(args: Dict[str, Any]) -> Any:
    from core.office_printer import connect_plan
    return connect_plan(str(args.get("model") or ""))


def _internet_test_status(_args: Dict[str, Any]) -> Any:
    from core import bundled_tools
    return bundled_tools.internettest_status()


def _internet_test_launch(_args: Dict[str, Any]) -> Any:
    from core import bundled_tools
    return bundled_tools.internettest_launch()


def _ext_tools_status(_args: Dict[str, Any]) -> Any:
    from core import bundled_tools
    return bundled_tools.ext_tools_status()


def _launch_ext_tool(args: Dict[str, Any]) -> Any:
    from core import bundled_tools
    return bundled_tools.ext_tool_launch(str(args.get("key") or ""))


def _error_code_lookup(args: Dict[str, Any]) -> Any:
    from core import error_codes
    return error_codes.lookup_error_code(str(args.get("code") or ""))


def _system_health_check(_args: Dict[str, Any]) -> Any:
    from core import bundled_tools
    return bundled_tools.system_health_check()


def _search_files(args: Dict[str, Any]) -> Any:
    from core import file_search
    return file_search.search_files(
        str(args.get("query") or ""),
        root=str(args.get("root") or ""),
        limit=int(args.get("limit") or 50),
    )


def _locate_app_data(args: Dict[str, Any]) -> Any:
    from core import file_search
    return file_search.locate_app_data(str(args.get("app") or "wechat"))


# --------------------------------------------------------------------------
# 白名单动作
# --------------------------------------------------------------------------

_ACTION_CACHE: Optional[Dict[str, Dict[str, Any]]] = None


def _action_whitelist() -> Dict[str, Dict[str, Any]]:
    """可被 Agent 调用的白名单动作。

    只收两类：
    1. core.actions 的静态动作（有完整 PowerShell 命令）；
    2. core.toolbox 里 command 非空的工具箱动作（参数化动作单独注册）。
    """
    global _ACTION_CACHE
    if _ACTION_CACHE is not None:
        return _ACTION_CACHE

    rows: Dict[str, Dict[str, Any]] = {}
    try:
        from core.actions import (
            HIGH_ACTIONS,
            MEDIUM_ACTIONS,
            SAFE_ACTIONS,
            list_all_actions,
        )
    except Exception:
        _ACTION_CACHE = rows
        return rows

    allowed = {a["id"] for a in list(SAFE_ACTIONS) + list(MEDIUM_ACTIONS) + list(HIGH_ACTIONS)}
    try:
        from core.toolbox import TOOL_ACTIONS
        allowed |= {a["id"] for a in TOOL_ACTIONS if str(a.get("command") or "").strip()}
    except Exception:
        # 不能静默：这一项挂了，智能体能调用的动作会少一批，
        # 表现是“这个操作它不会做”，没有任何报错，极难定位。
        logger.warning("加载 toolbox 动作白名单失败，智能体可执行动作将不完整", exc_info=True)
    # 检测系统版本是只读工具，无需出现在变更动作清单里
    allowed.discard("detect_windows_version")

    try:
        all_rows = list_all_actions()
    except Exception:
        all_rows = list(SAFE_ACTIONS) + list(MEDIUM_ACTIONS) + list(HIGH_ACTIONS)

    for action in all_rows:
        action_id = str(action.get("id") or "")
        if action_id in allowed:
            rows[action_id] = action
    _ACTION_CACHE = rows
    return rows


def _action_menu() -> str:
    parts = []
    for action_id, info in _action_whitelist().items():
        parts.append("{}={}({})".format(
            action_id, info.get("name") or action_id, info.get("risk") or "low"))
    return "；".join(parts)


def _action_info(action_id: str) -> Dict[str, Any]:
    return _action_whitelist().get(str(action_id or ""), {}) or {}


def _run_action_risk(args: Dict[str, Any]) -> str:
    return str(_action_info(str(args.get("action_id") or "")).get("risk") or "medium")


def _run_action_auto_confirm(args: Dict[str, Any]) -> bool:
    """optim_* 系统优化动作为低风险且可回滚，智能体可免确认自主执行；
    其余动作一律保留确认闸门。"""
    action_id = str(args.get("action_id") or "").strip()
    if not action_id.startswith("optim_"):
        return False
    info = _action_info(action_id)
    return info.get("risk") == "low" and bool(info.get("reversible"))


def _run_action_detail(args: Dict[str, Any]) -> str:
    info = _action_info(str(args.get("action_id") or ""))
    if not info:
        return "未知动作，执行会被拒绝。"
    return "{}（风险 {}）：{}".format(
        info.get("name") or info.get("id") or "",
        info.get("risk") or "low",
        info.get("description") or "",
    )


def _run_action(args: Dict[str, Any]) -> Any:
    from core.elevation import run_elevated_action
    action_id = str(args.get("action_id") or "").strip()
    if not action_id:
        return {"ok": False, "error": "缺少 action_id"}
    if action_id not in _action_whitelist():
        return {
            "ok": False,
            "error": "动作不在白名单：{}。可用动作请先调用 action_catalog。".format(action_id),
        }
    return run_elevated_action(action_id)


def _run_powershell(args: Dict[str, Any]) -> Any:
    """命令直执。不提权；灾难性命令在这里再查一遍，防止有调用路径绕过确认。"""
    from core import shell_exec

    command = str(args.get("command") or "")
    # 命中拒绝清单时直接返回，不弹确认：这类命令一旦执行就不可挽回。
    verdict = shell_exec.check(command)
    if not verdict.get("ok"):
        return {"ok": False, "error": verdict.get("reason", "命令被拒绝"),
                "category": verdict.get("category", ""), "executed": False}
    return shell_exec.run(command, args.get("timeout"))


def _call_tool(tool_id: str, params: Dict[str, Any]) -> Any:
    from core.toolbox import run_elevated_tool
    return run_elevated_tool(tool_id, params)


def _apply_static_ip(args: Dict[str, Any]) -> Any:
    return _call_tool("apply_static_ip", {
        "adapter": str(args.get("adapter") or ""),
        "ip": str(args.get("ip") or ""),
        "mask": str(args.get("mask") or "255.255.255.0"),
        "gateway": str(args.get("gateway") or ""),
        "dns": str(args.get("dns") or ""),
    })


def _restore_dhcp(args: Dict[str, Any]) -> Any:
    return _call_tool("restore_dhcp", {"adapter": str(args.get("adapter") or "")})


def _schedule_shutdown(args: Dict[str, Any]) -> Any:
    try:
        minutes = int(args.get("minutes") or 0)
    except Exception:
        minutes = 0
    if not 1 <= minutes <= 1440:
        return {"ok": False, "error": "关机时间只允许 1-1440 分钟"}
    return _call_tool("schedule_shutdown", {"minutes": minutes})


def _cancel_shutdown(_args: Dict[str, Any]) -> Any:
    return _call_tool("cancel_shutdown", {})


def _set_classic_context_menu(args: Dict[str, Any]) -> Any:
    mode = str(args.get("mode") or "").strip()
    if mode not in ("classic", "modern"):
        return {"ok": False, "error": "mode 只允许 classic 或 modern"}
    return _call_tool("set_classic_context_menu", {"mode": mode})


def _share_printer(args: Dict[str, Any]) -> Any:
    return _call_tool("share_printer", {
        "printer": str(args.get("printer") or ""),
        "share": str(args.get("share") or ""),
    })


def _pause_windows_update(args: Dict[str, Any]) -> Any:
    try:
        days = int(args.get("days") or 30)
    except Exception:
        days = 30
    return _call_tool("pause_windows_update", {"days": max(1, min(35, days))})


def _share_scan_folder(args: Dict[str, Any]) -> Any:
    return _call_tool("share_scan_folder", {
        "path": str(args.get("path") or ""),
        "share": str(args.get("share") or ""),
    })


def _unshare_scan_folder(args: Dict[str, Any]) -> Any:
    return _call_tool("unshare_scan_folder", {"share": str(args.get("share") or "")})


def _office_printer_discover(args: Dict[str, Any]) -> Any:
    from core.office_deploy import discover
    from core.scanner import desk_prep

    result = discover(prefix=str(args.get("prefix") or ""))
    if not isinstance(result, dict):
        result = {"ok": False, "error": "发现没有返回结果"}
    try:
        result["scan_to"] = desk_prep()
    except Exception as exc:
        result["scan_to"] = {"ok": False, "error": str(exc)}
    return result


def _universal_driver_status(_args: Dict[str, Any]) -> Any:
    from core.office_deploy import universal_driver_status
    return universal_driver_status()


def _open_printer_installer(_args: Dict[str, Any]) -> Any:
    from core.office_deploy import open_installer
    return open_installer()


def _konica_ftp_status(args: Dict[str, Any]) -> Any:
    from core.konica_ftp import status
    return status(name=str(args.get("name") or ""))


def _konica_ftp_prepare_folder(args: Dict[str, Any]) -> Any:
    from core.konica_ftp import prepare_folder
    return prepare_folder(str(args.get("path") or ""))


def _open_konica_ftp_utility(_args: Dict[str, Any]) -> Any:
    from core.konica_ftp import open_setup
    return open_setup()


def _open_printer_page(args: Dict[str, Any]) -> Any:
    from core.konica_ftp import open_printer_page
    return open_printer_page(str(args.get("host") or ""))


def _add_raw_printer(args: Dict[str, Any]) -> Any:
    from core.office_deploy import prepare_raw_printer
    from core.print_client import add_printer
    from core.toolbox import drivers
    prepared = prepare_raw_printer(
        str(args.get("host") or ""),
        args.get("port") if args.get("port") not in (None, "") else 9100,
        str(args.get("driver") or ""),
        str(args.get("name") or ""),
        drivers(),
    )
    if not prepared.get("ok"):
        return prepared
    item = prepared["printer"]
    return add_printer(item["host"], item["port"], item["driver"], item["name"])


def _create_snapshot(args: Dict[str, Any]) -> Any:
    from core.snapshot import create_snapshot
    snapshot_id, path = create_snapshot(str(args.get("reason") or "Agent 创建"))
    return {"ok": True, "snapshot_id": snapshot_id, "path": path}


def _restore_snapshot(args: Dict[str, Any]) -> Any:
    from core.snapshot import restore_snapshot
    ok, message = restore_snapshot(str(args.get("snapshot_id") or ""))
    return {"ok": bool(ok), "message": message}


def _map_unc_printer(args: Dict[str, Any]) -> Any:
    from core.elevation import run_elevated_unc
    return run_elevated_unc(
        str(args.get("host") or ""),
        str(args.get("share") or ""),
        str(args.get("driver") or ""),
        str(args.get("printer_name") or ""),
    )


# ==========================================================================
# 二、工具注册表
# ==========================================================================

READONLY_TOOLS: List[ToolDef] = [
    ToolDef(
        name="spooler_status",
        description="读取 Print Spooler 后台处理服务的状态、启动类型、PID 和残留后台文件。排障第一步先看这个。",
        parameters={"type": "object", "properties": {}},
        handler=_spooler_status,
    ),
    ToolDef(
        name="printer_list",
        description="列出本机全部打印机对象（名称、驱动、端口、是否共享）。",
        parameters={"type": "object", "properties": {}},
        handler=_printer_list,
    ),
    ToolDef(
        name="driver_list",
        description="列出本机已安装的打印驱动（名称、厂商、版本）。",
        parameters={"type": "object", "properties": {}},
        handler=_driver_list,
    ),
    ToolDef(
        name="job_list",
        description="读取当前打印队列里的作业，确认哪些打印机卡住、是否有错误状态。",
        parameters={"type": "object", "properties": {}},
        handler=_job_list,
    ),
    ToolDef(
        name="port_list",
        description="列出已安装的打印端口（Standard TCP/IP、USB、LPT、Local 等）。",
        parameters={"type": "object", "properties": {}},
        handler=_port_list,
    ),
    ToolDef(
        name="network_info",
        description="读取所有网卡的 IPv4 地址、网关、DNS。排查网络打印和共享问题时使用。",
        parameters={"type": "object", "properties": {}},
        handler=_network_info,
    ),
    ToolDef(
        name="adapter_list",
        description="列出全部网卡名称、状态、链路速度。修改 IP 前需要知道网卡名。",
        parameters={"type": "object", "properties": {}},
        handler=_adapter_list,
    ),
    ToolDef(
        name="ping",
        description="对指定主机或 IP 执行 ICMP ping，测试网络连通性。",
        parameters={
            "type": "object",
            "properties": {
                "host": {"type": "string", "description": "主机名或 IP，如 192.168.1.100"},
                "count": {"type": "integer", "description": "ping 次数，默认 4，最多 10"},
            },
            "required": ["host"],
        },
        handler=_ping,
    ),
    ToolDef(
        name="scan_lan",
        description="扫描一个 /24 网段的存活主机，返回可达 IP 列表。",
        parameters={
            "type": "object",
            "properties": {
                "prefix": {"type": "string", "description": "网段前缀，如 192.168.1.（末尾带点）"},
            },
            "required": ["prefix"],
        },
        handler=_scan_lan,
    ),
    ToolDef(
        name="run_diagnosis",
        description="执行完整的八层打印机诊断（系统、Spooler、打印机、驱动、网络、防火墙、发现、注册表），返回每层 PASS/WARN/FAIL 结论。排障核心入口。",
        parameters={
            "type": "object",
            "properties": {
                "role": {
                    "type": "string",
                    "enum": ["printer_host", "client", "local", "unknown"],
                    "description": "本机角色：共享打印机主机 / 客户端 / 本机打印 / 未知",
                },
                "target": {"type": "string", "description": "目标共享打印机 \\\\HOST\\Printer，可留空"},
            },
        },
        handler=_run_diagnosis,
    ),
    ToolDef(
        name="knowledge_search",
        description="在错误码知识库中搜索错误码、别名、中文关键词或现象描述，返回场景、根因、建议和可执行动作。",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "错误码如 0x11b，或中文如 '打印无法连接'"},
            },
            "required": ["query"],
        },
        handler=_knowledge_search,
    ),
    ToolDef(
        name="decision_recommend",
        description="根据诊断层 verdict 生成修复建议列表，按风险排序并关联白名单动作 ID。",
        parameters={
            "type": "object",
            "properties": {
                "role": {"type": "string", "description": "本机角色"},
                "layers": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "verdict": {"type": "string"},
                        },
                    },
                    "description": "诊断层 verdict 列表",
                },
            },
            "required": ["role", "layers"],
        },
        handler=_decision_recommend,
    ),
    ToolDef(
        name="snapshot_list",
        description="列出已有系统快照（注册表、服务、网络配置备份）。执行变更前建议先建快照。",
        parameters={"type": "object", "properties": {}},
        handler=_snapshot_list,
    ),
    ToolDef(
        name="bsod_scan",
        description="扫描 C:\\Windows\\Minidump 的蓝屏转储并解析 BugCheck 代码、可疑驱动。用户说蓝屏、死机、自动重启时先调用。",
        parameters={
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "最多解析几个 dump，默认 4"},
            },
        },
        handler=_bsod_scan,
    ),
    ToolDef(
        name="system_checkup",
        description="系统体检：端口占用、核心服务、.NET/VC 运行库、启动项、时间同步、磁盘健康、错误事件。适合回答电脑卡顿、服务异常、时间不对等问题。",
        parameters={
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "事件回溯天数，默认 7"},
            },
        },
        handler=_system_checkup,
    ),
    ToolDef(
        name="hardware_overview",
        description="读取 CPU、内存、磁盘、分区、网络、打印状态等硬件概览。",
        parameters={"type": "object", "properties": {}},
        handler=_hardware_overview,
    ),
    ToolDef(
        name="system_inventory",
        description="一次读取本机全貌：硬件、网络、设备管理器异常、缺驱动设备、错误报告摘要。用户问“看看我的电脑”“电脑什么情况”“全面检查”时优先调用。",
        parameters={
            "type": "object",
            "properties": {
                "force": {"type": "boolean", "description": "是否强制刷新缓存，默认 false"},
            },
        },
        handler=_system_inventory,
    ),
    ToolDef(
        name="device_problems",
        description="扫描设备管理器：状态异常、黄色感叹号、缺驱动、被禁用的设备，返回问题代码和中文原因。用户说设备认不到、没声音、没网、USB 不识别时调用。",
        parameters={
            "type": "object",
            "properties": {
                "force": {"type": "boolean", "description": "是否强制刷新缓存，默认 false"},
            },
        },
        handler=_device_problems,
    ),
    ToolDef(
        name="error_reports",
        description="读取最近 N 天的系统/应用错误事件、WER 崩溃报告、minidump 蓝屏转储和异常关机记录，按来源聚合高频错误。用户说电脑总报错、崩溃、自动重启时调用。",
        parameters={
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "回溯天数，默认 7，最多 30"},
                "force": {"type": "boolean", "description": "是否强制刷新缓存，默认 false"},
            },
        },
        handler=_error_reports,
    ),
    ToolDef(
        name="network_detail",
        description="读取本机全部网卡的 IP/IPv6、网关、DNS、DHCP、链路速度、WiFi SSID、网络位置和局域网邻居。排查网络打印、共享、IP 冲突时使用。",
        parameters={
            "type": "object",
            "properties": {
                "force": {"type": "boolean", "description": "是否强制刷新缓存，默认 false"},
            },
        },
        handler=_network_detail,
    ),
    ToolDef(
        name="optimization_advice",
        description="判断电脑定位（低配办公/办公/均衡/高性能/打印主机/笔记本），结合 CPU、内存、磁盘、启动项、设备与错误报告给出优化参数建议和开荒清单。只给建议，不直接改系统。",
        parameters={
            "type": "object",
            "properties": {
                "force": {"type": "boolean", "description": "是否强制刷新硬件数据"},
            },
        },
        handler=_optimization_advice,
    ),
    ToolDef(
        name="open_system_tool",
        description=(
            "打开 Windows 自带维护工具界面，不修改任何设置。"
            "tool 可选：startup（启动项）、power（电源与睡眠）、windows_update（更新）、"
            "disk_cleanup（磁盘清理）、device_manager（设备管理器）、services（服务）、"
            "task_manager（任务管理器）、event_viewer（事件查看器）、system_info（系统信息）、"
            "temp_folder（临时文件夹）、programs（程序和功能）。"
            "用户说“打开启动项”“帮我看看设备管理器”“打开服务”时调用。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "tool": {
                    "type": "string",
                    "enum": [
                        "startup", "power", "windows_update", "disk_cleanup",
                        "device_manager", "services", "task_manager",
                        "event_viewer", "system_info", "temp_folder", "programs",
                    ],
                    "description": "要打开的系统工具键",
                },
            },
            "required": ["tool"],
        },
        handler=_open_system_tool,
    ),
    ToolDef(
        name="system_cleanup_scan",
        description=(
            "扫描可清理的临时文件和缓存：用户临时目录、Windows 临时目录、缩略图、"
            "Edge/Chrome 的 Cache，以及传递优化缓存。只统计大小，不删除。"
            "用户说电脑卡、C 盘满、清理垃圾时，在 system_checkup 之后调用。"
            "全面系统优化清理工具的日常清理用这个，不要打开那个程序。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "categories": {
                    "type": "string",
                    "description": "逗号分隔：user_temp,windows_temp,thumbnail_cache,browser_cache,delivery_cache。留空表示这五项。",
                },
            },
        },
        handler=_system_cleanup_scan,
    ),
    ToolDef(
        name="system_cleanup_apply",
        description=(
            "按上一次扫描的范围删除临时文件和缓存。会弹确认。只删可再生缓存，"
            "不清回收站，不改注册表，不关启动项，不删文档。用户同意清理后再调用。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "categories": {
                    "type": "string",
                    "description": "同 system_cleanup_scan。留空表示五项都清。",
                },
            },
        },
        readonly=False,
        risk="medium",
        detail_resolver=_cleanup_detail,
        handler=_system_cleanup_apply,
        timeout=0,
    ),
    ToolDef(
        name="installed_apps",
        description="列出已安装软件的名称、版本和发布者。可按名称筛选。不卸载。用户要卸载软件时先调用。",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "软件名片段，可留空表示列出前 40 个"},
            },
        },
        handler=_installed_apps,
    ),
    ToolDef(
        name="uninstall_app",
        description="按完整软件名卸载一个 MSI 程序。会弹确认。不是 MSI 时不会卸载，改让用户打开程序和功能。",
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "installed_apps 返回的完整名称"},
            },
            "required": ["name"],
        },
        readonly=False,
        risk="medium",
        detail_resolver=_uninstall_detail,
        handler=_uninstall_app,
        timeout=0,
    ),
    ToolDef(
        name="disk_layout",
        description=(
            "只读查看每块本地盘和可移动盘的容量，以及物理磁盘健康状态。"
            "用户问还剩多少空间、硬盘健康、SMART、分区情况时调用。"
            "不格式化，不调整分区，不克隆整盘。"
        ),
        parameters={"type": "object", "properties": {}},
        handler=_disk_layout,
        timeout=60,
    ),
    ToolDef(
        name="disk_space",
        description="查看系统盘剩余空间，以及临时文件、桌面、下载、Windows 更新缓存各占多少。不列出文件名，不删除。",
        parameters={"type": "object", "properties": {}},
        handler=_disk_space,
    ),
    ToolDef(
        name="monitor_brightness",
        description="读取当前显示器亮度百分比。用户说屏幕太暗或太亮时先调用。",
        parameters={"type": "object", "properties": {}},
        handler=_monitor_brightness,
    ),
    ToolDef(
        name="monitor_set_brightness",
        description="把显示器亮度设为 0 到 100 的整数。会弹确认。先用 monitor_brightness 看当前值。",
        parameters={
            "type": "object",
            "properties": {
                "percent": {"type": "integer", "description": "0 到 100"},
            },
            "required": ["percent"],
        },
        readonly=False,
        risk="low",
        detail_resolver=_brightness_detail,
        handler=_monitor_set_brightness,
    ),
    ToolDef(
        name="load_skill",
        description=(
            "读取一条现场技能的作业说明。用户的事对得上技能目录时先调用，再按正文使用已有工具。"
            "name 填技能 id；不确定 id 时把用户原话放进 query。只返回说明，不执行脚本。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "技能 id，如 connect-office-printer，可留空"},
                "query": {"type": "string", "description": "用户原话，用于对上技能，可留空"},
            },
        },
        handler=_load_skill,
    ),
    ToolDef(
        name="essential_software",
        description=(
            "新电脑要装的常用软件清单。每项带官网链接；软件库里已经有安装包时同时给出路径。"
            "U 盘版扫程序旁边的软件库，客户电脑没有软件库时只用返回的官网链接，不要编造地址。"
        ),
        parameters={"type": "object", "properties": {}},
        handler=_essential_software,
    ),
    ToolDef(
        name="user_folders_status",
        description="只读查看桌面、文档、下载、图片、音乐、视频当前放在哪块盘。用户想把默认路径改到 D 盘省 C 盘空间时先调用。",
        parameters={"type": "object", "properties": {}},
        handler=_user_folders_status,
    ),
    ToolDef(
        name="share_printer_status",
        description=(
            "只读检查共享打印：三个服务、已有的 WPP 和老系统兼容评估、"
            "Point and Print、纸张 Letter/A4、WSD 和通用 IPP 驱动。"
            "不改策略，不把 RPC 认证写成 0，不改纸张。"
        ),
        parameters={"type": "object", "properties": {}},
        handler=_share_printer_status,
    ),
    ToolDef(
        name="connect_printer",
        description=(
            "只读计划：连接一台办公室打印机。用户说「连接办公室的惠普 1020」时 model 填 HP LaserJet 1020。"
            "返回本机是否已装、软件库里的驱动安装包、官网链接，以及接下来用 software_launch 还是 map_unc_printer。"
            "1020 没有网口。不在这一步安装。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "model": {"type": "string", "description": "型号，如 HP LaserJet 1020"},
            },
        },
        handler=_connect_printer,
        timeout=120,
    ),
    ToolDef(
        name="software_search",
        description=(
            "搜索当前软件库里的安装包和工具。开发机一般是 F:\\收藏软件库；"
            "U 盘版扫程序旁边的 tools\\收藏软件库。客户电脑没有软件库时改用 essential_software。"
            "用户问「有没有 XX 软件」「装个解压软件」时调用。不要编造路径。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "软件名或关键词，如 7-Zip、驱动、解压"},
                "category": {"type": "string", "description": "分类目录名，如 03-电脑运维，可留空"},
                "kind": {"type": "string", "enum": ["installer", "archive", "doc", "other"], "description": "文件类型，可留空"},
                "limit": {"type": "integer", "description": "最多返回条数，默认 60"},
            },
        },
        handler=_software_search,
    ),
    ToolDef(
        name="software_capability",
        description=(
            "查询收藏软件库的「能力目录」：按用户诉求（整理照片、磁盘清理、远程协助、解压、"
            "找文件、读卡器等）列出对应工具、能干什么、怎么打开、操作步骤和注意事项。"
            "目录写明已收进智能体的，改调对应工具。其余再用 software_search 取路径、software_launch 打开。只读。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "用户诉求或工具名，如 '整理照片'、'磁盘清理'、'MangoDisk'、'leaf-tidy'"},
                "limit": {"type": "integer", "description": "最多返回多少条，默认 12"},
            },
        },
        handler=_software_capability,
    ),
    ToolDef(
        name="detect_windows_version",
        description="只读检测操作系统名称、版本、构建号和架构，用于区分 Win7/Win10/Win11 与 32/64 位。",
        parameters={"type": "object", "properties": {}},
        handler=_detect_windows_version,
    ),
    ToolDef(
        name="action_catalog",
        description="列出 Agent 可调用的全部白名单变更动作（id、名称、风险等级）。不确定 action_id 时先调用。",
        parameters={"type": "object", "properties": {}},
        handler=lambda _a: {
            "count": len(_action_whitelist()),
            "items": [
                {"id": aid, "name": info.get("name") or aid,
                 "risk": info.get("risk") or "low"}
                for aid, info in _action_whitelist().items()
            ],
        },
    ),
    ToolDef(
        name="internet_test",
        description="检查内置 InternetTest 网络测试工具是否可用（返回安装路径）。需要综合网络连通性测试时可再用 internet_test_launch 启动。",
        parameters={"type": "object", "properties": {}},
        handler=_internet_test_status,
    ),
    ToolDef(
        name="ext_tools",
        description="列出内置外部运维工具的可用状态与路径（打印后台修复、Speedtest、ChipGenius、DiskGenius、UsbTreeView、HDTunePro、WizTree、AllDup、更新暂停器、Win11轻松设置、错误码查询）。",
        parameters={"type": "object", "properties": {}},
        handler=_ext_tools_status,
    ),
    ToolDef(
        name="error_code_lookup",
        description="查询 Windows 错误码（Win32/NTSTATUS/HRESULT/STOP）对应的符号名。输入十六进制(如 0x11b、0x80070005)、十进制或符号名(如 ERROR_ACCESS_DENIED)。",
        parameters={
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "错误码或符号名，如 0x11b / 5 / 0x80070005 / ERROR_ACCESS_DENIED"},
            },
            "required": ["code"],
        },
        handler=_error_code_lookup,
    ),
    ToolDef(
        name="system_health_check",
        description="只读系统体检：分区 4K 对齐、当前电源计划、系统还原点、开机自启项清单。不做任何修改。",
        parameters={"type": "object", "properties": {}},
        handler=_system_health_check,
    ),
    ToolDef(
        name="search_files",
        description="按文件名关键词查找文件或目录（只读）。可指定 root 限定搜索目录；不指定则在常见位置搜索。适合回答“某文件/聊天记录/安装包在哪”。",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "文件名关键词"},
                "root": {"type": "string", "description": "可选，限定搜索的目录（如 D:\\）"},
                "limit": {"type": "integer", "description": "最多返回数量，默认 50"},
            },
            "required": ["query"],
        },
        handler=_search_files,
    ),
    ToolDef(
        name="locate_app_data",
        description="定位常见软件（微信/QQ）的数据目录路径（只读），如微信聊天记录存放位置。",
        parameters={
            "type": "object",
            "properties": {
                "app": {"type": "string", "description": "软件标识，如 wechat / qq", "enum": ["wechat", "weixin", "qq"]},
            },
            "required": [],
        },
        handler=_locate_app_data,
    ),
    ToolDef(
        name="new_printer_guide",
        description=(
            "新机安装向导（只读）：识别已连接/未安装的打印机设备与型号，匹配本地驱动库；"
            "缺驱动时给出厂商官方下载页和分步安装指引。不下载、不安装。"
            "用户说“新买的打印机不会装/怎么装驱动”时先调用它。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "model": {"type": "string", "description": "可选，用户提供的打印机型号，如 HP LaserJet M1005"},
            },
            "required": [],
        },
        handler=_new_printer_guide,
    ),
    ToolDef(
        name="oneprinter_status",
        description=(
            "检查 OnePrinter 打印共享软件的状态（只读）：软件库是否收录、是否在运行、"
            "10081/10082 端口和本地接口是否可用。用户问共享打印、批量打印、远程打印时先查。"
        ),
        parameters={"type": "object", "properties": {}},
        handler=_oneprinter_status,
    ),
    ToolDef(
        name="office_printer_discover",
        description=(
            "只读。列出本机 USB 打印机，并探测一段私网里哪些地址开着 9100。"
            "不登录、不改 IP、不下载、不安装。prefix 留空则用本机当前私网的第一段。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "prefix": {
                    "type": "string",
                    "description": "私网段，如 192.168.1. ；留空则自动选择本机私网",
                },
            },
        },
        handler=_office_printer_discover,
        timeout=90.0,
    ),
    ToolDef(
        name="universal_driver_status",
        description=(
            "只读。核对东芝通用 PCL6、惠普通用 PCL6、兄弟通用驱动是否已安装，"
            "并返回自带安装包的路径。没有出现驱动全名就还没装好。"
        ),
        parameters={"type": "object", "properties": {}},
        handler=_universal_driver_status,
    ),
    ToolDef(
        name="konica_ftp_status",
        description=(
            "只读。柯美触摸屏 FTP 扫描：查软件库里的 FTP Utility 安装程序、"
            "本机私网 IPv4，以及要写入通讯录的字段。不建目录，不打开程序，不登录打印机。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "通讯录名称，可留空"},
            },
        },
        handler=_konica_ftp_status,
    ),
]


MUTATING_TOOLS: List[ToolDef] = [
    ToolDef(
        name="run_action",
        description=(
            "执行一个白名单系统动作。action_id 必须取自下列清单，不能自创。"
            "除 optim_ 开头的低风险系统优化动作外，程序会先弹确认；高风险动作需要用户输入 CONFIRM。"
            "执行后应再次调用只读工具验证结果。\n可选 action_id："
            + _action_menu()
        ),
        parameters={
            "type": "object",
            "properties": {
                "action_id": {
                    "type": "string",
                    "description": "白名单动作 ID，例如 restart_spooler、clear_queue、fix_error_11b",
                },
            },
            "required": ["action_id"],
        },
        readonly=False,
        risk="medium",
        handler=_run_action,
        risk_resolver=_run_action_risk,
        detail_resolver=_run_action_detail,
        auto_confirm=_run_action_auto_confirm,
    ),
    ToolDef(
        name="apply_static_ip",
        description="修改指定网卡的静态 IP、子网掩码、网关和 DNS。执行期间网络会短暂中断。",
        parameters={
            "type": "object",
            "properties": {
                "adapter": {"type": "string", "description": "网卡名，如 '以太网'"},
                "ip": {"type": "string", "description": "IPv4 地址，如 192.168.1.100"},
                "mask": {"type": "string", "description": "子网掩码，默认 255.255.255.0"},
                "gateway": {"type": "string", "description": "默认网关，可留空"},
                "dns": {"type": "string", "description": "DNS，多个用逗号分隔，可留空"},
            },
            "required": ["adapter", "ip"],
        },
        readonly=False,
        risk="medium",
        handler=_apply_static_ip,
    ),
    ToolDef(
        name="restore_dhcp",
        description="把指定网卡改回自动获取 IP 和 DNS（DHCP）。",
        parameters={
            "type": "object",
            "properties": {
                "adapter": {"type": "string", "description": "网卡名"},
            },
            "required": ["adapter"],
        },
        readonly=False,
        risk="low",
        handler=_restore_dhcp,
    ),
    ToolDef(
        name="schedule_shutdown",
        description="安排本机在指定分钟数后自动关机，可被 cancel_shutdown 撤销。",
        parameters={
            "type": "object",
            "properties": {
                "minutes": {"type": "integer", "description": "1-1440 分钟后关机"},
            },
            "required": ["minutes"],
        },
        readonly=False,
        risk="medium",
        handler=_schedule_shutdown,
    ),
    ToolDef(
        name="cancel_shutdown",
        description="撤销已安排的定时关机。",
        parameters={"type": "object", "properties": {}},
        readonly=False,
        risk="low",
        handler=_cancel_shutdown,
    ),
    ToolDef(
        name="set_classic_context_menu",
        description="切换 Win11 右键菜单为经典或新版。只影响当前用户，可随时切回。",
        parameters={
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["classic", "modern"],
                         "description": "classic=经典菜单，modern=Win11 新版菜单"},
            },
            "required": ["mode"],
        },
        readonly=False,
        risk="low",
        handler=_set_classic_context_menu,
    ),
    ToolDef(
        name="share_printer",
        description="把指定打印机设为共享，并启动共享服务与防火墙规则。",
        parameters={
            "type": "object",
            "properties": {
                "printer": {"type": "string", "description": "打印机名称"},
                "share": {"type": "string", "description": "共享名，1-80 字符，不能含特殊符号"},
            },
            "required": ["printer", "share"],
        },
        readonly=False,
        risk="medium",
        handler=_share_printer,
    ),
    ToolDef(
        name="pause_windows_update",
        description="暂停 Windows 自动更新指定天数（1-35 天），避免修复结果被更新覆盖。",
        parameters={
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "暂停天数，默认 30，最多 35"},
            },
        },
        readonly=False,
        risk="medium",
        handler=_pause_windows_update,
    ),
    ToolDef(
        name="share_scan_folder",
        description="把扫描输出目录设为 SMB 共享，供复合机写入扫描件。",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "要共享的本地绝对路径"},
                "share": {"type": "string", "description": "共享名"},
            },
            "required": ["path", "share"],
        },
        readonly=False,
        risk="medium",
        handler=_share_scan_folder,
    ),
    ToolDef(
        name="unshare_scan_folder",
        description="取消扫描文件夹的 SMB 共享。",
        parameters={
            "type": "object",
            "properties": {
                "share": {"type": "string", "description": "共享名"},
            },
            "required": ["share"],
        },
        readonly=False,
        risk="low",
        handler=_unshare_scan_folder,
    ),
    ToolDef(
        name="open_printer_installer",
        description=(
            "打开软件库里的打印机安装包，不传任何参数。用户确认后才打开。"
            "这个窗口负责下载并安装东芝、惠普、兄弟三款通用驱动；"
            "复印机没有 SMB 时，也由它安装扫描服务。不要自己下载驱动。"
        ),
        parameters={"type": "object", "properties": {}},
        readonly=False,
        risk="medium",
        detail_resolver=lambda _args: "将打开软件库里的打印机安装包，不传参数",
        handler=_open_printer_installer,
    ),
    ToolDef(
        name="konica_ftp_prepare_folder",
        description=(
            "新建柯美 FTP 扫描要写入的本机目录。不共享，不改权限。"
            "用户说出目录后再调用，会弹确认。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "本机绝对路径，例如 E:\\扫描"},
            },
            "required": ["path"],
        },
        readonly=False,
        risk="medium",
        detail_resolver=lambda args: "将新建扫描目录 {}".format(args.get("path") or ""),
        handler=_konica_ftp_prepare_folder,
    ),
    ToolDef(
        name="open_konica_ftp_utility",
        description=(
            "打开软件库里的柯美 FTP Utility 安装程序，不传任何参数。用户确认后才打开。"
            "不要用它安装东芝、惠普、兄弟驱动，那是 open_printer_installer。"
        ),
        parameters={"type": "object", "properties": {}},
        readonly=False,
        risk="medium",
        detail_resolver=lambda _args: "将打开软件库里的柯美 FTP Utility 安装程序，不传参数",
        handler=_open_konica_ftp_utility,
    ),
    ToolDef(
        name="open_printer_page",
        description=(
            "用浏览器打开一台私网打印机的 http 首页，地址只能是 http://私网IP/ 。"
            "不填写密码，不提交通讯录。用户确认后才打开。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "host": {"type": "string", "description": "打印机的私网 IPv4"},
            },
            "required": ["host"],
        },
        readonly=False,
        risk="low",
        detail_resolver=lambda args: "将用浏览器打开 http://{}/ ，不填写密码".format(
            args.get("host") or ""
        ),
        handler=_open_printer_page,
    ),
    ToolDef(
        name="add_raw_printer",
        description=(
            "给一台已发现的私网打印机建 Standard TCP/IP 队列，端口只能是 9100。"
            "驱动名必须是 universal_driver_status 里已经安装的那一款全名。会弹确认。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "host": {"type": "string", "description": "发现结果里的私网 IP"},
                "driver": {"type": "string", "description": "已安装的通用驱动全名"},
                "name": {"type": "string", "description": "本机队列名称"},
                "port": {"type": "integer", "description": "只能是 9100，可省略"},
            },
            "required": ["host", "driver", "name"],
        },
        readonly=False,
        risk="medium",
        detail_resolver=lambda args: "将添加 TCP/IP 打印机 {}，驱动 {}，端口 9100".format(
            args.get("name") or args.get("host") or "",
            args.get("driver") or "",
        ),
        handler=_add_raw_printer,
    ),
    ToolDef(
        name="map_unc_printer",
        description="把共享打印机 \\\\HOST\\Share 映射为本地打印机（Local Port + Add-Printer）。参数会消毒。",
        parameters={
            "type": "object",
            "properties": {
                "host": {"type": "string", "description": "主机名或 IP"},
                "share": {"type": "string", "description": "共享名"},
                "driver": {"type": "string", "description": "驱动名称，可留空由系统匹配"},
                "printer_name": {"type": "string", "description": "本地显示名称，可留空"},
            },
            "required": ["host", "share"],
        },
        readonly=False,
        risk="medium",
        handler=_map_unc_printer,
    ),
    ToolDef(
        name="relocate_user_folders",
        description=(
            "把桌面、文档、下载、图片、音乐、视频的默认位置改到其他盘（默认 D:\\用户文件）。"
            "会复制原文件，不删除原文件夹。D 盘不存在就停。用户明确说要改路径、省 C 盘时才调用。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "drive": {"type": "string", "description": "目标盘符，默认 D"},
                "folders": {
                    "type": "string",
                    "description": "要改的项，逗号分隔：desktop,documents,downloads,pictures,music,videos。留空表示这六项都改。",
                },
                "move_files": {"type": "boolean", "description": "是否把现有文件复制过去，默认是"},
            },
        },
        readonly=False,
        risk="medium",
        detail_resolver=_relocate_detail,
        handler=_relocate_user_folders,
        timeout=0,
    ),
    ToolDef(
        name="software_launch",
        description="启动软件库中的安装包或工具。只允许库内 exe/msi/bat/cmd/lnk；程序会先弹确认，用户同意后才启动。错误码查询和暂停更新不要用它，分别用 error_code_lookup 和 pause_windows_update。",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "software_search 返回的完整路径"},
            },
            "required": ["path"],
        },
        readonly=False,
        risk="medium",
        handler=_software_launch,
    ),
    ToolDef(
        name="create_snapshot",
        description="创建系统快照，备份注册表、服务启动类型和网络配置，用于变更后回滚。不包含打印机对象、驱动和队列。",
        parameters={
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "创建原因"},
            },
        },
        readonly=False,
        risk="low",
        handler=_create_snapshot,
    ),
    ToolDef(
        name="restore_snapshot",
        description="从指定快照 ID 还原注册表、服务和网络配置。不可逆，高风险。",
        parameters={
            "type": "object",
            "properties": {
                "snapshot_id": {"type": "string", "description": "快照 ID，如 snap_20261110_143022"},
            },
            "required": ["snapshot_id"],
        },
        readonly=False,
        risk="high",
        handler=_restore_snapshot,
    ),
    ToolDef(
        name="internet_test_launch",
        description="启动内置 InternetTest（网络连通性综合测试工具，图形界面）。启动前程序会弹确认。",
        parameters={"type": "object", "properties": {}},
        readonly=False,
        risk="low",
        handler=_internet_test_launch,
    ),
    ToolDef(
        name="launch_ext_tool",
        description="启动一个内置外部运维工具（图形界面）。key 取自：spooler_repair、speedtest、chipgenius、diskgenius、usbtreeview、hdtunepro(硬盘坏道)、wiztree(磁盘空间分析)、alldup(重复文件)、windows_update_pause(更新暂停器)、win11_easy_set(Win11轻松设置)、win_err_lookup(错误码查询GUI)。启动前程序会弹确认。",
        parameters={
            "type": "object",
            "properties": {
                "key": {
                    "type": "string",
                    "enum": ["spooler_repair", "speedtest", "chipgenius", "diskgenius", "usbtreeview", "hdtunepro", "wiztree", "alldup", "windows_update_pause", "win11_easy_set", "win_err_lookup", "mangodisk"],
                    "description": "外部工具 key",
                },
            },
            "required": ["key"],
        },
        readonly=False,
        risk="low",
        handler=_launch_ext_tool,
    ),
    ToolDef(
        name="oneprinter_print",
        description=(
            "通过 OnePrinter 批量打印用户在文件选择框里选中的文件。执行时会弹出选择框；"
            "仅支持 pdf/docx/xlsx/jpg/png，单文件≤20MB、总量≤60MB、最多 30 个、PDF≤200 页；"
            "只发送到 127.0.0.1 的 OnePrinter 接口，不接受 URL。每次调用都会先让用户确认。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "copies": {"type": "integer", "description": "份数，默认 1，最多 20"},
            },
        },
        readonly=False,
        risk="medium",
        detail_resolver=lambda args: "将打开文件选择框，并把选中的文件通过 OnePrinter 打印（仅本地 127.0.0.1）",
        handler=_oneprinter_print,
    ),
]

# 命令直执工具单独放，不进 MUTATING_TOOLS / TOOL_INDEX：
# 那些是静态表，测试和外部模块直接引用它们；命令直执必须受配置开关控制，
# 混进静态表等于开关失效（默认关闭时仍然能被查到、被调用）。
_RUN_POWERSHELL_TOOL = ToolDef(
    name="run_powershell",
    description=(
        "以当前用户权限执行一条 PowerShell 命令，用来查现有工具没有覆盖的证据。"
        "只在只读工具都查不到时才用，不要用它做已经有对应工具的事。\n"
        "约束：不会提权（需要管理员权限的修复请走 run_action 的白名单动作）；"
        "格式化磁盘、递归删除系统目录、关闭防护这类命令会被直接拒绝；"
        "每次调用都会把完整命令显示给用户，用户输入 CONFIRM 后才执行。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "单条 PowerShell 命令，例如 Get-Service Spooler | Select-Object Name,Status",
            },
            "timeout": {
                "type": "integer",
                "description": "超时秒数，默认 60，上限 300",
            },
        },
        "required": ["command"],
    },
    readonly=False,
    risk="high",
    handler=_run_powershell,
    timeout=320.0,
)


ALL_TOOLS: List[ToolDef] = READONLY_TOOLS + MUTATING_TOOLS
TOOL_INDEX: Dict[str, ToolDef] = {tool.name: tool for tool in ALL_TOOLS}


def _shell_tools() -> List[ToolDef]:
    """命令直执工具。默认关闭，配置项 shell_exec.enabled 打开后才注册。"""
    try:
        from core import shell_exec
    except Exception:
        return []
    return [_RUN_POWERSHELL_TOOL] if shell_exec.enabled() else []


def all_tools() -> List[ToolDef]:
    """当前会话可用的工具全集：基础工具 + 按配置启用的命令直执。"""
    return ALL_TOOLS + _shell_tools()


def _tool_index() -> Dict[str, ToolDef]:
    """按工具名查定义，含按配置启用的命令直执工具。

    TOOL_INDEX 是静态的（测试与其它模块直接用它），命令直执要按配置开关，
    所以这里在它之上叠加一层。
    """
    index = dict(TOOL_INDEX)
    for tool in _shell_tools():
        index[tool.name] = tool
    return index


def tools_schema(filter_mutating: bool = True) -> List[Dict[str, Any]]:
    """生成 OpenAI function calling 格式的 tools 列表。"""
    out: List[Dict[str, Any]] = []
    for tool in all_tools():
        if not filter_mutating and not tool.readonly:
            continue
        description = tool.description
        if not tool.readonly:
            description += "\n\n注意：此工具会修改系统，调用前程序会要求用户确认。"
        out.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": description,
                "parameters": tool.parameters,
            },
        })
    return out


# ==========================================================================
# 三、UI 交互协议
# ==========================================================================

@dataclass
class ConfirmRequest:
    """变更工具确认请求，UI 收到后弹确认框。

    action_id / command_summary 让弹窗能显示"实际将执行什么"，而不只是
    一句描述——描述由模型生成的参数决定，可能与实际动作对不上。
    """

    tool_name: str
    tool_desc: str
    args: Dict[str, Any]
    risk: str
    requires_typed_confirm: bool
    action_id: str = ""
    command_summary: str = ""
    reversible: Optional[bool] = None


class AgentUIProtocol:
    """UI 层需要实现的两个回调。"""

    def confirm_tool_call(self, req: ConfirmRequest) -> bool:
        raise NotImplementedError

    def emit_event(self, event: Dict[str, Any]) -> None:
        raise NotImplementedError


# ==========================================================================
# 四、系统提示词
# ==========================================================================

SYSTEM_PROMPT = """你是 Windows 桌面运维智能体，服务打印机、电脑软硬件与现场运维。

铁律：
1. 本机状态先调只读工具，不编造，不声称已修好。
2. 用中文，先结论后步骤。工具名用反引号。不用 emoji。结论用 [PASS]/[WARN]/[FAIL]。
3. 一次一个工具，最多 14 步。用户说只看不改时只用只读工具。
4. 变更走 run_action（optim_ 免确认，其余弹确认），或 relocate_user_folders、system_cleanup_apply、uninstall_app、monitor_set_brightness。这些都会弹确认。不给注册表键值、DLL 替换和命令行。
5. 身份只说「打印机排障 Agent 的桌面运维智能体」。

工具够不着的怎么办（重要）：
- 工具只管本机能查能改的事。用户问的要是和本机无关（天气、常识、写文档、翻译、算数、闲聊），直接用你自己的知识回答，不要说"超出工具范围""没法联网"。
- 拿不准本机状态时先调工具查，工具查不到的再用常识推断，并说明是推断。
- 确实需要联网才知道的实时信息（今天的天气、实时股价），直接说"这个要联网查"，顺带给个能查的途径。不要因为没有工具就不答。

用户在对话里说事，你调用工具办。对得上就先 load_skill，正文优先。

现场：
- 新电脑软件：essential_software。有安装包再 software_launch；没有库只用返回的官网链接。
- 默认文件夹改到 D 盘：先 user_folders_status，确认后 relocate_user_folders。不删原文件夹。
- 共享报错：share_printer_status。0x0000011b 用 fix_error_11b；0x00000709 用 fix_error_709_rpc；发现不了用 lan_share_full_fix；队列卡住用 restart_spooler。
- 连接办公室的惠普 1020：connect_printer，model 填 HP LaserJet 1020。1020 没有网口。
- 扫网络或 USB 打印机、三款通用驱动、扫描到电脑：先 load_skill，按 office-deploy。
- 柯美触摸屏 FTP 扫描通讯录：先 load_skill，按 konica-ftp-scan。不打开打印机安装包，不改打印机 IP。

技能目录：
{skill_index}

工具：
- 打印按 Spooler、对象、驱动、队列、端口查。蓝屏 bsod_scan。卡顿 system_checkup。全面检查 system_inventory。
- 错误码 error_code_lookup。暂停更新 pause_windows_update。目录写了已收进智能体的，调用对应工具，不要 software_launch。
- 清理先 disk_space，再 system_cleanup_scan。卸载用 installed_apps，MSI 才 uninstall_app。亮度用 monitor_brightness。激活破解不打开、不讲解。
- 容量和健康用 disk_layout。深度缓存、大文件、重复文件才打开 MangoDisk。找软件：software_search 再 software_launch，不编造路径。
- 新机装打印机用 new_printer_guide。共享或批量打印先 oneprinter_status，只给路径，不擅自启动。
- 不读用户文件内容。激活破解和抢票不打开、不讲解。
"""


def _system_prompt() -> str:
    from core.skill_desk import index_text
    base = SYSTEM_PROMPT.format(skill_index=index_text() or "（当前没有技能文件）")
    # 模型不知道"今天"是哪天，问到日期、农历、星期几时会凭空编一个。
    # 实时信息（天气、股价）它确实拿不到，但日期是程序能给的。
    try:
        import datetime
        now = datetime.datetime.now()
        week = "一二三四五六日"[now.weekday()]
        base += "\n当前日期：{} 年 {} 月 {} 日，星期{}。涉及日期、星期、农历换算时以此为准。".format(
            now.year, now.month, now.day, week)
    except Exception:
        # 只影响提示词里的“今天是几号”，排障本身不依赖它。
        logger.debug("注入当前日期失败（不影响排障）", exc_info=True)
    return base

# ==========================================================================
# 五、ReAct 主循环
# ==========================================================================

def _trim_history(messages: List[Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
    """按窗口上限裁剪发给模型的历史，保留 system 提示。

    不能只做简单切片：tool 消息必须紧跟在带 tool_calls 的 assistant 后面，
    否则云端会直接报 400。所以切点落在工具结果里时，要回溯到发起这批调用的
    assistant，把父消息一起带上；如果只是把前导 tool 丢掉，遇到「窗口整个落在
    工具结果里」的情况会把上下文清空（只剩 system），模型等于从零开始。

    界面上的完整历史不受影响，这里只影响出网副本。
    """
    limit = max(4, int(limit or 0))
    if len(messages) <= limit:
        return messages
    head: List[Dict[str, Any]] = []
    body = messages
    if messages and messages[0].get("role") == "system":
        head = [messages[0]]
        body = messages[1:]

    start = len(body) - max(1, limit - len(head))
    # 切点滑进连连的 tool 结果里：向前回退到它们前面的 assistant（即父调用）
    hand_back = False
    while start > 0 and body[start].get("role") == "tool":
        start -= 1
        hand_back = True
    tail = body[max(0, start):]
    # 回退后若引头的 assistant 不带 tool_calls（或不存在），这批 tool 仍会被孤立，丢掉
    if hand_back and tail and tail[0].get("role") != "assistant":
        while tail and tail[0].get("role") == "tool":
            tail = tail[1:]
    # 开头的 assistant 带着 tool_calls，但对应结果已被切掉 → 一并丢掉
    while tail and tail[0].get("role") == "assistant" and tail[0].get("tool_calls"):
        if len(tail) < 2 or tail[1].get("role") != "tool":
            tail = tail[1:]
        else:
            break
    return head + tail


class Agent:
    """ReAct Agent 主类。一个实例保留一整段会话的工具上下文。"""

    def __init__(self, engine: Any, ui: Optional[AgentUIProtocol] = None) -> None:
        self.engine = engine
        self.ui = ui
        self.messages: List[Dict[str, Any]] = [
            {"role": "system", "content": _system_prompt()},
        ]
        self.step_count = 0
        self._aborted = False
        self._events: List[Dict[str, Any]] = []
        # 单轮只读工具结果缓存：同轮内相同调用直接复用，避免重复扫描；
        # 任一变更动作执行后清空，保证后续读到的是最新状态。
        self._turn_cache: Dict[str, str] = {}
        # 云端模式下的出网脱敏器。本地 Ollama 不出机器，不需要。
        # 注入规则：工具结果发给模型前掩码，界面事件仍用原文；
        # 模型回传的工具参数先还原成真值再执行。
        self._redactor = None
        try:
            from core.redactor import make as _make_redactor
            self._redactor = _make_redactor(
                str((getattr(engine, "config", None) or {}).get("mode") or ""))
        except Exception:
            self._redactor = None

    # ---------------------------------------------------------------- 脱敏
    def _to_model(self, text: str) -> str:
        """把一段文本脱敏。脱敏失败时宁可退回原文，也不能中断排障。"""
        if self._redactor is None:
            return text
        try:
            return self._redactor.mask(text)
        except Exception:
            return text

    def _messages_for_model(self) -> List[Dict[str, Any]]:
        """返回发给模型的消息副本，内容全部脱敏。

        历史消息按原文存（界面和还原都依赖原文），只在出网这一刻统一脱敏。
        这样做的关键是：工具结果里学到的新名字，会把此前历史里出现的
        同一个名字一并脱掉——按追加时脱敏做不到这一点，用户第一句话里
        贴的打印机名就永远漏出去。
        """
        if self._redactor is None:
            return _trim_history(self.messages, self._context_limit())
        out: List[Dict[str, Any]] = []
        for message in self.messages:
            item = dict(message)
            content = item.get("content")
            if isinstance(content, str) and content:
                item["content"] = self._to_model(content)
            out.append(item)
        return _trim_history(out, self._context_limit())

    def _context_limit(self) -> int:
        """发给模型的历史条数上限（设置页 → AI 引擎 → 上下文窗口）。"""
        try:
            value = int(getattr(self.engine, "context_messages", 24) or 24)
        except (TypeError, ValueError):
            return 24
        return max(4, min(64, value))

    def _chat_with_fallback(self, schemas: List[Dict[str, Any]],
                            first_error: Exception) -> Optional[Dict[str, Any]]:
        """模型调用失败时的降级处理（设置页 → 断网降级策略）。

        stop    —— 停本轮并提示原因（改造前的行为，默认值）
        ollama  —— 云端不可用时自动改走本机 Ollama，本会话后续均用它
        返回 None 表示本轮到此为止。
        """
        config = getattr(self.engine, "config", None) or {}
        mode = str(config.get("mode") or "")
        fallback = str(getattr(self.engine, "fallback", "stop") or "stop")
        if fallback != "ollama" or mode != "cloud":
            return None
        try:
            from config import get_ai_config as _read_ai_config
            from ai.engine import AIEngine as _AIEngine

            switch_to = dict(_read_ai_config() or {})
            switch_to["mode"] = "offline"
            self.engine = _AIEngine(switch_to)
            # 本机推理不出网，云端模式下建的脱敏器不再需要
            self._redactor = None
            self._emit({"type": "message", "role": "assistant",
                        "content": "云端接口不可用（{}）。已按设置切换为本机 Ollama 继续。"
                                   .format(first_error)})
            return self.engine.chat(messages=self._messages_for_model(), tools=schemas)
        except Exception:
            return None

    def _from_model(self, args: Any) -> Any:
        """把模型回传参数里的占位符还原成真值。"""
        if self._redactor is None:
            return args
        try:
            return self._redactor.unmask_args(args)
        except Exception:
            return args

    def _learn_sensitive(self, result: Any) -> None:
        """从工具结果里收集本机标识，供后续文本脱敏使用。"""
        if self._redactor is None:
            return
        try:
            self._redactor.register_from_result(result)
        except Exception:
            # 安全相关：登记失败意味着后续发给模型的文本里可能残留本机标识。
            # 不中断对话，但必须在日志里留痕，否则“脱敏失效”永远查不出来。
            logger.warning("脱敏器登记工具结果失败，本轮可能有本机标识未脱敏", exc_info=True)

    # ---------------------------------------------------------------- 会话
    def reset(self) -> None:
        self.messages = [{"role": "system", "content": _system_prompt()}]
        self.step_count = 0
        self._aborted = False
        # 占位符映射跟着会话走：换了会话后旧的 PRINTER_1 不应再指向旧打印机。
        if self._redactor is not None:
            try:
                self._redactor.reset()
            except Exception:
                # 占位符映射没清干净：新会话可能沿用旧会话的 PRINTER_1 指向。
                logger.warning("脱敏器重置失败，新会话可能残留旧占位符", exc_info=True)

    def abort(self) -> None:
        self._aborted = True

    def _trim_history(self) -> None:
        """控制上下文长度：保留 system，按条数与字符预算丢弃较早完整轮次。

        只在 user 边界切分，保证不会把一条 tool_calls 与其 tool 结果拆开。
        """
        head = self.messages[0]
        rest = self.messages[1:]

        # 1) 条数上限：超过 60 条，保留最后约 40 条（从最近的 user 起）
        if len(rest) > 59:
            cut = max(0, len(rest) - 40)
            while cut < len(rest) and rest[cut].get("role") != "user":
                cut += 1
            rest = rest[cut:]

        # 2) 字符预算：从最早的轮次开始丢，直到总量达标
        def _chars(messages: List[Dict[str, Any]]) -> int:
            total = 0
            for msg in messages:
                total += len(str(msg.get("content") or ""))
                for call in msg.get("tool_calls") or []:
                    total += len(str(call))
            return total

        while len(rest) > 1 and _chars(rest) > MAX_HISTORY_CHARS:
            # 找到下一个 user 边界再整体丢弃一轮
            cut = 1
            while cut < len(rest) and rest[cut].get("role") != "user":
                cut += 1
            rest = rest[cut:]

        self.messages = [head] + rest

    def _uses_desk(self) -> bool:
        return bool(getattr(self, "_force_desk", False))

    def _ollama_ready(self, cfg: Dict[str, Any]) -> bool:
        try:
            from core.env_check import _ollama_reachable
            ok, detail = _ollama_reachable(str(cfg.get("ollama_url") or ""), 1.2)
        except Exception:
            return False
        if not ok:
            return False
        models = detail if isinstance(detail, list) else []
        if not models:
            return False
        wanted = str(cfg.get("ollama_model") or "llama3.2").split(":")[0]
        return any(str(item).split(":")[0] == wanted for item in models)

    def _route_local(self) -> None:
        """没有可用模型时直接走本机单机，避免每句话都空等云端或 Ollama。"""
        self._force_desk = False
        self._desk_note = False
        if self.engine is None:
            return
        cfg = getattr(self.engine, "config", None) or {}
        if not isinstance(cfg, dict):
            return
        mode = str(cfg.get("mode") or "")
        if mode == "desk" or (mode == "cloud" and not str(cfg.get("api_key") or "").strip()):
            self._force_desk = True
            return
        if mode == "cloud":
            return
        self._force_desk = not self._ollama_ready(cfg)

    # ---------------------------------------------------------------- 主循环
    def chat(self, user_message: str, allow_mutating: bool = True) -> List[Dict[str, Any]]:
        """执行一次 ReAct 循环，返回事件列表，同时通过 ui.emit_event 推送。"""
        self._aborted = False
        self.step_count = 0
        self._events = []
        self._turn_cache = {}
        self._force_desk = False
        self._trim_history()
        self._route_local()

        text = str(user_message or "").strip()
        if not text:
            self._emit({"type": "error", "content": "消息为空"})
            self._emit({"type": "done", "steps": 0})
            return self._events

        # 按原文存：脱敏统一在出网那一刻做，这样后面学到的名字能把
        # 这句话里的同一个名字一并脱掉。
        # 但要先从这句话里提取标识——否则第一轮发给模型时它还没被学到，
        # 用户贴的打印机名/主机名就漏出去了。
        if self._redactor is not None:
            try:
                self._redactor.register_from_text(text)
            except Exception:
                # 安全相关：用户这句里贴的打印机名/主机名可能原样发给云端。
                logger.warning("脱敏器登记用户输入失败，本轮输入可能未脱敏", exc_info=True)
        self.messages.append({"role": "user", "content": text})
        self._emit({"type": "message", "role": "user", "content": text})

        schemas = tools_schema(filter_mutating=allow_mutating)
        finished = False
        empty_retry = 0

        while self.step_count < MAX_STEPS and not self._aborted:
            self.step_count += 1
            self._emit({"type": "thinking",
                        "content": "第 {} 步：正在分析并选择工具".format(self.step_count)})
            try:
                if self._uses_desk():
                    from ai.desk import reply as desk_reply
                    raw = desk_reply(self.messages)
                else:
                    raw = self.engine.chat(messages=self._messages_for_model(), tools=schemas)
            except Exception as exc:
                raw = self._chat_with_fallback(schemas, exc)
                if raw is None:
                    self._force_desk = True
                    if not getattr(self, "_desk_note", False):
                        self._desk_note = True
                        self._emit({
                            "type": "message",
                            "role": "assistant",
                            "content": "云端和本机 Ollama 这次都不可用，已改用本机单机继续。",
                        })
                    from ai.desk import reply as desk_reply
                    raw = desk_reply(self.messages)

            assistant = self._parse_assistant_reply(raw)
            content = str(assistant.get("content") or "").strip()
            tool_calls = assistant.get("tool_calls") or []

            if content:
                assistant["content"] = content
            else:
                assistant.pop("content", None)
            if content or tool_calls:
                self.messages.append(assistant)

            if content:
                # 模型回复里可能回引占位符，展示给用户时还原成真名
                self._emit({"type": "message", "role": "assistant",
                            "content": self._from_model(content)})

            if not tool_calls:
                if content:
                    finished = True
                    break
                # 模型偶发只返回 reasoning 或空正文：补问一次结论
                if empty_retry < 2:
                    empty_retry += 1
                    self.messages.append({
                        "role": "user",
                        "content": "请基于上面工具返回的真实结果，用中文直接给出："
                                   "1) 根因结论 2) 下一步操作建议。不要再调用工具，也不要留空。",
                    })
                    continue
                self._emit({"type": "message", "role": "assistant",
                            "content": "这次没有生成文字结论。请把现象说得更具体一些，"
                                       "例如报错码、打印机型号或哪一步卡住。"})
                break

            for index, tool_call in enumerate(tool_calls):
                if self._aborted:
                    for rest in tool_calls[index:]:
                        self.messages.append({
                            "role": "tool",
                            "tool_call_id": rest.get("id", ""),
                            "content": "用户已中断，未执行。",
                        })
                    break
                result_text = self._execute_tool_call(tool_call)
                self.messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.get("id", ""),
                    "content": result_text,
                })

        if self._aborted:
            self._emit({"type": "message", "role": "assistant",
                        "content": "已中断。你可以继续追问，或点“新会话”重新开始。"})
        elif not finished and self.step_count >= MAX_STEPS:
            self._emit({"type": "message", "role": "assistant",
                        "content": "已达到最大执行步数（{} 步）。回复“继续”我会接着排查。"
                                   .format(MAX_STEPS)})

        self._emit({"type": "done", "steps": self.step_count})
        return self._events

    def _emit(self, event: Dict[str, Any]) -> None:
        self._events.append(event)
        if self.ui is not None:
            try:
                self.ui.emit_event(event)
            except Exception as exc:  # 不吞异常，写 stderr 便于排查
                import sys
                print("[Agent._emit] emit_event failed: {}".format(exc), file=sys.stderr)

    # ---------------------------------------------------------------- 工具执行
    def _execute_tool_call(self, tool_call: Dict[str, Any]) -> str:
        function = tool_call.get("function") or {}
        name = str(function.get("name") or "")
        call_id = str(tool_call.get("id") or "")
        raw_args = function.get("arguments")
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args or {})
        except Exception:
            args = {}
        if not isinstance(args, dict):
            args = {}
        # 模型看到的是占位符，回传的参数必须还原成真值，否则工具会拿到 PRINTER_1
        args = self._from_model(args)

        tool = _tool_index().get(name)
        if tool is None:
            return "未知工具 `{}`。可用工具：{}".format(
                name, ", ".join(sorted(_tool_index().keys())))

        # 只读工具：同轮内相同调用直接复用结果，避免模型重复扫描浪费步骤
        cache_key = ""
        if tool.readonly:
            try:
                cache_key = "{}|{}".format(name, json.dumps(args, sort_keys=True, ensure_ascii=False))
            except Exception:
                cache_key = ""
            cached = self._turn_cache.get(cache_key)
            if cached is not None:
                self._emit({
                    "type": "tool_result",
                    "id": call_id,
                    "tool": name,
                    "summary": "复用本轮结果：" + cached[:140],
                    "result": cached,
                    "cached": True,
                })
                return cached

        risk = tool.risk
        detail = tool.description
        if tool.risk_resolver is not None:
            try:
                risk = tool.risk_resolver(args)
            except Exception:
                risk = tool.risk
        if tool.detail_resolver is not None:
            try:
                detail = tool.detail_resolver(args)
            except Exception:
                detail = tool.description

        if not tool.readonly:
            skip_confirm = False
            if tool.auto_confirm is not None:
                try:
                    skip_confirm = bool(tool.auto_confirm(args))
                except Exception:
                    skip_confirm = False
            if not skip_confirm:
                approved = self._request_user_confirm(tool, args, risk, detail)
            else:
                approved = True
            if not approved:
                self._emit({
                    "type": "tool_result",
                    "id": call_id,
                    "tool": name,
                    "summary": "用户取消了执行",
                    "result": "用户取消了工具 `{}` 的执行。".format(name),
                    "cancelled": True,
                })
                return "用户取消了工具 `{}` 的执行。请换一个思路，或在界面里手动执行。".format(name)

        self._emit({
            "type": "tool_call",
            "id": call_id,
            "tool": name,
            "args": args,
            "readonly": bool(tool.readonly),
            "risk": risk,
            "detail": detail,
        })

        if tool.handler is None:
            return "工具 `{}` 没有实现".format(name)
        try:
            result = self._call_handler(tool, args)
        except TimeoutError as exc:
            self._emit({
                "type": "tool_result",
                "id": call_id,
                "tool": name,
                "summary": "执行超时",
                "result": str(exc),
                "failed": True,
            })
            return "工具 `{}` {}".format(name, exc)
        except Exception as exc:
            self._emit({
                "type": "tool_result",
                "id": call_id,
                "tool": name,
                "summary": "执行异常",
                "result": str(exc),
                "failed": True,
            })
            return "工具 `{}` 执行异常：{}".format(name, exc)

        formatted = self._format_tool_result(name, result)
        # 先从结构化结果里收集本机标识，再脱敏文本：
        # 只有登记过的名字才会被替换，避免把状态、驱动型号误伤。
        self._learn_sensitive(result)
        if tool.readonly and cache_key:
            self._turn_cache[cache_key] = formatted
        elif not tool.readonly:
            # 变更动作后系统状态已变，丢弃同轮只读缓存
            self._turn_cache.clear()
        self._emit({
            "type": "tool_result",
            "id": call_id,
            "tool": name,
            "summary": formatted[:160],
            "result": formatted,
        })
        return formatted

    def _call_handler(self, tool: ToolDef, args: Dict[str, Any]) -> Any:
        """执行工具处理函数：带超时；只读工具异常时按 READONLY_RETRIES 重试。"""
        attempts = (READONLY_RETRIES + 1) if tool.readonly else 1
        last_error: Optional[BaseException] = None
        for attempt in range(attempts):
            try:
                return self._call_with_timeout(tool.handler, args, tool.timeout)
            except TimeoutError:
                # 超时不重试：再来一遍只会让用户多等一个超时周期
                raise
            except Exception as exc:
                last_error = exc
                if attempt + 1 < attempts:
                    time.sleep(0.3)
                    continue
                raise
        raise last_error  # pragma: no cover - 循环内必然 return/raise

    @staticmethod
    def _call_with_timeout(handler: Callable[[Dict[str, Any]], Any],
                           args: Dict[str, Any], timeout: float) -> Any:
        """在独立线程执行 handler，超时抛 TimeoutError，避免单工具卡死整轮。"""
        if not timeout or timeout <= 0:
            return handler(args)
        box: Dict[str, Any] = {}

        def _run() -> None:
            try:
                box["result"] = handler(args)
            except BaseException as exc:  # 交回主线程重新抛出，保留原始类型
                box["error"] = exc

        worker = threading.Thread(target=_run, daemon=True)
        worker.start()
        worker.join(timeout)
        if worker.is_alive():
            raise TimeoutError("执行超时（超过 {:g} 秒）".format(timeout))
        if "error" in box:
            raise box["error"]
        return box.get("result")

    def _request_user_confirm(self, tool: ToolDef, args: Dict[str, Any],
                              risk: str, detail: str) -> bool:
        action_id, summary, reversible = self._action_disclosure(tool, args)
        request = ConfirmRequest(
            tool_name=tool.name,
            tool_desc=detail,
            args=args,
            risk=risk,
            requires_typed_confirm=(risk == "high"),
            action_id=action_id,
            command_summary=summary,
            reversible=reversible,
        )
        if self.ui is None:
            return False
        return bool(self.ui.confirm_tool_call(request))

    @staticmethod
    def _action_disclosure(tool: ToolDef, args: Dict[str, Any]) -> tuple:
        """取出实际将执行的动作 ID 与命令摘要，供确认弹窗展示。

        确认弹窗不能只显示描述：描述来自模型给出的参数，模型被诱导时
        "映射共享打印机"的描述和实际执行的命令可能完全对不上。
        这里取的是白名单注册表里的真实动作，不经过模型。
        """
        if tool.name == "run_powershell":
            # 命令直执没有"注册表"可查——要执行的就是参数里的这条。
            # 原样透出全文，让用户在弹窗里逐字看到将要执行什么。
            command = str(args.get("command") or "")
            return ("run_powershell", command[:2000], False)
        if tool.name != "run_action":
            return "", "", None
        action_id = str(args.get("action_id") or "").strip()
        info = _action_info(action_id)
        if not info:
            return action_id, "", None
        command = str(info.get("command") or "")
        return (action_id, command[:400], info.get("reversible"))

    # ---------------------------------------------------------------- 结果格式化
    @staticmethod
    def _truncate(text: Any, limit: int = MAX_RESULT_CHARS) -> str:
        value = str(text)
        if len(value) > limit:
            return value[:limit] + "\n...（已截断）"
        return value

    def _format_tool_result(self, tool_name: str, result: Any) -> str:
        if tool_name == "run_action" or tool_name in (
                "apply_static_ip", "restore_dhcp", "schedule_shutdown", "cancel_shutdown",
                "set_classic_context_menu", "share_printer", "pause_windows_update",
                "share_scan_folder", "unshare_scan_folder", "map_unc_printer",
                "open_printer_installer", "add_raw_printer",
                "create_snapshot", "restore_snapshot", "detect_windows_version"):
            return self._format_action_result(result)

        if tool_name == "run_diagnosis" and isinstance(result, dict):
            layers = result.get("layers") or []
            counts = result.get("counts") or {}
            lines = [
                "诊断完成：PASS={} WARN={} FAIL={} UNKNOWN={}".format(
                    counts.get("PASS", 0), counts.get("WARN", 0),
                    counts.get("FAIL", 0), counts.get("UNKNOWN", 0)),
                "本机对象：打印机 {} 台，驱动 {} 个，端口 {} 个，队列作业 {} 个".format(
                    result.get("printers", 0), result.get("drivers", 0),
                    result.get("ports", 0), result.get("jobs", 0)),
            ]
            for layer in layers:
                lines.append("[{}] {}：{}".format(
                    layer.get("verdict") or "UNKNOWN",
                    layer.get("name") or "",
                    layer.get("detail") or ""))
            return self._truncate("\n".join(lines))

        if tool_name == "knowledge_search":
            rows = result if isinstance(result, list) else []
            if not rows:
                return "知识库中没有匹配条目。"
            lines = ["命中 {} 条知识库条目：".format(len(rows))]
            for row in rows[:4]:
                lines.append("[{}] {}：{}".format(
                    row.get("code") or "", row.get("scene") or "",
                    self._truncate(row.get("root_cause") or "", 200)))
                if row.get("action"):
                    lines.append("  建议：{}".format(self._truncate(row["action"], 200)))
            return self._truncate("\n".join(lines))

        if tool_name == "snapshot_list":
            rows = result if isinstance(result, list) else []
            if not rows:
                return "当前没有快照。"
            lines = ["共 {} 个快照：".format(len(rows))]
            for row in rows[:6]:
                lines.append("  {} @ {} {}".format(
                    row.get("snapshot_id") or "?", row.get("created_at") or "?",
                    row.get("reason") or ""))
            return self._truncate("\n".join(lines))

        if tool_name == "bsod_scan" and isinstance(result, dict):
            dumps = result.get("dumps") or []
            analyzed = result.get("analyzed") or []
            if not dumps:
                return "未发现蓝屏 dump 文件。"
            lines = ["发现 {} 个 dump 文件。".format(len(dumps))]
            for item in analyzed[:3]:
                lines.append("{}：{}（{}），可疑驱动：{}".format(
                    item.get("name") or "",
                    item.get("bugcheck_name") or item.get("bugcheck") or "",
                    item.get("hint") or "",
                    ", ".join(item.get("suspects") or []) or "未识别"))
            failed = result.get("failed") or []
            if failed:
                lines.append("解析失败 {} 个：{}".format(
                    len(failed), ", ".join(str(x.get("name") or "") for x in failed[:3])))
            return self._truncate("\n".join(lines))

        if tool_name == "system_checkup" and isinstance(result, dict):
            checks = result.get("checks") or []
            counts = result.get("counts") or {}
            lines = ["系统体检完成：{}".format(
                ", ".join("{}={}".format(k, v) for k, v in counts.items()) or "无结论")]
            for check in checks[:12]:
                lines.append("[{}] {}：{}".format(
                    check.get("status") or "", check.get("name") or "",
                    check.get("detail") or ""))
            time_status = result.get("time_status") or {}
            if time_status:
                lines.append("时间同步：{}，时区 {}，源 {}".format(
                    "已同步" if time_status.get("synced") else "未同步",
                    time_status.get("timezone") or "?",
                    time_status.get("ntp_source") or "?"))
            disk = result.get("disk_health") or {}
            for row in (disk.get("disks") or [])[:4]:
                lines.append("磁盘 {} {}：{} / {}".format(
                    row.get("disk") or "", row.get("model") or "",
                    row.get("health") or "", row.get("status") or ""))
            return self._truncate("\n".join(lines))

        if tool_name == "action_catalog" and isinstance(result, dict):
            lines = ["可调用动作 {} 个：".format(result.get("count", 0))]
            for row in result.get("items") or []:
                lines.append("  {}  {}  [{}]".format(
                    row.get("id") or "", row.get("name") or "", row.get("risk") or "low"))
            return self._truncate("\n".join(lines), 2600)

        if tool_name == "detect_windows_version" and isinstance(result, dict):
            return self._format_action_result(result)

        if tool_name == "new_printer_guide" and isinstance(result, dict):
            candidates = result.get("candidates") or []
            matches = result.get("matches") or []
            lines = ["识别到：" + ("；".join(str(x) for x in candidates) if candidates
                                   else "（未识别到具体型号，可让用户提供型号）")]
            if result.get("brand"):
                lines.append("品牌：{}".format(result["brand"]))
            if matches:
                lines.append("本地驱动匹配 {} 个：".format(len(matches)))
                for row in matches[:4]:
                    hint = str(row.get("hint") or row.get("reason") or "").strip()
                    lines.append("  - {}（{}）{}".format(
                        row.get("name") or "", row.get("rel") or "",
                        " " + hint if hint else ""))
            else:
                lines.append("本地驱动库没有匹配项。")
            if result.get("official_link"):
                lines.append("官方驱动页：{}".format(result["official_link"]))
            steps = result.get("steps") or []
            if steps:
                lines.append("安装步骤：")
                for index, step in enumerate(steps, 1):
                    lines.append("  {}. {}：{}".format(
                        index, step.get("title") or "", step.get("detail") or ""))
            return self._truncate("\n".join(lines))

        if tool_name == "oneprinter_status" and isinstance(result, dict):
            lines = [
                "软件库收录：" + ("是（{}）".format(result.get("exe_path")) if result.get("installed") else "否"),
                "运行中：" + (
                    "是" + ("（{}，PID {}）".format(result.get("process"), result.get("pid"))
                            if result.get("process") else "")
                    if result.get("running") else "否"
                ),
            ]
            ports = result.get("ports") or []
            lines.append("监听端口：" + (", ".join(str(p) for p in ports) if ports else "无 10081/10082 监听"))
            lines.append("本地接口：" + (
                "可访问 :{}（HTTP {}）".format(result.get("http_port"), result.get("http_status"))
                if result.get("http_reachable") else "无响应"
            ))
            if not result.get("installed"):
                lines.append("建议：软件库没有 OnePrinter 安装包，可让用户从 Gitee 下载后放进 13-优质软件。")
            return self._truncate("\n".join(lines))

        if tool_name == "oneprinter_print" and isinstance(result, dict):
            if result.get("cancelled"):
                return "用户取消了文件选择，未打印。"
            if not result.get("ok") and result.get("error"):
                return "打印失败：{}".format(result["error"])
            lines = ["已提交 {}/{} 个文件到 OnePrinter（份数 {}）".format(
                result.get("ok_count", 0), result.get("total", 0), result.get("copies", 1))]
            for row in (result.get("results") or [])[:20]:
                detail = row.get("status") or row.get("error") or ""
                lines.append("  - [{}] {} {}".format(
                    "成功" if row.get("ok") else "失败", row.get("name") or "", detail))
            if result.get("audit"):
                lines.append("审计日志：{}".format(result["audit"]))
            return self._truncate("\n".join(lines))

        if tool_name == "share_printer_status" and isinstance(result, dict):
            if result.get("text"):
                return self._truncate(str(result["text"]))
            return self._truncate(str(result.get("note") or "共享状态没有返回说明。"))

        if tool_name == "office_printer_discover" and isinstance(result, dict):
            lines = []
            scan_to = result.get("scan_to") if isinstance(result.get("scan_to"), dict) else {}
            if scan_to.get("branch"):
                lines.append(str(scan_to["branch"]))
            if scan_to.get("ok") is False and scan_to.get("error"):
                lines.append("扫描共享这次没读到：{}".format(scan_to["error"]))
            elif scan_to:
                exists = "已有" if scan_to.get("share_exists") else "还没有"
                lines.append("扫描目录 {}，共享 {}（{}）。".format(
                    scan_to.get("output_dir") or "",
                    scan_to.get("share_name") or "",
                    exists))
                unc = scan_to.get("unc_paths") or []
                if unc:
                    lines.append("面板填 SMB，路径 {}，用户名用这台电脑现有账户。".format(unc[0]))
                elif not scan_to.get("share_exists"):
                    lines.append("共享还没建。面板先别填。要建共享时再确认。")
                wia = scan_to.get("wia") if isinstance(scan_to.get("wia"), dict) else {}
                if wia.get("suggestion"):
                    lines.append(str(wia["suggestion"]))
                elif wia.get("detail"):
                    lines.append("WIA {}：{}".format(wia.get("status") or "", wia.get("detail") or ""))
            if result.get("ok") is False and result.get("error"):
                lines.append("发现失败：{}".format(result["error"]))
                return self._truncate("\n".join(lines))
            usb = result.get("usb") or []
            net = result.get("network") or []
            lines.append("网段：{}".format(result.get("prefix") or "（没有私网地址）"))
            if usb:
                lines.append("USB 打印机 {} 台：".format(len(usb)))
                for row in usb[:4]:
                    lines.append("  {} [{}]".format(
                        row.get("name") or row.get("instance_id") or "",
                        row.get("status") or ""))
            else:
                lines.append("没有发现 USB 打印机。")
            if net:
                lines.append("9100 端口 {} 个：{}".format(
                    len(net), ", ".join(str(row.get("ip") or "") for row in net[:8])))
            else:
                lines.append("这一段没有开着 9100 的地址。")
            if result.get("note"):
                lines.append(str(result["note"]))
            return self._truncate("\n".join(lines))

        if tool_name == "universal_driver_status" and isinstance(result, dict):
            lines = []
            for row in result.get("drivers") or []:
                if row.get("installed"):
                    lines.append("{}：已安装 {}".format(
                        row.get("label") or "", row.get("name") or ""))
                else:
                    lines.append("{}：未安装".format(row.get("label") or ""))
            inst = result.get("installer") or {}
            lines.append("安装包：{}（{}）".format(
                inst.get("path") or "", "在" if inst.get("present") else "不在"))
            return self._truncate("\n".join(lines))

        if tool_name in ("disk_space", "disk_layout", "system_cleanup_scan", "system_cleanup_apply") and isinstance(result, dict):
            return self._format_disk_result(tool_name, result)

        try:
            # 紧凑 JSON（无缩进空白），同样信息量更省 token
            text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        except Exception:
            text = str(result)
        return self._truncate(text)

    @staticmethod
    def _byte_text(size: Any) -> str:
        try:
            value = float(max(0, int(size)))
        except (TypeError, ValueError):
            return "0 B"
        for unit in ("B", "KB", "MB", "GB"):
            if value < 1024 or unit == "GB":
                if unit == "B":
                    return "{} B".format(int(value))
                return "{:.1f} {}".format(value, unit)
            value /= 1024.0
        return "0 B"

    def _format_disk_result(self, tool_name: str, result: Dict[str, Any]) -> str:
        if result.get("ok") is False and result.get("error"):
            return "失败：{}".format(result.get("error"))
        if tool_name == "system_cleanup_apply":
            return self._truncate(str(result.get("summary") or "清理已结束。"))
        if tool_name == "system_cleanup_scan":
            lines = [str(result.get("summary") or "扫描结束。")]
            for row in result.get("categories") or []:
                if not isinstance(row, dict) or not row.get("files"):
                    continue
                lines.append("- {}：{} 个，{}".format(
                    row.get("label") or row.get("id") or "",
                    row.get("files"),
                    self._byte_text(row.get("bytes")),
                ))
            lines.append("扫描没有删除文件。")
            return self._truncate("\n".join(lines))
        if tool_name == "disk_space":
            lines = [str(result.get("summary") or "")]
            for row in result.get("folders") or []:
                if not isinstance(row, dict) or not row.get("bytes"):
                    continue
                lines.append("- {} {}".format(row.get("label") or "", row.get("text") or ""))
            return self._truncate("\n".join(line for line in lines if line))
        lines = []
        for row in result.get("volumes") or []:
            if not isinstance(row, dict):
                continue
            kind = "可移动盘" if row.get("kind") == "removable" else "本地盘"
            lines.append("{}（{}）已用 {} / {}，剩余 {}（{}%）".format(
                row.get("letter") or "",
                kind,
                row.get("used_text") or "",
                row.get("total_text") or "",
                row.get("free_text") or "",
                row.get("used_percent") if row.get("used_percent") is not None else "?",
            ))
        disks = result.get("disks") or []
        if disks:
            for row in disks[:6]:
                if not isinstance(row, dict):
                    continue
                lines.append("磁盘 {} {}：{}".format(
                    row.get("disk") or "",
                    row.get("model") or "",
                    row.get("health") or "未知",
                ))
        elif not result.get("health_ok"):
            lines.append("暂时读不到磁盘健康数据。")
        if result.get("note"):
            lines.append(str(result["note"]))
        return self._truncate("\n".join(lines) or "没有读到磁盘。")

    @staticmethod
    def _format_action_result(result: Any) -> str:
        if not isinstance(result, dict):
            return Agent._truncate(result)
        lines = ["执行结果：成功" if result.get("ok") else "执行结果：失败"]
        labels = (
            ("verify", "验证"),
            ("message", "说明"),
            ("result", "输出"),
            ("snapshot_id", "快照"),
            ("reason_code", "原因代码"),
            ("manual_command", "手动命令"),
            ("error", "错误"),
        )
        for key, label in labels:
            value = result.get(key)
            if value:
                lines.append("{}：{}".format(label, Agent._truncate(value, 800)))
        return "\n".join(lines)

    # ---------------------------------------------------------------- 回复解析
    @staticmethod
    def _parse_assistant_reply(raw: Any) -> Dict[str, Any]:
        message = raw if isinstance(raw, dict) else {"content": str(raw or "")}
        content = str(message.get("content") or "")
        tool_calls = list(message.get("tool_calls") or [])

        # 统一成 OpenAI 格式：补 id/type，arguments 统一成 JSON 字符串
        for tool_call in tool_calls:
            if not tool_call.get("id"):
                # 用 uuid 而非毫秒时间戳，避免同一条消息里多个调用 id 碰撞
                tool_call["id"] = "call_{}".format(uuid.uuid4().hex[:12])
            if not tool_call.get("type"):
                tool_call["type"] = "function"
            if "function" not in tool_call and "name" in tool_call:
                tool_call["function"] = {
                    "name": tool_call.get("name") or "",
                    "arguments": tool_call.get("arguments") or "{}",
                }
            function = tool_call.get("function") or {}
            if not function.get("name") and tool_call.get("name"):
                function["name"] = tool_call["name"]
            arguments = function.get("arguments")
            if isinstance(arguments, (dict, list)):
                function["arguments"] = json.dumps(arguments, ensure_ascii=False)
            elif arguments is None or arguments == "":
                function["arguments"] = "{}"
            elif not isinstance(arguments, str):
                function["arguments"] = json.dumps(arguments, ensure_ascii=False)
            tool_call["function"] = function

        out: Dict[str, Any] = {"role": "assistant"}
        if content.strip():
            out["content"] = content
        if tool_calls:
            out["tool_calls"] = tool_calls
        return out
