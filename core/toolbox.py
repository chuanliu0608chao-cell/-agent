# -*- coding: utf-8 -*-
"""实用工具箱内核（v3.1 新增）。

来源说明：本模块功能对照第三方「打印机共享维护工具.exe」的黑盒能力清单
（打印任务一键清除 / 清空所有打印机 / 卸载打印机驱动 / 局域网共享修复 /
 Spooler 服务控制 / IP 地址修改器 / 局域网查看 / Ping / 设备和打印机入口）
重写，全部按本项目既有的安全模型实现：

- 变更类动作一律进 TOOL_ACTIONS 白名单，由内核拼命令、Helper 提权执行、执行后回读验证；
- 界面层不得自拼任何 PowerShell；
- 参数化动作（IP 设置）走 run_elevated_tool()，参数在此处消毒后才落到命令行；
- 只读查询只采集、不改系统。

与 core/actions.py 的关系：TOOL_ACTIONS 结构完全一致，get_action_by_id() 会一并检索，
因此 elevated_helper.execute_action() 无需改动即可执行本模块的动作。
"""
import json
import os
import re
import subprocess
from typing import Any, Dict, List, Optional

from core.collectors import run_ps

# ==========================================================================
# 一、变更类动作白名单
# ==========================================================================
_SPOOL_DIR = r"$env:SystemRoot\System32\spool\PRINTERS"

TOOL_ACTIONS: List[Dict[str, Any]] = [
    {
        "id": "spooler_stop",
        "name": "停止 Print Spooler",
        "risk": "medium",
        "description": "停止后台处理服务；期间无法打印，用于卡死时先停下来看队列。",
        "command": "Stop-Service Spooler -Force -ErrorAction SilentlyContinue; "
                   "(Get-Service Spooler).Status",
        "verify": "(Get-Service Spooler).Status",
        "verify_expected": "Stopped",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "spooler_start",
        "name": "启动 Print Spooler",
        "risk": "low",
        "description": "启动后台处理服务，并回读运行状态。",
        "command": "Set-Service Spooler -StartupType Automatic -ErrorAction SilentlyContinue; "
                   "Start-Service Spooler -ErrorAction SilentlyContinue; "
                   "(Get-Service Spooler).Status",
        "verify": "(Get-Service Spooler).Status",
        "verify_expected": "Running",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "purge_spool_files",
        "name": "彻底清除打印后台文件",
        "risk": "medium",
        "description": "停止服务→清空 spool\\PRINTERS 下的 .SHD/.SPL 残留→再启动服务。"
                       "队列里未完成的作业会被永久丢弃。",
        "command": (
            "Stop-Service Spooler -Force -ErrorAction SilentlyContinue; "
            "Start-Sleep -Milliseconds 900; "
            "$d = Join-Path $env:SystemRoot 'System32\\spool\\PRINTERS'; "
            "if (Test-Path $d) { Get-ChildItem $d -Force -ErrorAction SilentlyContinue | "
            "Remove-Item -Force -Recurse -ErrorAction SilentlyContinue }; "
            "Start-Service Spooler -ErrorAction SilentlyContinue; "
            "Start-Sleep -Milliseconds 500; "
            "$n = 0; if (Test-Path $d) { $n = @(Get-ChildItem $d -Force -ErrorAction SilentlyContinue).Count }; "
            "$n"
        ),
        "verify": (
            "$d = Join-Path $env:SystemRoot 'System32\\spool\\PRINTERS'; "
            "if (Test-Path $d) { @(Get-ChildItem $d -Force -ErrorAction SilentlyContinue).Count } else { 0 }"
        ),
        "verify_expected": "0",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "clear_all_printers",
        "name": "清空所有打印机对象（自动先备份）",
        "risk": "high",
        "description": "先导出本机打印机清单（名称/驱动/端口/共享）到 "
                       "%LOCALAPPDATA%\\PrinterAgent\\backup，再删除全部打印机对象；"
                       "驱动与端口保留。误删可用「从备份还原打印机」找回。",
        "command": (
            "$bk = Join-Path $env:LOCALAPPDATA 'PrinterAgent\\backup'; "
            "New-Item -ItemType Directory -Force -Path $bk | Out-Null; "
            "$f = Join-Path $bk ('printers_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.json'); "
            "Get-Printer -ErrorAction SilentlyContinue | Select-Object Name,DriverName,PortName,Shared,ShareName | "
            "ConvertTo-Json -Depth 3 | Set-Content -Path $f -Encoding UTF8 -ErrorAction SilentlyContinue; "
            "$names = @(Get-Printer -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name); "
            "$before = $names.Count; "
            "foreach ($n in $names) { Remove-Printer -Name $n -ErrorAction SilentlyContinue }; "
            "\"$before,$(@(Get-Printer -ErrorAction SilentlyContinue).Count),\" + $f.Name"
        ),
        "verify": "@(Get-Printer -ErrorAction SilentlyContinue).Count",
        "verify_expected": "0",
        "reversible": True,
        "requires_elevation": True,
        "security_impact": "删除打印机对象本身不涉及安全基线，但会中断该机所有打印通道；清单已自动备份，可还原",
    },
    {
        "id": "restore_printers",
        "name": "从备份还原打印机",
        "risk": "medium",
        "description": "读取最近一次备份的打印机清单，按原驱动与端口重建打印机对象；"
                       "同名的跳过，驱动缺失的跳过并计数。",
        "command": (
            "$bk = Join-Path $env:LOCALAPPDATA 'PrinterAgent\\backup'; "
            "$f = Get-ChildItem $bk -Filter 'printers_*.json' -ErrorAction SilentlyContinue | "
            "Sort-Object LastWriteTime -Descending | Select-Object -First 1; "
            "if (-not $f) { 'NO_BACKUP' } else { "
            "$list = @(Get-Content $f.FullName -Raw -Encoding UTF8 | ConvertFrom-Json); "
            "$ok = 0; $skip = 0; "
            "foreach ($p in $list) { "
            "if (Get-Printer -Name $p.Name -ErrorAction SilentlyContinue) { continue } "
            "try { Add-Printer -Name $p.Name -DriverName $p.DriverName -PortName $p.PortName -ErrorAction Stop; $ok++ } "
            "catch { $skip++ } }; "
            "\"RESTORED=$ok SKIPPED=$skip FROM=\" + $f.Name }"
        ),
        "verify": "@(Get-Printer -ErrorAction SilentlyContinue).Count",
        "verify_expected_min": "1",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "clear_printer_connections",
        "name": "删除网络打印机连接",
        "risk": "medium",
        "description": "只删除 \\\\主机\\共享名 形式的网络打印机连接，保留本地打印机。",
        "command": (
            "$conns = @(Get-Printer -ErrorAction SilentlyContinue | Where-Object { $_.Name -like '\\\\*' }); "
            "foreach ($c in $conns) { Remove-Printer -Name $c.Name -ErrorAction SilentlyContinue }; "
            "@(Get-Printer -ErrorAction SilentlyContinue | Where-Object { $_.Name -like '\\\\*' }).Count"
        ),
        "verify": "@(Get-Printer -ErrorAction SilentlyContinue | Where-Object { $_.Name -like '\\\\*' }).Count",
        "verify_expected": "0",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "remove_thirdparty_drivers",
        "name": "卸载第三方打印驱动",
        "risk": "high",
        "description": "删除非微软内置的打印驱动（保留 Microsoft/Generic/Universal/PDF/XPS/Fax）。"
                       "被驱动占用的打印机需先删除。",
        "command": (
            "$keep = 'Microsoft|Generic|Universal|PDF|XPS|OneNote|Fax|Remote Desktop|Send To'; "
            "$drv = @(Get-PrinterDriver -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch $keep }); "
            "foreach ($d in $drv) { Remove-PrinterDriver -Name $d.Name -ErrorAction SilentlyContinue }; "
            "@(Get-PrinterDriver -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch $keep }).Count"
        ),
        "verify": (
            "$keep = 'Microsoft|Generic|Universal|PDF|XPS|OneNote|Fax|Remote Desktop|Send To'; "
            "@(Get-PrinterDriver -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch $keep }).Count"
        ),
        "verify_expected": "0",
        "reversible": False,
        "requires_elevation": True,
        "security_impact": "驱动被删除后需重新安装，原厂驱动包请提前备份",
    },
    {
        "id": "fix_error_709",
        "name": "修复打印共享报错 0x709",
        "risk": "medium",
        "description": "先导出 HKCU 打印配置到 %TEMP%\\pa_win709_backup.reg 做备份，"
                       "再清除默认打印机 Device 残留并重启服务。可回滚（reg import 备份文件）。",
        "command": (
            "reg export \"HKCU\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Windows\" "
            "\"$env:TEMP\\pa_win709_backup.reg\" /y | Out-Null; "
            "Remove-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Windows' "
            "-Name 'Device' -Force -ErrorAction SilentlyContinue; "
            "Restart-Service Spooler -Force -ErrorAction SilentlyContinue; "
            "if (Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Windows' "
            "-Name 'Device' -ErrorAction SilentlyContinue) { 'residual' } else { 'clean' }"
        ),
        "verify": (
            "if (Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Windows' "
            "-Name 'Device' -ErrorAction SilentlyContinue) { 'residual' } else { 'clean' }"
        ),
        "verify_expected": "clean",
        "reversible": True,
        "requires_elevation": True,
        "note": "备份路径：%TEMP%\\pa_win709_backup.reg",
    },
    {
        "id": "fix_error_11b",
        "name": "修复打印共享报错 0x11b",
        "risk": "high",
        "description": "同时写「实际生效点」SYSTEM\\CurrentControlSet\\Control\\Print 与「策略优先点」"
                       "SOFTWARE\\Policies\\Microsoft\\Windows NT\\Printers\\RPC，两处都为 0 才算成功；"
                       "只改其中一处是 0x11b 反复修不好的常见原因。",
        "command": (
            "$ps = @('HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Print', "
            "'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows NT\\Printers\\RPC'); "
            "foreach ($p in $ps) { New-Item -Path $p -Force | Out-Null; "
            "Set-ItemProperty -Path $p -Name RpcAuthnLevelPrivacyEnabled -Value 0 -Type DWord -Force -ErrorAction SilentlyContinue }; "
            "Restart-Service Spooler -Force -ErrorAction SilentlyContinue; "
            "$a = (Get-ItemProperty -Path $ps[0] -Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue).RpcAuthnLevelPrivacyEnabled; "
            "$b = (Get-ItemProperty -Path $ps[1] -Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue).RpcAuthnLevelPrivacyEnabled; "
            "\"$a,$b\""
        ),
        "verify": (
            "$ps = @('HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Print', "
            "'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows NT\\Printers\\RPC'); "
            "$a = (Get-ItemProperty -Path $ps[0] -Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue).RpcAuthnLevelPrivacyEnabled; "
            "$b = (Get-ItemProperty -Path $ps[1] -Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue).RpcAuthnLevelPrivacyEnabled; "
            "\"$a,$b\""
        ),
        "verify_expected": "0,0",
        "reversible": True,
        "requires_elevation": True,
        "security_impact": "降低 RPC 认证要求，排障后建议改回 1",
    },
    {
        "id": "enable_pdf_printer",
        "name": "启用 Microsoft Print to PDF",
        "risk": "medium",
        "description": "启用 Windows 自带 PDF 虚拟打印机；已存在时只做修复，不重复创建。",
        "command": (
            "Enable-WindowsOptionalFeature -Online -FeatureName Printing-PrintToPDFServices-Features "
            "-All -NoRestart -ErrorAction SilentlyContinue | Out-Null; "
            "Add-PrinterDriver -Name 'Microsoft Print To PDF' -ErrorAction SilentlyContinue; "
            "if (-not (Get-Printer -Name 'Microsoft Print to PDF' -ErrorAction SilentlyContinue)) { "
            "Add-Printer -Name 'Microsoft Print to PDF' -DriverName 'Microsoft Print To PDF' "
            "-PortName 'PORTPROMPT:' -ErrorAction SilentlyContinue }; "
            "@(Get-Printer -Name 'Microsoft Print to PDF' -ErrorAction SilentlyContinue).Count"
        ),
        "verify": "@(Get-Printer -Name 'Microsoft Print to PDF' -ErrorAction SilentlyContinue).Count",
        "verify_expected_min": "1",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "share_printer",
        "name": "共享指定打印机",
        "risk": "medium",
        "description": "把已安装的打印机设为共享，并确保 LanmanServer 与共享防火墙规则可用。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "pause_windows_update",
        "name": "暂停 Windows 自动更新",
        "risk": "medium",
        "description": "按 1-35 天暂停功能更新与质量更新；到期由 Windows 自动恢复。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "resume_windows_update",
        "name": "恢复 Windows 自动更新",
        "risk": "low",
        "description": "清除暂停标记，立即恢复自动更新。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "remove_print_driver_package",
        "name": "卸载残留打印驱动包",
        "risk": "high",
        "description": "用 pnputil /delete-driver 删除单个 oemXX.inf 驱动程序包；"
                       "发布名称在 build_tool_payload 内正则校验，逐条确认执行，禁止批量。",
        "command": "",
        "verify": "",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "export_driver_package",
        "name": "导出驱动包（L1）",
        "risk": "medium",
        "description": "用 pnputil /export-driver 把当前打印机用到的 oemXX.inf 导出到独立子目录；"
                       "由主程序打包为 zip。只导出本机已安装的 OEM 驱动。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "import_driver_package",
        "name": "安装驱动包（L1）",
        "risk": "high",
        "description": "用 pnputil /add-driver 安装包内 INF；签名与相对路径由主程序在调用前校验，"
                       "逐包确认执行，不自动创建打印机。",
        "command": "",
        "verify": "",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "share_scan_folder",
        "name": "共享扫描文件夹（SMB）",
        "risk": "medium",
        "description": "把本机文件夹发布为 SMB 共享，供扫描件回传；授权 BUILTIN\\Users 更改权限。"
                       "若同名共享已存在会先移除再重建。命令由内核统一拼装，界面只传参数。",
        "command": "",
        "verify": "Get-SmbShare 回读共享名",
        "reversible": True,
        "requires_elevation": True,
        "security_impact": "对外暴露共享，仅授权 BUILTIN\\Users；确认网络位置后再执行",
    },
    {
        "id": "unshare_scan_folder",
        "name": "取消共享扫描文件夹",
        "risk": "low",
        "description": "移除此前创建的 SMB 共享（Remove-SmbShare）；共享不存在时按成功处理。",
        "command": "",
        "verify": "Get-SmbShare 计数应为 0",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "client_raw_printer_add",
        "name": "添加打印服务器 RAW 队列（TCP/IP 9100）",
        "risk": "medium",
        "description": "为打印服务器标准 RAW 端口创建本机打印队列：Standard TCP/IP Port + 本机已有驱动，"
                       "不写驱动、不改服务端。端口名 PA-<host>-<port>，同名端口/队列已存在则复用。",
        "command": "",
        "verify": "Get-Printer 回读 PortName 应为 PA-<host>-<port>",
        "reversible": True,
        "requires_elevation": True,
        "security_impact": "仅在本机新增打印队列与端口，可随时用 remove 动作删除",
    },
    {
        "id": "client_raw_printer_remove",
        "name": "删除打印服务器 RAW 队列",
        "risk": "medium",
        "description": "删除本机创建的 PA-* 打印队列及其 TCP/IP 端口；只影响本机队列对象。",
        "command": "",
        "verify": "Get-Printer 计数应为 0",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "set_classic_context_menu",
        "name": "切换 Win11 右键菜单（经典/新版）",
        "risk": "low",
        "description": "通过 HKCU 注册表 CLSID {86ca1aa0-34aa-4e8b-a509-50c905bae2a2} 切换"
                       "经典右键菜单或 Windows 11 新版右键菜单，完成后自动重启 explorer.exe。"
                       "只影响当前用户，随时可切回。",
        "command": "",
        "verify": "Test-Path 回读 InprocServer32 子键",
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "schedule_shutdown",
        "name": "定时关机",
        "risk": "medium",
        "description": "安排本机在 1-1440 分钟后自动关机（shutdown /s /t）。"
                       "已设置后可用「取消定时关机」撤销（shutdown /a）。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "cancel_shutdown",
        "name": "取消定时关机",
        "risk": "low",
        "description": "撤销已安排的定时关机（shutdown /a）；没有已安排的关机时按提示处理。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "detect_windows_version",
        "name": "检测 Windows 版本",
        "risk": "low",
        "description": "只读采集操作系统名称、构建号、版本号，用于判定 Win7/Win10/Win11 并推荐差异化修复动作。",
        "command": (
            "$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue; "
            "[ordered]@{ caption=$os.Caption; version=$os.Version; build=$os.BuildNumber; "
            "product_type=$os.ProductType; arch=$os.OSArchitecture } | ConvertTo-Json -Compress"
        ),
        "verify": "$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue; $os.Caption",
        "verify_expected": "",
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "pause_windows_update_prolonged",
        "name": "长期暂停 Windows 自动更新（35 天）",
        "risk": "medium",
        "description": "将 Windows Update 暂停标记延至最长 35 天，修复完成后防止系统更新重置共享设置。到期自动恢复。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "replace_print_service_file",
        "name": "替换打印服务依赖文件（最后手段）",
        "risk": "high",
        "description": "根据系统版本，用指定的可信版本替换本机打印服务关键文件（如 spoolsv.exe、printfilterpipelinesvc.exe 等）。替换前自动备份原文件，支持从备份还原。仅在常规修复无效且用户明确确认时使用。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
        "security_impact": "替换系统级打印服务文件，操作不当可能导致打印服务无法启动；必须先备份，且只能替换白名单内的文件",
    },
    {
        "id": "restore_print_service_file",
        "name": "还原打印服务文件备份",
        "risk": "high",
        "description": "把之前由 replace_print_service_file 备份的原文件还原，撤销替换操作。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
]

TOOL_ACTION_INDEX = {a["id"]: a for a in TOOL_ACTIONS}


def get_tool_action(action_id: str) -> Optional[Dict[str, Any]]:
    return TOOL_ACTION_INDEX.get(action_id)


def tool_groups() -> List[Dict[str, Any]]:
    """按风险分组，供界面渲染。"""
    groups = [("low", "低风险"), ("medium", "中风险"), ("high", "高风险")]
    out = []
    for key, title in groups:
        items = [a for a in TOOL_ACTIONS
                 if a.get("risk") == key and str(a.get("command") or "").strip()]
        if items:
            out.append({"key": key, "title": title, "items": items})
    return out


# ==========================================================================
# 二、只读查询（不改系统）
# ==========================================================================
def _json(cmd: str, timeout: int = 40) -> Any:
    raw = run_ps(cmd, timeout)
    if not raw or raw.startswith("[采集失败]"):
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def _as_list(value: Any) -> List[Dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def printers() -> List[Dict[str, Any]]:
    cmd = ("Get-Printer -ErrorAction SilentlyContinue | "
           "Select-Object Name,DriverName,PortName,Shared,ShareName,PrinterStatus,Type | "
           "ConvertTo-Json -Depth 3 -Compress")
    return _as_list(_json(cmd))


def ports() -> List[Dict[str, Any]]:
    cmd = ("Get-PrinterPort -ErrorAction SilentlyContinue | "
           "Select-Object Name,Description,PrinterHostAddress,PortNumber | "
           "ConvertTo-Json -Depth 3 -Compress")
    return _as_list(_json(cmd))


def drivers() -> List[Dict[str, Any]]:
    cmd = ("Get-PrinterDriver -ErrorAction SilentlyContinue | "
           "Select-Object Name,Manufacturer,DriverVersion,PrinterEnvironment | "
           "ConvertTo-Json -Depth 3 -Compress")
    return _as_list(_json(cmd))


def jobs() -> List[Dict[str, Any]]:
    cmd = ("$r = @(Get-Printer -ErrorAction SilentlyContinue | ForEach-Object { "
           "$n = $_.Name; Get-PrintJob -PrinterName $n -ErrorAction SilentlyContinue | "
           "Select-Object @{n='Printer';e={$n}},Id,DocumentName,JobStatus,SubmittedTime,Size }); "
           "$r | ConvertTo-Json -Depth 3 -Compress")
    return _as_list(_json(cmd))


def spooler() -> Dict[str, Any]:
    cmd = ("$s = Get-Service Spooler -ErrorAction SilentlyContinue; "
           "$c = Get-CimInstance Win32_Service -Filter \"Name='Spooler'\" -ErrorAction SilentlyContinue; "
           "$d = Join-Path $env:SystemRoot 'System32\\spool\\PRINTERS'; "
           "$n = 0; if (Test-Path $d) { $n = @(Get-ChildItem $d -Force -ErrorAction SilentlyContinue).Count }; "
           "[ordered]@{ status=[string]$s.Status; start=[string]$s.StartType; "
           "pid=[int]$c.ProcessId; spool_files=$n } | ConvertTo-Json -Compress")
    data = _json(cmd, 20)
    return data if isinstance(data, dict) else {}


def adapters() -> List[Dict[str, Any]]:
    """列出全部网卡（已连接的排前面），供 IP 修改器选择。"""
    cmd = ("Get-NetAdapter -ErrorAction SilentlyContinue | "
           "Sort-Object @{Expression = { if ($_.Status -eq 'Up') { 0 } else { 1 } }} | "
           "Select-Object Name,InterfaceDescription,ifIndex,LinkSpeed,Status | "
           "ConvertTo-Json -Depth 3 -Compress")
    return _as_list(_json(cmd))


def ip_config() -> List[Dict[str, Any]]:
    cmd = ("$r = @(Get-NetIPConfiguration -ErrorAction SilentlyContinue | ForEach-Object { "
           "[ordered]@{ alias=[string]$_.InterfaceAlias; "
           "ipv4=((@($_.IPv4Address) | ForEach-Object { \"$($_.IPAddress)/$($_.PrefixLength)\" }) -join ', '); "
           "gateway=((@($_.IPv4DefaultGateway) | ForEach-Object { $_.NextHop }) -join ', '); "
           "dns=((@($_.DNSServer) | Where-Object { $_.AddressFamily -eq 2 } | ForEach-Object { $_.ServerAddresses }) -join ', ') } }); "
           "$r | ConvertTo-Json -Depth 4 -Compress")
    return _as_list(_json(cmd))


def shares() -> List[Dict[str, Any]]:
    cmd = ("Get-SmbShare -ErrorAction SilentlyContinue | "
           "Select-Object Name,Path,Description,Special | ConvertTo-Json -Depth 3 -Compress")
    return _as_list(_json(cmd))


def neighbors() -> List[Dict[str, Any]]:
    cmd = ("Get-NetNeighbor -AddressFamily IPv4 -ErrorAction SilentlyContinue | "
           "Where-Object { $_.IPAddress -notlike '224.*' -and $_.IPAddress -notlike '255.*' -and "
           "$_.State -ne 'Unreachable' } | "
           "Select-Object IPAddress,LinkLayerAddress,State,InterfaceAlias | "
           "ConvertTo-Json -Depth 3 -Compress")
    return _as_list(_json(cmd))


def scan_lan(prefix: str, timeout_ms: int = 350) -> List[str]:
    """并发 ping 一个 /24 网段，返回存活 IP。prefix 形如 192.168.110."""
    if not re.match(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.$", prefix or ""):
        raise ValueError("网段格式必须形如 192.168.1.")
    cmd = (
        "$tasks = @(); "
        "foreach ($i in 1..254) { $ip = '" + prefix + "' + $i; "
        "$p = New-Object System.Net.NetworkInformation.Ping; "
        "$tasks += [pscustomobject]@{ ip = $ip; t = $p.SendPingAsync($ip, " + str(int(timeout_ms)) + ") } }; "
        "$alive = @(); "
        "foreach ($x in $tasks) { try { if ($x.t.Result.Status -eq 'Success') { $alive += $x.ip } } catch {} }; "
        "$alive | ConvertTo-Json -Compress"
    )
    data = _json(cmd, 45)
    if isinstance(data, list):
        return [str(x) for x in data]
    if isinstance(data, str) and data:
        return [data]
    return []


def ping_host(host: str = "", count: int = 4) -> str:
    host = (host or "").strip()
    if not host:
        raise ValueError("请填写要 Ping 的主机或 IP")
    if not re.match(r"^[A-Za-z0-9\.\-_]{1,64}$", host):
        raise ValueError("主机名只允许字母、数字、点、连字符与下划线")
    count = max(1, min(10, int(count or 4)))
    cmd = "ping -n {} {} | Out-String -Width 200".format(count, host)
    return run_ps(cmd, timeout=30)


def lan_hosts(prefix: str, timeout_ms: int = 600, with_shares: bool = True,
              max_shares: int = 12) -> List[Dict[str, Any]]:
    """扫描 /24 网段并补充主机名、MAC 与共享名（只读，不写系统）。

    对照 LanSee 的能力：存活 IP 复用 scan_lan；主机名用 DNS 异步反查（900ms 超时）；
    MAC 复用 neighbors()；共享名用 CIM Win32_Share（最多 max_shares 台，失败留空不阻塞）。
    """
    alive = scan_lan(prefix, timeout_ms=timeout_ms)
    ips = [str(ip) for ip in alive if re.match(r"^\d{1,3}(\.\d{1,3}){3}$", str(ip))]
    if not ips:
        return []
    ips = ips[:32]
    limit = max(0, min(24, int(max_shares))) if with_shares else 0
    quoted = ", ".join("'{}'".format(ip) for ip in ips)
    cmd = (
        "$ips = @(" + quoted + "); "
        "$tasks = @(); "
        "foreach ($ip in $ips) { $tasks += [pscustomobject]@{ ip = $ip; "
        "t = [System.Net.Dns]::GetHostEntryAsync($ip) } }; "
        "$rows = @(); "
        "foreach ($x in $tasks) { $h = ''; "
        "try { if ($x.t.Wait(900)) { $h = [string]$x.t.Result.HostName } } catch { }; "
        "if ($h -eq $x.ip) { $h = '' }; "
        "$rows += [pscustomobject]@{ ip = $x.ip; hostname = $h; shares = @() } }; "
        "$tried = 0; "
        "foreach ($r in $rows) { "
        "if ($r.hostname -and $tried -lt " + str(limit) + ") { $tried++; "
        "try { $r.shares = @(Get-CimInstance Win32_Share -ComputerName $r.ip "
        "-OperationTimeoutSec 2 -ErrorAction Stop | "
        "Where-Object { $_.Name -notlike '*$' } | ForEach-Object { [string]$_.Name }) } catch { } } }; "
        "$rows | ConvertTo-Json -Depth 4 -Compress"
    )
    rows = _as_list(_json(cmd, 60))
    mac_map: Dict[str, str] = {}
    try:
        for item in neighbors():
            ip = str(item.get("IPAddress") or "").strip()
            mac = str(item.get("LinkLayerAddress") or "").strip()
            if ip and mac:
                mac_map[ip] = mac
    except Exception:
        mac_map = {}
    out: List[Dict[str, Any]] = []
    for row in rows:
        ip = str(row.get("ip") or "").strip()
        if not ip:
            continue
        shares = row.get("shares")
        if isinstance(shares, str):
            shares = [shares]
        elif not isinstance(shares, list):
            shares = []
        out.append({
            "ip": ip,
            "hostname": str(row.get("hostname") or "").strip(),
            "mac": mac_map.get(ip, ""),
            "shares": [str(s) for s in shares if s],
        })
    return out


def _strip_bom(text: str) -> str:
    if text and text[0] == "\ufeff":
        return text[1:]
    return text


def wifi_profiles() -> List[Dict[str, Any]]:
    """列出已保存的 WLAN 配置文件（只读：netsh wlan show profiles）。"""
    raw = run_ps(
        "$out = netsh wlan show profiles | Out-String; "
        "foreach ($line in ($out -split \"`r?`n\")) { "
        "if ($line -match ':\\s*(\\S.+)$') { $Matches[1].Trim() } }",
        timeout=25,
    )
    if not raw or raw.startswith("[采集失败]"):
        return []
    seen = set()
    items: List[Dict[str, Any]] = []
    for line in _strip_bom(raw).splitlines():
        name = line.strip()
        if name and name not in seen:
            seen.add(name)
            items.append({"name": name})
    return items


def wifi_profile_key(profile: str) -> Dict[str, Any]:
    """读取指定 WLAN 配置文件的明文密码（netsh show profile keyclear，只读）。"""
    profile = (profile or "").strip()
    if not profile or any(ch in profile for ch in "\\/:*?\"<>|"):
        raise ValueError("配置文件名不合法")
    name_q = _ps_single_quote(profile)
    raw = run_ps(
        "(netsh wlan show profile name={n} keyclear | Out-String)".format(n=name_q),
        timeout=25,
    )
    raw = _strip_bom(raw)
    if not raw or raw.startswith("[采集失败]"):
        return {"ok": False, "error": "读取失败，可能未保存过该配置"}
    key = ""
    auth = ""
    in_section = False
    for line in raw.splitlines():
        stripped = line.strip()
        if "安全类型" in stripped or stripped.lower().startswith("auth"):
            in_section = "auth"
            continue
        if stripped.lower().startswith("key content") or "密钥内容" in stripped:
            in_section = "key"
            continue
        if in_section and stripped:
            if in_section == "key":
                key = stripped
                in_section = False
            elif in_section == "auth":
                auth = stripped
                in_section = False
    return {"ok": True, "profile": profile, "key": key, "auth": auth}


def activation_status() -> Dict[str, Any]:
    """Windows 激活状态（slmgr /xpr /dli，只读）。"""
    raw = run_ps(
        "$a = & slmgr.vbs /xpr 2>&1 | Out-String; "
        "$b = & slmgr.vbs /dli 2>&1 | Out-String; "
        "[ordered]@{ xpr=$a; dli=$b } | ConvertTo-Json -Compress",
        timeout=30,
    )
    data = _json(raw, 35)
    if not isinstance(data, dict):
        return {"ok": False, "error": "采集失败", "xpr": "", "dli": ""}
    return {"ok": True, "xpr": str(data.get("xpr") or "").strip(),
            "dli": str(data.get("dli") or "").strip()}


def classic_menu_state() -> Dict[str, Any]:
    """Win11 右键菜单模式（只读检测）：classic=经典，modern=新版。"""
    raw = run_ps(
        "$key = 'HKCU:\\Software\\Classes\\CLSID\\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}'; "
        "if (Test-Path $key) { 'exists' } else { 'absent' }",
        timeout=15,
    )
    mode = "modern"
    if raw and "exists" in raw:
        mode = "classic"
    return {"ok": True, "mode": mode,
            "note": "classic=经典右键菜单；modern=Windows 11 新版右键菜单"}


def default_prefix() -> str:
    """从当前 IPv4 地址推导 /24 前缀；取不到就回退 192.168.1."""
    for row in ip_config():
        m = re.match(r"^(\d{1,3}\.\d{1,3}\.\d{1,3})\.\d{1,3}", str(row.get("ipv4") or ""))
        if m:
            return m.group(1) + "."
    return "192.168.1."


def gather_core() -> Dict[str, Any]:
    """第一梯队采集：只取 Spooler + 打印机 + 队列，约 1 秒内返回，先让页面出内容。

    驱动 / 网卡 / IP 由 gather(fast=False) 补齐——这些命令最慢（Get-PrinterDriver、
    Get-NetIPConfiguration 在部分机器上要 2-3 秒），不能挡着首屏。
    """
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$s = Get-Service Spooler; "
        "$c = Get-CimInstance Win32_Service -Filter \"Name='Spooler'\"; "
        "$d = Join-Path $env:SystemRoot 'System32\\spool\\PRINTERS'; "
        "$n = 0; if (Test-Path $d) { $n = @(Get-ChildItem $d -Force -ErrorAction SilentlyContinue).Count }; "
        "$pr = @(Get-Printer | Select-Object Name,DriverName,PortName,Shared,ShareName,PrinterStatus,Type); "
        "$jb = @(Get-Printer | ForEach-Object { $nm = $_.Name; "
        "Get-PrintJob -PrinterName $nm -ErrorAction SilentlyContinue | "
        "Select-Object @{n='Printer';e={$nm}},Id,DocumentName,JobStatus,SubmittedTime,Size }); "
        "[ordered]@{ spooler=[ordered]@{ status=[string]$s.Status; start=[string]$s.StartType; "
        "pid=[int]$c.ProcessId; spool_files=$n }; "
        "printers=$pr; jobs=$jb } | ConvertTo-Json -Depth 5 -Compress"
    )
    data = _json(cmd, 30)
    if not isinstance(data, dict):
        data = {}
    sp = data.get("spooler")
    return {
        "spooler": sp if isinstance(sp, dict) else {},
        "printers": _as_list(data.get("printers")),
        "jobs": _as_list(data.get("jobs")),
    }


def gather(fast: bool = False) -> Dict[str, Any]:
    """一次 PowerShell 收齐工具箱首页所需的全部只读数据。

    原来逐个函数调用要起 7 个 powershell 进程（约 6-10 秒），合并成一条脚本后
    只需 1 个进程，界面打开速度提升到 2 秒内。fast=True 时退化为只采第一梯队。
    """
    if fast:
        return gather_core()
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$s = Get-Service Spooler; "
        "$c = Get-CimInstance Win32_Service -Filter \"Name='Spooler'\"; "
        "$d = Join-Path $env:SystemRoot 'System32\\spool\\PRINTERS'; "
        "$n = 0; if (Test-Path $d) { $n = @(Get-ChildItem $d -Force -ErrorAction SilentlyContinue).Count }; "
        "$pr = @(Get-Printer | Select-Object Name,DriverName,PortName,Shared,ShareName,PrinterStatus,Type); "
        "$jb = @(Get-Printer | ForEach-Object { $nm = $_.Name; "
        "Get-PrintJob -PrinterName $nm -ErrorAction SilentlyContinue | "
        "Select-Object @{n='Printer';e={$nm}},Id,DocumentName,JobStatus,SubmittedTime,Size }); "
        "$dv = @(Get-PrinterDriver | Select-Object Name,Manufacturer,DriverVersion,PrinterEnvironment); "
        "$ad = @(Get-NetAdapter | "
        "Sort-Object @{Expression = { if ($_.Status -eq 'Up') { 0 } else { 1 } }} | "
        "Select-Object Name,InterfaceDescription,ifIndex,LinkSpeed,Status); "
        "$ip = @(Get-NetIPConfiguration | ForEach-Object { [ordered]@{ alias=[string]$_.InterfaceAlias; "
        "ipv4=((@($_.IPv4Address) | ForEach-Object { \"$($_.IPAddress)/$($_.PrefixLength)\" }) -join ', '); "
        "gateway=((@($_.IPv4DefaultGateway) | ForEach-Object { $_.NextHop }) -join ', '); "
        "dns=((@($_.DNSServer) | Where-Object { $_.AddressFamily -eq 2 } | ForEach-Object { $_.ServerAddresses }) -join ', ') } }); "
        "[ordered]@{ spooler=[ordered]@{ status=[string]$s.Status; start=[string]$s.StartType; "
        "pid=[int]$c.ProcessId; spool_files=$n }; "
        "printers=$pr; jobs=$jb; drivers=$dv; adapters=$ad; ip=$ip } | "
        "ConvertTo-Json -Depth 5 -Compress"
    )
    data = _json(cmd, 60)
    if not isinstance(data, dict):
        data = {}

    sp = data.get("spooler")
    result = {
        "spooler": sp if isinstance(sp, dict) else {},
        "printers": _as_list(data.get("printers")),
        "jobs": _as_list(data.get("jobs")),
        "drivers": _as_list(data.get("drivers")),
        "adapters": _as_list(data.get("adapters")),
        "ip": _as_list(data.get("ip")),
    }
    prefix = ""
    for row in result["ip"]:
        m = re.match(r"^(\d{1,3}\.\d{1,3}\.\d{1,3})\.\d{1,3}", str(row.get("ipv4") or ""))
        if m:
            prefix = m.group(1) + "."
            break
    result["prefix"] = prefix or "192.168.1."
    return result


# ==========================================================================
# 三、快捷入口（只打开系统面板，不做任何变更）
# ==========================================================================
PANELS = {
    "printers": ("设备和打印机", "control printers"),
    "devices": ("打印机管理控制台", "printmanagement.msc"),
    "network": ("网络连接", "ncpa.cpl"),
    "services": ("服务管理器", "services.msc"),
}


def open_panel(key: str) -> bool:
    item = PANELS.get(key)
    if not item:
        return False
    try:
        subprocess.Popen(item[1], shell=True, creationflags=0x08000000)
        return True
    except Exception:
        return False


# ==========================================================================
# 四、参数化动作（IP 地址修改 / 恢复 DHCP）
# ==========================================================================
_IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def _safe(value: str, label: str, pattern: Optional[str] = None) -> str:
    """参数消毒：白名单字符 + 长度上限，绝不让引号进入命令行。"""
    value = (value or "").strip()
    if not value:
        raise ValueError("{}不能为空".format(label))
    if len(value) > 64:
        raise ValueError("{}过长".format(label))
    if pattern and not re.match(pattern, value):
        raise ValueError("{}格式不正确：{}".format(label, value))
    if re.search(r"['\"`;|&\r\n]", value):
        raise ValueError("{}含非法字符".format(label))
    return value


def _prefix_len(mask: str) -> int:
    """点分掩码 → 前缀长度；掩码非法直接报错。"""
    if not _IP_RE.match(mask or ""):
        raise ValueError("子网掩码格式不正确")
    parts = [int(x) for x in mask.split(".")]
    bits = "".join(bin(p)[2:].zfill(8) for p in parts)
    if "01" in bits:
        raise ValueError("子网掩码不连续：{}".format(mask))
    return bits.count("1")


def build_ip_plan(adapter: str, ip: str, mask: str, gateway: str, dns: str) -> Dict[str, Any]:
    """消毒并生成一份可读的变更计划（界面先展示，用户确认后才执行）。"""
    adapter = _safe(adapter, "网卡名")
    ip = _safe(ip, "IP 地址", r"^\d{1,3}(\.\d{1,3}){3}$")
    mask = _safe(mask, "子网掩码", r"^\d{1,3}(\.\d{1,3}){3}$")
    gateway = (gateway or "").strip()
    if gateway:
        gateway = _safe(gateway, "默认网关", r"^\d{1,3}(\.\d{1,3}){3}$")
    dns_list = [d.strip() for d in (dns or "").replace("，", ",").split(",") if d.strip()]
    for d in dns_list:
        _safe(d, "DNS", r"^\d{1,3}(\.\d{1,3}){3}$")
    return {
        "adapter": adapter,
        "ip": ip,
        "mask": mask,
        "prefix_len": _prefix_len(mask),
        "gateway": gateway,
        "dns": dns_list,
    }


def _ps_single_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _safe_abs_path(value: Any, label: str) -> str:
    text = str(value or "").strip()
    if not text or len(text) > 240:
        raise ValueError(label + "为空或过长")
    if any(ch in text for ch in "\"'`;\r\n"):
        raise ValueError(label + "包含非法字符")
    if not re.match(r"^[A-Za-z]:\\", text):
        raise ValueError(label + "必须是绝对路径")
    return text


_SHARE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")


def _share_name(value: Any, label: str = "共享名") -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError("{}不能为空".format(label))
    if len(text) > 32:
        raise ValueError("{}过长（最多 32 字符）".format(label))
    if not _SHARE_NAME_RE.match(text):
        raise ValueError("{}含非法字符：{}".format(label, text))
    return text


def build_tool_payload(tool_id: str, params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """参数化动作 payload 的唯一生成来源（主程序与提权 Helper 共用）。

    Helper 侧会重新调用本函数生成命令，而不是执行外部传入的 command，
    因此即使临时 payload 文件被替换，也只能执行这里登记的动作。
    """
    params = params if isinstance(params, dict) else {}

    if tool_id == "apply_static_ip":
        dns_value = params.get("dns", "")
        if isinstance(dns_value, (list, tuple)):
            dns_value = ",".join(str(x) for x in dns_value)
        plan = build_ip_plan(params.get("adapter", ""), params.get("ip", ""),
                             params.get("mask", ""), params.get("gateway", ""),
                             dns_value)
        addr = _ps_single_quote(plan["adapter"])
        cmd = (
            "$a = Get-NetAdapter -Name {a} -ErrorAction SilentlyContinue; "
            "if (-not $a) {{ 'ADAPTER_NOT_FOUND'; exit 0 }}; "
            "$idx = $a.ifIndex; "
            "Remove-NetIPAddress -InterfaceIndex $idx -AddressFamily IPv4 -Confirm:$false -ErrorAction SilentlyContinue; "
            "Remove-NetRoute -InterfaceIndex $idx -Confirm:$false -ErrorAction SilentlyContinue; "
            "New-NetIPAddress -InterfaceIndex $idx -IPAddress {ip} -PrefixLength {plen}{gw} -ErrorAction SilentlyContinue | Out-Null; "
            "Set-DnsClientServerAddress -InterfaceIndex $idx -ServerAddresses {dns} -ErrorAction SilentlyContinue; "
            "(Get-NetIPAddress -InterfaceIndex $idx -AddressFamily IPv4 -ErrorAction SilentlyContinue).IPAddress -join ','"
        ).format(
            a=addr,
            ip=plan["ip"],
            plen=plan["prefix_len"],
            gw=(" -DefaultGateway " + plan["gateway"]) if plan["gateway"] else "",
            dns=(",".join(plan["dns"]) if plan["dns"] else "$null"),
        )
        verify = "(Get-NetIPAddress -InterfaceIndex (Get-NetAdapter -Name {}).ifIndex -AddressFamily IPv4).IPAddress -join ','".format(addr)
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": plan["ip"], "plan": plan,
                "params": {"adapter": plan["adapter"], "ip": plan["ip"],
                           "mask": plan["mask"], "gateway": plan["gateway"],
                           "dns": ",".join(plan["dns"])}}

    if tool_id == "restore_dhcp":
        adapter = _safe(params.get("adapter", ""), "网卡名")
        addr = _ps_single_quote(adapter)
        cmd = (
            "$a = Get-NetAdapter -Name {a} -ErrorAction SilentlyContinue; "
            "if (-not $a) {{ 'ADAPTER_NOT_FOUND'; exit 0 }}; "
            "$idx = $a.ifIndex; "
            "Set-NetIPInterface -InterfaceIndex $idx -Dhcp Enabled -ErrorAction SilentlyContinue; "
            "Set-DnsClientServerAddress -InterfaceIndex $idx -ResetServerAddresses -ErrorAction SilentlyContinue; "
            "ipconfig /renew | Out-Null; "
            "(Get-NetIPInterface -InterfaceIndex $idx -AddressFamily IPv4).Dhcp"
        ).format(a=addr)
        verify = "(Get-NetIPInterface -InterfaceIndex (Get-NetAdapter -Name {}).ifIndex -AddressFamily IPv4).Dhcp".format(addr)
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": "Enabled", "plan": {"adapter": adapter},
                "params": {"adapter": adapter}}

    if tool_id == "share_printer":
        printer = str(params.get("printer") or "").strip()
        share = str(params.get("share") or "").strip()
        if not printer:
            raise ValueError("未选择要共享的打印机")
        if not share or len(share) > 80 or any(ch in share for ch in '\\/[]:|<>+=;,?*"'):
            raise ValueError("共享名不合法（1-80 字符，不能包含 \\ / [ ] : | < > + = ; , ? * \"）")
        name_q = _ps_single_quote(printer)
        share_q = _ps_single_quote(share)
        cmd = (
            "Set-Printer -Name {n} -Shared $true -ShareName {s} -ErrorAction Stop; "
            "Set-Service LanmanServer -StartupType Automatic -ErrorAction SilentlyContinue; "
            "Start-Service LanmanServer -ErrorAction SilentlyContinue; "
            "foreach ($g in @('文件和打印机共享','File and Printer Sharing')) {{ "
            "Get-NetFirewallRule -DisplayGroup $g -ErrorAction SilentlyContinue | "
            "Enable-NetFirewallRule -ErrorAction SilentlyContinue }}; "
            "(Get-Printer -Name {n}).ShareName"
        ).format(n=name_q, s=share_q)
        verify = "(Get-Printer -Name {}).ShareName".format(name_q)
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": share, "plan": {"printer": printer, "share": share},
                "params": {"printer": printer, "share": share}}

    if tool_id == "pause_windows_update":
        try:
            days = int(params.get("days") or 30)
        except Exception:
            days = 30
        days = max(1, min(35, days))
        cmd = (
            "$p = 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings'; "
            "New-Item -Path $p -Force | Out-Null; "
            "$start = (Get-Date).ToUniversalTime(); $end = $start.AddDays({days}); "
            "$fmt = 'yyyy-MM-ddTHH:mm:ssZ'; "
            "Set-ItemProperty -Path $p -Name PauseUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseUpdatesExpiryTime -Value $end.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseFeatureUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseFeatureUpdatesEndTime -Value $end.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseQualityUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseQualityUpdatesEndTime -Value $end.ToString($fmt) -Force; "
            "(Get-ItemProperty -Path $p -Name PauseUpdatesExpiryTime).PauseUpdatesExpiryTime"
        ).format(days=days)
        verify = ("(Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings' "
                  "-Name PauseUpdatesExpiryTime -ErrorAction SilentlyContinue).PauseUpdatesExpiryTime")
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": None, "plan": {"days": days}, "params": {"days": days}}

    if tool_id == "resume_windows_update":
        cmd = (
            "$p = 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings'; "
            "foreach ($n in @('PauseUpdatesStartTime','PauseUpdatesExpiryTime',"
            "'PauseFeatureUpdatesStartTime','PauseFeatureUpdatesEndTime',"
            "'PauseQualityUpdatesStartTime','PauseQualityUpdatesEndTime')) { "
            "Remove-ItemProperty -Path $p -Name $n -Force -ErrorAction SilentlyContinue }; "
            "'resumed'"
        )
        verify = ("(Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings' "
                  "-Name PauseUpdatesExpiryTime -ErrorAction SilentlyContinue).PauseUpdatesExpiryTime")
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": "", "plan": {}, "params": {}}

    if tool_id == "remove_print_driver_package":
        published = str(params.get("published") or "").strip().lower()
        if not re.fullmatch(r"oem\d+\.inf", published):
            raise ValueError("发布名称不合法（应为 oemXX.inf 格式）")
        pub = _ps_single_quote(published)
        cmd = (
            "$out = (& pnputil.exe /delete-driver {pub} /uninstall /force 2>&1) | Out-String; "
            "if ($LASTEXITCODE -eq 0) {{ Write-Output ('DELETE_OK ' + $out.Trim()) }} "
            "else {{ Write-Output ('DELETE_FAIL ' + $out.Trim()) }}"
        ).format(pub=pub)
        verify = ("@(pnputil.exe /enum-drivers | Select-String -SimpleMatch {pub}).Count"
                  ).format(pub=pub)
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": "0", "plan": {"published": published},
                "params": {"published": published}}

    if tool_id == "export_driver_package":
        published = params.get("published") or []
        if isinstance(published, str):
            published = [published]
        clean: List[str] = []
        for name in published:
            text = str(name or "").strip().lower()
            if not re.fullmatch(r"oem\d+\.inf", text):
                raise ValueError("发布名称不合法（应为 oemXX.inf 格式）")
            clean.append(text)
        if not clean:
            raise ValueError("未选择要导出的驱动")
        base = _safe_abs_path(params.get("work_dir", ""), "导出工作目录")
        base_q = _ps_single_quote(base)
        loops = []
        for name in clean:
            loops.append(
                ("$dest = Join-Path {base} {pub}; "
                 "New-Item -ItemType Directory -Force -Path $dest | Out-Null; "
                 "$p = Start-Process -FilePath pnputil.exe "
                 "-ArgumentList @('/export-driver', {pub}, $dest) "
                 "-Wait -PassThru -NoNewWindow; "
                 "if ($p.ExitCode -eq 0) {{ Write-Output ('EXPORT_OK ' + {pub}) }} "
                 "else {{ Write-Output ('EXPORT_FAIL ' + {pub} + ' rc=' + $p.ExitCode) }}").format(
                    base=base_q, pub=_ps_single_quote(name))
            )
        cmd = "; ".join(loops) + (
            "; (Get-ChildItem -Path {base} -Directory -ErrorAction SilentlyContinue "
            "| Measure-Object).Count").format(base=base_q)
        verify = ("(Get-ChildItem -Path {base} -Directory -ErrorAction SilentlyContinue "
                  "| Measure-Object).Count").format(base=base_q)
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": str(len(clean)),
                "plan": {"published": clean, "work_dir": base},
                "params": {"published": clean, "work_dir": base}}

    if tool_id == "import_driver_package":
        entries = params.get("entries") or []
        base = _safe_abs_path(params.get("extract_dir", ""), "解压目录")
        clean_entries: List[Dict[str, str]] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            published = str(entry.get("published") or "").strip().lower()
            rel = str(entry.get("inf_rel") or "").strip()
            if not re.fullmatch(r"oem\d+\.inf", published):
                raise ValueError("发布名称不合法（应为 oemXX.inf 格式）")
            if not rel or ".." in rel or rel.startswith(("/", "\\")):
                raise ValueError("包内路径不合法")
            clean_entries.append({"published": published, "inf_rel": rel})
        if not clean_entries:
            raise ValueError("未选择要安装的驱动")
        base_q = _ps_single_quote(base)
        loops = []
        for entry in clean_entries:
            loops.append(
                ("$inf = Join-Path {base} {rel}; "
                 "if (-not (Test-Path $inf)) {{ Write-Output 'ADD_MISS {pub}' }} "
                 "else {{ $p = Start-Process -FilePath pnputil.exe "
                 "-ArgumentList @('/add-driver', $inf, '/install') "
                 "-Wait -PassThru -NoNewWindow; "
                 "if ($p.ExitCode -eq 0) {{ Write-Output ('ADD_OK ' + {pub}) }} "
                 "else {{ Write-Output ('ADD_FAIL ' + {pub} + ' rc=' + $p.ExitCode) }} }}").format(
                    base=base_q, rel=_ps_single_quote(entry["inf_rel"]),
                    pub=_ps_single_quote(entry["published"]))
            )
        cmd = "; ".join(loops) + (
            "; (Get-PrinterDriver -ErrorAction SilentlyContinue | Measure-Object).Count")
        return {"id": tool_id, "command": cmd, "verify": "",
                "expect": None,
                "plan": {"entries": clean_entries, "extract_dir": base},
                "params": {"entries": clean_entries, "extract_dir": base}}

    if tool_id == "set_default_printer":
        printer = _safe(params.get("printer", ""), "打印机名")
        name_q = _ps_single_quote(printer)
        cmd = (
            "$p = Get-Printer -Name {n} -ErrorAction Stop; "
            "$w = New-Object -ComObject WScript.Network; "
            "$w.SetDefaultPrinter($p.Name); "
            "(Get-CimInstance Win32_Printer | Where-Object {{ $_.Default }} | "
            "Select-Object -First 1).Name"
        ).format(n=name_q)
        verify = ("(Get-CimInstance Win32_Printer | Where-Object {{ $_.Default }} | "
                  "Select-Object -First 1).Name")
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": printer, "plan": {"printer": printer},
                "params": {"printer": printer}}

    if tool_id == "set_print_config":
        printer = _safe(params.get("printer", ""), "打印机名")
        paper = str(params.get("paper") or "").strip()
        duplex = str(params.get("duplex") or "").strip()
        color = str(params.get("color") or "").strip()
        if paper and paper not in ("A3", "A4", "A5", "Letter", "Legal"):
            raise ValueError("纸张只允许 A3/A4/A5/Letter/Legal")
        if duplex and duplex not in ("OneSided", "TwoSidedLongEdge", "TwoSidedShortEdge"):
            raise ValueError("双面模式不合法")
        if color and color not in ("Color", "Monochrome"):
            raise ValueError("颜色模式不合法")
        if not (paper or duplex or color):
            raise ValueError("至少选择一项：纸张 / 双面 / 颜色")
        name_q = _ps_single_quote(printer)
        extra = []
        if paper:
            extra.append("-PaperSize '{}'".format(paper))
        if duplex:
            extra.append("-DuplexingMode {}".format(duplex))
        if color:
            extra.append("-Color {}".format(color))
        cmd = (
            "Set-PrintConfiguration -PrinterName {n} {args} -ErrorAction Stop; "
            "Get-PrintConfiguration -PrinterName {n} | "
            "Select-Object PaperSize,DuplexingMode,Color | ConvertTo-Json -Compress"
        ).format(n=name_q, args=" ".join(extra))
        if paper:
            verify = ("Get-PrintConfiguration -PrinterName {} | "
                      "Select-Object -ExpandProperty PaperSize").format(name_q)
            expect = paper
        elif duplex:
            verify = ("Get-PrintConfiguration -PrinterName {} | "
                      "Select-Object -ExpandProperty DuplexingMode").format(name_q)
            expect = duplex
        else:
            verify = ("Get-PrintConfiguration -PrinterName {} | "
                      "Select-Object -ExpandProperty Color").format(name_q)
            expect = color
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": expect,
                "plan": {"printer": printer, "paper": paper,
                         "duplex": duplex, "color": color},
                "params": {"printer": printer, "paper": paper,
                           "duplex": duplex, "color": color}}

    if tool_id == "read_printer_acl":
        cmd = (
            "$rows = @(Get-Printer | ForEach-Object { [ordered]@{ "
            "name = [string]$_.Name; sddl = [string]$_.PermissionSDDL } }); "
            "$rows | ConvertTo-Json -Depth 3 -Compress"
        )
        return {"id": tool_id, "command": cmd, "verify": "", "expect": None,
                "plan": {}, "params": {}}

    if tool_id == "share_scan_folder":
        folder = _safe_abs_path(params.get("path", ""), "共享路径")
        share = _share_name(params.get("share", ""))
        share_q = _ps_single_quote(share)
        folder_q = _ps_single_quote(folder)
        cmd = (
            "$n = {n}; $p = {p}; "
            "if (Get-SmbShare -Name $n -ErrorAction SilentlyContinue) {{ "
            "Remove-SmbShare -Name $n -Force -ErrorAction SilentlyContinue }}; "
            "New-SmbShare -Name $n -Path $p -ContinuouslyAvailable:$false -ErrorAction Stop; "
            "Grant-SmbShareAccess -Name $n -AccountName 'BUILTIN\\Users' -AccessRight Change "
            "-ErrorAction SilentlyContinue; "
            "(Get-SmbShare -Name $n -ErrorAction SilentlyContinue).Name"
        ).format(n=share_q, p=folder_q)
        verify = "(Get-SmbShare -Name {n} -ErrorAction SilentlyContinue).Name".format(n=share_q)
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": share,
                "plan": {"folder": folder, "share": share},
                "params": {"path": folder, "share": share}}

    if tool_id == "unshare_scan_folder":
        share = _share_name(params.get("share", ""))
        share_q = _ps_single_quote(share)
        cmd = (
            "$n = {n}; "
            "Remove-SmbShare -Name $n -Force -ErrorAction SilentlyContinue; "
            "(Get-SmbShare -Name $n -ErrorAction SilentlyContinue | Measure-Object).Count"
        ).format(n=share_q)
        verify = ("(Get-SmbShare -Name {n} -ErrorAction SilentlyContinue | "
                  "Measure-Object).Count").format(n=share_q)
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": "0",
                "plan": {"share": share},
                "params": {"share": share}}

    if tool_id == "client_raw_printer_add":
        from core import print_client as _print_client
        host = _print_client._host(str(params.get("host", "")))
        port = _print_client._port(params.get("port"))
        driver = _print_client._driver_name(str(params.get("driver", "")))
        name = _print_client._printer_name(str(params.get("name", "")))
        port_name = _print_client.port_name(host, port)
        port_q = _ps_single_quote(port_name)
        host_q = _ps_single_quote(host)
        driver_q = _ps_single_quote(driver)
        name_q = _ps_single_quote(name)
        cmd = (
            "if (-not (Get-PrinterPort -Name {port} -ErrorAction SilentlyContinue)) {{ "
            "Add-PrinterPort -Name {port} -PrinterHostAddress {host} -ErrorAction Stop }}; "
            "if (-not (Get-Printer -Name {name} -ErrorAction SilentlyContinue)) {{ "
            "Add-Printer -Name {name} -DriverName {driver} -PortName {port} -ErrorAction Stop }}; "
            "(Get-Printer -Name {name} -ErrorAction SilentlyContinue).PortName"
        ).format(port=port_q, host=host_q, name=name_q, driver=driver_q)
        verify = "(Get-Printer -Name {name} -ErrorAction SilentlyContinue).PortName".format(name=name_q)
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": port_name,
                "plan": {"host": host, "port": port, "driver": driver,
                         "name": name, "port_name": port_name},
                "params": {"host": host, "port": port, "driver": driver, "name": name}}

    if tool_id == "client_raw_printer_remove":
        from core import print_client as _print_client
        name = _print_client._printer_name(str(params.get("name", "")))
        name_q = _ps_single_quote(name)
        cmd = (
            "$p = (Get-Printer -Name {name} -ErrorAction SilentlyContinue).PortName; "
            "Remove-Printer -Name {name} -ErrorAction SilentlyContinue; "
            "if ($p) {{ Remove-PrinterPort -Name $p -ErrorAction SilentlyContinue }}; "
            "(Get-Printer | Where-Object {{ $_.Name -eq {name} }} | Measure-Object).Count"
        ).format(name=name_q)
        verify = ("(Get-Printer | Where-Object {{ $_.Name -eq {name} }} | "
                  "Measure-Object).Count").format(name=name_q)
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": "0",
                "plan": {"name": name},
                "params": {"name": name}}

    if tool_id == "set_classic_context_menu":
        mode = str(params.get("mode") or "").strip()
        if mode not in ("classic", "modern"):
            raise ValueError("模式不合法（classic/modern）")
        cmd = (
            "$key = 'HKCU:\\Software\\Classes\\CLSID\\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}'; "
            "if ('" + mode + "' -eq 'classic') { "
            "New-Item -Path ($key + '\\InprocServer32') -Force | Out-Null } "
            "else { Remove-Item -Path $key -Recurse -Force -ErrorAction SilentlyContinue }; "
            "Stop-Process -Name explorer -Force -ErrorAction SilentlyContinue; "
            "Start-Process explorer.exe; "
            "if (Test-Path ($key + '\\InprocServer32')) { 'classic' } else { 'modern' }"
        )
        verify = (
            "$key = 'HKCU:\\Software\\Classes\\CLSID\\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}'; "
            "if (Test-Path ($key + '\\InprocServer32')) { 'classic' } else { 'modern' }"
        )
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": mode,
                "plan": {"mode": mode}, "params": {"mode": mode}}

    if tool_id == "schedule_shutdown":
        minutes = int(params.get("minutes") or 0)
        if not (1 <= minutes <= 1440):
            raise ValueError("关机时间只允许 1-1440 分钟")
        cmd = (
            "shutdown /s /t {m} /c 'PrinterAgent scheduled shutdown - cancel with shutdown /a'; "
            "Get-Date -Format 'yyyy-MM-dd HH:mm:ss'"
        ).format(m=minutes)
        verify = ""
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": None,
                "plan": {"minutes": minutes}, "params": {"minutes": minutes}}

    if tool_id == "cancel_shutdown":
        cmd = "shutdown /a 2>&1 | Out-String; 'CANCELLED'"
        verify = ""
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": None,
                "plan": {}, "params": {}}

    if tool_id == "detect_windows_version":
        cmd = (
            "$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue; "
            "[ordered]@{ caption=$os.Caption; version=$os.Version; build=$os.BuildNumber; "
            "product_type=$os.ProductType; arch=$os.OSArchitecture } | ConvertTo-Json -Compress"
        )
        verify = "$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue; $os.Caption"
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": None,
                "plan": {}, "params": {}}

    if tool_id == "pause_windows_update_prolonged":
        days = 35
        cmd = (
            "$p = 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings'; "
            "New-Item -Path $p -Force | Out-Null; "
            "$start = (Get-Date).ToUniversalTime(); $end = $start.AddDays({days}); "
            "$fmt = 'yyyy-MM-ddTHH:mm:ssZ'; "
            "Set-ItemProperty -Path $p -Name PauseUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseUpdatesExpiryTime -Value $end.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseFeatureUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseFeatureUpdatesEndTime -Value $end.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseQualityUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseQualityUpdatesEndTime -Value $end.ToString($fmt) -Force; "
            "(Get-ItemProperty -Path $p -Name PauseUpdatesExpiryTime).PauseUpdatesExpiryTime"
        ).format(days=days)
        verify = ("(Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings' "
                  "-Name PauseUpdatesExpiryTime -ErrorAction SilentlyContinue).PauseUpdatesExpiryTime")
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": None, "plan": {"days": days}, "params": {"days": days}}

    if tool_id == "replace_print_service_file":
        source = _safe_abs_path(params.get("source", ""), "替换源文件路径")
        target = str(params.get("target", "")).strip().lower()
        allowed_targets = {"spoolsv.exe", "printfilterpipelinesvc.exe", "printconfig.dll"}
        if target not in allowed_targets:
            raise ValueError("目标文件不在替换白名单内：{}".format(target))
        sysdir = os.environ.get("SystemRoot", r"C:\Windows") + r"\System32"
        target_path = os.path.join(sysdir, target)
        target_q = _ps_single_quote(target_path)
        source_q = _ps_single_quote(source)
        backup_dir = str(data_root() / "backup" / "print_files")
        backup_q = _ps_single_quote(backup_dir)
        cmd = (
            "$src = {s}; $dst = {t}; $bdir = {b}; "
            "if (-not (Test-Path $src)) {{ Write-Output 'SOURCE_MISSING'; exit 0 }}; "
            "if (-not (Test-Path $dst)) {{ Write-Output 'TARGET_MISSING'; exit 0 }}; "
            "New-Item -ItemType Directory -Force -Path $bdir | Out-Null; "
            "$bak = Join-Path $bdir ($target + '.bak_' + (Get-Date -Format 'yyyyMMdd_HHmmss')); "
            "Copy-Item -Path $dst -Destination $bak -Force -ErrorAction Stop; "
            "Copy-Item -Path $src -Destination $dst -Force -ErrorAction Stop; "
            "Write-Output ('REPLACED ' + $bak)"
        ).format(s=source_q, t=target_q, b=backup_q)
        verify = ("if (Test-Path {t}) {{ 'EXISTS' }} else {{ 'MISSING' }}".format(t=target_q))
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": "EXISTS", "plan": {"source": source, "target": target,
                                             "backup_dir": backup_dir},
                "params": {"source": source, "target": target}}

    if tool_id == "restore_print_service_file":
        target = str(params.get("target", "")).strip().lower()
        allowed_targets = {"spoolsv.exe", "printfilterpipelinesvc.exe", "printconfig.dll"}
        if target not in allowed_targets:
            raise ValueError("目标文件不在还原白名单内：{}".format(target))
        backup_dir = str(data_root() / "backup" / "print_files")
        backup_q = _ps_single_quote(backup_dir)
        sysdir = os.environ.get("SystemRoot", r"C:\Windows") + r"\System32"
        target_path = os.path.join(sysdir, target)
        target_q = _ps_single_quote(target_path)
        cmd = (
            "$bdir = {b}; $dst = {t}; "
            "$bak = Get-ChildItem $bdir -Filter ($target + '.bak_*') -ErrorAction SilentlyContinue | "
            "Sort-Object LastWriteTime -Descending | Select-Object -First 1; "
            "if (-not $bak) {{ Write-Output 'NO_BACKUP'; exit 0 }}; "
            "Copy-Item -Path $bak.FullName -Destination $dst -Force -ErrorAction Stop; "
            "Write-Output ('RESTORED_FROM ' + $bak.Name)"
        ).format(b=backup_q, t=target_q)
        verify = ("if (Test-Path {t}) {{ 'EXISTS' }} else {{ 'MISSING' }}".format(t=target_q))
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": "EXISTS", "plan": {"target": target, "backup_dir": backup_dir},
                "params": {"target": target}}

    return None


def run_elevated_tool(tool_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """参数化动作的统一入口：消毒 → 组命令 → 交给 Helper 提权执行 → 回读验证。"""
    from core.elevation import run_elevated_payload

    payload = build_tool_payload(tool_id, params)
    if payload is None:
        return {"ok": False, "error": "未知工具动作: {}".format(tool_id)}
    return run_elevated_payload(payload)
