# -*- coding: utf-8 -*-
"""系统洞察：设备管理器问题设备、错误报告、网络详情。

边界：
- 只读采集，不修改任何设备、驱动或注册表；
- 所有命令走 core.collectors.run_ps，单次超时受控；
- 返回结果只在本机使用，不上传。

三个入口：
- devices()        设备管理器里状态异常/缺驱动的设备
- error_reports()  系统/应用错误事件 + WER 报告 + minidump + 异常关机
- network_detail() 直接复用 core.machine 的网络采集结果
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

from core.collectors import run_ps

_PS_TIMEOUT = 45
_CACHE_TTL = 30
_CACHE: Dict[str, Dict[str, Any]] = {}

# ConfigManagerErrorCode 常见值 -> 中文说明
PROBLEM_CODES = {
    1: "设备未正确配置",
    3: "驱动可能已损坏或内存不足",
    10: "设备无法启动",
    12: "资源不足，无法分配",
    14: "需要重启电脑才能完成配置",
    18: "需要重新安装驱动程序",
    19: "注册表配置损坏，需要重装驱动",
    21: "系统正在移除设备",
    22: "设备已被禁用",
    24: "设备不存在、工作不正常或驱动未安装",
    28: "驱动未安装",
    29: "固件未提供所需资源",
    31: "无法加载该设备所需的驱动",
    32: "驱动启动类型被禁用",
    37: "驱动初始化失败",
    39: "驱动损坏或缺失",
    43: "设备因报告问题被系统停止",
    45: "设备当前未连接",
    46: "系统正在关机",
    47: "设备已准备好安全移除",
    48: "设备被阻止启动",
    52: "设备数字签名验证失败",
}

_DEVICES_CMD = r'''
$ErrorActionPreference='SilentlyContinue'
$all = @(Get-CimInstance Win32_PnPEntity)
$items = @($all | Where-Object { $_.ConfigManagerErrorCode -ne 0 } | ForEach-Object {
  [ordered]@{
    name = [string]$_.Name
    class = [string]$_.PNPClass
    status = [string]$_.Status
    code = [int]$_.ConfigManagerErrorCode
    device_id = [string]$_.DeviceID
    manufacturer = [string]$_.Manufacturer
    service = [string]$_.Service
  }
})
[ordered]@{ total = $all.Count; items = $items } | ConvertTo-Json -Depth 5 -Compress
'''

_EVENTS_CMD = r'''
$ErrorActionPreference='SilentlyContinue'
$start = (Get-Date).AddDays(-7)
$items = @()
foreach ($log in @('System','Application')) {
  $items += @(Get-WinEvent -FilterHashtable @{LogName=$log; Level=1,2; StartTime=$start} -MaxEvents 80 |
    ForEach-Object {
      $m = [string]$_.Message
      if ($m.Length -gt 420) { $m = $m.Substring(0,420) }
      [ordered]@{
        time = $_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
        log = $log
        id = [int]$_.Id
        level = [string]$_.LevelDisplayName
        provider = [string]$_.ProviderName
        message = $m
      }
    })
}
$items | Sort-Object time -Descending | Select-Object -First 120 | ConvertTo-Json -Depth 4 -Compress
'''

_WER_DUMPS_CMD = r'''
$ErrorActionPreference='SilentlyContinue'
$wer = @()
foreach ($root in @("$env:ProgramData\Microsoft\Windows\WER\ReportArchive",
                    "$env:ProgramData\Microsoft\Windows\WER\ReportQueue")) {
  if (Test-Path $root) {
    $wer += @(Get-ChildItem $root -Directory | Sort-Object LastWriteTime -Descending |
      Select-Object -First 12 | ForEach-Object {
        $file = Join-Path $_.FullName 'Report.wer'
        $app = ''
        $type = ''
        $sig = ''
        if (Test-Path $file) {
          $lines = Get-Content $file -ErrorAction SilentlyContinue
          $a = $lines | Where-Object { $_ -like 'AppName=*' } | Select-Object -First 1
          $t = $lines | Where-Object { $_ -like 'EventType=*' } | Select-Object -First 1
          $s = $lines | Where-Object { $_ -like 'Sig[0].Value=*' } | Select-Object -First 1
          if ($a) { $app = $a.Substring(8) }
          if ($t) { $type = $t.Substring(10) }
          if ($s) { $sig = $s }
        }
        [ordered]@{
          folder = $_.Name
          time = $_.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss')
          app = $app
          type = $type
          signature = $sig
        }
      })
  }
}
$dumps = @(Get-ChildItem "$env:SystemRoot\Minidump" -Filter *.dmp |
  Sort-Object LastWriteTime -Descending | Select-Object -First 8 | ForEach-Object {
    [ordered]@{
      name = $_.Name
      time = $_.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss')
      size = [long]$_.Length
    }
  })
$shutdown = @(Get-WinEvent -FilterHashtable @{LogName='System'; Id=41,1001,6008;
    StartTime=(Get-Date).AddDays(-30)} -MaxEvents 20 | ForEach-Object {
      $m = [string]$_.Message
      if ($m.Length -gt 300) { $m = $m.Substring(0,300) }
      [ordered]@{
        time = $_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
        id = [int]$_.Id
        provider = [string]$_.ProviderName
        message = $m
      }
    })
[ordered]@{ wer = $wer; dumps = $dumps; unexpected_shutdowns = $shutdown } |
  ConvertTo-Json -Depth 4 -Compress
'''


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


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except Exception:
        return 0


def _cached(key: str, builder, force: bool = False) -> Dict[str, Any]:
    now = time.time()
    hit = _CACHE.get(key)
    if hit and not force and now - float(hit.get("at") or 0) < _CACHE_TTL:
        return hit["data"]
    data = builder()
    _CACHE[key] = {"at": now, "data": data}
    return data


# ------------------------------------------------------------------ 设备
def _build_devices() -> Dict[str, Any]:
    raw = run_ps(_DEVICES_CMD, timeout=_PS_TIMEOUT)
    data = _json(raw)
    if not isinstance(data, dict):
        return {"ok": False, "error": "读取设备管理器信息失败", "items": [], "counts": {}}

    items: List[Dict[str, Any]] = []
    for row in _rows(data.get("items")):
        code = _int(row.get("code"))
        name = _text(row.get("name"))
        if not name:
            continue
        items.append({
            "name": name,
            "class": _text(row.get("class")),
            "status": _text(row.get("status")),
            "code": code,
            "problem": PROBLEM_CODES.get(code, "未知问题代码 {}".format(code)),
            "device_id": _text(row.get("device_id")),
            "manufacturer": _text(row.get("manufacturer")),
            "service": _text(row.get("service")),
            "missing_driver": code in (1, 18, 28, 39),
            "disabled": code == 22,
        })

    items.sort(key=lambda x: (not x["missing_driver"], x["code"], x["name"].lower()))
    missing = [item for item in items if item["missing_driver"]]
    return {
        "ok": True,
        "total": max(0, _int(data.get("total"))),
        "items": items,
        "missing_drivers": missing,
        "counts": {
            "problems": len(items),
            "missing_drivers": len(missing),
            "disabled": sum(1 for item in items if item["disabled"]),
            "other": len(items) - len(missing) - sum(1 for item in items if item["disabled"]),
        },
        "error": "",
    }


def devices(force: bool = False) -> Dict[str, Any]:
    return _cached("devices", _build_devices, force=force)


# ------------------------------------------------------------------ 错误报告
def _build_error_reports(days: int = 7) -> Dict[str, Any]:
    events_cmd = _EVENTS_CMD.replace("AddDays(-7)", "AddDays(-{})".format(max(1, min(30, int(days or 7)))))
    events_raw = _json(run_ps(events_cmd, timeout=60))
    wer_raw = _json(run_ps(_WER_DUMPS_CMD, timeout=60))

    events: List[Dict[str, Any]] = []
    for row in _rows(events_raw):
        events.append({
            "time": _text(row.get("time")),
            "log": _text(row.get("log")),
            "id": _int(row.get("id")),
            "level": _text(row.get("level")),
            "provider": _text(row.get("provider")),
            "message": _text(row.get("message")),
        })

    wer: List[Dict[str, Any]] = []
    dumps: List[Dict[str, Any]] = []
    shutdowns: List[Dict[str, Any]] = []
    if isinstance(wer_raw, dict):
        for row in _rows(wer_raw.get("wer")):
            wer.append({
                "folder": _text(row.get("folder")),
                "time": _text(row.get("time")),
                "app": _text(row.get("app")),
                "type": _text(row.get("type")),
                "signature": _text(row.get("signature")),
            })
        for row in _rows(wer_raw.get("dumps")):
            dumps.append({
                "name": _text(row.get("name")),
                "time": _text(row.get("time")),
                "size": _int(row.get("size")),
            })
        for row in _rows(wer_raw.get("unexpected_shutdowns")):
            shutdowns.append({
                "time": _text(row.get("time")),
                "id": _int(row.get("id")),
                "provider": _text(row.get("provider")),
                "message": _text(row.get("message")),
            })

    # 按 provider/事件 ID 聚合，给出“谁在反复报错”
    groups: Dict[str, Dict[str, Any]] = {}
    for event in events:
        key = "{}|{}".format(event["provider"], event["id"])
        group = groups.get(key)
        if group is None:
            group = {
                "provider": event["provider"],
                "id": event["id"],
                "count": 0,
                "level": event["level"],
                "last": event["time"],
                "sample": event["message"][:160],
            }
            groups[key] = group
        group["count"] += 1
    top = sorted(groups.values(), key=lambda x: x["count"], reverse=True)[:12]

    return {
        "ok": bool(events or wer or dumps or shutdowns),
        "events": events,
        "top_sources": top,
        "wer": wer,
        "dumps": dumps,
        "unexpected_shutdowns": shutdowns,
        "counts": {
            "events": len(events),
            "errors": sum(1 for e in events if "错误" in e["level"] or e["level"].lower() == "error"),
            "critical": sum(1 for e in events if "严重" in e["level"] or "critical" in e["level"].lower()),
            "wer": len(wer),
            "dumps": len(dumps),
            "unexpected_shutdowns": len(shutdowns),
        },
        "error": "" if events or wer else "未读取到错误事件，可能日志为空或权限不足",
    }


def error_reports(force: bool = False, days: int = 7) -> Dict[str, Any]:
    days = max(1, min(30, int(days or 7)))
    return _cached("errors:{}".format(days), lambda: _build_error_reports(days), force=force)


# ------------------------------------------------------------------ 网络
def network_detail(force: bool = False) -> Dict[str, Any]:
    try:
        from core import machine
        data = machine.overview(force=force)
        network = data.get("network") if isinstance(data, dict) else None
        if isinstance(network, dict):
            return network
        return {"ok": False, "error": "网络信息为空", "adapters": [], "profiles": [], "neighbors": []}
    except Exception as exc:
        return {"ok": False, "error": "读取网络详情失败：{}".format(exc), "adapters": [], "profiles": [], "neighbors": []}


def clear_cache() -> None:
    _CACHE.clear()
    try:
        from core import machine
        machine.clear_cache()
    except Exception:
        pass


# ------------------------------------------------------------------ 汇总
def inventory(force: bool = False) -> Dict[str, Any]:
    """给 Agent 用的系统总览：硬件 + 网络 + 设备 + 错误摘要。"""
    from core import machine

    overview = machine.overview(force=force)
    dev = devices(force=force)
    err = error_reports(force=force)
    hardware = overview.get("hardware") if isinstance(overview, dict) else {}
    network = overview.get("network") if isinstance(overview, dict) else {}
    return {
        "ok": bool((hardware or {}).get("ok")) or bool((network or {}).get("ok")),
        "hardware": hardware or {},
        "network": network or {},
        "devices": {
            "ok": dev.get("ok"),
            "counts": dev.get("counts") or {},
            "missing_drivers": (dev.get("missing_drivers") or [])[:20],
            "problems": (dev.get("items") or [])[:30],
        },
        "errors": {
            "ok": err.get("ok"),
            "counts": err.get("counts") or {},
            "top_sources": (err.get("top_sources") or [])[:10],
            "unexpected_shutdowns": (err.get("unexpected_shutdowns") or [])[:5],
            "dumps": (err.get("dumps") or [])[:5],
        },
        "collected_at": int(time.time()),
    }
