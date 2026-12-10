# -*- coding: utf-8 -*-
"""OnePrinter 状态探测（只读）。

只检查：软件库是否收录、进程是否在跑、10081/10082 端口是否监听、本地接口是否响应。
不启动、不安装、不修改任何配置。
"""
from __future__ import annotations

import json
import urllib.request
from typing import Any, Dict, List

from core import software_shelf
from core.collectors import run_ps

_PROBE_CMD = (
    "$ErrorActionPreference='SilentlyContinue';"
    "$p=Get-Process | Where-Object { $_.ProcessName -match 'oneprinter|one-printer' } | Select-Object -First 1;"
    "$ports=@(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | "
    "Where-Object { $_.LocalPort -eq 10081 -or $_.LocalPort -eq 10082 } | "
    "Select-Object -ExpandProperty LocalPort);"
    "[pscustomobject]@{"
    "process=if($p){$p.ProcessName}else{''};"
    "pid=if($p){$p.Id}else{0};"
    "ports=@($ports)"
    "} | ConvertTo-Json -Compress"
)


def _find_exe() -> str:
    try:
        result = software_shelf.search(query="oneprinter", limit=30)
    except Exception:
        return ""
    for item in result.get("items") or []:
        path = str(item.get("path") or "")
        if path.lower().endswith(".exe"):
            return path
    return ""


def _probe() -> Dict[str, Any]:
    raw = run_ps(_PROBE_CMD, timeout=20)
    if not raw or raw.startswith("[采集失败]"):
        return {}
    try:
        data = json.loads(raw.strip())
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _http_probe() -> Dict[str, Any]:
    for port in (10081, 10082):
        try:
            request = urllib.request.Request("http://127.0.0.1:{}/".format(port), method="GET")
            with urllib.request.urlopen(request, timeout=1.5) as response:
                return {"reachable": True, "port": port, "status": int(response.status)}
        except Exception:
            continue
    return {"reachable": False, "port": 0, "status": 0}


def status() -> Dict[str, Any]:
    exe = _find_exe()
    info = _probe()
    ports: List[int] = []
    for value in info.get("ports") or []:
        try:
            ports.append(int(value))
        except (TypeError, ValueError):
            continue
    http = _http_probe()
    running = bool(info.get("process")) or bool(http.get("reachable"))
    return {
        "ok": True,
        "installed": bool(exe),
        "exe_path": exe,
        "running": running,
        "process": str(info.get("process") or ""),
        "pid": info.get("pid") or 0,
        "ports": sorted(set(ports)),
        "http_reachable": bool(http.get("reachable")),
        "http_port": http.get("port") or 0,
        "http_status": http.get("status") or 0,
        "note": "只读探测：不启动、不安装；需要使用时给出软件库路径和步骤。",
    }
