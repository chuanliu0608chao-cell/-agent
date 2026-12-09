# -*- coding: utf-8 -*-
"""首页「电脑硬件 / 网络信息」只读采集。

边界：
- 只查询 CIM / NetTCPIP / netsh，不修改任何系统设置，不需要管理员；
- 不读取用户文件内容，序列号等标识只在本机界面展示，不上传；
- 温度、风扇转速需要厂商驱动或管理员接口，统一标注为「未采集」，
  不做假数据、不猜测。

数据分两类：
- overview()：硬件 + 网络，变化慢，缓存 30 秒；
- metrics()：CPU/内存/磁盘占用，前端每 5 秒轮询一次，单次一条 PowerShell。
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from typing import Any, Dict, List, Optional

from core.collectors import run_ps

CACHE_SECONDS = 30
FAIL_CACHE_SECONDS = 5
METRICS_TTL = 5
PRINT_STATUS_TTL = 15
PRINT_STATUS_FAIL_TTL = 5
_PS_TIMEOUT = 40

_CACHE: Dict[str, Any] = {"at": 0.0, "data": None}
_PRINT_CACHE: Dict[str, Any] = {"at": 0.0, "data": None}

# 本机打印链路常用的监听端口；只读取本机 Listen 状态，不做远端探测。
PRINT_PORTS = (135, 139, 445, 631, 9100)

# ------------------------------------------------------------------ 采集脚本
_HARDWARE_CMD = r'''
$ErrorActionPreference='SilentlyContinue'
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$bb = Get-CimInstance Win32_BaseBoard
$cpu = @(Get-CimInstance Win32_Processor)
$mem = @(Get-CimInstance Win32_PhysicalMemory)
$dd = @(Get-CimInstance Win32_DiskDrive)
$vol = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3")
$gpu = @(Get-CimInstance Win32_VideoController)
$gpuMem = @{}
$gpuClass = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
Get-ChildItem $gpuClass -ErrorAction SilentlyContinue | ForEach-Object {
  $entry = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue
  $desc = [string]$entry.DriverDesc
  if ($desc) {
    $bytes = 0
    $qw = $entry.'HardwareInformation.qwMemorySize'
    $ms = $entry.'HardwareInformation.MemorySize'
    if ($qw) { $bytes = [long]$qw }
    elseif ($ms) { $bytes = [long]$ms }
    if ($bytes -gt 0) { $gpuMem[$desc] = $bytes }
  }
}
$up = 0
if ($os.LastBootUpTime) { $up = [int]((Get-Date) - $os.LastBootUpTime).TotalSeconds }
[ordered]@{
  os = [ordered]@{
    caption = [string]$os.Caption
    version = [string]$os.Version
    build = [string]$os.BuildNumber
    arch = [string]$os.OSArchitecture
    uptime_seconds = $up
    boot_time = if ($os.LastBootUpTime) { $os.LastBootUpTime.ToString('yyyy-MM-dd HH:mm:ss') } else { '' }
  }
  computer = [ordered]@{
    manufacturer = [string]$cs.Manufacturer
    model = [string]$cs.Model
    domain = [string]$cs.Domain
    hostname = [string]$env:COMPUTERNAME
  }
  board = [ordered]@{
    manufacturer = [string]$bb.Manufacturer
    product = [string]$bb.Product
    serial = [string]$bb.SerialNumber
  }
  cpu = @($cpu | ForEach-Object {
    [ordered]@{
      name = ([string]$_.Name).Trim()
      cores = [int]$_.NumberOfCores
      threads = [int]$_.NumberOfLogicalProcessors
      max_mhz = [int]$_.MaxClockSpeed
      load = [int]$_.LoadPercentage
    }
  })
  memory = [ordered]@{
    total = [long]$os.TotalVisibleMemorySize * 1024
    free = [long]$os.FreePhysicalMemory * 1024
    modules = @($mem | ForEach-Object {
      [ordered]@{
        slot = [string]$_.DeviceLocator
        size = [long]$_.Capacity
        speed = [int]$_.Speed
        manufacturer = [string]$_.Manufacturer
      }
    })
  }
  disks = @($dd | ForEach-Object {
    [ordered]@{
      model = [string]$_.Model
      size = [long]$_.Size
      media = [string]$_.MediaType
      interface = [string]$_.InterfaceType
      status = [string]$_.Status
    }
  })
  volumes = @($vol | ForEach-Object {
    [ordered]@{
      drive = [string]$_.DeviceID
      label = [string]$_.VolumeName
      fs = [string]$_.FileSystem
      total = [long]$_.Size
      free = [long]$_.FreeSpace
    }
  })
  gpus = @($gpu | ForEach-Object {
    $gpuName = [string]$_.Name
    $ram = 0
    if ($gpuMem.ContainsKey($gpuName)) { $ram = [long]$gpuMem[$gpuName] }
    if ($ram -le 0 -and $_.AdapterRAM) {
      $ram = [long]$_.AdapterRAM
      if ($ram -lt 0) { $ram = 0 }
    }
    [ordered]@{
      name = $gpuName
      memory = $ram
      driver = [string]$_.DriverVersion
    }
  })
} | ConvertTo-Json -Depth 6 -Compress
'''

_NETWORK_CMD = r'''
$ErrorActionPreference='SilentlyContinue'
$ad = @(Get-NetAdapter | Select-Object Name,InterfaceDescription,ifIndex,MacAddress,LinkSpeed,Status,Virtual)
$cfg = @(Get-NetIPConfiguration | ForEach-Object {
  $dns = @(@($_.DNSServer) | ForEach-Object { @($_.ServerAddresses) })
  [ordered]@{
    alias = [string]$_.InterfaceAlias
    description = [string]$_.InterfaceDescription
    ipv4 = @(@($_.IPv4Address) | ForEach-Object { "$($_.IPAddress)/$($_.PrefixLength)" })
    ipv6 = @(@($_.IPv6Address) | ForEach-Object { "$($_.IPAddress)/$($_.PrefixLength)" })
    gateway = @(@($_.IPv4DefaultGateway) | ForEach-Object { [string]$_.NextHop })
    dns = $dns
    dhcp = [string]$_.NetIPv4Interface.Dhcp
  }
})
$prof = @(Get-NetConnectionProfile | ForEach-Object {
  [ordered]@{
    name = [string]$_.Name
    category = [string]$_.NetworkCategory
    ipv4 = [string]$_.IPv4Connectivity
    ipv6 = [string]$_.IPv6Connectivity
    ifIndex = [int]$_.InterfaceIndex
  }
})
$nb = @(Get-NetNeighbor -AddressFamily IPv4 | Where-Object {
  $_.IPAddress -and $_.LinkLayerAddress -and
  $_.State -ne 'Unreachable' -and $_.State -ne 'Incomplete' -and
  $_.LinkLayerAddress -ne 'FF-FF-FF-FF-FF-FF' -and
  $_.LinkLayerAddress -notlike '01-00-5E-*' -and
  $_.IPAddress -notlike '224.*' -and $_.IPAddress -notlike '239.*' -and
  $_.IPAddress -notlike '255.*' -and $_.IPAddress -notlike '*.255' -and
  $_.IPAddress -ne '0.0.0.0'
} | Select-Object -First 300 @{n='IPAddress';e={[string]$_.IPAddress}},
  @{n='LinkLayerAddress';e={[string]$_.LinkLayerAddress}},
  @{n='State';e={[string]$_.State}},
  @{n='InterfaceAlias';e={[string]$_.InterfaceAlias}})
$ssid = ''
$wlanState = ''
$w = (netsh wlan show interfaces) -join "`n"
if ($w -match '(?m)^\s*SSID\s*:\s*(.+?)\s*$') { $ssid = $Matches[1] }
if ($w -match '(?m)^\s*(?:State|状态)\s*:\s*(.+?)\s*$') { $wlanState = $Matches[1] }
[ordered]@{
  hostname = [string]$env:COMPUTERNAME
  adapters = $ad
  config = $cfg
  profiles = $prof
  neighbors = $nb
  wifi = [ordered]@{ ssid = $ssid; state = $wlanState }
} | ConvertTo-Json -Depth 6 -Compress
'''

_METRICS_CMD = r'''
$ErrorActionPreference='SilentlyContinue'
$cpu = @(Get-CimInstance Win32_Processor)
$os = Get-CimInstance Win32_OperatingSystem
$vol = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3")
[ordered]@{
  cpu_load = [int](($cpu | Measure-Object -Property LoadPercentage -Average).Average)
  memory = [ordered]@{
    total = [long]$os.TotalVisibleMemorySize * 1024
    free = [long]$os.FreePhysicalMemory * 1024
  }
  volumes = @($vol | ForEach-Object {
    [ordered]@{
      drive = [string]$_.DeviceID
      total = [long]$_.Size
      free = [long]$_.FreeSpace
    }
  })
} | ConvertTo-Json -Depth 4 -Compress
'''


_PRINT_STATUS_CMD = r'''
$ErrorActionPreference='SilentlyContinue'
$sp = Get-Service Spooler
$jobs = @(Get-PrintJob)
$last = @(Get-WinEvent -LogName 'Microsoft-Windows-PrintService/Operational' -MaxEvents 5 |
  ForEach-Object {
    $msg = [string]$_.Message
    if ($msg.Length -gt 160) { $msg = $msg.Substring(0, 160) }
    [ordered]@{
      time = $_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
      id = [int]$_.Id
      level = [string]$_.LevelDisplayName
      message = $msg
    }
  })
$listen = @(Get-NetTCPConnection -State Listen |
  Where-Object { $_.LocalPort -in @(135,139,445,631,9100) } |
  Select-Object LocalPort,LocalAddress |
  Sort-Object LocalPort -Unique)
[ordered]@{
  spooler = [ordered]@{
    status = [string]$sp.Status
    start = [string]$sp.StartType
  }
  job_count = [int]$jobs.Count
  jobs = @($jobs | Select-Object -First 5 PrinterName,Id,DocumentName,JobStatus,Size)
  last_events = $last
  listening_ports = $listen
} | ConvertTo-Json -Depth 5 -Compress
'''


# ------------------------------------------------------------------ 基础工具
def _json(raw: str) -> Optional[Any]:
    if not raw or raw.startswith("[采集失败]"):
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def _rows(value: Any) -> List[Dict[str, Any]]:
    if isinstance(value, list):
        return [x for x in value if isinstance(x, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _pick(row: Dict[str, Any], *names: str) -> Any:
    """PowerShell 属性名大小写不固定（Name / name），统一做大小写无关取值。"""
    if not isinstance(row, dict):
        return None
    lower = {str(key).lower(): value for key, value in row.items()}
    for name in names:
        value = lower.get(name.lower())
        if value is not None:
            return value
    return None


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except Exception:
        return 0


def _bytes(value: Any) -> int:
    n = _int(value)
    return n if n > 0 else 0


def _percent(used: int, total: int) -> int:
    if total <= 0:
        return 0
    return max(0, min(100, int(round(used * 100.0 / total))))


def _unique(items: List[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _etag(value: Any) -> str:
    """按内容生成弱 ETag，供前端 If-None-Match 判断快照是否变化。"""
    try:
        raw = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    except Exception:
        raw = str(value)
    return 'W/"{}"'.format(hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16])


_NEIGHBOR_STATES = {
    "0": "不可达", "1": "探测中", "2": "探测中", "3": "延迟",
    "4": "陈旧", "5": "可达", "6": "永久",
    "unreachable": "不可达", "incomplete": "不完整", "probe": "探测中",
    "delay": "延迟", "stale": "陈旧", "reachable": "可达",
    "permanent": "永久",
}


def _neighbor_state(value: Any) -> str:
    raw = _text(value)
    return _NEIGHBOR_STATES.get(raw.lower(), raw)


def _volume_rows(value: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in _rows(value):
        total = _bytes(_pick(row, "total", "size"))
        free = _bytes(_pick(row, "free", "freespace"))
        if total <= 0:
            continue
        used = max(0, total - free)
        drive = _text(_pick(row, "drive", "deviceid"))
        out.append({
            "drive": drive,
            "label": _text(_pick(row, "label", "volumename")),
            "fs": _text(_pick(row, "fs", "filesystem")),
            "total": total,
            "free": free,
            "used": used,
            "percent": _percent(used, total),
        })
    out.sort(key=lambda x: x["drive"])
    return out


# ------------------------------------------------------------------ 解析
def _parse_hardware(data: Any) -> Dict[str, Any]:
    if not isinstance(data, dict):
        return {"ok": False, "error": "硬件信息解析失败"}

    os_info = data.get("os") if isinstance(data.get("os"), dict) else {}
    computer = data.get("computer") if isinstance(data.get("computer"), dict) else {}
    board = data.get("board") if isinstance(data.get("board"), dict) else {}
    memory = data.get("memory") if isinstance(data.get("memory"), dict) else {}

    cpus = []
    for row in _rows(data.get("cpu")):
        cpus.append({
            "name": _text(row.get("name")),
            "cores": _int(row.get("cores")),
            "threads": _int(row.get("threads")),
            "max_mhz": _int(row.get("max_mhz")),
            "load": max(0, min(100, _int(row.get("load")))),
        })

    total = _bytes(memory.get("total"))
    free = _bytes(memory.get("free"))
    if free > total:
        free = total
    used = max(0, total - free)

    modules = []
    for row in _rows(memory.get("modules")):
        size = _bytes(row.get("size"))
        if size <= 0:
            continue
        modules.append({
            "slot": _text(row.get("slot")),
            "size": size,
            "speed": _int(row.get("speed")),
            "manufacturer": _text(row.get("manufacturer")),
        })

    disks = []
    for row in _rows(data.get("disks")):
        size = _bytes(row.get("size"))
        if size <= 0:
            continue
        disks.append({
            "model": _text(row.get("model")),
            "size": size,
            "media": _text(row.get("media")),
            "interface": _text(row.get("interface")),
            "status": _text(row.get("status")),
        })

    gpus = []
    for row in _rows(data.get("gpus")):
        name = _text(row.get("name"))
        if not name:
            continue
        gpus.append({
            "name": name,
            "memory": _bytes(row.get("memory")),
            "driver": _text(row.get("driver")),
            "virtual": any(tag in name.lower() for tag in (
                "remote display", "idddriver", "virtual", "oray",
                "parsec", "sunshine", "displaylink",
            )),
        })
    # 物理显卡优先，虚拟显示适配器放后面，避免把远程/串流显示当独显
    gpus.sort(key=lambda item: (bool(item.get("virtual")), item.get("name") or ""))

    return {
        "ok": True,
        "os": {
            "caption": _text(os_info.get("caption")),
            "version": _text(os_info.get("version")),
            "build": _text(os_info.get("build")),
            "arch": _text(os_info.get("arch")),
            "uptime_seconds": max(0, _int(os_info.get("uptime_seconds"))),
            "boot_time": _text(os_info.get("boot_time")),
        },
        "computer": {
            "manufacturer": _text(computer.get("manufacturer")),
            "model": _text(computer.get("model")),
            "domain": _text(computer.get("domain")),
            "hostname": _text(computer.get("hostname")),
        },
        "board": {
            "manufacturer": _text(board.get("manufacturer")),
            "product": _text(board.get("product")),
            "serial": _text(board.get("serial")),
        },
        "cpu": cpus,
        "memory": {
            "total": total,
            "free": free,
            "used": used,
            "percent": _percent(used, total),
            "modules": modules,
        },
        "disks": disks,
        "volumes": _volume_rows(data.get("volumes")),
        "gpus": gpus,
        # 透明说明：这些指标没有采集，而不是显示 0
        "unsupported": ["温度", "风扇转速", "电池健康度"],
    }


def _parse_network(data: Any) -> Dict[str, Any]:
    if not isinstance(data, dict):
        return {"ok": False, "error": "网络信息解析失败"}

    configs = {}
    for row in _rows(data.get("config")):
        alias = _text(_pick(row, "alias")).lower()
        if not alias:
            continue
        configs[alias] = row

    adapters = []
    for row in _rows(data.get("adapters")):
        name = _text(_pick(row, "name"))
        if not name:
            continue
        cfg = configs.get(name.lower()) or {}
        dhcp_raw = _text(_pick(cfg, "dhcp")).lower()
        adapters.append({
            "name": name,
            "description": _text(_pick(row, "interfaceDescription", "description")),
            "mac": _text(_pick(row, "macAddress", "mac")),
            "speed": _text(_pick(row, "linkSpeed", "speed")),
            "status": _text(_pick(row, "status")),
            "virtual": bool(_pick(row, "virtual")),
            "ipv4": _unique([_text(x) for x in (_pick(cfg, "ipv4") or []) if _text(x)]),
            "ipv6": _unique([_text(x) for x in (_pick(cfg, "ipv6") or []) if _text(x)]),
            "gateway": _unique([_text(x) for x in (_pick(cfg, "gateway") or []) if _text(x)]),
            "dns": _unique([_text(x) for x in (_pick(cfg, "dns") or []) if _text(x)]),
            "dhcp": dhcp_raw in ("dhcp", "enabled", "true"),
        })

    # 已连接优先，虚拟网卡靠后，同名稳定排序
    adapters.sort(key=lambda a: (a["status"].lower() != "up", a["virtual"], a["name"].lower()))

    profiles = []
    for row in _rows(data.get("profiles")):
        profiles.append({
            "name": _text(_pick(row, "name")),
            "category": _text(_pick(row, "category")),
            "ipv4": _text(_pick(row, "ipv4")),
            "ipv6": _text(_pick(row, "ipv6")),
        })

    neighbors = []
    seen = set()
    for row in _rows(data.get("neighbors")):
        ip = _text(_pick(row, "ipAddress", "ip"))
        mac = _text(_pick(row, "linkLayerAddress", "mac")).upper()
        if not ip or not mac:
            continue
        key = (ip, mac)
        if key in seen:
            continue
        seen.add(key)
        neighbors.append({
            "ip": ip,
            "mac": mac,
            "state": _neighbor_state(_pick(row, "state")),
            "adapter": _text(_pick(row, "interfaceAlias", "adapter")),
        })

    def sort_key(item: Dict[str, Any]):
        parts = item["ip"].split(".")
        try:
            return tuple(int(p) for p in parts)
        except Exception:
            return (999, 999, 999, 999)

    neighbors.sort(key=sort_key)
    neighbors = neighbors[:200]

    wifi = data.get("wifi") if isinstance(data.get("wifi"), dict) else {}
    up_count = sum(1 for a in adapters if a["status"].lower() == "up")

    return {
        "ok": True,
        "hostname": _text(data.get("hostname")),
        "adapters": adapters,
        "profiles": profiles,
        "neighbors": neighbors,
        "wifi": {"ssid": _text(wifi.get("ssid")), "state": _text(wifi.get("state"))},
        "counts": {"total": len(adapters), "up": up_count},
    }


# ------------------------------------------------------------------ 对外接口
def _collect_hardware() -> Dict[str, Any]:
    raw = run_ps(_HARDWARE_CMD, timeout=_PS_TIMEOUT)
    data = _json(raw)
    if data is None:
        return {"ok": False, "error": "读取硬件信息失败（WMI 未返回数据）"}
    parsed = _parse_hardware(data)
    if not parsed.get("ok"):
        parsed["error"] = "硬件信息字段不完整"
    return parsed


def _collect_network() -> Dict[str, Any]:
    raw = run_ps(_NETWORK_CMD, timeout=_PS_TIMEOUT)
    data = _json(raw)
    if data is None:
        return {"ok": False, "error": "读取网络信息失败（NetTCPIP 未返回数据）"}
    parsed = _parse_network(data)
    if not parsed.get("ok"):
        parsed["error"] = "网络信息字段不完整"
    return parsed


def overview(force: bool = False) -> Dict[str, Any]:
    """硬件 + 网络概览；30 秒内复用缓存，失败时 5 秒后重试。"""
    now = time.time()
    cached = _CACHE.get("data")
    ttl = CACHE_SECONDS if (cached or {}).get("ok") else FAIL_CACHE_SECONDS
    if cached and not force and now - float(_CACHE.get("at") or 0) < ttl:
        return cached

    with ThreadPoolExecutor(max_workers=2) as pool:
        hw_future = pool.submit(_collect_hardware)
        net_future = pool.submit(_collect_network)
        hardware = hw_future.result()
        network = net_future.result()

    data = {
        "ok": bool(hardware.get("ok")) or bool(network.get("ok")),
        "hardware": hardware,
        "network": network,
        "collected_at": int(now),
        "fetched_at": int(now),
        "ttl": CACHE_SECONDS if (hardware.get("ok") or network.get("ok")) else FAIL_CACHE_SECONDS,
        "source": "cim+netip",
    }
    data["etag"] = _etag({
        "hardware": hardware,
        "network": network,
        "collected_at": data["collected_at"],
    })
    _CACHE["at"] = now
    _CACHE["data"] = data
    return data


def clear_cache() -> None:
    _CACHE["at"] = 0.0
    _CACHE["data"] = None
    _PRINT_CACHE["at"] = 0.0
    _PRINT_CACHE["data"] = None


# ------------------------------------------------------------------ 实时占用（Win32 API）
class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


def _filetime_value(value: "_FILETIME") -> int:
    return (int(value.dwHighDateTime) << 32) | int(value.dwLowDateTime)


def _sample_cpu_times() -> Optional[tuple]:
    if os.name != "nt":
        return None
    try:
        idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
        ok = ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
        if not ok:
            return None
        return (_filetime_value(idle), _filetime_value(kernel), _filetime_value(user))
    except Exception:
        return None


_CPU_SAMPLE: Optional[tuple] = _sample_cpu_times()


def _cpu_native() -> Optional[int]:
    """用 GetSystemTimes 的两次采样差值算总体 CPU 占用率。"""
    global _CPU_SAMPLE
    current = _sample_cpu_times()
    if current is None:
        return None
    previous, _CPU_SAMPLE = _CPU_SAMPLE, current
    if previous is None:
        return None
    delta_idle = current[0] - previous[0]
    delta_total = (current[1] - previous[1]) + (current[2] - previous[2])
    if delta_total <= 0:
        return None
    load = (1.0 - delta_idle / delta_total) * 100.0
    return max(0, min(100, int(round(load))))


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _memory_native() -> Optional[Dict[str, Any]]:
    if os.name != "nt":
        return None
    try:
        status = _MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
    except Exception:
        return None
    total = int(status.ullTotalPhys)
    free = int(status.ullAvailPhys)
    if total <= 0:
        return None
    used = max(0, total - free)
    return {"total": total, "free": free, "used": used, "percent": _percent(used, total)}


def _fixed_drives() -> List[str]:
    if os.name != "nt":
        return []
    try:
        candidates = os.listdrives()
    except Exception:
        return []
    drives: List[str] = []
    for drive in candidates:
        try:
            if ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(drive)) != 3:
                continue
        except Exception:
            continue
        drives.append(drive)
    return drives


def _volumes_native() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for drive in _fixed_drives():
        try:
            usage = shutil.disk_usage(drive)
        except Exception:
            continue
        total = int(usage.total)
        if total <= 0:
            continue
        free = int(usage.free)
        used = max(0, total - free)
        out.append({
            "drive": drive.rstrip("\\/"),
            "label": "",
            "fs": "",
            "total": total,
            "free": free,
            "used": used,
            "percent": _percent(used, total),
        })
    out.sort(key=lambda x: x["drive"])
    return out


def _parse_print_status(data: Any) -> Dict[str, Any]:
    if not isinstance(data, dict):
        return {
            "ok": False, "error": "读取打印服务状态失败", "spooler": {},
            "job_count": 0, "jobs": [], "recent_events": [],
            "listening": [], "ports": {},
        }

    spooler = data.get("spooler") if isinstance(data.get("spooler"), dict) else {}
    jobs = []
    for row in _rows(data.get("jobs")):
        jobs.append({
            "printer": _text(_pick(row, "printerName", "printer")),
            "id": _int(_pick(row, "id")),
            "document": _text(_pick(row, "documentName", "document")),
            "status": _text(_pick(row, "jobStatus", "status")),
            "size": _bytes(_pick(row, "size")),
        })

    events = []
    for row in _rows(data.get("last_events")):
        events.append({
            "time": _text(_pick(row, "time")),
            "id": _int(_pick(row, "id")),
            "level": _text(_pick(row, "level")),
            "message": _text(_pick(row, "message"))[:160],
        })

    listening = []
    for row in _rows(data.get("listening_ports")):
        port = _int(_pick(row, "localPort", "port"))
        if port <= 0:
            continue
        listening.append({
            "port": port,
            "address": _text(_pick(row, "localAddress", "address")),
        })
    listening.sort(key=lambda item: item["port"])

    ports = {str(port): any(item["port"] == port for item in listening)
             for port in PRINT_PORTS}

    return {
        "ok": True,
        "spooler": {
            "status": _text(spooler.get("status")) or "Unknown",
            "start": _text(spooler.get("start")) or "Unknown",
        },
        "job_count": max(0, _int(data.get("job_count"))),
        "jobs": jobs,
        "recent_events": events,
        "listening": listening,
        "ports": ports,
        "error": "",
    }


def _collect_print_status() -> Dict[str, Any]:
    raw = run_ps(_PRINT_STATUS_CMD, timeout=20)
    data = _json(raw)
    if data is None:
        return _parse_print_status(None)
    parsed = _parse_print_status(data)
    parsed["at"] = int(time.time())
    parsed["source"] = "powershell"
    return parsed


def print_status(force: bool = False) -> Dict[str, Any]:
    """打印服务状态：Spooler、队列作业、最近事件、本机监听端口。

    与 metrics 分开做 15 秒缓存：5 秒轮询不必反复起 PowerShell。
    """
    now = time.time()
    cached = _PRINT_CACHE.get("data")
    ttl = PRINT_STATUS_TTL if (cached or {}).get("ok") else PRINT_STATUS_FAIL_TTL
    if cached and not force and now - float(_PRINT_CACHE.get("at") or 0) < ttl:
        return cached

    data = _collect_print_status()
    _PRINT_CACHE["at"] = now
    _PRINT_CACHE["data"] = data
    return data


def metrics() -> Dict[str, Any]:
    """CPU / 内存 / 磁盘占用，供首页每 5 秒轮询。

    走 Win32 API（只读、无子进程），避免每 5 秒起一次 PowerShell；
    拿不到时再退回 PowerShell，保证非 Windows 或异常环境仍有数据。
    """
    fast = _metrics_native()
    source = "win32"
    if fast is None:
        fast = _metrics_powershell()
        source = "powershell"
    if not fast.get("ok"):
        return fast

    fast["print"] = print_status()
    fast["collected_at"] = int(fast.get("at") or time.time())
    fast["ttl"] = METRICS_TTL
    fast["source"] = source
    fast["etag"] = _etag({
        "cpu_load": fast.get("cpu_load"),
        "memory": fast.get("memory"),
        "volumes": fast.get("volumes"),
        "print": fast.get("print"),
        "collected_at": fast["collected_at"],
    })
    return fast


def _metrics_native() -> Optional[Dict[str, Any]]:
    if os.name != "nt":
        return None
    try:
        memory = _memory_native()
        volumes = _volumes_native()
    except Exception:
        return None
    if memory is None:
        return None
    return {
        "ok": True,
        "cpu_load": _cpu_native(),
        "memory": memory,
        "volumes": volumes,
        "at": int(time.time()),
    }


def _metrics_powershell() -> Dict[str, Any]:
    raw = run_ps(_METRICS_CMD, timeout=20)
    data = _json(raw)
    if not isinstance(data, dict):
        return {"ok": False, "error": "读取实时占用失败"}

    mem = data.get("memory") if isinstance(data.get("memory"), dict) else {}
    total = _bytes(mem.get("total"))
    free = _bytes(mem.get("free"))
    if free > total:
        free = total
    used = max(0, total - free)

    return {
        "ok": True,
        "cpu_load": max(0, min(100, _int(data.get("cpu_load")))),
        "memory": {
            "total": total,
            "free": free,
            "used": used,
            "percent": _percent(used, total),
        },
        "volumes": _volume_rows(data.get("volumes")),
        "at": int(time.time()),
    }
