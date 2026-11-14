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
