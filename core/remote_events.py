# -*- coding: utf-8 -*-
"""批量事件日志采集：WEC 优先 + WinRM 逐台回退（v4.7.0）。

背景（对照 EventViewerX 思路，仅吸收设计不拷代码）：
批量诊断超过 20 台时，逐台开 WinRM 会话拉 Get-WinEvent 既慢又挤会话资源。
WEC（Windows Event Collection）允许在本机用 .NET EventLogSession 直接指向
远端转发端点 http://host:5987/ 拉取通道日志，不需要 WinRM 会话。

边界与约束（如实设计，不夸大）：
- WEC 端点不是 Windows 默认开启：远端需启用 WEC 转发端（WAS 的
  EventCollector 配置或 WecSvc 订阅端），且 5987 防火墙放行。
  因此 WEC 是「加速通道」，探测失败自动回退逐台 WinRM，结果里
  method 字段如实标注每台走的是 wec 还是 winrm。
- 采集全程只读，不向远端写入任何订阅/配置；凭据只在进程内存中使用。
- 不引入 pywinrm 之外的新依赖（WEC 走本地 PowerShell + System.Core）。
"""
from __future__ import annotations

import json
import socket
import time
from typing import Any, Dict, List, Optional, Sequence

# 超过该台数时建议优先走 WEC（探测不到的台自动回退 WinRM）
WEC_RECOMMEND_THRESHOLD = 20
WEC_PORT = 5987
DEFAULT_CHANNELS = ("Application", "System",
                    "Microsoft-Windows-PrintService/Operational")
MAX_EVENTS_PER_HOST = 100


def wec_recommended(host_count: int) -> bool:
    return int(host_count or 0) > WEC_RECOMMEND_THRESHOLD


def _port_open(host: str, port: int, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def probe_wec(host: str, timeout: float = 3.0) -> Dict[str, Any]:
    """探测目标机 WEC 转发端点（TCP 5987）。只读，不建会话。"""
    host = str(host or "").strip()
    if not host:
        return {"ok": False, "host": host, "error": "主机名不能为空"}
    open_ = _port_open(host, WEC_PORT, timeout)
    return {
        "ok": open_,
        "host": host,
        "port": WEC_PORT,
        "error": "" if open_ else "5987 未开放（远端未启用 WEC 转发端点）",
    }


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _wec_command(host: str, user: str, password: str,
                 channels: Sequence[str], max_events: int) -> str:
    """本地 PowerShell：EventLogSession 指向远端 5987 拉取最近 24h 事件。"""
    host_q = _ps_quote(host)
    user_q = _ps_quote(user)
    pwd_q = _ps_quote(password)
    chans = ",".join(_ps_quote(c) for c in channels)
    uri = "http://[" + user_q + ":" + pwd_q + "@" + host_q + ":%d/]" % WEC_PORT
    return r'''
$ErrorActionPreference = 'SilentlyContinue'
$uri = %(uri)s
try {
  $session = New-Object System.Diagnostics.Eventing.Reader.EventLogSession($uri, $null, 0, 30000)
} catch {
  @{ ok = $false; error = $($_.Exception.Message) } | ConvertTo-Json -Compress; exit 0
}
$events = @()
foreach ($ch in @(%(chans)s)) {
  try {
    $q = [System.Diagnostics.Eventing.Reader.EventLogQuery]::new(
      $ch, [System.Diagnostics.Eventing.Reader.PathType]::LogName,
      '*[System[TimeCreated[timestamp() - [TimeSpan]::FromHours(24) le timestamp()]]]')
    $reader = New-Object System.Diagnostics.Eventing.Reader.EventLogReader($q, $session)
    while ($true) {
      try { $e = $reader.ReadEvent() } catch [System.Exception] { break }
      if ($null -eq $e) { break }
      if ($events.Count -ge %(max)d) { break }
      $events += [ordered]@{
        channel = $ch; id = [int]$e.Id; level = [string]$e.LevelDisplayName
        provider = [string]$e.ProviderName
        time = $e.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
        message = ([string]$e.Message).Substring(0, [Math]::Min(300, ([string]$e.Message).Length))
      }
    }
  } catch {}
}
@{ ok = $true; events = $events } | ConvertTo-Json -Depth 4 -Compress
''' % {"uri": uri, "chans": chans, "max": max_events}


def _winrm_event_command(channels: Sequence[str], max_events: int) -> str:
    """WinRM 侧 Get-WinEvent 脚本（回退路径，与本机 collectors 同口径）。"""
    chans = ",".join(_ps_quote(c) for c in channels)
    return r'''
$ErrorActionPreference = 'SilentlyContinue'
$events = @()
foreach ($ch in @(%(chans)s)) {
  try {
    $evts = @(Get-WinEvent -LogName $ch -MaxEvents %(max)d -ErrorAction SilentlyContinue)
    foreach ($e in $evts) {
      $events += [ordered]@{
        channel = $ch; id = [int]$e.Id; level = [string]$e.LevelDisplayName
        provider = [string]$e.ProviderName
        time = $e.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
        message = ([string]$e.Message).Substring(0, [Math]::Min(300, ([string]$e.Message).Length))
      }
    }
  } catch {}
}
@($events) | ConvertTo-Json -Depth 4 -Compress
''' % {"chans": chans, "max": max_events}


def _parse_events(raw: str) -> List[Dict[str, Any]]:
    text = (raw or "").strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except Exception:
        return []
    if isinstance(data, dict):
        if data.get("ok") is False:
            raise RuntimeError(str(data.get("error") or "WEC 会话建立失败"))
        data = data.get("events") or []
    events = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        events.append({
            "channel": str(item.get("channel") or ""),
            "id": item.get("id"),
            "level": str(item.get("level") or ""),
            "provider": str(item.get("provider") or ""),
            "time": str(item.get("time") or ""),
            "message": str(item.get("message") or "")[:300],
        })
    return events


def collect_host_events(host: str, user: str = "", password: str = "",
                        channels: Optional[Sequence[str]] = None,
                        max_events: int = MAX_EVENTS_PER_HOST,
                        port: int = 5985,
                        try_wec: bool = True) -> Dict[str, Any]:
    """单台采集：WEC 优先（探测+拉取），失败回退 WinRM 逐台路径。

    返回 {ok, host, method: wec|winrm|none, events, error, elapsed_s}。
    """
    from core import remote_core
    chans = list(channels or DEFAULT_CHANNELS)
    host = str(host or "").strip()
    if not host:
        return {"ok": False, "host": host, "method": "none", "events": [],
                "error": "主机名不能为空", "elapsed_s": 0}

    started = time.time()
    if try_wec and user:
        probe = probe_wec(host)
        if probe["ok"]:
            from core.collectors import run_ps
            raw = run_ps(_wec_command(host, user, password, chans, max_events),
                         timeout=90)
            if raw and not raw.startswith("[采集失败]"):
                try:
                    events = _parse_events(raw)
                    return {"ok": True, "host": host, "method": "wec",
                            "events": events[:max_events], "error": "",
                            "elapsed_s": round(time.time() - started, 1)}
                except (RuntimeError, ValueError):
                    pass  # 会话建立失败/解析异常 → 回退 WinRM

    if not remote_core.winrm_available():
        return {"ok": False, "host": host, "method": "none", "events": [],
                "error": "WEC 不可达且 pywinrm 未安装，无法采集",
                "elapsed_s": round(time.time() - started, 1)}
    result = remote_core.run_remote_ps(host, user, password,
                                       _winrm_event_command(chans, max_events), port)
    if not result.get("ok"):
        return {"ok": False, "host": host, "method": "winrm", "events": [],
                "error": result.get("error") or "WinRM 采集失败",
                "elapsed_s": round(time.time() - started, 1)}
    try:
        events = _parse_events(result.get("stdout") or "")
    except Exception:
        return {"ok": False, "host": host, "method": "winrm", "events": [],
                "error": "事件解析失败", "elapsed_s": round(time.time() - started, 1)}
    return {"ok": True, "host": host, "method": "winrm",
            "events": events[:max_events], "error": "",
            "elapsed_s": round(time.time() - started, 1)}


def collect_events_batch(hosts: List[Dict[str, str]], parallel: int = 4,
                         channels: Optional[Sequence[str]] = None,
                         max_events: int = MAX_EVENTS_PER_HOST,
                         force_method: str = "auto") -> Dict[str, Any]:
    """批量事件采集。hosts: [{host, user, password, port?}, ...]

    force_method: auto（WEC 优先+回退）/ wec（仅 WEC）/ winrm（仅逐台）。
    逐台失败不影响整体；结果如实标注每台 method 与失败原因。
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    hosts = [h for h in (hosts or []) if isinstance(h, dict) and str(h.get("host") or "").strip()]
    if not hosts:
        return {"ok": False, "error": "主机列表为空"}
    if force_method not in ("auto", "wec", "winrm"):
        force_method = "auto"

    try_wec = force_method in ("auto", "wec")
    results: List[Dict[str, Any]] = []
    started = time.time()
    with ThreadPoolExecutor(max_workers=min(max(1, parallel), 8)) as pool:
        futures = {
            pool.submit(collect_host_events,
                        str(h.get("host") or ""), str(h.get("user") or ""),
                        str(h.get("password") or ""), channels, max_events,
                        int(h.get("port") or 5985), try_wec and force_method != "winrm"):
            str(h.get("host") or "")
            for h in hosts
        }
        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception as exc:
                results.append({"ok": False, "host": futures[fut], "method": "none",
                                "events": [], "error": str(exc), "elapsed_s": 0})
    elapsed = round(time.time() - started, 1)
    results.sort(key=lambda r: r.get("host", ""))
    ok_count = sum(1 for r in results if r.get("ok"))
    wec_count = sum(1 for r in results if r.get("method") == "wec")
    winrm_count = sum(1 for r in results if r.get("method") == "winrm")
    return {
        "ok": True,
        "total": len(hosts),
        "ok_count": ok_count,
        "failed": len(hosts) - ok_count,
        "wec": wec_count,
        "winrm": winrm_count,
        "elapsed_s": elapsed,
        "results": results,
    }
