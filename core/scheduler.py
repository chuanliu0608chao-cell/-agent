# -*- coding: utf-8 -*-
"""计划任务管理：列出、创建、删除、启用/禁用。

只读：列出任务与状态。变更：通过 schtasks 创建/删除，只接受白名单参数。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from core.collectors import run_ps


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def list_tasks(limit: int = 100) -> Dict[str, Any]:
    """列出计划任务（只读）。"""
    cmd = r'''
$tasks = @(Get-ScheduledTask -ErrorAction SilentlyContinue | Select-Object -First {limit})
$rows = @()
foreach ($t in $tasks) {{
    $info = $t | Get-ScheduledTaskInfo -ErrorAction SilentlyContinue
    $rows += [ordered]@{{
        name = [string]$t.TaskName
        path = [string]$t.TaskPath
        state = [string]$t.State
        author = [string]$t.Author
        next_run = if ($info) {{ [string]$info.NextRunTime }} else {{ '' }}
        last_run = if ($info) {{ [string]$info.LastRunTime }} else {{ '' }}
        last_result = if ($info) {{ [int]$info.LastTaskResult }} else {{ 0 }}
    }}
}}
$rows | ConvertTo-Json -Depth 3 -Compress
'''.format(limit=max(1, min(1000, int(limit or 100))))
    raw = run_ps(cmd, timeout=60)
    try:
        rows = json.loads(raw) if raw and not raw.startswith("[采集失败]") else []
    except Exception:
        rows = []
    if not isinstance(rows, list):
        rows = []
    return {"ok": True, "total": len(rows), "items": rows}


def _valid_name(name: str) -> str:
    name = (name or "").strip()
    if not name or len(name) > 200 or any(ch in name for ch in '\\/:*?"<>|'):
        raise ValueError("任务名不合法")
    return name


def _valid_time(hour: int, minute: int) -> str:
    hour, minute = int(hour), int(minute)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("时间不合法")
    return f"{hour:02d}:{minute:02d}"


def create_task(name: str, command: str, args: str = "",
                hour: int = 9, minute: int = 0,
                days: str = "DAILY") -> Dict[str, Any]:
    """创建计划任务（schtasks /create）。command 只允许本地可执行文件。"""
    try:
        name = _valid_name(name)
        time_str = _valid_time(hour, minute)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    if not command.strip() or not re.fullmatch(r"[A-Za-z]:\\[\w\.\-\\ ]+\.exe", command.strip()):
        return {"ok": False, "error": "命令必须是本机 exe 绝对路径"}
    if args and not re.fullmatch(r"[\w\s\-=/\.:\",]+", args):
        return {"ok": False, "error": "参数含非法字符"}
    if days not in ("DAILY", "WEEKLY", "MONTHLY", "ONCE"):
        return {"ok": False, "error": "周期不合法"}
    cmd = (
        'schtasks /create /tn {name} /tr "{cmd} {args}" /sc {days} /st {time} /f'
    ).format(
        name=_ps_quote(name), cmd=command.strip(),
        args=args.strip(), days=days, time=time_str)
    r = run_ps(cmd, timeout=60)
    ok = "SUCCESS" in (r or "").upper() or "成功" in (r or "")
    return {"ok": ok, "message": "任务已创建" if ok else (r or "")[:300]}


def delete_task(name: str) -> Dict[str, Any]:
    try:
        name = _valid_name(name)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    cmd = "schtasks /delete /tn {name} /f".format(name=_ps_quote(name))
    r = run_ps(cmd, timeout=60)
    ok = "SUCCESS" in (r or "").upper() or "成功" in (r or "")
    return {"ok": ok, "message": "任务已删除" if ok else (r or "")[:300]}


def enable_task(name: str, enabled: bool = True) -> Dict[str, Any]:
    try:
        name = _valid_name(name)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    action = "enable" if enabled else "disable"
    cmd = "schtasks /change /tn {name} /{action}".format(
        name=_ps_quote(name), action=action)
    r = run_ps(cmd, timeout=60)
    ok = "SUCCESS" in (r or "").upper() or "成功" in (r or "")
    return {"ok": ok, "message": f"已{action}" if ok else (r or "")[:300]}


def run_task_now(name: str) -> Dict[str, Any]:
    try:
        name = _valid_name(name)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    cmd = "schtasks /run /tn {name}".format(name=_ps_quote(name))
    r = run_ps(cmd, timeout=60)
    ok = "SUCCESS" in (r or "").upper() or "成功" in (r or "")
    return {"ok": ok, "message": "已触发运行" if ok else (r or "")[:300]}
