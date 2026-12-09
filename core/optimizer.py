# -*- coding: utf-8 -*-
"""电脑定位与优化建议：根据硬件画像给出“开荒 / 调参”清单。

只给建议，不直接改系统：
- 能落到白名单动作的，给出 action_id，由 Agent 走 run_action + 确认；
- 需要人工判断的，标记 manual，并说明原因和代价；
- 不做“一键全改”，避免把办公机按游戏机调、或把打印主机按工作站调。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import config as app_config
from core import machine
from core.collectors import run_ps
from core import system_insight

_ENV_CMD = r'''
$ErrorActionPreference='SilentlyContinue'
$battery = @(Get-CimInstance Win32_Battery).Count
$startup = @(Get-CimInstance Win32_StartupCommand).Count
$plan = ''
$raw = (powercfg /getactivescheme) -join ' '
if ($raw -match '\((.+?)\)') { $plan = $Matches[1] }
$physical = @(Get-PhysicalDisk | ForEach-Object {
  [ordered]@{ model = [string]$_.FriendlyName; media = [string]$_.MediaType; bus = [string]$_.BusType }
})
[ordered]@{
  battery = $battery
  startup_count = $startup
  power_plan = $plan
  physical = $physical
} | ConvertTo-Json -Depth 4 -Compress
'''

PROFILE_LABEL = {
    "low_end": "低配办公机",
    "office": "办公 / 家用机",
    "balanced": "均衡办公机",
    "performance": "高性能 / 设计机",
    "printer_host": "打印主机",
    "laptop": "笔记本",
}


def _json(raw: str) -> Optional[Any]:
    import json
    if not raw or raw.startswith("[采集失败]"):
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def _gb(value: Any) -> float:
    try:
        return round(float(value or 0) / (1024 ** 3), 1)
    except Exception:
        return 0.0


def _env() -> Dict[str, Any]:
    data = _json(run_ps(_ENV_CMD, timeout=30))
    if not isinstance(data, dict):
        return {"battery": 0, "startup_count": 0, "power_plan": "", "physical": []}
    raw_physical = data.get("physical")
    if isinstance(raw_physical, dict):
        raw_physical = [raw_physical]
    physical = []
    for row in raw_physical or []:
        if isinstance(row, dict):
            physical.append({
                "model": str(row.get("model") or ""),
                "media": str(row.get("media") or ""),
                "bus": str(row.get("bus") or ""),
            })
    return {
        "battery": int(data.get("battery") or 0),
        "startup_count": int(data.get("startup_count") or 0),
        "power_plan": str(data.get("power_plan") or ""),
        "physical": physical,
    }


def _is_ssd(disks: List[Dict[str, Any]], physical: List[Dict[str, Any]] = None) -> bool:
    for disk in physical or []:
        text = "{} {} {}".format(disk.get("model") or "", disk.get("media") or "", disk.get("bus") or "").upper()
        if "SSD" in text or "NVME" in text or "SOLID" in text:
            return True
    for disk in disks or []:
        text = "{} {}".format(disk.get("media") or "", disk.get("interface") or "").upper()
        if "SSD" in text or "NVME" in text or "SOLID" in text:
            return True
    return False


def _has_discrete_gpu(gpus: List[Dict[str, Any]]) -> bool:
    for gpu in gpus or []:
        name = str(gpu.get("name") or "").lower()
        memory = int(gpu.get("memory") or 0)
        if any(tag in name for tag in ("nvidia", "geforce", "radeon", "rx ", "quadro")):
            return True
        if memory >= 2 * 1024 ** 3:
            return True
    return False


def _classify(hardware: Dict[str, Any], env: Dict[str, Any], role: str) -> Dict[str, Any]:
    mem_total = _gb((hardware.get("memory") or {}).get("total"))
    cpus = hardware.get("cpu") or []
    cores = int((cpus[0] or {}).get("cores") or 0) if cpus else 0
    threads = int((cpus[0] or {}).get("threads") or 0) if cpus else 0
    disks = hardware.get("disks") or []
    gpus = hardware.get("gpus") or []
    os_info = hardware.get("os") or {}
    ssd = _is_ssd(disks, env.get("physical"))
    laptop = int(env.get("battery") or 0) > 0
    dgpu = _has_discrete_gpu(gpus)

    if role == "printer_host":
        profile = "printer_host"
    elif laptop:
        profile = "laptop"
    elif mem_total and mem_total <= 4.5:
        profile = "low_end"
    elif mem_total and mem_total <= 8.5 and not dgpu:
        profile = "office"
    elif mem_total >= 31.5 or dgpu:
        profile = "performance"
    else:
        profile = "balanced"

    score = 0
    if ssd:
        score += 35
    if mem_total >= 8:
        score += 20
    if mem_total >= 16:
        score += 15
    if cores >= 4:
        score += 15
    if threads >= 8:
        score += 10
    if dgpu:
        score += 5
    score = max(0, min(100, score))

    return {
        "profile": profile,
        "label": PROFILE_LABEL.get(profile, profile),
        "score": score,
        "cpu": {
            "name": str((cpus[0] or {}).get("name") or "") if cpus else "",
            "cores": cores,
            "threads": threads,
        },
        "memory_gb": mem_total,
        "ssd": ssd,
        "discrete_gpu": dgpu,
        "laptop": laptop,
        "os": {
            "caption": str(os_info.get("caption") or ""),
            "build": str(os_info.get("build") or ""),
            "arch": str(os_info.get("arch") or ""),
        },
        "startup_count": int(env.get("startup_count") or 0),
        "power_plan": str(env.get("power_plan") or ""),
    }


def _recommend(profile: Dict[str, Any], hardware: Dict[str, Any],
               devices: Dict[str, Any], errors: Dict[str, Any]) -> List[Dict[str, Any]]:
    recs: List[Dict[str, Any]] = []

    def add(rid: str, title: str, detail: str, risk: str = "low",
            kind: str = "manual", action_id: str = "", page: str = "",
            tool: str = "", software_query: str = "") -> None:
        recs.append({
            "id": rid,
            "title": title,
            "detail": detail,
            "risk": risk,
            "kind": kind,
            "action_id": action_id,
            "page": page,
            "tool": tool,
            "software_query": software_query,
        })

    dev_counts = (devices or {}).get("counts") or {}
    if dev_counts.get("missing_drivers"):
        add(
            "install_missing_drivers",
            "安装 {} 个缺失驱动".format(dev_counts.get("missing_drivers")),
            "设备管理器里有设备没有驱动，音频、网卡、蓝牙、读卡器最容易漏。先在“系统信息 → 设备”查看清单，再到驱动库找对应品牌。",
            "medium", "tool", page="/system?tab=devices", software_query="驱动",
        )
    elif dev_counts.get("problems"):
        add(
            "check_device_problems",
            "检查 {} 个异常设备".format(dev_counts.get("problems")),
            "设备管理器里有黄色感叹号。先看问题代码，再决定禁用、重装驱动还是换硬件。",
            "low", "manual", page="/system?tab=devices", tool="device_manager",
        )

    if not profile.get("ssd"):
        add(
            "upgrade_ssd",
            "系统盘换 SSD",
            "机械硬盘是整机卡顿的最大来源。换 2.5 寸 SATA SSD 或 NVMe（先确认接口），迁移系统后开机和程序响应会明显提升。",
            "medium", "manual",
        )
    mem = float(profile.get("memory_gb") or 0)
    if mem and mem <= 4.5:
        add(
            "add_memory",
            "内存加到 8 GB 以上",
            "当前约 {:.1f} GB，Win10/11 日常办公建议 8 GB 起，开浏览器多标签和微信建议 16 GB。".format(mem),
            "medium", "manual",
        )
    elif mem < 15.5 and profile.get("profile") in ("office", "balanced"):
        add(
            "memory_16",
            "考虑升级到 16 GB 内存",
            "当前约 {:.1f} GB。多开浏览器、微信、WPS 时内存占用容易超过 80%。".format(mem),
            "low", "manual",
        )

    volumes = (hardware.get("volumes") or [])
    tight = [v for v in volumes if int(v.get("percent") or 0) >= 85]
    if tight:
        names = "、".join("{}(剩{}%)".format(v.get("drive"), 100 - int(v.get("percent") or 0)) for v in tight[:3])
        add(
            "clean_disk",
            "清理磁盘空间",
            "{} 使用率超过 85%。先清临时文件、回收站、Windows 更新缓存，再考虑迁移大文件。".format(names),
            "low", "manual", page="/toolbox", tool="disk_cleanup", software_query="清理",
        )

    if int(profile.get("startup_count") or 0) >= 12:
        add(
            "trim_startup",
            "精简开机启动项",
            "检测到 {} 个启动项。任务管理器 → 启动，只保留输入法、杀软、云盘等必需项。".format(profile.get("startup_count")),
            "low", "manual", tool="startup", software_query="启动",
        )

    build = str((profile.get("os") or {}).get("build") or "")
    if build and build.isdigit() and int(build) < 10240:
        add(
            "legacy_os",
            "系统版本过旧",
            "当前构建号 {}，低于 Win10 首发版本。Win7/8 已停止安全更新，尽量只在内网离线使用。".format(build),
            "medium", "manual", tool="windows_update",
        )

    err_counts = (errors or {}).get("counts") or {}
    if int(err_counts.get("unexpected_shutdowns") or 0) >= 2 or int(err_counts.get("dumps") or 0) >= 1:
        add(
            "analyze_crashes",
            "分析蓝屏 / 异常关机",
            "检测到 {} 个 minidump、{} 次异常关机。先看错误报告里的 BugCheck 和可疑驱动，再决定是否更新驱动。".format(
                err_counts.get("dumps") or 0, err_counts.get("unexpected_shutdowns") or 0),
            "low", "manual", page="/system?tab=errors", tool="event_viewer",
        )
    elif int(err_counts.get("errors") or 0) >= 30:
        add(
            "review_errors",
            "检查反复出现的错误事件",
            "最近 7 天有 {} 条错误事件。先看“错误报告”里的高频来源，判断是驱动、磁盘还是应用崩溃。".format(
                err_counts.get("errors")),
            "low", "manual", page="/system?tab=errors", tool="event_viewer",
        )

    if profile.get("profile") == "printer_host":
        add(
            "printer_host_tuning",
            "按打印主机调优",
            "关闭休眠和快速启动，保持 Spooler 自动启动，固定 IP，暂停 Windows 更新到维护窗口，避免共享被更新重置。",
            "low", "manual", page="/capabilities/repair", tool="services",
        )
    if profile.get("laptop"):
        add(
            "laptop_power",
            "笔记本电源策略",
            "插电时用“平衡/高性能”，电池时用“节能”；关闭快速启动可减少驱动残留和网络假死。",
            "low", "manual", tool="power",
        )
    elif profile.get("profile") == "performance":
        add(
            "desktop_power",
            "桌面机电源与视觉",
            "台式机可切高性能电源、关闭动画和透明效果；老机器收益更明显。Intel 13/14 代不建议长期高性能。",
            "low", "manual", tool="power",
        )

    if not recs:
        add(
            "keep_current",
            "当前状态良好",
            "没有发现明显短板。保持驱动、备份和磁盘空间即可。",
            "low", "manual",
        )
    return recs


def advice(force: bool = False) -> Dict[str, Any]:
    overview = machine.overview(force=force)
    hardware = (overview or {}).get("hardware") or {}
    role = str(app_config.load_config().get("role") or "unknown")
    env = _env()
    profile = _classify(hardware, env, role)
    devices = system_insight.devices(force=False)
    errors = system_insight.error_reports(force=False)
    recs = _recommend(profile, hardware, devices, errors)

    checklist = [
        {"id": "drivers", "title": "补齐驱动", "detail": "设备管理器无黄色感叹号，网卡/声卡/蓝牙/读卡器可用。"},
        {"id": "runtime", "title": "运行库", "detail": "安装 .NET Framework、VC++ 运行库、DirectX（按需）。"},
        {"id": "updates", "title": "系统更新", "detail": "补丁打到当前维护窗口，之后按需暂停自动更新。"},
        {"id": "disk", "title": "磁盘空间", "detail": "系统盘保留 15% 以上空间，机械盘建议换 SSD。"},
        {"id": "network", "title": "网络", "detail": "固定 IP 或 DHCP 正常，网关/DNS 可解析，打印主机固定 IP。"},
        {"id": "startup", "title": "启动项", "detail": "只保留输入法、杀软、云盘等必需项。"},
        {"id": "printer", "title": "打印链路", "detail": "Spooler 自动启动，驱动匹配，共享权限和 445 端口正常。"},
        {"id": "backup", "title": "备份与快照", "detail": "重要资料有备份；变更前创建系统快照。"},
        {"id": "security", "title": "安全", "detail": "杀软可用，关闭不必要的远程和共享暴露。"},
        {"id": "handover", "title": "交付", "detail": "记录主机名、IP、打印机、共享名和账号，留给现场。"},
    ]

    return {
        "ok": bool(hardware.get("ok")) or bool(profile.get("cpu")),
        "profile": profile,
        "recommendations": recs,
        "checklist": checklist,
        "devices": {
            "counts": (devices or {}).get("counts") or {},
            "missing_drivers": ((devices or {}).get("missing_drivers") or [])[:10],
        },
        "errors": (errors or {}).get("counts") or {},
        "collected_at": int(__import__("time").time()),
    }
