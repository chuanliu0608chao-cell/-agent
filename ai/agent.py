# -*- coding: utf-8 -*-
"""AI Agent 核心：把白名单动作 + 只读采集变成 AI 可调的 tool，
ReAct 循环让 Agent 能对话 → 思考 → 调工具 → 观察 → 再思考 → 给方案。

安全设计（绝不退让）：
- 只读 tools 直接执行，不弹确认；
- 变更 tools 必须走白名单 + Helper 提权 + 用户确认对话框；
- high risk 变更除了弹确认，还要输入 "CONFIRM" 二次确认；
- Tool 调用失败或返回异常 → Agent 可以换思路重试，但最多迭代 MAX_STEPS 步，
  防止卡死循环。

Tool schema 用 OpenAI function calling 格式，Ollama /api/chat 和云端 API /chat/completions
都原生支持。
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple


# ==========================================================================
# 一、Tool Schema 注册（给模型看的描述 + 给 Agent 执行的 handler）
# ==========================================================================

@dataclass
class ToolDef:
    """单个工具的完整定义。"""
    name: str                    # tool 名称，模型调用时传这个
    description: str             # 给模型看的描述（要让模型知道什么时候用、怎么用）
    parameters: Dict[str, Any]   # JSON Schema 的 parameters object
    readonly: bool = True        # True = 只读（不改系统，不弹确认）；False = 变更
    risk: str = "low"            # 变更工具的风险等级：low / medium / high
    _handler: Optional[Callable[[Dict[str, Any]], Any]] = field(default=None)


# ---- 只读工具 ----

def _spooler_status(_args):
    from core.toolbox import spooler
    return spooler()


def _printer_list(_args):
    from core.toolbox import printers
    return printers()


def _driver_list(_args):
    from core.toolbox import drivers
    return drivers()


def _job_list(_args):
    from core.toolbox import jobs
    return jobs()


def _port_list(_args):
    from core.toolbox import ports
    return ports()


def _network_info(_args):
    from core.toolbox import ip_config
    return ip_config()


def _adapter_list(_args):
    from core.toolbox import adapters
    return adapters()


def _ping(args):
    from core.toolbox import ping_host
    host = args.get("host", "")
    count = int(args.get("count", 4))
    return ping_host(host, count)


def _scan_lan(args):
    from core.toolbox import scan_lan
    return scan_lan(args.get("prefix", "192.168.1."))


def _run_diagnosis(args):
    from core.collectors import collect_all
    from core.analyzers import analyze_layers
    role = args.get("role", "unknown")
    target = args.get("target", "")
    data = collect_all(role, target)
    layers = analyze_layers(data)
    return {
        "role": role,
        "target": target,
        "layers": [{"name": l.name, "verdict": l.verdict, "detail": l.detail} for l in layers],
        "system": getattr(data, "system", {}),
        "network": getattr(data, "network", {}),
    }


def _snapshot_list(_args):
    from core.snapshot import list_snapshots
    snaps = list_snapshots()
    return snaps


def _knowledge_search(args):
    from core.knowledge import match_error_code
    return match_error_code(args.get("query", ""))


def _decision_recommend(args):
    from core.decision_tree import build_recommendations
    layers_data = args.get("layers") or []
    # 把 dict 转成 LayerResult-like 对象
    class _L:
        def __init__(self, d):
            self.verdict = d.get("verdict", "")
            self.name = d.get("name", "")
    layers = [_L(x) for x in layers_data]
    role = args.get("role", "unknown")
    return build_recommendations(role, layers)


def _bsod_logs(args):
    from core.toolbox import bsod_logs
    return bsod_logs(int(args.get("hours", 72)))


def _time_status(_args):
    from core.toolbox import time_status
    return time_status()


def _runtime_status(_args):
    from core.toolbox import runtime_status
    return runtime_status()


def _antivirus_status(_args):
    from core.toolbox import antivirus_status
    return antivirus_status()


def _firewall_status(_args):
    from core.toolbox import firewall_status
    return firewall_status()


# ---- 软件仓库 / 厂商清理 ----

def _software_repo_list(args):
    from core.software_repo import summary_for_agent
    return summary_for_agent(query=args.get("query", ""),
                             category=args.get("category", ""),
                             limit=int(args.get("limit", 20)))


def _software_capability(args):
    from core.software_repo import agent_catalog
    return agent_catalog(query=args.get("query", ""),
                         limit=int(args.get("limit", 12)))


def _vendor_cleanup_list(_args):
    from core.cleanup import list_profiles
    rows = list_profiles()
    return "可清理的厂商：\n" + "\n".join("  - {} ({})".format(p["name"], p["id"]) for p in rows)


def _vendor_cleanup_scan(args):
    from core.cleanup import scan_text
    return scan_text(args.get("vendor", ""))


def _software_install(args):
    from core.software_repo import resolve, launch
    from core.software_capabilities import launch_block_reason
    query = args.get("name") or args.get("path") or ""
    item, candidates = resolve(query)
    if not item:
        if candidates:
            lines = ["❌ 找到多个匹配，请换更精确的名称，或直接传 path："]
            for c in candidates[:10]:
                lines.append("  - {} [{}] {}".format(c.get("name"), c.get("category"), c.get("path")))
            return "\n".join(lines)
        return "❌ 软件仓库里没有找到：{}".format(query)
    reason = launch_block_reason(item.get("path", ""))
    if reason:
        return reason
    return launch(item.get("path", ""), silent=bool(args.get("silent", False)))


def _vendor_cleanup_run(args):
    from core.cleanup import clean
    return clean(args.get("vendor", ""))


READONLY_TOOLS: List[ToolDef] = [
    ToolDef(
        name="spooler_status",
        description="读取 Print Spooler 后台处理服务的当前状态、启动类型、PID、是否有残留后台文件。排障第一步应该先看这个。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_spooler_status,
    ),
    ToolDef(
        name="printer_list",
        description="列出本机已登记的全部打印机对象（名称、驱动、端口、是否共享）。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_printer_list,
    ),
    ToolDef(
        name="driver_list",
        description="列出本机已安装的全部打印驱动（名称、厂商、版本）。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_driver_list,
    ),
    ToolDef(
        name="job_list",
        description="读取当前打印队列里有多少作业、哪些打印机卡住了。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_job_list,
    ),
    ToolDef(
        name="port_list",
        description="列出已安装的打印端口（Standard TCP/IP、LPT、USB、Local 等）。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_port_list,
    ),
    ToolDef(
        name="network_info",
        description="读取所有网卡的 IPv4 地址/网关/DNS。排障网络问题时用。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_network_info,
    ),
    ToolDef(
        name="adapter_list",
        description="列出全部网卡（名称、状态、链路速度）。修改 IP 前需要知道网卡名。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_adapter_list,
    ),
    ToolDef(
        name="ping",
        description="对指定主机或 IP 执行 ICMP ping，测试网络连通性。",
        parameters={
            "type": "object",
            "properties": {
                "host": {"type": "string", "description": "主机名或 IP，如 192.168.1.100 或 PRINT-SRV"},
                "count": {"type": "integer", "description": "ping 次数，默认 4，最多 10"},
            },
            "required": ["host"],
        },
        readonly=True,
        _handler=_ping,
    ),
    ToolDef(
        name="scan_lan",
        description="扫描一个 /24 网段的存活主机（并发 ping），返回可达 IP 列表。",
        parameters={
            "type": "object",
            "properties": {
                "prefix": {"type": "string", "description": "网段前缀，如 192.168.1.（末尾带点）"},
            },
            "required": ["prefix"],
        },
        readonly=True,
        _handler=_scan_lan,
    ),
    ToolDef(
        name="run_diagnosis",
        description="执行完整的 8 层打印机诊断（系统+Spooler+打印机+驱动+网络+防火墙+发现+注册表），返回每层的 PASS/WARN/FAIL 结论。这是排障的核心入口。",
        parameters={
            "type": "object",
            "properties": {
                "role": {"type": "string", "enum": ["printer_host", "client", "local", "unknown"],
                         "description": "本机角色"},
                "target": {"type": "string", "description": "目标共享打印机，格式 \\\\HOST\\Printer，可留空"},
            },
        },
        readonly=True,
        _handler=_run_diagnosis,
    ),
    ToolDef(
        name="snapshot_list",
        description="列出已有的系统快照（注册表/服务/网络配置的备份）。修复动作执行前建议先创建快照。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_snapshot_list,
    ),
    ToolDef(
        name="knowledge_search",
        description="在错误码知识库中搜索错误码、别名、中文关键词或现象描述，返回匹配的条目（场景、根因、建议、可执行性）。",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索词：错误码如 0x11b，或中文如 '打印无法连接'"},
            },
            "required": ["query"],
        },
        readonly=True,
        _handler=_knowledge_search,
    ),
    ToolDef(
        name="decision_recommend",
        description="基于诊断结果的 8 层 verdict，生成修复建议列表（推荐做什么、按风险排序、关联白名单动作 ID）。",
        parameters={
            "type": "object",
            "properties": {
                "role": {"type": "string", "description": "本机角色"},
                "layers": {"type": "array", "items": {"type": "object",
                    "properties": {"name": {"type": "string"}, "verdict": {"type": "string"}}},
                    "description": "诊断层 verdict 列表"},
            },
            "required": ["role", "layers"],
        },
        readonly=True,
        _handler=_decision_recommend,
    ),

    # ---- 系统级只读诊断 ----
    ToolDef(
        name="bsod_logs",
        description="读取系统事件日志中最近 N 小时（默认 72）的蓝屏/严重/错误级事件。Agent 可以据此分析最近的系统崩溃。",
        parameters={
            "type": "object",
            "properties": {
                "hours": {"type": "integer", "description": "回溯时间范围（小时），默认 72"},
            },
        },
        readonly=True,
        _handler=_bsod_logs,
    ),
    ToolDef(
        name="time_status",
        description="读取系统时间同步状态（偏移量、时间源、上次同步时间）。Kerberos 认证失败、打印服务无法连接时要查这个。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_time_status,
    ),
    ToolDef(
        name="runtime_status",
        description="检查 VC++ 运行库 / .NET Framework 4 / DirectX 安装状态。打印驱动、某些排障工具依赖这些。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_runtime_status,
    ),
    ToolDef(
        name="antivirus_status",
        description="列出当前安装的杀毒/安全软件（Windows Defender 也算）。杀软是打印拦截的常见根因之一。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_antivirus_status,
    ),
    ToolDef(
        name="firewall_status",
        description="读取 Windows Defender 防火墙三个 profile（域/专用/公用）的开启状态和入站出站默认动作。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_firewall_status,
    ),

    # ---- 软件仓库 / 厂商清理 ----
    ToolDef(
        name="software_repo_list",
        description="列出 U 盘软件仓库的分类与条目（只读）。安装前先用它确认软件是否存在；也可传 category 查看某个分类。",
        parameters={
            "type": "object",
            "properties": {
                "category": {"type": "string", "description": "分类名，如 '7.解压工具'、'18.调试软件'，可留空"},
                "limit": {"type": "integer", "description": "最多返回多少条，默认 20"},
            },
        },
        readonly=True,
        _handler=_software_repo_list,
    ),
    ToolDef(
        name="software_search",
        description="在 U 盘软件仓库里按名称/文件名/分类搜索软件（只读）。",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索词，如 '7-Zip'、'解压'、'ToDesk'"},
                "limit": {"type": "integer", "description": "最多返回多少条，默认 20"},
            },
            "required": ["query"],
        },
        readonly=True,
        _handler=lambda a: _software_repo_list({"query": a.get("query", ""),
                                                "limit": a.get("limit", 20)}),
    ),
    ToolDef(
        name="software_capability",
        description="查询收藏软件库的「能力目录」：按用户诉求（整理照片、磁盘清理、远程协助、解压、找文件等）列出对应工具、怎么打开、怎么做、注意什么（只读）。找到后再用 software_install 打开。",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "用户诉求或工具名，如 '整理照片'、'磁盘清理'、'MangoDisk'、'leaf-tidy'"},
                "limit": {"type": "integer", "description": "最多返回多少条，默认 12"},
            },
        },
        readonly=True,
        _handler=_software_capability,
    ),
    ToolDef(
        name="vendor_cleanup_list",
        description="列出内置的安全软件清理档案（360 / 腾讯管家 / 火绒 / 金山 / 2345 / McAfee）。",
        parameters={"type": "object", "properties": {}},
        readonly=True,
        _handler=_vendor_cleanup_list,
    ),
    ToolDef(
        name="vendor_cleanup_scan",
        description="只读扫描某厂商的安全软件残留：卸载项、服务/驱动、进程、目录、启动项、计划任务。清理前必须先扫描。",
        parameters={
            "type": "object",
            "properties": {
                "vendor": {"type": "string",
                           "description": "厂商 id：360 / tencent / huorong / kingsoft / 2345 / mcafee"},
            },
            "required": ["vendor"],
        },
        readonly=True,
        _handler=_vendor_cleanup_scan,
    ),
]


# ---- 变更工具（全部走白名单 + Helper）----

def _exec_action(args):
    """白名单动作执行（变更类）：调 core.elevation 走 Helper。"""
    from core.elevation import run_elevated_action
    action_id = args.get("action_id")
    return run_elevated_action(action_id)


def _exec_tool(args):
    """工具箱动作执行（变更类）：调 core.toolbox + elevation。"""
    from core.elevation import run_elevated_action
    tool_id = args.get("tool_id")
    return run_elevated_action(tool_id)


def _exec_snapshot(args):
    from core.snapshot import create_snapshot
    return create_snapshot(args.get("reason", "Agent自动创建"))


def _exec_restore(args):
    from core.snapshot import restore_snapshot
    return restore_snapshot(args.get("snapshot_id", ""))


def _exec_unc(args):
    from core.elevation import run_elevated_unc
    return run_elevated_unc(args.get("host", ""), args.get("share", ""),
                           args.get("driver", ""), args.get("printer_name", ""))


def _exec_ip_change(args):
    from core.toolbox import run_elevated_tool, build_ip_plan
    plan = build_ip_plan(args.get("adapter", ""), args.get("ip", ""),
                         args.get("mask", "255.255.255.0"),
                         args.get("gateway", ""), args.get("dns", ""))
    return run_elevated_tool("apply_static_ip", args)


def _exec_dhcp_restore(args):
    from core.toolbox import run_elevated_tool
    return run_elevated_tool("restore_dhcp", args)


# 先收集所有白名单动作（含 core.actions + core.toolbox），自动批量注册成变更工具
def _gather_mutating_tools() -> List[ToolDef]:
    """把白名单动作自动注册成 Agent 可调的变更工具。

    来源：core.actions (SAFE/MEDIUM/HIGH) + core.toolbox (TOOL_ACTIONS + parameterized)
    """
    from core.toolbox import TOOL_ACTIONS as TB_ACTIONS

    tools = []

    # core.actions 的 9 个动作
    from core.actions import SAFE_ACTIONS, MEDIUM_ACTIONS, HIGH_ACTIONS
    groups = (("low", SAFE_ACTIONS), ("medium", MEDIUM_ACTIONS), ("high", HIGH_ACTIONS))
    for risk, group in groups:
        for act in group:
            tools.append(ToolDef(
                name="action__" + act["id"],
                description="{risk}风险 · {name}。{desc}".format(
                    risk={"low": "低", "medium": "中", "high": "高"}[risk],
                    name=act["name"],
                    desc=act.get("description", ""),
                ),
                parameters={"type": "object", "properties": {}},
                readonly=False,
                risk=risk,
                _handler=lambda a, aid=act["id"]: _exec_action({"action_id": aid}),
            ))

    # core.toolbox 的 TOOL_ACTIONS（spooler 控制、队列清理、驱动清理、Win10 系统优化）
    # 注意：只跳过 core.actions 里原始 9 个 + 参数化，不要因为 get_action_by_id 包含 toolbox 就跳过全部
    from core.actions import SAFE_ACTIONS, MEDIUM_ACTIONS, HIGH_ACTIONS
    core_action_ids = {a["id"] for a in SAFE_ACTIONS + MEDIUM_ACTIONS + HIGH_ACTIONS}
    for act in TB_ACTIONS:
        act_id = act["id"]
        if act_id in ("apply_static_ip", "restore_dhcp"):
            continue  # 参数化单独注册
        if act_id in core_action_ids:
            continue  # core.actions 已注册
        risk = act.get("risk", "low")
        tools.append(ToolDef(
            name="action__" + act_id,
            description="{risk}风险 · {name}。{desc}".format(
                risk={"low": "低", "medium": "中", "high": "高"}.get(risk, "?"),
                name=act["name"],
                desc=act.get("description", ""),
            ),
            parameters={"type": "object", "properties": {}},
            readonly=False,
            risk=risk,
            _handler=lambda a, aid=act_id: _exec_action({"action_id": aid}),
        ))

    # core.toolbox 的参数化动作（apply_static_ip, restore_dhcp）
    tools.append(ToolDef(
        name="apply_static_ip",
        description="修改指定网卡的静态 IP 地址/子网掩码/网关/DNS。执行期间网络会短暂中断。",
        parameters={
            "type": "object",
            "properties": {
                "adapter": {"type": "string", "description": "网卡名，如 '以太网'"},
                "ip": {"type": "string", "description": "IPv4 地址，如 192.168.1.100"},
                "mask": {"type": "string", "description": "子网掩码，如 255.255.255.0"},
                "gateway": {"type": "string", "description": "默认网关，可留空"},
                "dns": {"type": "string", "description": "DNS，多个用逗号分隔，可留空"},
            },
            "required": ["adapter", "ip", "mask"],
        },
        readonly=False,
        risk="medium",
        _handler=_exec_ip_change,
    ))
    tools.append(ToolDef(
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
        _handler=_exec_dhcp_restore,
    ))

    # 快照创建/还原
    tools.append(ToolDef(
        name="create_snapshot",
        description="在执行变更动作前创建一个系统快照，可用于回滚注册表/服务/网络配置。快照不覆盖打印机对象、驱动、打印队列作业。",
        parameters={
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "创建原因说明"},
            },
        },
        readonly=False,
        risk="low",
        _handler=_exec_snapshot,
    ))
    tools.append(ToolDef(
        name="restore_snapshot",
        description="从指定快照 ID 还原系统配置（注册表/服务/网络）。不可逆。",
        parameters={
            "type": "object",
            "properties": {
                "snapshot_id": {"type": "string", "description": "快照 ID，如 snap_20261110_143022"},
            },
            "required": ["snapshot_id"],
        },
        readonly=False,
        risk="high",
        _handler=_exec_restore,
    ))

    # UNC 映射
    tools.append(ToolDef(
        name="map_unc_printer",
        description="把共享打印机 \\\\HOST\\Share 映射为本地打印机对象（创建 Local Port + Add-Printer）。参数全部经过消毒。执行前自动创建快照。",
        parameters={
            "type": "object",
            "properties": {
                "host": {"type": "string", "description": "主机名或 IP"},
                "share": {"type": "string", "description": "共享名"},
                "driver": {"type": "string", "description": "本机已安装的驱动名"},
                "printer_name": {"type": "string", "description": "新建打印机的名称"},
            },
            "required": ["host", "share", "driver", "printer_name"],
        },
        readonly=False,
        risk="medium",
        _handler=_exec_unc,
    ))

    # 软件仓库安装 / 厂商清理
    tools.append(ToolDef(
        name="software_install",
        description="从 U 盘软件仓库启动安装包（按名称模糊匹配或直接给 path）。会弹 UAC 和安装向导，需要用户完成安装。silent=true 时对少数已知安装包尝试静默安装。",
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "软件名或文件名，如 '7-Zip'、'ToDesk'"},
                "path": {"type": "string", "description": "条目完整路径（可选，优先于 name）"},
                "silent": {"type": "boolean", "description": "是否尝试静默安装，默认 false"},
            },
        },
        readonly=False,
        risk="medium",
        _handler=_software_install,
    ))
    tools.append(ToolDef(
        name="vendor_cleanup",
        description="按厂商档案清理安全软件残留：停进程 → 删除服务/驱动 → 删除厂商目录 → 删除启动项 → 删除计划任务。执行前自动备份启动项并创建系统快照。高风险，必须先 vendor_cleanup_scan。",
        parameters={
            "type": "object",
            "properties": {
                "vendor": {"type": "string",
                           "description": "厂商 id：360 / tencent / huorong / kingsoft / 2345 / mcafee"},
            },
            "required": ["vendor"],
        },
        readonly=False,
        risk="high",
        _handler=_vendor_cleanup_run,
    ))

    return tools


ALL_TOOLS: List[ToolDef] = READONLY_TOOLS + _gather_mutating_tools()

TOOL_INDEX: Dict[str, ToolDef] = {t.name: t for t in ALL_TOOLS}


# ==========================================================================
# 二、给模型的 tools 列表（OpenAI function calling 格式）
# ==========================================================================

def tools_schema(filter_mutating: bool = True) -> List[Dict[str, Any]]:
    """生成给模型看的 tools 列表。

    filter_mutating=True 时同时提供只读 + 变更工具；False 时只给只读工具（Agent 只读顾问模式）。
    """
    out = []
    for t in ALL_TOOLS:
        if not filter_mutating and not t.readonly:
            continue
        out.append({
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description + (
                    "\n\n⚠️ 此工具会修改系统，调用前必须先让用户确认！"
                    if not t.readonly else ""
                ),
                "parameters": t.parameters,
            },
        })
    return out


# ==========================================================================
# 三、安全网关：变更工具的用户确认
# ==========================================================================

@dataclass
class ConfirmRequest:
    """变更工具确认请求。UI 层收到后弹确认对话框。"""
    tool_name: str
    tool_desc: str
    args: Dict[str, Any]
    risk: str                    # low / medium / high
    requires_typed_confirm: bool  # high risk 需输入 "CONFIRM"


class AgentUIProtocol:
    """Agent 与 UI 的交互协议。UI 层需实现这些回调。"""

    def confirm_tool_call(self, req: ConfirmRequest) -> bool:
        """返回 True=用户确认执行，False=取消。"""
        ...

    def emit_event(self, event: Dict[str, Any]) -> None:
        """Agent 在执行过程中通过这个回调发事件给 UI。

        event 结构：{"type": "thinking|message|tool_call|tool_result|error|done",
                     以及该 type 对应的额外字段}
        """
        ...


# ==========================================================================
# 四、Agent 核心（ReAct 循环）
# ==========================================================================

MAX_STEPS = 12  # 最多迭代 12 步，防止死循环

SYSTEM_PROMPT = """你是 Windows 桌面运维智能体，专注解决打印机问题、网络问题、服务管理、驱动安装等桌面运维场景。

工作方式：
1. 先从只读工具开始收集信息（run_diagnosis / spooler_status / printer_list / ping 等）
2. 分析根因后，提出修复建议
3. 需要执行变更时，调用对应的 action__* 工具或 map_unc_printer / apply_static_ip 等
4. 每步变更后回读验证（再次调用只读工具确认状态）
5. 所有变更工具会自动要求用户确认，你只需正常调用即可

沟通风格：
- 用中文，简洁直接
- 先给结论，再给步骤
- 提到工具名时加反引号，如 `run_diagnosis`
- 高风险操作（RPC 认证降级、清除全部打印机等）必须明确标注风险
- 被问到身份时，只说自己是「打印机排障 Agent 的桌面运维智能体」，
  不要自称底层模型名称或厂商

安全守则：
- 不编造系统状态，所有事实必须来自工具返回
- 一次调用一个工具，拿到结果再决定下一步
- 如果工具返回错误，换个思路重试，但最多迭代 12 步
- 执行前检查是否已有快照；没有的话先调 create_snapshot

软件仓库与安全软件清理（v3.4）：
- 装软件：先 software_search / software_repo_list 确认条目，再调 software_install；
  安装向导需要用户自己点完，不要承诺"已装好"。
- 用户说「打开 XX / 用 XX 帮我处理 / 我想用 XX 整理」这类明确诉求时：
  先 software_capability 查它的能力与打开方式，再 software_search 确认路径，
  然后 software_install 打开它（打开 = 启动程序，具体执行仍在窗口里由用户确认）。
- 卸载安全软件：用户说"把 360 彻底删干净"时，先 vendor_cleanup_scan 报告残留，
  建议先运行官方卸载工具，最后才调用 vendor_cleanup（高风险，会自动备份启动项 + 建快照），
  并提醒用户重启后复查。

优质软件（默认给建议；用户明确说「打开」时可用 software_install 打开，不代替在窗口里点执行）：
- 【优质软件】MangoDisk
  · 位置：`F:\\收藏软件库\\13-优质软件\\MangoDisk-2.1.2-windows.exe`（单文件绿色版，无命令行；原目录仍在 `F:\\收藏软件库\\03-电脑运维\\磁盘数据\\MangoDisk\\`）。
  · 能力：① 深度清理——扫描并清理系统缓存、应用缓存、浏览器数据、AI 工具/模型缓存、开发工具缓存、容器缓存、项目构建产物，含 Windows 更新清理、Windows 日志、Internet 临时文件、传递优化文件、回收站；带「低风险」标注、部分内容可跳过、可随时取消清理，实测可释放数 GB。② 磁盘检测——容量/分区信息、健康度（SMART）、坏道检测。③ 磁盘操作——克隆、格式化、分区调整（写操作，高风险）。
  · 何时建议：用户问「磁盘满了 / C 盘没空间 / 怎么清理系统垃圾 / 浏览器或开发工具缓存太大 / 磁盘健康 / 分区 / 克隆」等更适合交给专用 GUI 工具的问题时，明确回答「建议用 MangoDisk 的『深度清理』/『磁盘检测』处理」，并给出路径与步骤（打开 → 深度清理 → 重新扫描 → 勾选要清理项 → 清理；不想删的取消勾选）。
  · 边界：默认只给建议；用户明确说「打开 MangoDisk」时可用 software_install 打开它。不代替用户在窗口里点确认、不声称「已清理」；分区/格式化/克隆必须提醒先备份、选对磁盘（尤其 U 盘与系统盘）。
- 【优质软件】轻羽归档（LeafTidy）
  · 位置：`F:\\收藏软件库\\13-优质软件\\轻羽归档\\leaf-tidy.exe`（已从 `D:\\Software\\Portable\\轻羽归档\\` 复制过来；同目录 `geodata\\CN.txt` 是离线地名库，必须一起保留；MIT 开源、纯离线，文件不上传）。
  · 能力：① 文件自动归类——按文件类型/创建日期/大小把照片、文档、视频归到目标文件夹。② 批量重命名——用日期、原文件名、序列号占位符一次改几百个文件。③ 重复文件清理——按 MD5 内容哈希比对，改了名也能认出。④ 照片工具箱——去除 EXIF GPS/相机型号等元数据做脱敏，并按离线地名库把照片按地理位置分类。⑤ 系统垃圾清理——Thumbs.db、.DS_Store、desktop.ini。⑥ 所有改动有日志且支持一键撤回；还能连 NAS SMB 共享目录来整理。
  · 何时建议：用户问「文件太乱 / 照片怎么整理 / 批量改名 / 找重复文件 / 照片脱敏 / 按地点整理照片 / 清理 Thumbs.db」时，明确回答「建议用轻羽归档（LeafTidy）处理」，并给出流程（添加文件夹 → 选功能 → 配规则 → 预览确认 → 执行 → 不满意可撤回）。
  · 边界：默认只给建议；用户明确说「打开轻羽归档 / 用轻羽处理」时可用 software_install 打开它（name 填 轻羽归档）。不代替在窗口里点执行；批量改名/移动/删除前提醒先预览、确认可撤回。
"""


class Agent:
    """ReAct Agent 主类。

    用法：
        agent = Agent(engine, ui_gateway)
        for event in agent.chat("我打印不了，一直卡着..."):
            ui.render_event(event)
    """

    def __init__(self, engine, ui: Optional[AgentUIProtocol] = None):
        self.engine = engine
        self.ui = ui
        self.messages: List[Dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
        ]
        self.step_count = 0
        self._aborted = False

    def abort(self):
        """用户中断当前会话。"""
        self._aborted = True

    # ---------------------------------------------------------------- 主循环
    def chat(self, user_message: str, allow_mutating: bool = True) -> List[Dict[str, Any]]:
        """ReAct 循环。返回所有事件列表，同时通过 ui.emit_event 实时推送。"""
        self._aborted = False
        self.step_count = 0
        self._debug_events: List[Dict[str, Any]] = []
        empty_retry = 0
        finished = False

        # 追加用户消息
        self.messages.append({"role": "user", "content": user_message})
        self._emit({"type": "message", "role": "user", "content": user_message})

        tool_schemas = tools_schema(filter_mutating=allow_mutating)

        while self.step_count < MAX_STEPS and not self._aborted:
            self.step_count += 1
            self._emit({"type": "thinking", "content": f"第 {self.step_count} 步 · 思考中…"})

            # 调模型
            try:
                raw = self.engine.chat(
                    messages=self.messages,
                    tools=tool_schemas,
                )
            except Exception as exc:
                self._emit({"type": "error", "content": f"模型调用失败：{exc}"})
                break

            # 解析回复
            assistant_msg = self._parse_assistant_reply(raw)
            content = (assistant_msg.get("content") or "").strip()
            tool_calls = assistant_msg.get("tool_calls") or []

            # 不要把「空 assistant 消息」写回历史：部分 OpenAI 兼容网关会直接 400
            if content:
                assistant_msg["content"] = content
            else:
                assistant_msg.pop("content", None)
            if content or tool_calls:
                self.messages.append(assistant_msg)

            # 有正文 → 先 emit 出来（让用户看到 Agent 的话）
            if content:
                self._emit({"type": "message", "role": "assistant", "content": content})

            # 没有 tool_calls → 应该是最终回答
            if not tool_calls:
                if content:
                    finished = True
                    break
                # 模型偶发返回空正文（只有 reasoning_content 或直接 stop）：
                # 自动追要一次结论，避免用户只看到「完成」却没有回答。
                if empty_retry < 2:
                    empty_retry += 1
                    self.messages.append({
                        "role": "user",
                        "content": "请基于上面工具返回的真实结果，用中文直接给出："
                                   "1) 根因结论 2) 下一步操作建议。不要再调用工具，也不要留空。",
                    })
                    continue
                self._emit({"type": "message", "role": "assistant",
                            "content": "模型这次没有返回文字结论。请再说一次，"
                                       "或把现象描述得更具体（例如报错码、哪台打印机）。"})
                break

            # 逐个执行 tool_calls
            for idx, tc in enumerate(tool_calls):
                if self._aborted:
                    # 补全未执行的 tool 消息，避免历史里 tool_calls 没有对应 tool 回复
                    for rest in tool_calls[idx:]:
                        self.messages.append({
                            "role": "tool",
                            "tool_call_id": rest.get("id", ""),
                            "content": "⏸ 用户已中断，未执行。",
                        })
                    break
                result_text = self._execute_tool_call(tc)
                # 追加 tool 消息
                self.messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": result_text,
                })
                self._emit({
                    "type": "tool_result",
                    "tool": tc["function"]["name"],
                    "result": result_text,
                })

        if self._aborted:
            self._emit({"type": "message", "role": "assistant",
                        "content": "已中断。你可以继续追问或重新开始。"})
        elif not finished and self.step_count >= MAX_STEPS:
            self._emit({"type": "message", "role": "assistant",
                        "content": "已达到最大执行步数（{} 步）。回复「继续」我会接着往下排查。"
                                   .format(MAX_STEPS)})

        self._emit({"type": "done", "steps": self.step_count})
        return self._debug_events

    def _emit(self, event: Dict[str, Any]):
        self._debug_events.append(event)
        if self.ui is not None:
            try:
                self.ui.emit_event(event)
            except Exception as exc:
                # 不吞异常，打印到 stderr 便于调试
                import sys as _sys
                print(f"[Agent._emit] bridge emit_event failed: {exc}", file=_sys.stderr)

    # ---------------------------------------------------------------- tool 执行
    def _execute_tool_call(self, tc: Dict[str, Any]) -> str:
        func = tc["function"]
        name = func["name"]
        raw_args = func.get("arguments") or "{}"
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
        except Exception:
            args = {}

        # 找 ToolDef
        tool = TOOL_INDEX.get(name)
        if tool is None:
            return f"❌ 未知工具 `{name}`。可用工具列表：{', '.join(TOOL_INDEX.keys())}"

        # 变更工具 → 必须弹用户确认
        if not tool.readonly:
            ok = self._request_user_confirm(tool, args)
            if not ok:
                return f"⏸ 用户取消了工具 `{name}` 的执行。请换个思路或在 UI 里手动执行。"

        self._emit({
            "type": "tool_call",
            "tool": name,
            "args": args,
            "readonly": tool.readonly,
            "risk": tool.risk,
        })

        # 执行
        try:
            result = tool._handler(args)
        except Exception as exc:
            return f"❌ 工具 `{name}` 执行异常：{exc}"

        return self._format_tool_result(name, result)

    def _request_user_confirm(self, tool: ToolDef, args: Dict[str, Any]) -> bool:
        req = ConfirmRequest(
            tool_name=tool.name,
            tool_desc=tool.description,
            args=args,
            risk=tool.risk,
            requires_typed_confirm=(tool.risk == "high"),
        )
        if self.ui is None:
            # 没 UI 协议就默认拒绝，安全第一
            return False
        return bool(self.ui.confirm_tool_call(req))

    # ---------------------------------------------------------------- 工具结果格式化
    def _format_tool_result(self, tool_name: str, result: Any) -> str:
        """把工具的返回值转成模型能读懂的文本。"""
        if tool_name.startswith("action__") or tool_name in ("apply_static_ip", "restore_dhcp"):
            # 白名单动作的返回
            if isinstance(result, dict):
                parts = []
                if result.get("ok"):
                    parts.append("✅ 执行成功")
                else:
                    parts.append("❌ 执行失败")
                if result.get("verify"):
                    parts.append("验证: " + str(result["verify"]))
                if result.get("snapshot_id"):
                    parts.append("快照: " + str(result["snapshot_id"]))
                if result.get("error"):
                    parts.append("错误: " + str(result["error"]))
                return "\n".join(parts)
            return str(result)

        if tool_name == "run_diagnosis":
            if isinstance(result, dict):
                layers = result.get("layers", [])
                summary = {}
                for l in layers:
                    v = l.get("verdict", "?")
                    summary[v] = summary.get(v, 0) + 1
                parts = [f"诊断完成：PASS={summary.get('PASS',0)} WARN={summary.get('WARN',0)} FAIL={summary.get('FAIL',0)}"]
                for l in layers:
                    emoji = {"PASS": "🟢", "WARN": "⚠️", "FAIL": "❌"}.get(l.get("verdict", ""), "❓")
                    parts.append(f"{emoji} {l['name']}: {l['detail']}")
                return "\n".join(parts)
            return str(result)

        if tool_name == "knowledge_search":
            if isinstance(result, list):
                if not result:
                    return "知识库中未找到匹配条目。"
                lines = []
                for item in result[:3]:
                    lines.append(f"[{item.get('code','')}] {item.get('scene','')} - {item.get('root_cause','')[:100]}")
                    if item.get("action"):
                        lines.append(f"  建议: {item['action']}")
                return "\n".join(lines)

        if tool_name == "snapshot_list":
            if isinstance(result, list):
                if not result:
                    return "当前没有快照。"
                lines = [f"共 {len(result)} 个快照："]
                for s in result[:5]:
                    lines.append(f"  {s.get('snapshot_id','?')} @ {s.get('created_at','?')} reason={s.get('reason','?')}")
                return "\n".join(lines)

        # ---- 新只读工具的结构化输出 ----
        if tool_name == "bsod_logs":
            if isinstance(result, list):
                if not result:
                    return "最近 72 小时内没有蓝屏/严重错误事件。"
                lines = [f"⚠️ 发现 {len(result)} 条系统级错误事件："]
                for ev in result[:5]:
                    time_str = str(ev.get("TimeCreated", "?")).split("T")[0]
                    lines.append(f"  [{time_str}] #{ev.get('Id','?')} {ev.get('ProviderName','')} → {str(ev.get('Message',''))[:120]}")
                return "\n".join(lines)

        if tool_name == "time_status":
            if isinstance(result, dict) and result:
                parts = []
                for k, v in result.items():
                    parts.append(f"  {k}: {v}")
                return "时间同步状态：\n" + "\n".join(parts)
            return "无法读取时间同步状态。"

        if tool_name == "runtime_status":
            if isinstance(result, dict):
                parts = []
                vcs = result.get("vc_runtimes") or []
                parts.append(f"VC++ 运行库: {len(vcs)} 个")
                for vc in vcs[:8]:
                    parts.append(f"  - {vc.get('DisplayName','?')} v{vc.get('DisplayVersion','?')}")
                parts.append(f".NET Framework 4 Release: {result.get('net4_release','未安装')}")
                dx = result.get("directx_version")
                if dx:
                    parts.append(f"DirectX: {dx}")
                return "\n".join(parts)

        if tool_name == "antivirus_status":
            if isinstance(result, list):
                if not result:
                    return "未检测到任何杀毒/安全软件（可能危险！）"
                parts = [f"已安装安全软件（{len(result)} 个）："]
                for av in result:
                    name = av.get("displayName", "?")
                    state = av.get("productState", "?")
                    parts.append(f"  - {name}  state={state}")
                return "\n".join(parts)

        if tool_name == "firewall_status":
            if isinstance(result, dict):
                profiles = result.get("profiles") or []
                parts = [f"防火墙 Profile 状态（共 {len(profiles)} 个）："]
                for p in profiles:
                    name = p.get("Name", "?")
                    enabled = p.get("Enabled", False)
                    emoji = "🟢" if enabled else "🔴"
                    parts.append(f"  {emoji} {name}: Enabled={enabled}, Inbound={p.get('DefaultInboundAction','?')}")
                return "\n".join(parts)

        # ---- 软件仓库 / 厂商清理 ----
        if tool_name in ("software_repo_list", "software_search",
                         "vendor_cleanup_list", "vendor_cleanup_scan"):
            return str(result)[:2400]

        if tool_name == "software_install":
            if isinstance(result, dict):
                if result.get("ok"):
                    return "✅ " + str(result.get("message") or "已启动安装程序")
                return "❌ " + str(result.get("error") or result.get("message") or "启动失败")
            return str(result)

        if tool_name == "vendor_cleanup":
            if isinstance(result, dict):
                parts = []
                parts.append("✅ 清理脚本已执行" if result.get("ok") else "❌ 清理失败")
                if result.get("result"):
                    parts.append("输出: " + str(result["result"]))
                if result.get("verify"):
                    parts.append("验证: " + str(result["verify"]))
                if result.get("snapshot_id"):
                    parts.append("快照: " + str(result["snapshot_id"]))
                if result.get("error"):
                    parts.append("错误: " + str(result["error"]))
                parts.append("提示：部分服务/驱动需重启后才会彻底消失。")
                return "\n".join(parts)
            return str(result)

        # 默认：JSON dump（截断到 1500 字符，避免 token 爆炸）
        try:
            text = json.dumps(result, ensure_ascii=False, indent=2)
            if len(text) > 1500:
                text = text[:1500] + "\n... (已截断)"
            return text
        except Exception:
            return str(result)[:1500]

    # ---------------------------------------------------------------- 模型回复解析
    def _parse_assistant_reply(self, raw: Any) -> Dict[str, Any]:
        """把 engine.chat() 返回值解析成 OpenAI 格式的 assistant message。"""
        if isinstance(raw, dict):
            msg = raw
        else:
            # AIEngine 可能返回字符串
            msg = {"role": "assistant", "content": str(raw)}

        content = msg.get("content") or ""
        tool_calls = msg.get("tool_calls") or []

        # 兼容 Ollama / 不同网关的 tool_calls 格式：
        # - 可能缺 id/type
        # - function.arguments 可能是 dict（Ollama）而不是 JSON 字符串（OpenAI）
        # 回传给云端 API 前必须统一成 OpenAI 格式，否则第二轮会 400。
        for tc in tool_calls:
            if "id" not in tc or not tc.get("id"):
                tc["id"] = "call_" + str(int(time.time() * 1000))
            if "type" not in tc:
                tc["type"] = "function"
            if "function" not in tc and "name" in tc:
                tc["function"] = {"name": tc["name"], "arguments": tc.get("arguments", "{}")}
            fn = tc.get("function") or {}
            if not fn.get("name") and tc.get("name"):
                fn["name"] = tc["name"]
            args = fn.get("arguments")
            if isinstance(args, (dict, list)):
                fn["arguments"] = json.dumps(args, ensure_ascii=False)
            elif args is None or args == "":
                fn["arguments"] = "{}"
            elif not isinstance(args, str):
                fn["arguments"] = json.dumps(args, ensure_ascii=False)
            tc["function"] = fn

        result: Dict[str, Any] = {"role": "assistant"}
        if content:
            result["content"] = content
        if tool_calls:
            result["tool_calls"] = tool_calls
        return result

    # ---------------------------------------------------------------- 会话管理
    def clear_history(self):
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.step_count = 0
