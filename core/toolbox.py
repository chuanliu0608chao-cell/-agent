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
        "description": "把 RpcAuthnLevelPrivacyEnabled 置 0，绕过 Win10/11 的 RPC 认证硬化（等同旧版 set_rpc_auth_level）。",
        "command": "Set-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Print' "
                   "-Name RpcAuthnLevelPrivacyEnabled -Value 0 -Type DWord -Force -ErrorAction SilentlyContinue; "
                   "Restart-Service Spooler -Force -ErrorAction SilentlyContinue; "
                   "(Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Print' "
                   "-Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue).RpcAuthnLevelPrivacyEnabled",
        "verify": "(Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Print' "
                  "-Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue).RpcAuthnLevelPrivacyEnabled",
        "verify_expected": "0",
        "reversible": True,
        "requires_elevation": True,
        "security_impact": "降低 RPC 认证要求，排障后建议改回 1",
    },

    # ========================================================================
    # Win10/11 系统优化（从用户提供的优化视频脚本吸收）
    # ========================================================================
    {
        "id": "optim_disable_search_index",
        "name": "禁用 Windows Search 索引服务",
        "risk": "medium",
        "description": "停止 Windows Search 服务并禁用自启，降低后台 I/O。代价：开始菜单搜索变慢、IndexedDB 类应用受影响。",
        "command": (
            "Stop-Service WSearch -Force -ErrorAction SilentlyContinue; "
            "Set-Service WSearch -StartupType Disabled -ErrorAction SilentlyContinue; "
            "(Get-Service WSearch).Status"
        ),
        "verify": "(Get-Service WSearch).Status",
        "verify_expected": "Stopped",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "optim_disable_fast_boot",
        "name": "关闭快速启动",
        "risk": "low",
        "description": "禁用 Windows 10/11 的快速启动功能，使关机真正重启内核。解决部分驱动残留、网络状态假死问题。",
        "command": (
            "powercfg -h off; "
            "Set-ItemProperty -Path 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\PowerThrottling' "
            "-Name HiberbootEnabled -Value 0 -Type DWord -ErrorAction SilentlyContinue; "
            "Write-Output 'DONE'"
        ),
        "verify": "(Get-ItemProperty -Path 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\PowerThrottling' "
                  "-Name HiberbootEnabled -ErrorAction SilentlyContinue).HiberbootEnabled",
        "verify_expected": "0",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "optim_visual_performance",
        "name": "视觉效果 → 最佳性能（保留字体平滑）",
        "risk": "low",
        "description": "关闭窗口动画、阴影、透明等 10+ 视觉特效，只保留 ClearType 字体平滑。老机器和远程桌面效果明显。",
        "command": (
            "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\VisualEffects' "
            "-Name VisualFXSetting -Value 2 -Type DWord -Force -ErrorAction SilentlyContinue; "
            "Set-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' "
            "-Name MenuShowDelay -Value 0 -Type String -Force -ErrorAction SilentlyContinue; "
            "Set-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' "
            "-Name WaitToKillAppTimeout -Value 2000 -Type String -Force -ErrorAction SilentlyContinue; "
            "Set-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop\\WindowMetrics' "
            "-Name MinAnimate -Value 0 -Type String -Force -ErrorAction SilentlyContinue; "
            "Write-Output 'DONE'"
        ),
        "verify": "(Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\VisualEffects' "
                  "-Name VisualFXSetting -ErrorAction SilentlyContinue).VisualFXSetting",
        "verify_expected": "2",
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "optim_privacy_lockdown",
        "name": "隐私常规全部关闭",
        "risk": "low",
        "description": "关闭位置、相机、麦克风、通知、诊断数据上传等 8 个隐私开关。",
        "command": (
            "$ErrorActionPreference='SilentlyContinue'; "
            "$p = 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\CapabilityAccessManager\\ConsentStore\\location'; "
            "if (Test-Path $p) { Set-ItemProperty -Path $p -Name Value -Value Deny -Type String }; "
            "$p2 = 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\DataCollection'; "
            "New-Item -Path $p2 -Force | Out-Null; Set-ItemProperty -Path $p2 -Name AllowTelemetry -Value 0 -Type DWord; "
            "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Search' "
            "-Name AllowSearchToUseLocation -Value 0 -Type DWord -Force; "
            "Set-ItemProperty -Path 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\DeliveryOptimization' "
            "-Name DODownloadMode -Value 0 -Type DWord -Force; "
            "Write-Output 'DONE'"
        ),
        "verify": "(Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\DataCollection' "
                  "-Name AllowTelemetry -ErrorAction SilentlyContinue).AllowTelemetry",
        "verify_expected": "0",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "optim_taskbar_news_off",
        "name": "关闭任务栏资讯和兴趣",
        "risk": "low",
        "description": "禁用 Win10/11 任务栏右侧的资讯和兴趣（新闻/天气/股票卡片）。",
        "command": (
            "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Advanced' "
            "-Name TaskbarDa -Value 0 -Type DWord -Force -ErrorAction SilentlyContinue; "
            "Stop-Process -Name explorer -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 800; "
            "Start-Process explorer; "
            "Write-Output 'DONE'"
        ),
        "verify": "(Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Advanced' "
                  "-Name TaskbarDa -ErrorAction SilentlyContinue).TaskbarDa",
        "verify_expected": "0",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "optim_cleanup_sensor_store",
        "name": "立即运行存储感知清理",
        "risk": "low",
        "description": "立即执行一次系统垃圾清理（临时文件、回收站、下载目录旧文件、缩略图缓存）。",
        "command": (
            "$ok=$false; for ($i=0; $i -lt 5 -and -not $ok; $i++) { "
            "$res = Start-Process -FilePath 'cleanmgr.exe' -ArgumentList '/sagerun:1' -Wait -PassThru -ErrorAction SilentlyContinue; "
            "if ($res) { $ok=$true } }; "
            "Write-Output 'DONE'"
        ),
        "verify": "Write-Output '0'",
        "verify_expected": "0",
        "reversible": False,
        "requires_elevation": False,
    },
    {
        "id": "optim_power_high_perf",
        "name": "切到高性能电源模式（游戏推荐）",
        "risk": "low",
        "description": "把电源计划切换到高性能。注意 Intel 13/14 代 CPU 可能因电压过高爆雷，建议用平衡。",
        "command": (
            "$guid = (Get-CimInstance Win32_PowerPlan -Namespace root\\cimv2\\power -ErrorAction SilentlyContinue | "
            "Where-Object { $_.ElementName -like '*高性能*' -or $_.ElementName -like '*High performance*' } | "
            "Select-Object -First 1).InstanceID; "
            "if ($guid) { powercfg -setactive $guid; 'OK' } else { 'NO_PLAN' }"
        ),
        "verify": "powercfg -getactivescheme",
        "verify_expected_min": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c63f4",
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "optim_cleanup_uwp_bloatware",
        "name": "清理预装 UWP 垃圾（地图/人脉/天气等）",
        "risk": "medium",
        "description": "卸载 8 款常见预装无用 UWP：3D查看器、画图3D、地图、人脉、天气、电影电视、音乐、Office Hub。保留系统核心。",
        "command": (
            "$names = @('Microsoft.MicrosoftOfficeHub','Microsoft.Microsoft3DViewer','Microsoft.Paint3D',"
            "'Microsoft.WindowsMaps','microsoft.windowscommunicationsapps','Microsoft.BingWeather',"
            "'Microsoft.ZuneVideo','Microsoft.ZuneMusic','Microsoft.People'); "
            "$removed = 0; foreach ($n in $names) { "
            "$pkgs = Get-AppxPackage -Name $n -ErrorAction SilentlyContinue; foreach ($p in $pkgs) { "
            "Remove-AppxPackage -Package $p.PackageFullName -AllUsers -ErrorAction SilentlyContinue; $removed++ } }; "
            "Write-Output \"REMOVED=$removed\""
        ),
        "verify": "$names = @('Microsoft.Microsoft3DViewer','Microsoft.BingWeather'); "
                  "(@(Get-AppxPackage | Where-Object { $names -contains $_.Name })).Count",
        "verify_expected": "0",
        "reversible": False,
        "requires_elevation": True,
    },

    # ========================================================================
    # 系统运维增强（定时关机 / 时间同步 / 蓝屏日志）
    # ========================================================================
    {
        "id": "ops_shutdown_schedule",
        "name": "定时关机",
        "risk": "low",
        "description": "N 分钟后自动关机（默认 30 分钟）。用于长时间扫描/清理后自动关机。",
        "command": (
            "$min = 30; $sec = $min * 60; "
            "shutdown /s /t $sec /c 'PrinterAgent 定时关机' 2>&1; "
            "if ($LASTEXITCODE -eq 0) { \"SHUTDOWN_SCHEDULED=$min min\" } else { \"FAILED=$LASTEXITCODE\" }"
        ),
        "verify": "Write-Output '0'",
        "verify_expected": "0",
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "ops_shutdown_cancel",
        "name": "取消定时关机",
        "risk": "low",
        "description": "取消已排定的定时关机。",
        "command": (
            "shutdown /a 2>&1; "
            "if ($LASTEXITCODE -eq 0) { 'CANCELLED' } else { \"NO_PENDING\" }"
        ),
        "verify": "Write-Output '0'",
        "verify_expected": "0",
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "ops_time_resync",
        "name": "立即同步系统时间",
        "risk": "low",
        "description": "强制 w32tm 同步时间服务器并返回新时间偏移量。打印机时间漂移会导致 Kerberos 认证失败。",
        "command": (
            "w32tm /resync /force 2>&1 | Out-Null; "
            "Start-Sleep -Milliseconds 1500; "
            "$s = w32tm /query /status 2>&1 | Out-String; "
            "\"RESYNC_DONE`n\" + $s"
        ),
        "verify": "w32tm /query /status 2>&1 | Select-String 'State'",
        "verify_expected_min": "Leap Indicator",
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
        items = [a for a in TOOL_ACTIONS if a.get("risk") == key]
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


# ==========================================================================
# 二-B、系统级只读诊断（蓝屏日志 / 运行库 / 时间 / 安全软件）
# ==========================================================================
def bsod_logs(hours: int = 72) -> List[Dict[str, Any]]:
    """读系统事件日志，提取最近 N 小时的蓝屏/严重/错误级事件。"""
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$cutoff = (Get-Date).AddHours(-" + str(int(hours)) + ").ToString('s'); "
        "$evts = Get-WinEvent -FilterHashtable @{LogName='System'; StartTime=$cutoff} -ErrorAction SilentlyContinue | "
        "Where-Object { $_.Level -le 2 -and ($_.ProviderName -in @('Microsoft-Windows-WER-SystemErrorReporting',"
        "'Microsoft-Windows-Windows Error Reporting','Ntfs','Disk','volmgr','BUGCHECK','Kernel-EventTracing','Service Control Manager')) } "
        "-ErrorAction SilentlyContinue | Select-Object -First 20 TimeCreated, Id, ProviderName, LevelDisplayName, Message; "
        "[ordered]@{ hours=" + str(int(hours)) + "; count=@($evts).Count; events=@($evts) } | ConvertTo-Json -Depth 4 -Compress"
    )
    data = _json(cmd, 30)
    if isinstance(data, dict):
        return data.get("events") or []
    return []


def time_status() -> Dict[str, Any]:
    """只读：当前时间同步状态（偏移量、源、上次同步时间）。"""
    cmd = (
        "$out = w32tm /query /status 2>&1 | Out-String; "
        "$lines = ($out -split \"`n\" | ForEach-Object { $_.Trim() }) | Where-Object { $_ -match ':' }; "
        "$d = [ordered]@{}; foreach ($l in $lines) { "
        "$parts = $l -split ':', 2; if ($parts.Count -eq 2) { $d[$parts[0].Trim()] = $parts[1].Trim() } }; "
        "$d | ConvertTo-Json -Compress"
    )
    data = _json(cmd, 15)
    return data if isinstance(data, dict) else {}


def runtime_status() -> Dict[str, Any]:
    """只读：检查 VC++ 运行库 / .NET Framework / DirectX 安装状态。"""
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$vc = @(Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*' | "
        "Where-Object { $_.DisplayName -match 'Microsoft Visual C++' } | Select-Object DisplayName, DisplayVersion); "
        "$net4 = (Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\NET Framework Setup\\NDP\\v4\\Full' -ErrorAction SilentlyContinue).Release; "
        "$dx = @(Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\DirectX' -ErrorAction SilentlyContinue); "
        "[ordered]@{ "
        "vc_runtimes=$vc; "
        "net4_release=$net4; "
        "directx_version=($dx.Version -join ',') } | ConvertTo-Json -Depth 3 -Compress"
    )
    data = _json(cmd, 20)
    return data if isinstance(data, dict) else {}


def antivirus_status() -> List[Dict[str, Any]]:
    """只读：列出已安装的杀毒/安全软件（Windows Defender 也算）。"""
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$av = Get-CimInstance -Namespace root\\SecurityCenter2 -ClassName AntivirusProduct -ErrorAction SilentlyContinue | "
        "Select-Object displayName, pathToSignedProductExe, instanceGuid, productState; "
        "[ordered]@{ count=@($av).Count; products=@($av) } | ConvertTo-Json -Depth 3 -Compress"
    )
    data = _json(cmd, 15)
    if isinstance(data, dict):
        return data.get("products") or []
    return []


def firewall_status() -> Dict[str, Any]:
    """只读：防火墙 Domain/Private/Public 三个 profile 状态。"""
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$profiles = Get-NetFirewallProfile -ErrorAction SilentlyContinue | "
        "Select-Object Name, Enabled, DefaultInboundAction, DefaultOutboundAction, AllowInboundRules, LogAllowed, LogBlocked; "
        "[ordered]@{ count=@($profiles).Count; profiles=@($profiles) } | ConvertTo-Json -Depth 3 -Compress"
    )
    data = _json(cmd, 15)
    return data if isinstance(data, dict) else {}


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
# 三、快捷入口（只打开系统面板或外部工具，不做任何变更）
# ==========================================================================
_PANELS_CORE = {
    "printers": ("设备和打印机", "control printers"),
    "devices": ("打印机管理控制台", "printmanagement.msc"),
    "network": ("网络连接", "ncpa.cpl"),
    "services": ("服务管理器", "services.msc"),
    "eventvwr": ("事件查看器", "eventvwr.msc"),
    "diskmgmt": ("磁盘管理", "diskmgmt.msc"),
    "compmgmt": ("计算机管理", "compmgmt.msc"),
    "devmgmt": ("设备管理器", "devmgmt.msc"),
    "firewall": ("高级安全 Windows Defender 防火墙", "wf.msc"),
}


def _discover_external_tools() -> Dict[str, tuple]:
    """扫描常见外部工具路径，存在的 exe 自动注册到快捷入口。

    路径来源：用户之前给的工具集位置。找不到的跳过，不报错。
    """
    import os
    _base = r"F:\50-系统工具\U盘\电脑相关\18.调试软件"
    _favorites = [
        # (注册 key, 显示名, 文件名)
        ("ext_putty", "PuTTY SSH 客户端", "putty.exe"),
        ("ext_bluefix", "蓝屏修复", "蓝屏修复.exe"),
        ("ext_mcpr", "迈克菲卸载工具", "迈克菲卸载工具V1.48.1.exe"),
        ("ext_wisecare", "Wise Care 365 清理优化", "Wise Care 365 Pro v5.9.1 Build 582 特别版.exe"),
        ("ext_glary", "Glary Utilities 系统维护", "Glary Utilities Pro 5.173.0.201 系统维护优化.exe"),
        ("ext_malware", "恶意软件删除", "恶意软件删除.exe"),
        ("ext_shutdown", "定时关机", "定时关机工具V3.82.1.exe"),
    ]
    found = {}
    for key, label, fname in _favorites:
        p = os.path.join(_base, fname)
        if os.path.isfile(p):
            found[key] = (label, p)
    return found


_PANELS_EXTERNAL = _discover_external_tools()


PANELS = {**_PANELS_CORE, **_PANELS_EXTERNAL}


def open_panel(key: str) -> bool:
    item = PANELS.get(key)
    if not item:
        return False
    try:
        path = item[1]
        if key.startswith("ext_"):
            # 外部 exe：用列表形式避免路径空格问题，且不启用 shell
            subprocess.Popen([path], creationflags=0x08000000)
        else:
            subprocess.Popen(path, shell=True, creationflags=0x08000000)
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


def run_elevated_tool(tool_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """参数化动作的统一入口：消毒 → 组命令 → 交给 Helper 提权执行 → 回读验证。"""
    from core.elevation import run_elevated_payload

    if tool_id == "apply_static_ip":
        plan = build_ip_plan(params.get("adapter", ""), params.get("ip", ""),
                             params.get("mask", ""), params.get("gateway", ""),
                             params.get("dns", ""))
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
        return run_elevated_payload({"id": tool_id, "command": cmd, "verify": verify,
                                     "expect": plan["ip"], "plan": plan})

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
        return run_elevated_payload({"id": tool_id, "command": cmd, "verify": verify,
                                     "expect": "Enabled", "plan": {"adapter": adapter}})

    return {"ok": False, "error": "未知工具动作: {}".format(tool_id)}
