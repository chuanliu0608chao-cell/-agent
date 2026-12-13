# -*- coding: utf-8 -*-
"""工具箱只读采集与快捷入口（只采集、不改系统）。

从 core/toolbox.py 拆出：打印机 / 端口 / 驱动 / 队列 / 网卡 / IP / 共享 / 邻居 / WiFi
等查询，以及打开系统面板的快捷入口。所有 PowerShell 只读调用经由 core.collectors.run_ps。"""

import json
import re
import subprocess
from typing import Any, Dict, List

from core.collectors import run_ps

from core.toolbox_payload import _ps_single_quote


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
