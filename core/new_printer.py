# -*- coding: utf-8 -*-
"""新机安装向导（只读）。

流程：识别已连接/未安装的打印机设备 → 匹配本地驱动库 → 缺驱动时给厂商官方下载页。
安全边界：不下载、不安装、不改系统；只返回信息、链接和步骤。
"""
from __future__ import annotations

import json
from typing import Any, Dict, List

from core import driver_library
from core.collectors import run_ps
from core.toolbox import printers as _installed_printers

_PNP_CMD = (
    "$ErrorActionPreference='SilentlyContinue';"
    "$rows=@();"
    "$rows += Get-PnpDevice -Class Printer -ErrorAction SilentlyContinue;"
    "$rows += Get-PnpDevice -ErrorAction SilentlyContinue | "
    "Where-Object { $_.FriendlyName -match 'USB Printing|IEEE 1284|Printer' -and $_.Class -ne 'Printer' };"
    "$rows | Select-Object FriendlyName,InstanceId,Status,Class,Problem | ConvertTo-Json -Compress"
)

# 通用/系统自带名称，识别型号时忽略
_GENERIC_TOKENS = (
    "microsoft print to pdf", "microsoft xps", "fax", "onenote",
    "usb printing support", "ieee 1284.4", "generic", "通用", "虚拟",
    "导出为", "wps", "foxit", "adobe pdf", "send to onenote",
)
# 名称里出现这些词通常不是型号
_SKIP_TOKENS = ("打印机", "printer", "port", "端口")


def _pnp_devices() -> List[Dict[str, Any]]:
    raw = run_ps(_PNP_CMD, timeout=25)
    if not raw or raw.startswith("[采集失败]"):
        return []
    try:
        data = json.loads(raw.strip())
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    out: List[Dict[str, Any]] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        name = str(row.get("FriendlyName") or "").strip()
        if not name:
            continue
        out.append({
            "name": name,
            "instance_id": str(row.get("InstanceId") or ""),
            "status": str(row.get("Status") or ""),
            "class": str(row.get("Class") or ""),
            "problem": row.get("Problem"),
        })
    return out


def _is_generic(text: str) -> bool:
    low = str(text or "").lower()
    if low.endswith(" pdf") or low.endswith("pdf"):
        return True
    return any(token in low for token in _GENERIC_TOKENS)


def _candidates(printers: List[Dict], devices: List[Dict], model: str) -> List[str]:
    seen: List[str] = []

    def add(value: Any) -> None:
        text = str(value or "").strip()
        if not text or len(text) < 2:
            return
        low = text.lower()
        if _is_generic(low) or any(token in low for token in _SKIP_TOKENS):
            return
        if any(low == item.lower() for item in seen):
            return
        seen.append(text)

    if model:
        add(model)
    for printer in printers or []:
        if isinstance(printer, dict):
            add(printer.get("DriverName"))
            add(printer.get("Name"))
    for device in devices or []:
        add(device.get("name"))
    return seen[:8]


def _brand(text: str) -> str:
    low = str(text or "").lower()
    for alias, cn in driver_library.BRAND_ALIASES.items():
        if alias and alias in low:
            return cn
    for cn in driver_library.BRAND_LINKS:
        if cn in text:
            return cn
    return ""


def guide(model: str = "") -> Dict[str, Any]:
    """生成新机安装指引（只读，无副作用）。"""
    try:
        printers = _installed_printers()
    except Exception:
        printers = []
    try:
        devices = _pnp_devices()
    except Exception:
        devices = []

    candidates = _candidates(printers, devices, model)
    brand = _brand(" ".join(candidates)) or _brand(model)
    official_link = driver_library.brand_link(brand) if brand else ""

    matches: List[Dict[str, Any]] = []
    library_error = ""
    try:
        scan = driver_library.scan()
        if scan.get("error"):
            library_error = str(scan["error"])
        items = scan.get("items") or []
        probe = [{"Name": name, "DriverName": name} for name in candidates]
        rows = driver_library.recommend(probe, [], items, limit=8) if probe else []
        detailed = []
        try:
            from core.driver_match import recommend_detailed
            detailed = recommend_detailed(probe, [], items, limit=8) if probe else []
        except Exception:
            detailed = []
        hints = {}
        for extra in detailed:
            item = extra.get("item") or {}
            path = str(item.get("path") or "")
            if path:
                hints[path] = extra
        for row in rows:
            extra = hints.get(str(row.get("path") or "")) or {}
            matches.append({
                "name": row.get("name") or "",
                "path": row.get("path") or "",
                "rel": row.get("rel") or "",
                "kind": row.get("kind") or "",
                "size": row.get("size") or 0,
                "level": extra.get("level") or "",
                "hint": extra.get("hint") or "",
                "reason": extra.get("reason") or "",
            })
    except Exception as exc:
        library_error = str(exc)

    steps: List[Dict[str, str]] = []
    if matches:
        steps.append({
            "title": "安装本地驱动",
            "detail": "打开匹配到的安装包/驱动，按向导安装；装完回到本页点“重新识别”。",
        })
    elif official_link:
        steps.append({
            "title": "下载官方驱动",
            "detail": "本地库没有匹配项，点“打开{}官网”按型号与系统版本下载驱动。".format(brand or ""),
        })
    else:
        steps.append({
            "title": "下载官方驱动",
            "detail": "本地库没有匹配项，请到对应品牌官网按型号与系统版本下载驱动。",
        })
    steps.extend([
        {
            "title": "连接打印机",
            "detail": "USB 直接连电脑；网络打印机记下 IP（常见 9100 端口），用网线接入同一局域网。",
        },
        {
            "title": "添加打印机",
            "detail": "Windows 设置 → 蓝牙和其他设备 → 打印机和扫描仪 → 添加设备；网络机可选“按 IP 添加”。",
        },
        {
            "title": "打印测试页",
            "detail": "添加成功后，在本页选中该打印机并点“测试页”验证。",
        },
    ])

    installed = []
    for printer in printers or []:
        if isinstance(printer, dict):
            installed.append({
                "name": printer.get("Name") or "",
                "driver": printer.get("DriverName") or "",
                "port": printer.get("PortName") or "",
                "shared": bool(printer.get("Shared")),
            })

    return {
        "ok": True,
        "model": str(model or "").strip(),
        "installed": installed,
        "devices": devices,
        "candidates": candidates,
        "brand": brand,
        "official_link": official_link,
        "portals": driver_library.portals(),
        "matches": matches,
        "library_root": driver_library.get_root(),
        "steps": steps,
        "note": "只读向导：不下载、不安装、不改系统；安装包需要你手动确认后启动。",
        "library_error": library_error,
    }
