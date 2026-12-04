# -*- coding: utf-8 -*-
"""WinRM 远程运维核心模块：连接管理、命令执行、健康评分。

依赖 pywinrm（pip install pywinrm）。
目标机器必须预先开启 WinRM：
  winrm quickconfig
  winrm set winrm/config/service @{AllowUnencrypted="true"}  # 内网可开
  winrm set winrm/config/service/auth @{Basic="true"}        # 内网可开
"""
from __future__ import annotations

import json
import socket
import time
from typing import Any, Dict, List, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    import winrm
    _WINRM_OK = True
except ImportError:
    _WINRM_OK = False

_TIMEOUT = 60


def winrm_available() -> bool:
    return _WINRM_OK


def _make_session(host: str, user: str, password: str, port: int = 5985,
                  use_ssl: bool = False) -> Any:
    protocol = "https" if use_ssl else "http"
    auth = (user, password)
    return winrm.Session(
        f"{protocol}://{host}:{port}/wsman",
        auth=auth,
        transport="ntlm",
        server_cert_validation="ignore" if use_ssl else "validate",
        timeout=_TIMEOUT,
    )


def _ping(host: str, timeout: int = 3) -> bool:
    try:
        socket.setdefaulttimeout(timeout)
        socket.gethostbyname(host)
        return True
    except Exception:
        return False


def _tcp_port(host: str, port: int, timeout: int = 3) -> bool:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        s.connect((host, port))
        s.close()
        return True
    except Exception:
        return False


def check_host(host: str, user: str = "", password: str = "",
               port: int = 5985, timeout: int = 5) -> Dict[str, Any]:
    result: Dict[str, Any] = {"host": host, "ok": False, "details": []}
    if not _ping(host, timeout):
        result["details"].append("ping failed")
        return result
    result["details"].append("ping OK")
    winrm_ok = _tcp_port(host, port, timeout)
    if not winrm_ok:
        result["details"].append(f"WinRM:{port} unreachable")
        return result
    result["details"].append(f"WinRM:{port} OK")
    if user and password:
        try:
            session = _make_session(host, user, password, port)
            r = session.run_ps("Write-Output 'connected'")
            if r.status_code == 0:
                result["ok"] = True
                result["details"].append("authentication OK")
            else:
                result["details"].append(f"auth failed: {r.std_err[:200]}")
        except Exception as exc:
            result["details"].append(f"connection error: {exc}")
    else:
        result["ok"] = True
        result["details"].append("no credentials, connectivity only")
    return result


def run_remote_ps(host: str, user: str, password: str, command: str,
                  port: int = 5985, timeout: int = 60) -> Dict[str, Any]:
    if not _WINRM_OK:
        return {"ok": False, "error": "pywinrm not installed"}
    try:
        session = _make_session(host, user, password, port)
        r = session.run_ps(command)
        if r.status_code == 0:
            return {"ok": True, "stdout": r.std_out.strip(), "stderr": r.std_err.strip()[:500]}
        return {"ok": False, "error": r.std_err.strip()[:500], "stdout": r.std_out.strip()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def batch_check(hosts: List[str], user: str = "", password: str = "",
                port: int = 5985, timeout: int = 5) -> List[Dict[str, Any]]:
    results = []
    def _check_one(h):
        return check_host(h, user, password, port, timeout)
    with ThreadPoolExecutor(max_workers=min(20, len(hosts))) as pool:
        futures = {pool.submit(_check_one, h): h for h in hosts}
        for f in as_completed(futures):
            results.append(f.result())
    return results


def run_diagnosis_remote(host: str, user: str, password: str,
                         role: str = "unknown",
                         port: int = 5985) -> Dict[str, Any]:
    cmd = r'''
$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
$out = [ordered]@{}
$out.system = [ordered]@{ caption=$os.Caption; version=$os.Version; build=$os.BuildNumber; arch=$os.OSArchitecture }
$sp = Get-Service Spooler -ErrorAction SilentlyContinue
$out.spooler = [ordered]@{ status=[string]$sp.Status; start_type=[string]$sp.StartType }
$out.printers = @(Get-CimInstance Win32_Printer -ErrorAction SilentlyContinue | Select-Object Name,DriverName,PortName,Shared,ShareName,Default | ConvertTo-Json -Compress)
$out.drivers = @(Get-CimInstance Win32_PrinterDriver -ErrorAction SilentlyContinue | Select-Object Name,Version,DriverPath | ConvertTo-Json -Compress)
$out.ports = @(Get-CimInstance Win32_TCPIPPrinterPort -ErrorAction SilentlyContinue | Select-Object Name,HostAddress | ConvertTo-Json -Compress)
$out.jobs = @(Get-CimInstance Win32_PrintJob -ErrorAction SilentlyContinue | Select-Object Name,Status,PrinterName | ConvertTo-Json -Compress)
$out.wmi_ok = $true
$out | ConvertTo-Json -Depth 5 -Compress
'''
    result = run_remote_ps(host, user, password, cmd, port)
    if not result.get("ok"):
        return result
    try:
        data = json.loads(result["stdout"])
        return {"ok": True, "data": data, "host": host}
    except Exception:
        return {"ok": False, "error": "parse failed", "raw": result["stdout"]}


def run_asset_inventory(host: str, user: str, password: str,
                        port: int = 5985) -> Dict[str, Any]:
    cmd = r'''
$out = [ordered]@{}
$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
$out.os = [ordered]@{ name=$os.Caption; version=$os.Version; build=$os.BuildNumber }
$cs = Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue
$out.computer = [ordered]@{ name=$cs.Name; manufacturer=$cs.Manufacturer; model=$cs.Model; total_ram_gb=[math]::Round($cs.TotalPhysicalMemory/1GB,1) }
$cpu = Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue
$out.cpu = [ordered]@{ name=$cpu.Name; cores=$cpu.NumberOfCores; threads=$cpu.NumberOfLogicalProcessors }
$disks = @(Get-CimInstance Win32_DiskDrive -ErrorAction SilentlyContinue | ForEach-Object {
    [ordered]@{ device=$_.DeviceID; model=$_.Model; size_gb=[math]::Round($_.Size/1GB,1); interface=$_.InterfaceType }
})
$out.disks = $disks
$vols = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" -ErrorAction SilentlyContinue | ForEach-Object {
    [ordered]@{ letter=$_.DeviceID; size_gb=[math]::Round($_.Size/1GB,1); free_gb=[math]::Round($_.FreeSpace/1GB,1); pct_free=[math]::Round($_.FreeSpace/$_.Size*100,1) }
})
$out.volumes = $vols
$sw = @(Get-CimInstance Win32_Product -ErrorAction SilentlyContinue | Select-Object Name,Version | ConvertTo-Json -Compress)
$out.software_count = ($sw.Length)
$out | ConvertTo-Json -Depth 5 -Compress
'''
    result = run_remote_ps(host, user, password, cmd, port)
    if not result.get("ok"):
        return result
    try:
        data = json.loads(result["stdout"])
        return {"ok": True, "data": data, "host": host}
    except Exception:
        return {"ok": False, "error": "parse inventory failed", "raw": result["stdout"]}


def run_service_list(host: str, user: str, password: str,
                     port: int = 5985) -> Dict[str, Any]:
    cmd = r'''
Get-Service | Select-Object Name,DisplayName,Status,StartType | ConvertTo-Json -Depth 2 -Compress
'''
    result = run_remote_ps(host, user, password, cmd, port)
    if not result.get("ok"):
        return result
    try:
        services = json.loads(result["stdout"])
        running = sum(1 for s in services if s.get("Status") == "Running")
        stopped = sum(1 for s in services if s.get("Status") == "Stopped")
        return {"ok": True, "services": services, "total": len(services),
                "running": running, "stopped": stopped, "host": host}
    except Exception:
        return {"ok": False, "error": "parse services failed", "raw": result["stdout"]}


def run_process_list(host: str, user: str, password: str,
                     port: int = 5985) -> Dict[str, Any]:
    cmd = r'''
Get-Process | Sort-Object CPU -Descending | Select-Object -First 50 Name,ID,CPU,WorkingSet64,MainWindowTitle | ConvertTo-Json -Compress
'''
    result = run_remote_ps(host, user, password, cmd, port)
    if not result.get("ok"):
        return result
    try:
        procs = json.loads(result["stdout"])
        return {"ok": True, "processes": procs, "count": len(procs), "host": host}
    except Exception:
        return {"ok": False, "error": "parse processes failed", "raw": result["stdout"]}


def run_disk_health(host: str, user: str, password: str,
                    port: int = 5985) -> Dict[str, Any]:
    cmd = r'''
$out = @()
foreach ($disk in Get-CimInstance Win32_DiskDrive -ErrorAction SilentlyContinue) {
    $out += [ordered]@{
        device = $disk.DeviceID
        model = $disk.Model
        size_gb = [math]::Round($disk.Size/1GB,1)
        interface = $disk.InterfaceType
        status = $disk.Status
    }
}
$vols = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" -ErrorAction SilentlyContinue | ForEach-Object {
    [ordered]@{
        letter = $_.DeviceID
        volume_name = $_.VolumeName
        size_gb = [math]::Round($_.Size/1GB,1)
        free_gb = [math]::Round($_.FreeSpace/1GB,1)
        pct_free = [math]::Round($_.FreeSpace/$_.Size*100,1)
        status = if ($_.FreeSpace/$_.Size -lt 0.05) { "FAIL" } elseif ($_.FreeSpace/$_.Size -lt 0.1) { "WARN" } else { "OK" }
    }
})
$result = [ordered]@{ disks = $out; volumes = $vols }
$result | ConvertTo-Json -Depth 5 -Compress
'''
    result = run_remote_ps(host, user, password, cmd, port)
    if not result.get("ok"):
        return result
    try:
        data = json.loads(result["stdout"])
        return {"ok": True, "data": data, "host": host}
    except Exception:
        return {"ok": False, "error": "parse disk health failed", "raw": result["stdout"]}


def run_net_test(host: str, user: str, password: str,
                 targets: List[str], port: int = 5985) -> Dict[str, Any]:
    target_json = json.dumps(targets)
    cmd = f'''
$targets = {target_json}
$results = @()
foreach ($t in $targets) {{
    $ping = Test-Connection -ComputerName $t -Count 2 -Quiet -ErrorAction SilentlyContinue
    $tcp445 = (Test-NetConnection -ComputerName $t -Port 445 -WarningAction SilentlyContinue).TcpTestSucceeded
    $results += [ordered]@{{ target=$t; ping=$ping; tcp445=$tcp445 }}
}}
$results | ConvertTo-Json -Compress
'''
    result = run_remote_ps(host, user, password, cmd, port)
    if not result.get("ok"):
        return result
    try:
        data = json.loads(result["stdout"])
        return {"ok": True, "tests": data, "host": host}
    except Exception:
        return {"ok": False, "error": "parse net test failed", "raw": result["stdout"]}
