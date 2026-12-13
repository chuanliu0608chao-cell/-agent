# -*- coding: utf-8 -*-
"""系统体检（门面）：端口监听矩阵、服务依赖与失败事件、日志聚合、时间同步、
关键服务组、.NET/运行库、磁盘健康。

v5.2.3 起按职责拆分为：

- core/checkup_collect.py  只读采集（Get-* / w32tm query / 事件日志查询）
- core/checkup_assess.py   判定规则（纯函数，输入即输出，便于单测）

本模块保留 run_checkup() 入口并重新导出子模块符号，对外接口不变。
安全约束：全程只读，不自动执行修复；事件消息截断到 240 字。
"""

import time
from typing import Any, Dict

from core.checkup_collect import (
    WATCH_PORTS,
    SERVICE_NAMES,
    SERVICE_GROUPS,
    LOG_FOCUS,
    _json,
    _as_list,
    collect_ports,
    collect_services,
    collect_service_groups,
    collect_dotnet_runtimes,
    collect_startup_items,
    collect_time_status,
    _DISK_HEALTH_STATUS,
    _disk_health_value,
    collect_disk_health,
    collect_events,
)
from core.checkup_assess import (
    group_events,
    _check,
    assess,
)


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


__all__ = [
    "WATCH_PORTS",
    "SERVICE_NAMES",
    "SERVICE_GROUPS",
    "LOG_FOCUS",
    "_json",
    "_as_list",
    "collect_ports",
    "collect_services",
    "collect_service_groups",
    "collect_dotnet_runtimes",
    "collect_startup_items",
    "collect_time_status",
    "_DISK_HEALTH_STATUS",
    "_disk_health_value",
    "collect_disk_health",
    "collect_events",
    "group_events",
    "_check",
    "assess",
]
