# -*- coding: utf-8 -*-

"""系统体检（只读）：端口监听矩阵、服务依赖与失败事件、系统日志聚合，

时间同步状态、关键服务组、.NET/运行库检测、磁盘健康（SMART/存储控制器只读状态）。



安全约束：

- 只调用 Get-* / w32tm query / reg query / 事件日志查询，不含任何 Set-/Remove-/Restart- 命令；

- 结果只用于界面呈现与诊断建议，不自动执行修复；

- 事件消息截断到 240 字，避免日志体积过大。

"""

import json

import re

import time

from typing import Any, Dict, List



from core.collectors import run_ps



WATCH_PORTS: Dict[int, str] = {

    445: "SMB 共享",

    139: "NetBIOS",

    135: "RPC 终结点",

    9100: "RAW 打印",

    631: "IPP 打印",

    515: "LPD 打印",

    5357: "WSD 打印",

    3702: "WS-Discovery",

    3700: "WSD 事件",

    17800: "手机打印页",

    17798: "静默打印服务",

    161: "SNMP",

}



SERVICE_NAMES = [

    "Spooler", "RPCSS", "RpcEptMapper", "DcomLaunch",

    "LanmanServer", "LanmanWorkstation",

    "FDResPub", "fdPHost", "SSDPSRV", "upnphost",

    "PrintNotify", "WSDPrintDevice",

]



# 关键服务组（只读检测）：组名 -> [(服务名, 说明)]

SERVICE_GROUPS: Dict[str, List[tuple]] = {

    "打印与共享": [

        ("Spooler", "打印后台处理程序"),

        ("LanmanServer", "Server/SMB 共享"),

        ("LanmanWorkstation", "Workstation/SMB 客户端"),

        ("FDResPub", "Function Discovery 发布"),

        ("fdPHost", "Function Discovery 主机"),

        ("SSDPSRV", "SSDP 发现"),

    ],

    "Windows 更新与安装": [

        ("wuauserv", "Windows Update"),

        ("BITS", "后台智能传输"),

        ("CryptSvc", "加密服务"),

        ("msiserver", "Windows Installer"),

        ("TrustedInstaller", "模块安装程序"),

    ],

    "时间与网络基础": [

        ("W32Time", "Windows 时间"),

        ("Dhcp", "DHCP 客户端"),

        ("Dnscache", "DNS 客户端"),

        ("NlaSvc", "网络位置感知"),

    ],

    "RPC 与系统核心": [

        ("RPCSS", "远程过程调用"),

        ("RpcEptMapper", "RPC 终结点映射"),

        ("DcomLaunch", "DCOM 启动"),

        ("EventLog", "Windows 事件日志"),

    ],

}



LOG_FOCUS: Dict[int, Dict[str, str]] = {

    808: {"provider": "PrintService", "label": "打印作业失败"},

    372: {"provider": "PrintService", "label": "驱动/端口异常"},

    511: {"provider": "PrintService", "label": "打印服务异常"},

    7000: {"provider": "Service Control Manager", "label": "服务启动失败"},

    7009: {"provider": "Service Control Manager", "label": "服务启动超时"},

    7011: {"provider": "Service Control Manager", "label": "服务调用挂起"},

    7031: {"provider": "Service Control Manager", "label": "服务意外终止"},

    7034: {"provider": "Service Control Manager", "label": "服务异常停止"},

    41: {"provider": "Kernel-Power", "label": "非正常关机/蓝屏重启"},

    1001: {"provider": "BugCheck", "label": "蓝屏记录"},

    7: {"provider": "Disk", "label": "磁盘坏块"},

    11: {"provider": "Disk", "label": "磁盘控制器错误"},

    51: {"provider": "Disk", "label": "分页/写盘错误"},

    17: {"provider": "WHEA-Logger", "label": "硬件纠正错误"},

    18: {"provider": "WHEA-Logger", "label": "硬件致命错误"},

    19: {"provider": "WHEA-Logger", "label": "硬件错误"},

    1000: {"provider": "Application Error", "label": "程序崩溃"},

}





def _json(command: str, timeout: int = 45) -> Any:

    raw = run_ps(command, timeout=timeout)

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

        return [item for item in value if isinstance(item, dict)]

    if isinstance(value, dict):

        return [value]

    return []





def collect_ports() -> Dict[str, Any]:

    ports = ",".join(str(p) for p in WATCH_PORTS)

    cmd = (

        "$ErrorActionPreference='SilentlyContinue'; "

        "$listen = @(Get-NetTCPConnection -State Listen); "

        "$procs = @{}; Get-Process | ForEach-Object { $procs[[int]$_.Id] = $_.ProcessName }; "

        "$watch = @(" + ports + "); "

        "$rows = @(); "

        "foreach ($p in $watch) { "

        "foreach ($c in @($listen | Where-Object { $_.LocalPort -eq $p })) { "

        "$rows += [ordered]@{ port = $p; address = [string]$c.LocalAddress; "

        "pid = [int]$c.OwningProcess; process = [string]$procs[[int]$c.OwningProcess] } } }; "

        "$tw = @(Get-NetTCPConnection -State TimeWait).Count; "

        "[ordered]@{ listening = $rows; total = @($listen).Count; time_wait = [int]$tw } | "

        "ConvertTo-Json -Depth 4 -Compress"

    )

    data = _json(cmd, timeout=40)

    if not isinstance(data, dict):

        return {"listening": [], "total": 0, "time_wait": 0, "error": "端口采集失败"}

    return {

        "listening": _as_list(data.get("listening")),

        "total": int(data.get("total") or 0),

        "time_wait": int(data.get("time_wait") or 0),

    }





def collect_services() -> List[Dict[str, Any]]:

    names = ",".join("'{}'".format(n) for n in SERVICE_NAMES)

    cmd = (

        "$ErrorActionPreference='SilentlyContinue'; "

        "$names = @(" + names + "); "

        "$rows = @(); "

        "foreach ($n in $names) { "

        "$s = Get-Service $n -ErrorAction SilentlyContinue; "

        "if ($s) { "

        "$deps = @($s.ServicesDependedOn | ForEach-Object { [ordered]@{ name = $_.Name; status = [string]$_.Status } }); "

        "$rows += [ordered]@{ name = $s.Name; display = [string]$s.DisplayName; "

        "status = [string]$s.Status; start = [string]$s.StartType; deps = $deps } } }; "

        "$rows | ConvertTo-Json -Depth 5 -Compress"

    )

    data = _json(cmd, timeout=30)

    return _as_list(data)





def collect_service_groups() -> List[Dict[str, Any]]:

    """按组采集关键服务状态（只读）。"""

    all_names = []

    for items in SERVICE_GROUPS.values():

        for name, _ in items:

            if name not in all_names:

                all_names.append(name)

    names = ",".join("'{}'".format(n) for n in all_names)

    cmd = (

        "$ErrorActionPreference='SilentlyContinue'; "

        "$names = @(" + names + "); "

        "$rows = @{}; "

        "foreach ($n in $names) { "

        "$s = Get-Service $n -ErrorAction SilentlyContinue; "

        "if ($s) { $rows[$n] = [ordered]@{ status = [string]$s.Status; start = [string]$s.StartType } } "

        "else { $rows[$n] = [ordered]@{ status = 'NotFound'; start = '' } } }; "

        "$rows | ConvertTo-Json -Depth 4 -Compress"

    )

    data = _json(cmd, timeout=30)

    if not isinstance(data, dict):

        data = {}

    groups: List[Dict[str, Any]] = []

    for group_name, items in SERVICE_GROUPS.items():

        rows = []

        for name, desc in items:

            info = data.get(name) if isinstance(data.get(name), dict) else {}

            rows.append({

                "name": name,

                "desc": desc,

                "status": str(info.get("status") or "Unknown"),

                "start": str(info.get("start") or ""),

            })

        groups.append({"group": group_name, "items": rows})

    return groups





def collect_dotnet_runtimes() -> Dict[str, Any]:

    """只读：检测 .NET Framework 已安装版本与常见 VC++ 运行库线索。"""

    ps = r"""

$ndp = 'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP'

$fw = @()

if (Test-Path $ndp) {

    Get-ChildItem $ndp -ErrorAction SilentlyContinue | ForEach-Object {

        $n = $_.PSChildName

        if ($n -match '^v4') {

            $full = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue

            if ($full.Release) { $fw += [ordered]@{name = 'v4.x'; version = $full.Version; release = $full.Release; install = $full.Install } }

        } elseif ($n -match '^v[1-3]') {

            $full = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue

            $fw += [ordered]@{name = $n; version = [string]$full.Version; release = ''; install = [string]$full.Install }

        }

    }

}

$vc = @()

$vcRoots = @(

    'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64',

    'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x86'

)

foreach ($r in $vcRoots) {

    if (Test-Path $r) {

        $p = Get-ItemProperty $r -ErrorAction SilentlyContinue

        if ($p) { $vc += [ordered]@{key = $r; version = [string]$p.Version; installed = $p.Installed } }

    }

}

[ordered]@{framework = $fw; vcredist = $vc} | ConvertTo-Json -Depth 4 -Compress

"""

    data = _json(ps, timeout=30)

    if not isinstance(data, dict):

        return {"framework": [], "vcredist": [], "error": "读取失败"}

    return {

        "framework": _as_list(data.get("framework")) if isinstance(data.get("framework"), list) else ([data.get("framework")] if isinstance(data.get("framework"), dict) else []),

        "vcredist": _as_list(data.get("vcredist")) if isinstance(data.get("vcredist"), list) else ([data.get("vcredist")] if isinstance(data.get("vcredist"), dict) else []),

    }






def collect_startup_items() -> Dict[str, Any]:
    """只读：枚举注册表开机启动项（Run/RunOnce）与启动文件夹，不自动修改。"""

    ps = r"""

$ErrorActionPreference='SilentlyContinue';

$rows = @();

# HKCU/HKLM Run 与 RunOnce

$roots = @(

  [ordered]@{ hive = 'HKCU'; key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'; label = 'HKCU\Run' },

  [ordered]@{ hive = 'HKCU'; key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce'; label = 'HKCU\RunOnce' },

  [ordered]@{ hive = 'HKLM'; key = 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Run'; label = 'HKLM\Run' },

  [ordered]@{ hive = 'HKLM'; key = 'HKLM:\Software\Microsoft\Windows\CurrentVersion\RunOnce'; label = 'HKLM\RunOnce' },

);

foreach ($root in $roots) {

  if (-not (Test-Path $root.key -ErrorAction SilentlyContinue)) { continue };

  Get-ItemProperty $root.key -ErrorAction SilentlyContinue | ForEach-Object {

    $_.PSObject.Properties | Where-Object { $_.Name -notin @('PSPath','PSParentPath','PSChildName','PSDrive','PSProvider') } | ForEach-Object {

      $rows += [ordered]@{

        source = $root.label;

        name = $_.Name;

        value = [string]$_.Value;

        location = $root.key;

      };

    };

  };

};

# 启动文件夹（当前用户 + 全局）

$folders = @(

  [ordered]@{ source = '启动文件夹(当前用户)'; path = (Join-Path ([Environment]::GetFolderPath('Startup')) '') },

  [ordered]@{ source = '启动文件夹(全局)'; path = (Join-Path ([Environment]::GetFolderPath('CommonStartup')) '') },

);

foreach ($f in $folders) {

  if (-not (Test-Path $f.path -ErrorAction SilentlyContinue)) { continue };

  Get-ChildItem $f.path -ErrorAction SilentlyContinue | ForEach-Object {

    $rows += [ordered]@{

      source = $f.source;

      name = $_.Name;

      value = $_.FullName;

      location = $f.path;

    };

  };

};

$rows | ConvertTo-Json -Depth 3 -Compress

"""

    data = _json(ps, timeout=30)

    if not isinstance(data, list):

        return {"items": [], "count": 0, "error": "读取失败"}

    items = []

    for item in data:

        items.append({

            "source": str(item.get("source") or ""),

            "name": str(item.get("name") or ""),

            "value": str(item.get("value") or "")[:200],

            "location": str(item.get("location") or ""),

        })

    return {"items": items, "count": len(items)}






def collect_time_status() -> Dict[str, Any]:

    """只读：时间同步状态（w32tm + 时区）。"""

    tz = run_ps("tzutil /g", timeout=10).strip()

    # w32tm query /status 可能需要管理员但通常普通用户也能查部分信息；取输出文本

    raw = run_ps("w32tm /query /status 2>&1", timeout=20)

    err = raw.startswith("[采集失败]")

    text = "" if err else raw.replace("\r\n", "\n")

    ntp_source = ""

    leap = ""

    stratum = ""

    for line in text.splitlines():

        lower = line.lower()

        if "source" in lower or ("源" in line and ":" in line):

            ntp_source = line.split(":", 1)[-1].strip() if ":" in line else ntp_source

        if "stratum" in lower or ("层" in line and ":" in line):

            stratum = line.split(":", 1)[-1].strip() if ":" in line else stratum

        if "leap" in lower or "闰秒" in line:

            leap = line.split(":", 1)[-1].strip() if ":" in line else leap

    # 简单判断：有源且不含 Local CMOS Clock 或未配置时提示

    synced = bool(ntp_source) and ("未配置" not in text) and ("not configured" not in text.lower())

    if "Local CMOS Clock" in ntp_source or "本地" in ntp_source:

        synced = False

    return {

        "ok": not err,

        "timezone": tz,

        "ntp_source": ntp_source,

        "stratum": stratum,

        "leap": leap,

        "synced": synced,

        "raw": text[:1500],

        "error": raw if err else "",

    }





# 物理磁盘健康状态 -> 体检状态映射（参考 CrystalDiskInfo 的分级口径，只读）
_DISK_HEALTH_STATUS = {
    "Healthy": "PASS",
    "OK": "PASS",
    "Degraded": "WARN",
    "Unreadable": "UNKNOWN",
    "Predicted Failure": "FAIL",
    "Critical": "FAIL",
    "Failed": "FAIL",
}


def _disk_health_value(row: Dict[str, Any]) -> Any:
    """从 Get-PhysicalDisk / Win32_DiskDrive 行里取健康度原始值（容错多字段名）。"""
    for key in ("health", "HealthStatus", "HealthStatusLabel"):
        value = row.get(key)
        if value is not None:
            return value
    return None


def collect_disk_health() -> Dict[str, Any]:
    """只读采集物理磁盘健康（SMART/存储控制器健康状态）。

    - 首选 Get-PhysicalDisk（PhysicalDrive0..N，HealthStatus 为 Healthy/Degraded/...）；
    - 无该 cmdlet（旧系统/Server Core）时回退 Win32_DiskDrive 的 SMART 健康布尔；
    - 全程 Get-*，无任何写操作；失败返回 {"ok": False, "error": ...} 不阻塞体检。
    """
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$out = [ordered]@{ disks = @(); source = 'Get-PhysicalDisk' }; "
        "$pds = @(Get-PhysicalDisk -ErrorAction SilentlyContinue); "
        "if ($pds.Count -gt 0) { "
        "$out.disks = @($pds | ForEach-Object { [ordered]@{ "
        "disk = [string]$_.FriendlyName; size = [long]$_.Size; "
        "health = [string]$_.HealthStatus; media = [string]$_.MediaType; "
        "model = [string]$_.Model } }) ; "
        "} else { "
        "$out.source = 'Win32_DiskDrive'; "
        "$out.disks = @(@(Get-CimInstance Win32_DiskDrive -ErrorAction SilentlyContinue) | "
        "ForEach-Object { $h = 'Unreadable'; "
        "try { $h = if ([bool]$_.Status -eq $false) { 'Failed' } else { 'Healthy' } } catch { }; "
        "[ordered]@{ disk = [string]$_.Model; size = [long]$_.Size; "
        "health = [string]$h; media = [string]$_.InterfaceType; model = [string]$_.Model } }) ; "
        "} ; "
        "$out | ConvertTo-Json -Depth 3 -Compress"
    )
    data = _json(cmd, timeout=60)
    if not isinstance(data, dict):
        return {"ok": False, "disks": [], "source": "", "error": "磁盘健康采集失败"}
    rows = data.get("disks") or []
    if isinstance(rows, dict):
        rows = [rows]
    disks: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw_health = _disk_health_value(row)
        health = str(raw_health or "Unreadable").strip()
        disks.append({
            "disk": str(row.get("disk") or "未命名磁盘"),
            "model": str(row.get("model") or ""),
            "size": int(row.get("size") or 0),
            "media": str(row.get("media") or ""),
            "health": health,
            "status": _DISK_HEALTH_STATUS.get(health, "UNKNOWN"),
        })
    return {"ok": True, "source": str(data.get("source") or ""), "disks": disks}


def collect_events(days: int = 7) -> List[Dict[str, Any]]:
    system_ids = ",".join(str(i) for i in LOG_FOCUS if i != 1000)

    cmd = (

        "$ErrorActionPreference='SilentlyContinue'; "

        "$start = (Get-Date).AddDays(-" + str(int(days)) + "); "

        "$sysIds = @(" + system_ids + "); "

        "$rows = @(); "

        "$sys = @(); "

        "try { $sys = @(Get-WinEvent -FilterHashtable @{LogName='System'; StartTime=$start; Id=$sysIds} "

        "-MaxEvents 200 -ErrorAction SilentlyContinue) } catch {}; "

        "$app = @(); "

        "try { $app = @(Get-WinEvent -FilterHashtable @{LogName='Application'; StartTime=$start; Id=@(1000)} "

        "-MaxEvents 50 -ErrorAction SilentlyContinue) } catch {}; "

        "foreach ($e in @($sys) + @($app)) { "

        "$msg = [string]$e.Message; if ($msg.Length -gt 240) { $msg = $msg.Substring(0, 240) }; "

        "$rows += [ordered]@{ time = $e.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss'); id = [int]$e.Id; "

        "provider = [string]$e.ProviderName; level = [string]$e.LevelDisplayName; message = $msg } }; "

        "if ($rows.Count -gt 0) { $rows | ConvertTo-Json -Depth 3 -Compress } else { '[]' }"

    )

    data = _json(cmd, timeout=60)

    return _as_list(data)





def group_events(events: List[Dict[str, Any]], limit: int = 12) -> List[Dict[str, Any]]:

    buckets: Dict[tuple, Dict[str, Any]] = {}

    for item in events:

        key = (str(item.get("provider") or ""), int(item.get("id") or 0))

        bucket = buckets.get(key)

        if bucket is None:

            bucket = {

                "provider": key[0],

                "id": key[1],

                "count": 0,

                "last": "",

                "level": item.get("level") or "",

                "label": (LOG_FOCUS.get(key[1]) or {}).get("label", ""),

                "samples": [],

            }

            buckets[key] = bucket

        bucket["count"] += 1

        moment = str(item.get("time") or "")

        if moment > bucket["last"]:

            bucket["last"] = moment

        message = str(item.get("message") or "").strip()

        if message and message not in bucket["samples"] and len(bucket["samples"]) < 3:

            bucket["samples"].append(message)





    ordered = sorted(buckets.values(), key=lambda x: (-x["count"], x["last"]))

    return ordered[:limit]





def _check(name: str, status: str, detail: str, action_id: str = "") -> Dict[str, Any]:

    return {"name": name, "status": status, "detail": detail, "action_id": action_id}





def assess(ports: Dict[str, Any], services: List[Dict[str, Any]],

           events: List[Dict[str, Any]], time_status: Dict[str, Any] = None,

           service_groups: List[Dict[str, Any]] = None,

           runtimes: Dict[str, Any] = None,
           startup_items: Dict[str, Any] = None,
           disk_health: Dict[str, Any] = None) -> List[Dict[str, Any]]:

    checks: List[Dict[str, Any]] = []

    by_name = {str(s.get("name") or ""): s for s in services}



    spooler = by_name.get("Spooler")

    if spooler:

        running = str(spooler.get("status") or "").lower() == "running"

        checks.append(_check(

            "Print Spooler 服务",

            "PASS" if running else "FAIL",

            "状态：{}；启动类型：{}".format(spooler.get("status"), spooler.get("start")),

            "" if running else "restart_spooler",

        ))

        bad_deps = [

            str(d.get("name"))

            for d in (spooler.get("deps") or [])

            if str(d.get("status") or "").lower() != "running"

        ]

        checks.append(_check(

            "Spooler 依赖服务",

            "PASS" if not bad_deps else "FAIL",

            "依赖未运行：{}".format("、".join(bad_deps)) if bad_deps

            else "RPCSS / RpcEptMapper / DcomLaunch 均运行",

            "" if not bad_deps else "restart_spooler",

        ))

    else:

        checks.append(_check("Print Spooler 服务", "UNKNOWN", "未读取到 Spooler 服务状态"))



    listening = {int(row.get("port") or 0): row for row in ports.get("listening") or []}

    checks.append(_check(

        "共享端口 445",

        "PASS" if 445 in listening else "FAIL",

        "445 正在监听" if 445 in listening else "445 未监听；共享/UNC 访问会被阻断",

        "" if 445 in listening else "enable_firewall_rules",

    ))

    checks.append(_check(

        "RPC 端口 135",

        "PASS" if 135 in listening else "WARN",

        "135 正在监听" if 135 in listening else "135 未监听；部分共享/打印枚举会失败",

    ))

    raw_print = listening.get(9100)

    checks.append(_check(

        "RAW 打印端口 9100",

        "PASS" if raw_print else "WARN",

        ("9100 被 {}（PID {}）占用".format(raw_print.get("process") or "未知",

                                            raw_print.get("pid")))

        if raw_print else "本机未监听 9100；直连网络打印机时由打印机侧监听",

    ))

    if 631 in listening and not raw_print:

        checks.append(_check(

            "IPP 端口 631",

            "PASS",

            "631 正在监听（{}）".format(listening[631].get("process") or "未知"),

        ))



    bugcheck = [e for e in events if int(e.get("id") or 0) == 1001]

    power = [e for e in events if int(e.get("id") or 0) == 41]

    if bugcheck or power:

        checks.append(_check(

            "蓝屏/异常重启",

            "FAIL" if bugcheck else "WARN",

            "最近 7 天：蓝屏记录 {} 条，异常关机 {} 条".format(len(bugcheck), len(power)),



        ))

    else:

        checks.append(_check(

            "蓝屏/异常重启",

            "PASS",

            "最近 7 天没有 BugCheck 1001 或 Kernel-Power 41 记录",

        ))



    whea = [e for e in events if str(e.get("provider") or "") == "WHEA-Logger"

            or int(e.get("id") or 0) in (17, 18, 19)]

    checks.append(_check(

        "硬件错误（WHEA）",

        "WARN" if whea else "PASS",

        "最近 7 天 {} 条硬件错误，建议检查内存/插槽/供电".format(len(whea)) if whea

        else "未发现硬件纠正/致命错误",

    ))



    disk = [e for e in events if int(e.get("id") or 0) in (7, 11, 51)]

    checks.append(_check(

        "磁盘异常",

        "WARN" if disk else "PASS",

        "最近 7 天 {} 条磁盘错误，建议检查磁盘健康".format(len(disk)) if disk

        else "未发现磁盘坏块/控制器错误",

    ))



    service_fail = [e for e in events if int(e.get("id") or 0) in (7000, 7009, 7011, 7031, 7034)]

    spooler_fail = [e for e in service_fail

                    if "spooler" in str(e.get("message") or "").lower()

                    or "print" in str(e.get("message") or "").lower()]

    checks.append(_check(

        "服务失败事件",

        "FAIL" if spooler_fail else ("WARN" if service_fail else "PASS"),

        "最近 7 天服务失败 {} 条，其中涉及打印 {} 条".format(len(service_fail), len(spooler_fail))

        if service_fail else "最近 7 天没有服务失败事件",

        "restart_spooler" if spooler_fail else "",

    ))



    # 时间同步

    ts = time_status or {}

    if ts.get("ok"):

        src = ts.get("ntp_source") or "未获取"

        synced = bool(ts.get("synced"))

        detail = "时区：{}；时间源：{}".format(ts.get("timezone") or "未知", src)

        if ts.get("stratum"):

            detail += "；层级：{}".format(ts.get("stratum"))

        checks.append(_check(

            "时间同步",

            "PASS" if synced else "WARN",

            detail if synced else detail + "（可能未配置 NTP 或使用本地 CMOS，证书/共享/更新可能受影响）",

            "" if synced else "sync_time",

        ))

    elif ts:

        checks.append(_check("时间同步", "UNKNOWN", "无法读取时间同步状态：{}".format(

            (ts.get("error") or "未知")[:120])))



    # 关键服务组

    for group in (service_groups or []):

        gname = str(group.get("group") or "关键服务")

        items = group.get("items") or []

        down = [i for i in items if str(i.get("status") or "").lower() not in ("running", "notfound")]

        missing = [i for i in items if str(i.get("status") or "").lower() == "notfound"]

        # NotFound 在某些系统版本可能正常，单独提示

        bad = [i for i in items if str(i.get("status") or "").lower() not in ("running", "notfound")]

        running_n = sum(1 for i in items if str(i.get("status") or "").lower() == "running")

        if bad:

            names = "、".join("{}({})".format(i.get("name"), i.get("status")) for i in bad[:6])

            # 仅对更新相关组给出通用重启建议动作（若后续添加），这里先不强绑

            aid = ""

            if gname == "Windows 更新与安装":

                aid = "restart_update_services"

            elif gname == "时间与网络基础":

                aid = "restart_time_service"

            checks.append(_check(

                f"服务组：{gname}",

                "WARN" if gname != "打印与共享" else "FAIL",

                "异常 {}/{}：{}".format(len(bad), len(items), names),

                aid,

            ))

        else:

            note = "全部运行（{}/{}）".format(running_n, len(items))

            if missing:

                note += "；部分服务不存在：{}".format("、".join(i.get("name") for i in missing[:4]))

            checks.append(_check(f"服务组：{gname}", "PASS", note))



    # .NET / 运行库

    rt = runtimes or {}

    if rt.get("error") and not rt.get("framework") and not rt.get("vcredist"):

        checks.append(_check(".NET / 运行库", "UNKNOWN", "无法读取运行库信息：{}".format(rt.get("error"))))

    elif rt:

        fw = rt.get("framework") or []

        vc = rt.get("vcredist") or []

        # 解析 .NET 4.x release

        rel = 0

        ver4 = ""

        for item in fw:

            try:

                r = int(item.get("release") or 0)

                if r > rel:

                    rel = r

                    ver4 = str(item.get("version") or "")

            except Exception:

                pass

        parts = []

        if rel:

            parts.append(".NET Framework 4.x release={}{}".format(rel, f" ({ver4})" if ver4 else ""))

        elif fw:

            parts.append(".NET: {}".format("、".join(str(x.get("name") or x.get("version") or "") for x in fw[:4])))

        else:

            parts.append("未检测到 .NET Framework 注册表项")

        if vc:

            parts.append("VC++ 2015-2022: {}".format("、".join(str(x.get("version") or "") for x in vc[:2])))

        else:

            parts.append("未检测到 VC++ 14 运行库注册表项")

        # .NET 4.6.2=394802, 4.8=528040 常见基线；过低才提示

        status = "PASS"

        if not fw:

            status = "WARN"

        elif rel and rel < 394802:

            status = "WARN"

        checks.append(_check(".NET / 运行库", status, "；".join(parts)))




    # 开机启动项（只读枚举）
    su = startup_items or {}
    if su.get("error") and not su.get("items"):
        checks.append(_check("开机启动项", "UNKNOWN", "无法读取启动项：{}".format(su.get("error"))))
    elif su:
        items = su.get("items") or []
        run_once = [i for i in items if "RunOnce" in str(i.get("source") or "")]
        parts = []
        if items:
            parts.append("共 {} 项".format(len(items)))
        else:
            parts.append("未检测到 Run/RunOnce/启动文件夹项")
        if run_once:
            parts.append("RunOnce 残留 {} 项：{}".format(
                len(run_once),
                "、".join(str(i.get("name") or "?") for i in run_once[:5]),
            ))
        checks.append(_check("开机启动项", "PASS" if not run_once else "WARN", "；".join(parts)))

    # 磁盘健康（只读 SMART / 存储控制器状态）
    dh = disk_health or {}
    if dh.get("error") and not dh.get("disks"):
        checks.append(_check("磁盘健康", "UNKNOWN", "无法读取磁盘健康状态：{}".format(dh.get("error"))))
    elif dh:
        ddisks = dh.get("disks") or []
        parts = []
        worst = "PASS"
        order = {"PASS": 0, "WARN": 1, "UNKNOWN": 1, "FAIL": 2}
        for d in ddisks:
            name = str(d.get("disk") or "?")
            health = str(d.get("health") or "未知")
            status = str(d.get("status") or "UNKNOWN")
            parts.append("{}：{}".format(name, health))
            if order.get(status, 1) > order.get(worst, 0):
                worst = status
        if ddisks:
            tail = "共 {} 块物理磁盘".format(len(ddisks))
            if worst == "FAIL":
                tail += "；存在健康失败/即将故障的磁盘，建议优先备份并更换"
            elif worst == "WARN":
                tail += "；有磁盘处于降级状态，建议关注"
            checks.append(_check("磁盘健康", worst, "；".join(parts[:6]) + ("…" if len(parts) > 6 else "") + "（" + tail + "）"))

    return checks





def run_checkup(days: int = 7) -> Dict[str, Any]:

    started = time.time()

    ports = collect_ports()

    services = collect_services()

    events = collect_events(days)

    time_status = collect_time_status()

    service_groups = collect_service_groups()

    runtimes = collect_dotnet_runtimes()

    startup_items = collect_startup_items()

    disk_health = collect_disk_health()

    checks = assess(ports, services, events, time_status, service_groups, runtimes, startup_items, disk_health)

    counts = {"PASS": 0, "WARN": 0, "FAIL": 0, "UNKNOWN": 0}

    for item in checks:

        key = item["status"]

        counts[key] = counts.get(key, 0) + 1

    return {

        "ok": True,

        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),

        "days": days,

        "ports": ports,

        "watch_ports": [{"port": p, "label": label} for p, label in WATCH_PORTS.items()],

        "services": services,

        "time_status": time_status,

        "service_groups": service_groups,

        "runtimes": runtimes,

        "startup_items": startup_items,
        "disk_health": disk_health,

        "groups": group_events(events),

        "events_total": len(events),

        "checks": checks,

        "counts": counts,

        "elapsed_ms": int((time.time() - started) * 1000),

    }

