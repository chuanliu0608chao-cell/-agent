# -*- coding: utf-8 -*-
"""安全软件清理（vendor cleanup）：按厂商档案做「先备份、再清理」。

为什么单独一个模块：
- 卸载 360 / 腾讯管家 / 火绒 / 金山 / 2345 / 迈克菲 这类安全软件，
  官方卸载器经常残留服务、驱动、计划任务、启动项；
- 这些残留正是"卸载后打印机/网络出问题"的常见根因；
- 但直接删注册表风险极高，所以这里只做「按厂商关键字精确命中」的清理，
  并在动手前把 Run 启动项导出成 .reg 备份 + 生成删除清单。

扫描（只读）：
    scan(vendor) → 卸载项 / 服务 / 进程 / 目录 / 计划任务 / 启动项

清理（高风险，走 Helper 提权）：
    停进程 → sc delete 服务/驱动 → 删厂商目录 → 删启动项 → 删计划任务
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

PROFILES: List[Dict[str, Any]] = [
    {
        "id": "360",
        "name": "360 安全卫士 / 360 杀毒",
        "match": "360|奇虎|Qihoo",
        "services": ["360rp", "360rps", "360sd", "360Safe", "360Tray", "360ws",
                     "QHActiveDefense", "QHWatchdog", "360Box", "360FsFlt", "360AvFlt", "QHFS"],
        "dirs": [
            r"C:\Program Files (x86)\360", r"C:\Program Files\360",
            r"C:\ProgramData\360safe", r"C:\ProgramData\360",
            r"C:\Users\Public\360safe",
        ],
        "official": ["360"],
    },
    {
        "id": "tencent",
        "name": "腾讯电脑管家",
        "match": "腾讯电脑管家|QQPCMgr|QQPCRTP|Tencent.*PCMgr",
        "services": ["QQPCMgr", "QQPCRTP", "QQPCTray", "QQPCRealTimeSpeedup", "TAOAccelerator"],
        "dirs": [
            r"C:\Program Files (x86)\Tencent\QQPCMgr", r"C:\Program Files\Tencent\QQPCMgr",
            r"C:\ProgramData\Tencent\QQPCMgr",
        ],
        "official": ["腾讯电脑管家"],
    },
    {
        "id": "huorong",
        "name": "火绒安全",
        "match": "火绒|Huorong|HipsDaemon|HipsMain",
        "services": ["HipsDaemon", "HipsMain", "HipsTray", "HipsCtrl", "HipsHooker"],
        "dirs": [
            r"C:\Program Files\Huorong", r"C:\Program Files (x86)\Huorong",
            r"C:\ProgramData\Huorong",
        ],
        "official": ["火绒"],
    },
    {
        "id": "kingsoft",
        "name": "金山毒霸 / 金山卫士",
        "match": "金山毒霸|金山卫士|Kingsoft|kxescore|kxe",
        "services": ["kxescore", "kXeTray", "KscServer", "KWatch3", "kdefend"],
        "dirs": [
            r"C:\Program Files (x86)\Kingsoft", r"C:\Program Files\Kingsoft",
            r"C:\ProgramData\Kingsoft",
        ],
        "official": ["金山"],
    },
    {
        "id": "2345",
        "name": "2345 安全卫士 / 2345 软件管家",
        "match": "2345安全|2345软件|2345Explorer|2345Pinyin",
        "services": ["2345Safe", "2345Explorer", "2345SoftMgr"],
        "dirs": [
            r"C:\Program Files (x86)\2345Soft", r"C:\Program Files\2345Soft",
            r"C:\ProgramData\2345Soft",
        ],
        "official": ["2345"],
    },
    {
        "id": "mcafee",
        "name": "McAfee / 迈克菲",
        "match": "McAfee|迈克菲",
        "services": ["McAPExe", "McAWFwk", "McAfeeCore", "mfehidk", "mfeavfk", "mfefirek",
                     "McAfeeSiteAdvisor", "McNeoHostSvc"],
        "dirs": [
            r"C:\Program Files\McAfee", r"C:\Program Files (x86)\McAfee",
            r"C:\ProgramData\McAfee",
        ],
        "official": ["迈克菲", "McAfee", "MCPR"],
    },
]


def list_profiles() -> List[Dict[str, Any]]:
    return [{"id": p["id"], "name": p["name"]} for p in PROFILES]


def get_profile(vendor: str) -> Optional[Dict[str, Any]]:
    v = (vendor or "").strip().lower()
    for p in PROFILES:
        if p["id"] == v:
            return p
    for p in PROFILES:
        if v and (v in p["name"].lower() or v == p["name"]):
            return p
    return None


def official_tool_for(vendor: str) -> str:
    """在软件仓库里找厂商官方卸载工具（如「迈克菲卸载工具」）。"""
    p = get_profile(vendor)
    if not p:
        return ""
    try:
        from core.software_repo import all_items
        for it in all_items():
            name = str(it.get("name") or "")
            if "卸载" not in name:
                continue
            for kw in p.get("official") or []:
                if kw.lower() in name.lower():
                    return str(it.get("path") or "")
    except Exception:
        pass
    return ""


def _ps_str(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _ps_array(values: List[str]) -> str:
    return "@(" + ",".join(_ps_str(v) for v in values) + ")"


# ------------------------------------------------------------------ 只读扫描
def scan(vendor: str) -> Dict[str, Any]:
    p = get_profile(vendor)
    if not p:
        return {"ok": False, "error": "未知厂商：{}".format(vendor)}

    pat = p["match"]
    svc = _ps_array(p.get("services") or [])
    dirs = _ps_array(p.get("dirs") or [])

    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$pat=" + _ps_str(pat) + "; "
        "$svcNames=" + svc + "; "
        "$dirs=" + dirs + "; "
        "$un=@(); foreach ($r in @("
        "'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*',"
        "'HKLM:\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*',"
        "'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*')) { "
        "$un += @(Get-ItemProperty $r | Where-Object { $_.DisplayName -match $pat } | "
        "Select-Object DisplayName,DisplayVersion,InstallLocation,UninstallString,QuietUninstallString) }; "
        "$svcs=@(Get-CimInstance Win32_Service | Where-Object { ($svcNames -contains $_.Name) -or ($_.DisplayName -match $pat) } | "
        "Select-Object Name,DisplayName,State,StartMode,PathName); "
        "$procs=@(Get-Process | Where-Object { $_.ProcessName -match $pat } | Select-Object ProcessName,Id); "
        "$exist=@($dirs | Where-Object { Test-Path $_ }); "
        "$tasks=@(Get-ScheduledTask | Where-Object { $_.TaskName -match $pat } | Select-Object TaskName,TaskPath,State); "
        "$runs=@(); foreach ($rk in @("
        "'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run',"
        "'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run',"
        "'HKLM:\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Run')) { "
        "$kp=Get-ItemProperty $rk; if ($kp) { "
        "$kp.PSObject.Properties | Where-Object { $_.Name -notlike 'PS*' -and "
        "($_.Name -match $pat -or ([string]$_.Value) -match $pat) } | "
        "ForEach-Object { $runs += [pscustomobject]@{ key=$rk; name=$_.Name } } } }; "
        "[ordered]@{ uninstall=@($un); services=@($svcs); processes=@($procs); "
        "dirs=@($exist); tasks=@($tasks); runs=@($runs) } | ConvertTo-Json -Depth 4 -Compress"
    )

    from core.collectors import run_ps
    raw = run_ps(cmd, timeout=60)
    try:
        data = json.loads(raw) if raw and not raw.startswith("[采集失败]") else {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}

    data["vendor"] = p["id"]
    data["vendor_name"] = p["name"]
    data["official_tool"] = official_tool_for(p["id"])
    data["ok"] = True
    data["counts"] = {
        "uninstall": len(data.get("uninstall") or []),
        "services": len(data.get("services") or []),
        "processes": len(data.get("processes") or []),
        "dirs": len(data.get("dirs") or []),
        "tasks": len(data.get("tasks") or []),
        "runs": len(data.get("runs") or []),
    }
    return data


# ------------------------------------------------------------------ 清理脚本
def _build_clean_script(p: Dict[str, Any]) -> tuple:
    pat = p["match"]
    svc = _ps_array(p.get("services") or [])
    dirs = _ps_array(p.get("dirs") or [])

    script = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$pat=" + _ps_str(pat) + "; "
        "$svcNames=" + svc + "; "
        "$dirs=" + dirs + "; "
        "$backup=Join-Path $env:LOCALAPPDATA 'PrinterAgent\\backup'; "
        "New-Item -ItemType Directory -Force -Path $backup | Out-Null; "
        "$ts=Get-Date -Format 'yyyyMMdd_HHmmss'; "
        # 1) 备份启动项与卸载信息
        "foreach ($rk in @("
        "'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run',"
        "'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run',"
        "'HKLM:\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Run')) { "
        "if (Test-Path $rk) { $safe=($rk -replace '[\\\\:]','_'); "
        "reg export $rk (Join-Path $backup ($safe + '_' + $ts + '.reg')) /y | Out-Null } }; "
        # 2) 备份命中项清单
        "$manifest=Join-Path $backup ('cleanup_" + p["id"] + "_' + $ts + '.json'); "
        "$svcList=@(Get-CimInstance Win32_Service | Where-Object { ($svcNames -contains $_.Name) -or ($_.DisplayName -match $pat) } | Select-Object Name,DisplayName,PathName); "
        "$dirList=@($dirs | Where-Object { Test-Path $_ }); "
        "[ordered]@{ vendor=" + _ps_str(p["id"]) + "; time=$ts; services=$svcList; dirs=$dirList } | "
        "ConvertTo-Json -Depth 4 | Set-Content -Path $manifest -Encoding UTF8; "
        # 3) 停进程
        "$killed=0; Get-Process | Where-Object { $_.ProcessName -match $pat } | ForEach-Object { "
        "try { Stop-Process -Id $_.Id -Force -ErrorAction Stop; $killed++ } catch {} }; "
        # 4) 删服务 / 驱动
        "$svcRemoved=0; $svcList | ForEach-Object { $n=$_.Name; "
        "Stop-Service -Name $n -Force -ErrorAction SilentlyContinue; "
        "sc.exe delete $n | Out-Null; $svcRemoved++ }; "
        # 5) 删目录
        "$dirRemoved=0; foreach ($d in $dirList) { "
        "try { Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction Stop; $dirRemoved++ } catch {} }; "
        # 6) 删启动项
        "$runRemoved=0; foreach ($rk in @("
        "'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run',"
        "'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run',"
        "'HKLM:\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Run')) { "
        "$kp=Get-ItemProperty $rk; if ($kp) { "
        "$kp.PSObject.Properties | Where-Object { $_.Name -notlike 'PS*' -and "
        "($_.Name -match $pat -or ([string]$_.Value) -match $pat) } | "
        "ForEach-Object { Remove-ItemProperty -Path $rk -Name $_.Name -Force -ErrorAction SilentlyContinue; $runRemoved++ } } }; "
        # 7) 删计划任务
        "$taskRemoved=0; Get-ScheduledTask | Where-Object { $_.TaskName -match $pat } | ForEach-Object { "
        "try { Unregister-ScheduledTask -TaskName $_.TaskName -TaskPath $_.TaskPath -Confirm:$false -ErrorAction Stop; $taskRemoved++ } catch {} }; "
        "\"KILLED=$killed SERVICES=$svcRemoved DIRS=$dirRemoved RUNS=$runRemoved TASKS=$taskRemoved MANIFEST=$manifest\""
    )

    verify = (
        "$pat=" + _ps_str(pat) + "; $svcNames=" + svc + "; $dirs=" + dirs + "; "
        "$s=@(Get-CimInstance Win32_Service | Where-Object { ($svcNames -contains $_.Name) -or ($_.DisplayName -match $pat) }).Count; "
        "$d=@($dirs | Where-Object { Test-Path $_ }).Count; "
        "\"services=$s dirs=$d\""
    )
    return script, verify


def clean(vendor: str) -> Dict[str, Any]:
    """执行清理（高风险）。脚本经 Helper 提权运行。"""
    p = get_profile(vendor)
    if not p:
        return {"ok": False, "error": "未知厂商：{}".format(vendor)}

    script, verify = _build_clean_script(p)
    from core.elevation import run_elevated_payload
    result = run_elevated_payload({
        "id": "vendor_cleanup_" + p["id"],
        "command": script,
        "verify": verify,
        "expect": "services=0 dirs=0",
        "plan": {"vendor": p["id"], "name": p["name"]},
    })
    if isinstance(result, dict):
        result.setdefault("vendor", p["id"])
        result.setdefault("vendor_name", p["name"])
    return result


def scan_text(vendor: str) -> str:
    data = scan(vendor)
    if not data.get("ok"):
        return data.get("error") or "扫描失败"

    lines = ["{} 残留扫描".format(data.get("vendor_name", vendor)), ""]
    counts = data.get("counts") or {}
    if not any(counts.values()):
        lines.append("没有发现残留（服务/目录/进程/启动项/计划任务均为 0）。")
        return "\n".join(lines)

    lines.append("概览：服务 {} · 目录 {} · 进程 {} · 启动项 {} · 计划任务 {} · 卸载项 {}".format(
        counts.get("services", 0), counts.get("dirs", 0), counts.get("processes", 0),
        counts.get("runs", 0), counts.get("tasks", 0), counts.get("uninstall", 0)))
    lines.append("")

    for svc in (data.get("services") or [])[:8]:
        lines.append("· 服务 {}（{}）{}".format(svc.get("Name"), svc.get("State"),
                                             svc.get("DisplayName") or ""))
    for d in (data.get("dirs") or [])[:8]:
        lines.append("· 目录 {}".format(d))
    for proc in (data.get("processes") or [])[:8]:
        lines.append("· 进程 {} (PID {})".format(proc.get("ProcessName"), proc.get("Id")))
    for run in (data.get("runs") or [])[:8]:
        lines.append("· 启动项 {} <- {}".format(run.get("name"), run.get("key")))
    for task in (data.get("tasks") or [])[:8]:
        lines.append("· 计划任务 {}{}".format(task.get("TaskPath") or "", task.get("TaskName")))
    for un in (data.get("uninstall") or [])[:6]:
        lines.append("· 卸载项 {} {}".format(un.get("DisplayName"), un.get("DisplayVersion") or ""))

    tool = data.get("official_tool")
    if tool:
        lines.append("")
        lines.append("建议先运行官方卸载工具：{}".format(tool))
    return "\n".join(lines)
