# -*- coding: utf-8 -*-
from typing import Dict, List, Any, Optional

SAFE_ACTIONS: List[Dict[str, Any]] = [
    {
        "id": "restart_spooler",
        "name": "重启 Print Spooler 服务",
        "risk": "low",
        "description": "停止并重新启动打印后台处理程序服务",
        "command": "Restart-Service Spooler -Force",
        "verify": "(Get-Service Spooler).Status",
        "verify_expected": "Running",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "clear_queue",
        "name": "清空打印队列",
        "risk": "low",
        "description": "删除所有卡住的打印作业",
        "command": "Get-PrintJob -ErrorAction SilentlyContinue | Remove-PrintJob -ErrorAction SilentlyContinue",
        "verify": "@(Get-PrintJob -ErrorAction SilentlyContinue).Count",
        "verify_expected": "0",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "clear_queue_and_restart",
        "name": "清队列 + 重启 Spooler",
        "risk": "low",
        "description": "先清空作业再重启 Spooler",
        "command": "Get-PrintJob -ErrorAction SilentlyContinue | Remove-PrintJob -ErrorAction SilentlyContinue; Restart-Service Spooler -Force",
        "verify": "(Get-Service Spooler).Status",
        "verify_expected": "Running",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "enable_discovery",
        "name": "启动网络发现服务",
        "risk": "low",
        "description": "启动发现相关服务",
        "command": "Set-Service FDResPub,fdPHost,SSDPSRV,upnphost -StartupType Manual -ErrorAction SilentlyContinue; Start-Service FDResPub,fdPHost,SSDPSRV,upnphost -ErrorAction SilentlyContinue",
        "verify": "@(Get-Service FDResPub,fdPHost,SSDPSRV,upnphost | Where-Object {$_.Status -eq 'Running'}).Count",
        "verify_expected": "4",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "enable_firewall_rules",
        "name": "启用文件和打印机共享防火墙规则",
        "risk": "low",
        "description": "启用中文组名防火墙规则",
        "command": "Get-NetFirewallRule -DisplayGroup '文件和打印机共享' -ErrorAction SilentlyContinue | Enable-NetFirewallRule -ErrorAction SilentlyContinue",
        "verify": "@(Get-NetFirewallRule -DisplayGroup '文件和打印机共享' | Where-Object {$_.Enabled -eq 'True'}).Count",
        "verify_expected_min": "1",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "set_network_private",
        "name": "网络改为专用",
        "risk": "low",
        "description": "网络配置改为 Private",
        "command": "Get-NetConnectionProfile -ErrorAction SilentlyContinue | Set-NetConnectionProfile -NetworkCategory Private -ErrorAction SilentlyContinue",
        "verify": (
            "$c = (Get-NetConnectionProfile -ErrorAction SilentlyContinue | Select-Object -First 1).NetworkCategory; "
            "if ($c -eq 'Private' -or $c -eq 1 -or $c -eq '专用') { 'Private' } else { [string]$c }"
        ),
        "verify_expected": "Private",
        "reversible": True,
        "requires_elevation": True,
    },
]

MEDIUM_ACTIONS: List[Dict[str, Any]] = [
    {
        "id": "clear_ghost_connections",
        "name": "清除 HKCU 残留打印机连接",
        "risk": "medium",
        "description": "删除 HKCU\\Printers\\Connections 残留",
        "command": "Remove-Item 'HKCU:\\Printers\\Connections\\*' -Recurse -Force -ErrorAction SilentlyContinue",
        "verify": "@(Get-ChildItem 'HKCU:\\Printers\\Connections' -ErrorAction SilentlyContinue).Count",
        "verify_expected": "0",
        "reversible": False,
        "requires_elevation": False,
    },
    {
        "id": "lan_share_full_fix",
        "name": "局域网共享一键修复",
        "risk": "medium",
        "description": (
            "一次性把共享链路拉通：LanmanServer/LanmanWorkstation 设为自动并启动，"
            "网络发现相关服务启动，当前网络改为专用，启用「网络发现」「文件和打印机共享」防火墙规则。"
        ),
        "command": (
            "Set-Service LanmanServer,LanmanWorkstation -StartupType Automatic -ErrorAction SilentlyContinue; "
            "Start-Service LanmanServer,LanmanWorkstation -ErrorAction SilentlyContinue; "
            "Set-Service FDResPub,fdPHost,SSDPSRV,upnphost -StartupType Manual -ErrorAction SilentlyContinue; "
            "Start-Service FDResPub,fdPHost,SSDPSRV,upnphost -ErrorAction SilentlyContinue; "
            "Get-NetConnectionProfile -ErrorAction SilentlyContinue | Set-NetConnectionProfile -NetworkCategory Private -ErrorAction SilentlyContinue; "
            "Get-NetFirewallRule -DisplayGroup '文件和打印机共享' -ErrorAction SilentlyContinue | Enable-NetFirewallRule -ErrorAction SilentlyContinue; "
            "Get-NetFirewallRule -DisplayGroup '网络发现' -ErrorAction SilentlyContinue | Enable-NetFirewallRule -ErrorAction SilentlyContinue"
        ),
        "verify": "@(Get-Service LanmanServer,LanmanWorkstation | Where-Object {$_.Status -eq 'Running'}).Count",
        "verify_expected_min": "1",
        "reversible": True,
        "requires_elevation": True,
    },
]

HIGH_ACTIONS: List[Dict[str, Any]] = [
    {
        "id": "set_rpc_auth_level",
        "name": "调整 RPC 认证等级（修复 0x11b）",
        "risk": "high",
        "description": "RpcAuthnLevelPrivacyEnabled=0",
        "command": "Set-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Print' -Name RpcAuthnLevelPrivacyEnabled -Value 0 -Type DWord -Force -ErrorAction SilentlyContinue",
        "verify": "(Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Print' -Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue).RpcAuthnLevelPrivacyEnabled",
        "verify_expected": "0",
        "security_impact": "降低 RPC 认证要求，仅建议临时使用",
        "reversible": True,
        "requires_elevation": True,
    },
]


def _tool_actions() -> List[Dict[str, Any]]:
    """工具箱动作（core/toolbox.py）延迟导入，避免与 collectors 形成导入环。"""
    try:
        from core.toolbox import TOOL_ACTIONS
        return TOOL_ACTIONS
    except Exception:
        return []


def get_action_by_id(action_id: str) -> Optional[Dict[str, Any]]:
    for group in (SAFE_ACTIONS, MEDIUM_ACTIONS, HIGH_ACTIONS, _tool_actions()):
        for a in group:
            if a["id"] == action_id:
                return a
    return None


def list_all_actions() -> List[Dict[str, Any]]:
    """全部动作（安全 + 中等 + 高危 + 工具箱），供 UI 渲染与白名单校验使用。"""
    return list(SAFE_ACTIONS) + list(MEDIUM_ACTIONS) + list(HIGH_ACTIONS) + list(_tool_actions())

