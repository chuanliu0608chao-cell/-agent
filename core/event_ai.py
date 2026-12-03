# -*- coding: utf-8 -*-
"""事件日志 AI 分析：采集系统/应用/安全日志，调用 AI 引擎给出根因与建议。

只读能力：不修改任何日志或系统状态。采集结果交给 AIEngine.analyze 生成
中文分析报告，供人工判断。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from core.collectors import run_ps


def _json(raw: str, timeout: int = 60) -> Any:
    if not raw or raw.startswith("[采集失败]"):
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def collect_event_summary(days: int = 7, max_per_log: int = 100) -> Dict[str, Any]:
    """采集最近 N 天系统/应用/安全日志，按事件 ID 聚合。"""
    days = max(1, min(90, int(days or 7)))
    cmd = r'''
$ErrorActionPreference = 'SilentlyContinue'
$start = (Get-Date).AddDays(-{days})
$result = [ordered]@{{ system = @(); application = @(); security = @() }}

foreach ($log in @('System','Application','Security')) {{
    try {{
        $evts = @(Get-WinEvent -FilterHashtable @{{ LogName=$log; StartTime=$start; Level=@(1,2,3) }} -MaxEvents {max} -ErrorAction SilentlyContinue)
        foreach ($e in $evts) {{
            $msg = [string]$e.Message
            if ($msg.Length -gt 300) {{ $msg = $msg.Substring(0, 300) }}
            $result[$log] += [ordered]@{{
                time = $e.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
                id = [int]$e.Id
                provider = [string]$e.ProviderName
                level = [string]$e.LevelDisplayName
                message = $msg
            }}
        }}
    }} catch {{}}
}}
$result | ConvertTo-Json -Depth 4 -Compress
'''.format(days=days, max=max_per_log)
    data = _json(run_ps(cmd, timeout=90))
    if not isinstance(data, dict):
        return {"ok": False, "error": "采集事件日志失败", "system": [], "application": [], "security": []}
    return {"ok": True, "days": days, **data}


def aggregate_events(events: List[Dict[str, Any]], limit: int = 20) -> List[Dict[str, Any]]:
    """按 (provider, id) 聚合事件，统计次数与最近时间。"""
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
    return sorted(buckets.values(), key=lambda x: (-x["count"], x["last"]))[:limit]


def _call_ai(payload: Dict[str, Any]) -> str:
    """调用 AI 引擎分析事件日志。失败时返回空串，不阻塞。"""
    try:
        from ai.engine import AIEngine
        engine = AIEngine()
        return engine.analyze(payload)
    except Exception:
        return ""


def analyze_events(days: int = 7, with_ai: bool = True) -> Dict[str, Any]:
    """事件日志采集 + AI 分析。"""
    collected = collect_event_summary(days)
    if not collected.get("ok"):
        return collected

    agg = {
        "system": aggregate_events(collected.get("system") or []),
        "application": aggregate_events(collected.get("application") or []),
        "security": aggregate_events(collected.get("security") or []),
    }
    totals = {
        "system": len(collected.get("system") or []),
        "application": len(collected.get("application") or []),
        "security": len(collected.get("security") or []),
    }

    ai_text = ""
    if with_ai:
        ai_text = _call_ai({
            "title": "Windows 事件日志分析",
            "system_events": agg["system"][:10],
            "application_events": agg["application"][:10],
            "security_events": agg["security"][:10],
            "totals": totals,
        })

    return {
        "ok": True,
        "days": days,
        "totals": totals,
        "groups": agg,
        "ai_analysis": ai_text,
        "ai_available": bool(ai_text),
    }


def analyze_events_remote(host: str, user: str, password: str,
                          days: int = 7, port: int = 5985) -> Dict[str, Any]:
    """远程机器事件日志采集 + AI 分析。"""
    try:
        from core.remote_core import run_remote_ps
    except Exception:
        return {"ok": False, "error": "pywinrm 不可用"}
    cmd = r'''
$ErrorActionPreference = 'SilentlyContinue'
$start = (Get-Date).AddDays(-{days})
$result = [ordered]@{{ system = @(); application = @(); security = @() }}
foreach ($log in @('System','Application','Security')) {{
    try {{
        $evts = @(Get-WinEvent -FilterHashtable @{{ LogName=$log; StartTime=$start; Level=@(1,2,3) }} -MaxEvents 80 -ErrorAction SilentlyContinue)
        foreach ($e in $evts) {{
            $msg = [string]$e.Message
            if ($msg.Length -gt 300) {{ $msg = $msg.Substring(0, 300) }}
            $result[$log] += [ordered]@{{ time=$e.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss'); id=[int]$e.Id; provider=[string]$e.ProviderName; level=[string]$e.LevelDisplayName; message=$msg }}
        }}
    }} catch {{}}
}}
$result | ConvertTo-Json -Depth 4 -Compress
'''.format(days=max(1, min(90, int(days or 7))))
    r = run_remote_ps(host, user, password, cmd, port)
    if not r.get("ok"):
        return {"ok": False, "error": r.get("error", "采集失败"), "host": host}
    try:
        data = json.loads(r["stdout"])
    except Exception:
        return {"ok": False, "error": "解析远程事件失败", "host": host}
    agg = {
        "system": aggregate_events(data.get("system") or []),
        "application": aggregate_events(data.get("application") or []),
        "security": aggregate_events(data.get("security") or []),
    }
    return {
        "ok": True, "host": host, "days": days,
        "totals": {k: len(data.get(k) or []) for k in ("system", "application", "security")},
        "groups": agg,
    }
