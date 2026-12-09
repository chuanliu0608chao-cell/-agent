# -*- coding: utf-8 -*-
import json
import re
import subprocess
from typing import Any, Dict, List
from datetime import datetime
from core.models import DiagnosisData, Evidence

SPOOLER_DEPENDENCIES = ["RPCSS", "RpcEptMapper", "DcomLaunch"]
DISCOVERY_SERVICES = ["FDResPub", "fdPHost", "SSDPSRV", "upnphost"]


def run_ps(command: str, timeout: int = 30) -> str:
    full_cmd = f"[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; {command}"
    try:
        proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-Command", full_cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=0x08000000,
        )
        try:
            stdout, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.communicate(timeout=5)
            except Exception:
                pass
            return "[采集失败] 超时"
        return stdout.strip()
    except Exception as e:
        return f"[采集失败] {e}"


def _parse_json(raw: str) -> Any:
    if not raw or raw.startswith("[采集失败]"):
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


# ==========================================================================
# 合并采集脚本：将串行 run_ps 合并为 5 个 PowerShell 块，减少进程启动次数
# ==========================================================================

# 块1：系统 + Spooler + 依赖服务
_BLOCK_SYSTEM_SPOOLER = r'''
$out = [ordered]@{}
$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
$cs = Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue
$out.system = [ordered]@{
    os = [string]$os.Caption
    build = [string]$os.BuildNumber
    arch = [string]$os.OSArchitecture
    computer_name = [string]$env:COMPUTERNAME
    domain = [string]$cs.Domain
}
$sp = Get-Service Spooler -ErrorAction SilentlyContinue
$spCim = Get-CimInstance Win32_Service -Filter "Name='Spooler'" -ErrorAction SilentlyContinue
$out.spooler = [ordered]@{
    status = [string]$sp.Status
    start_mode = [string]$sp.StartType
    path = [string]$spCim.PathName
    dependencies = [ordered]@{}
}
foreach ($svc in @("RPCSS","RpcEptMapper","DcomLaunch")) {
    $s = Get-Service $svc -ErrorAction SilentlyContinue
    $out.spooler.dependencies[$svc] = [ordered]@{
        status = [string]$s.Status
        start_mode = [string]$s.StartType
    }
}
$out | ConvertTo-Json -Depth 6 -Compress
'''

# 块2：打印机 + 驱动 + 端口 + 作业
_BLOCK_PRINTERS = r'''
$out = [ordered]@{
    printers = @(Get-Printer -ErrorAction SilentlyContinue | Select-Object Name,DriverName,PortName,Shared,ShareName)
    drivers = @(Get-PrinterDriver -ErrorAction SilentlyContinue | Select-Object Name,Manufacturer,MajorVersion,PrinterEnvironment)
    ports = @(Get-PrinterPort -ErrorAction SilentlyContinue | Select-Object Name,Description,PrinterHostAddress,PortNumber)
    jobs = @(Get-PrintJob -ErrorAction SilentlyContinue | Select-Object PrinterName,Id,DocumentName,JobStatus,Size)
}
$out | ConvertTo-Json -Depth 5 -Compress
'''

# 块3：网络配置 + 防火墙计数 + 发现服务
_BLOCK_NETWORK = r'''
$out = [ordered]@{}
$prof = Get-NetConnectionProfile -ErrorAction SilentlyContinue | Select-Object -First 1
if ($prof) {
    $out.network = [ordered]@{
        Name = [string]$prof.Name
        NetworkCategory = [string]$prof.NetworkCategory
        IPv4Connectivity = [string]$prof.IPv4Connectivity
        InterfaceIndex = $prof.InterfaceIndex
    }
} else { $out.network = [ordered]@{} }
$fwGroups = @('文件和打印机共享','File and Printer Sharing')
$fwRules = @(foreach ($g in $fwGroups) { Get-NetFirewallRule -DisplayGroup $g -ErrorAction SilentlyContinue })
$fw = @($fwRules | Where-Object {$_.Enabled -eq 'True'})
$fwPorts = @()
foreach ($r in $fw) {
    $pf = Get-NetFirewallPortFilter -AssociatedNetFirewallRule $r -ErrorAction SilentlyContinue
    foreach ($p in @($pf)) { if ($p.LocalPort) { $fwPorts += [string]$p.LocalPort } }
}
$out.firewall = [ordered]@{
    display_group = ($fwGroups -join ' / ')
    enabled_count = $fw.Count
    ports = @($fwPorts | Sort-Object -Unique)
    has_445 = [bool](($fwPorts -contains '445') -or ($fwPorts -contains 'Any'))
}
$out.discovery = [ordered]@{}
foreach ($svc in @("FDResPub","fdPHost","SSDPSRV","upnphost")) {
    $s = Get-Service $svc -ErrorAction SilentlyContinue
    $out.discovery[$svc] = [ordered]@{
        status = [string]$s.Status
        start_mode = [string]$s.StartType
    }
}
$out | ConvertTo-Json -Depth 5 -Compress
'''

# 块4：注册表打印相关项
_BLOCK_REGISTRY = r'''
$out = [ordered]@{}
$p1 = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Print' -Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue
$out.RpcAuthnLevelPrivacyEnabled = if ($p1) { [string]$p1.RpcAuthnLevelPrivacyEnabled } else { '(未设置/默认)' }
$p2 = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Printers\PointAndPrint' -Name RestrictDriverInstallationToAdministrators -ErrorAction SilentlyContinue
$out.RestrictDriverInstallationToAdministrators = if ($p2) { [string]$p2.RestrictDriverInstallationToAdministrators } else { '(未设置/默认)' }
$dep = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\Spooler' -Name DependOnService -ErrorAction SilentlyContinue).DependOnService -join ','
$out.Spooler_DependOnService = if ($dep) { [string]$dep } else { '(未读取)' }
$cnt = @(Get-ChildItem 'HKCU:\Printers\Connections' -ErrorAction SilentlyContinue).Count
$out.HKCU_Connections = [string]$cnt
# Windows Protected Print（WPP）策略：组策略状态 + 模式，enabled=1 时仅允许 Windows Ready Print 驱动
$wppGp = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Printers\WPP' -Name WindowsProtectedPrintGroupPolicyState -ErrorAction SilentlyContinue
$out.WPP_GroupPolicyState = if ($wppGp) { [string]$wppGp.WindowsProtectedPrintGroupPolicyState } else { '(未设置/默认)' }
$wppMode = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Printers\WPP' -Name WindowsProtectedPrintMode -ErrorAction SilentlyContinue
$out.WPP_Mode = if ($wppMode) { [string]$wppMode.WindowsProtectedPrintMode } else { '(未设置/默认)' }
# Legacy 兼容：LanManager 认证级别 + 打印 RPC Named Pipe 协议回退
$lm = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Lsa' -Name LmCompatibilityLevel -ErrorAction SilentlyContinue
$out.LmCompatibilityLevel = if ($lm) { [string]$lm.LmCompatibilityLevel } else { '(未设置/默认)' }
$rpcPipe = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Printers\RPC' -Name RpcUseNamedPipeProtocol -ErrorAction SilentlyContinue
$out.RpcUseNamedPipeProtocol = if ($rpcPipe) { [string]$rpcPipe.RpcUseNamedPipeProtocol } else { '(未设置/默认)' }
$out | ConvertTo-Json -Depth 4 -Compress
'''

# 块5：SMB 配置 + 事件日志
_BLOCK_SMB_EVENTS = r'''
$out = [ordered]@{}
$client = Get-SmbClientConfiguration -ErrorAction SilentlyContinue
$out.client = if ($client) {
    [ordered]@{
        RequireSecuritySignature = $client.RequireSecuritySignature
        EnableInsecureGuestLogons = $client.EnableInsecureGuestLogons
        EnableSecuritySignature = $client.EnableSecuritySignature
    }
} else { [ordered]@{} }
$server = Get-SmbServerConfiguration -ErrorAction SilentlyContinue
$out.server = if ($server) {
    [ordered]@{
        EnableSMB1Protocol = $server.EnableSMB1Protocol
        EnableSecuritySignature = $server.EnableSecuritySignature
        RequireSecuritySignature = $server.RequireSecuritySignature
    }
} else { [ordered]@{} }
$out.events = @(Get-WinEvent -LogName 'Microsoft-Windows-PrintService/Admin' -MaxEvents 15 -ErrorAction SilentlyContinue | Select-Object TimeCreated,Id,LevelDisplayName,Message)
$out | ConvertTo-Json -Depth 5 -Compress
'''


# ==========================================================================
# 单采集函数（保留供动作/快照/兼容调用，采集主路径走合并块）
# ==========================================================================

def collect_system_info() -> Dict:
    return {
        "os": run_ps("(Get-CimInstance Win32_OperatingSystem).Caption"),
        "build": run_ps("(Get-CimInstance Win32_OperatingSystem).BuildNumber"),
        "arch": run_ps("(Get-CimInstance Win32_OperatingSystem).OSArchitecture"),
        "computer_name": run_ps("$env:COMPUTERNAME"),
        "domain": run_ps("(Get-CimInstance Win32_ComputerSystem).Domain"),
    }


def collect_spooler_state() -> Dict:
    status = run_ps("(Get-Service Spooler -ErrorAction SilentlyContinue).Status")
    start_mode = run_ps("(Get-Service Spooler -ErrorAction SilentlyContinue).StartType")
    path = run_ps("(Get-CimInstance Win32_Service -Filter \"Name='Spooler'\").PathName")
    deps = {}
    for svc in SPOOLER_DEPENDENCIES:
        deps[svc] = {
            "status": run_ps(f"(Get-Service {svc} -ErrorAction SilentlyContinue).Status"),
            "start_mode": run_ps(f"(Get-Service {svc} -ErrorAction SilentlyContinue).StartType"),
        }
    return {
        "status": status or "Unknown",
        "start_mode": start_mode or "Unknown",
        "path": path,
        "dependencies": deps,
    }


def collect_printers() -> List[Dict]:
    raw = run_ps(
        "Get-Printer -ErrorAction SilentlyContinue | "
        "Select-Object Name,DriverName,PortName,Shared,ShareName | ConvertTo-Json -Compress"
    )
    data = _parse_json(raw)
    if data is None:
        return []
    return [data] if isinstance(data, dict) else data


def collect_drivers() -> List[Dict]:
    raw = run_ps(
        "Get-PrinterDriver -ErrorAction SilentlyContinue | "
        "Select-Object Name,Manufacturer,MajorVersion,PrinterEnvironment | ConvertTo-Json -Compress"
    )
    data = _parse_json(raw)
    if data is None:
        return []
    return [data] if isinstance(data, dict) else data


def collect_ports() -> List[Dict]:
    raw = run_ps(
        "Get-PrinterPort -ErrorAction SilentlyContinue | "
        "Select-Object Name,Description,PrinterHostAddress,PortNumber | ConvertTo-Json -Compress"
    )
    data = _parse_json(raw)
    if data is None:
        return []
    return [data] if isinstance(data, dict) else data


def collect_jobs() -> List[Dict]:
    raw = run_ps(
        "Get-PrintJob -ErrorAction SilentlyContinue | "
        "Select-Object PrinterName,Id,DocumentName,JobStatus,Size | ConvertTo-Json -Compress"
    )
    data = _parse_json(raw)
    if data is None:
        return []
    return [data] if isinstance(data, dict) else data


def collect_network_profile() -> Dict:
    raw = run_ps(
        "Get-NetConnectionProfile -ErrorAction SilentlyContinue | "
        "Select-Object Name,NetworkCategory,IPv4Connectivity,InterfaceIndex | ConvertTo-Json -Compress"
    )
    data = _parse_json(raw)
    if data is None:
        return {}
    if isinstance(data, list):
        return data[0] if data else {}
    return data


def collect_firewall_rules() -> Dict:
    count = run_ps(
        "$groups = @('文件和打印机共享','File and Printer Sharing'); $n = 0; "
        "foreach ($g in $groups) { $n += @(Get-NetFirewallRule -DisplayGroup $g "
        "-ErrorAction SilentlyContinue | Where-Object {$_.Enabled -eq 'True'}).Count }; $n"
    )
    try:
        enabled_count = int(count) if count.isdigit() else 0
    except Exception:
        enabled_count = 0
    return {"display_group": "文件和打印机共享 / File and Printer Sharing",
            "enabled_count": enabled_count}


def collect_discovery_services() -> Dict:
    result = {}
    for svc in DISCOVERY_SERVICES:
        result[svc] = {
            "status": run_ps(f"(Get-Service {svc} -ErrorAction SilentlyContinue).Status"),
            "start_mode": run_ps(f"(Get-Service {svc} -ErrorAction SilentlyContinue).StartType"),
        }
    return result


def collect_registry_print() -> Dict:
    def _reg(path, name):
        return (
            run_ps(f"(Get-ItemProperty '{path}' -Name {name} -ErrorAction SilentlyContinue).{name}")
            or "(未设置/默认)"
        )

    return {
        "RpcAuthnLevelPrivacyEnabled": _reg(
            r"HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Print",
            "RpcAuthnLevelPrivacyEnabled",
        ),
        "RestrictDriverInstallationToAdministrators": _reg(
            r"HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Printers\PointAndPrint",
            "RestrictDriverInstallationToAdministrators",
        ),
        "Spooler_DependOnService": run_ps(
            "(Get-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\Spooler' "
            "-Name DependOnService -ErrorAction SilentlyContinue).DependOnService -join ','"
        )
        or "(未读取)",
        "HKCU_Connections": run_ps(
            "@(Get-ChildItem 'HKCU:\\Printers\\Connections' -ErrorAction SilentlyContinue).Count"
        )
        or "0",
        "WPP_GroupPolicyState": _reg(
            r"HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Printers\WPP",
            "WindowsProtectedPrintGroupPolicyState",
        ),
        "WPP_Mode": _reg(
            r"HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Printers\WPP",
            "WindowsProtectedPrintMode",
        ),
        "LmCompatibilityLevel": _reg(
            r"HKLM:\SYSTEM\CurrentControlSet\Control\Lsa",
            "LmCompatibilityLevel",
        ),
        "RpcUseNamedPipeProtocol": _reg(
            r"HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Printers\RPC",
            "RpcUseNamedPipeProtocol",
        ),
    }


def collect_smb_config() -> Dict:
    client = _parse_json(
        run_ps(
            "Get-SmbClientConfiguration | Select-Object RequireSecuritySignature,"
            "EnableInsecureGuestLogons,EnableSecuritySignature | ConvertTo-Json -Compress"
        )
    ) or {}
    server = _parse_json(
        run_ps(
            "Get-SmbServerConfiguration | Select-Object EnableSMB1Protocol,"
            "EnableSecuritySignature,RequireSecuritySignature | ConvertTo-Json -Compress"
        )
    ) or {}
    return {"client": client, "server": server}


def collect_print_events(max_events: int = 15) -> List[Dict]:
    raw = run_ps(
        f"Get-WinEvent -LogName 'Microsoft-Windows-PrintService/Admin' -MaxEvents {max_events} "
        f"-ErrorAction SilentlyContinue | Select-Object TimeCreated,Id,LevelDisplayName,Message | "
        f"ConvertTo-Json -Compress",
        timeout=20,
    )
    data = _parse_json(raw)
    if data is None:
        return []
    return [data] if isinstance(data, dict) else data


def probe_target(target_path: str) -> Dict:
    if not target_path:
        return {"status": "未指定目标"}
    match = re.match(r"^\\\\([^\\]+)\\", target_path)
    if not match:
        return {"status": r"路径格式错误，应为 \\HOST\Printer"}
    host = match.group(1)
    return {
        "host": host,
        "dns_resolution": run_ps(
            f"Resolve-DnsName {host} -ErrorAction SilentlyContinue | "
            f"Select-Object -First 1 -ExpandProperty IPAddress"
        )
        or "(解析失败)",
        "tcp445": run_ps(
            f"(Test-NetConnection -ComputerName {host} -Port 445 -WarningAction SilentlyContinue).TcpTestSucceeded"
        ),
        "tcp135": run_ps(
            f"(Test-NetConnection -ComputerName {host} -Port 135 -WarningAction SilentlyContinue).TcpTestSucceeded"
        ),
        "share_namespace": run_ps(f"Test-Path '{target_path}'"),
    }


def collect_all(role: str = "unknown", target: str = "") -> DiagnosisData:
    """主采集路径：5 个合并 PowerShell 块，替代串行 29 次 run_ps。"""
    data = DiagnosisData(
        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        role=role,
    )

    b1 = _parse_json(run_ps(_BLOCK_SYSTEM_SPOOLER)) or {}
    data.system = b1.get("system") or {}
    sp = b1.get("spooler") or {}
    if not isinstance(sp.get("dependencies"), dict):
        sp["dependencies"] = {}
    data.spooler = sp

    b2 = _parse_json(run_ps(_BLOCK_PRINTERS)) or {}
    data.printers = b2.get("printers") or []
    data.drivers = b2.get("drivers") or []
    data.ports = b2.get("ports") or []
    data.jobs = b2.get("jobs") or []

    b3 = _parse_json(run_ps(_BLOCK_NETWORK)) or {}
    data.network = b3.get("network") or {}
    data.firewall = b3.get("firewall") or {}
    disc = b3.get("discovery") or {}
    data.discovery = disc if isinstance(disc, dict) else {}

    b4 = _parse_json(run_ps(_BLOCK_REGISTRY)) or {}
    data.registry = b4 if isinstance(b4, dict) else {}

    b5 = _parse_json(run_ps(_BLOCK_SMB_EVENTS)) or {}
    data.smb = {
        "client": b5.get("client") or {},
        "server": b5.get("server") or {},
    }
    data.events = b5.get("events") or []

    if target:
        data.target_probe = probe_target(target)
    data.evidence = collect_evidence(data)
    return data


# 层级 → 证据字段路径（id 与前端 Evidence 区层字段路径一致，供 Finding.evidence_ids 引用）
_LAYER_FIELD_MAP = {
    "1. Spooler 服务": ["spooler.status", "spooler.start_mode", "spooler.path"],
    "2. 依赖服务": ["spooler.dependencies"],
    "3. 打印机清单": ["printers"],
    "4. 驱动": ["drivers"],
    "5. 网络配置": ["network"],
    "6. 防火墙规则": ["firewall"],
    "7. 网络发现": ["discovery"],
    "8. 注册表策略": ["registry"],
    "9. 端口": ["ports"],
    "10. 队列": ["jobs"],
    "11. 目标端探测": ["target_probe"],
    "12. 打印事件": ["events"],
    "附加": ["smb"],
}


def _dig(data: DiagnosisData, path: str):
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            cur = getattr(cur, part, None)
        if cur is None:
            return None
    return cur


def collect_evidence(data: DiagnosisData) -> List[Evidence]:
    """把采集结果落成证据清单；空值字段跳过，id 与前端层字段路径保持一致。"""
    evidence: List[Evidence] = []
    for layer, paths in _LAYER_FIELD_MAP.items():
        for path in paths:
            value = _dig(data, path)
            if value is None:
                continue
            evidence.append(Evidence(
                id=path,
                layer=layer,
                source="collect_all",
                value=value,
                status="ok",
                sensitive=False,
            ))
    return evidence
