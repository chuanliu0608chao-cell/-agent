# -*- coding: utf-8 -*-
"""读取和设置显示器亮度。只接受 0 到 100 的整数。"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional


def _percent(value: Any) -> Optional[int]:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number < 0 or number > 100:
        return None
    return number


def get_brightness(reader: Optional[Callable[[], Any]] = None) -> Dict[str, Any]:
    if reader is not None:
        raw = reader()
    else:
        raw = _read_wmi()
    if isinstance(raw, dict) and raw.get("error"):
        return {"ok": False, "error": str(raw["error"])}
    number = _percent(raw)
    if number is None:
        return {"ok": False, "error": "这台电脑没有返回可用的亮度"}
    return {"ok": True, "percent": number, "summary": "当前亮度 {}%。".format(number)}


def set_brightness(percent: Any, writer: Optional[Callable[[int], Any]] = None) -> Dict[str, Any]:
    number = _percent(percent)
    if number is None:
        return {"ok": False, "error": "亮度要填 0 到 100 的整数"}
    if writer is not None:
        result = writer(number)
    else:
        result = _write_wmi(number)
    if isinstance(result, dict) and result.get("error"):
        return {"ok": False, "error": str(result["error"]), "percent": number}
    return {"ok": True, "percent": number, "summary": "已把亮度调到 {}%。".format(number)}


def _read_wmi() -> Any:
    try:
        import wmi  # type: ignore
        client = wmi.WMI(namespace="wmi")
        rows = client.WmiMonitorBrightness()
    except Exception as exc:
        return {"error": "读不到亮度：{}".format(exc)}
    if not rows:
        return {"error": "没有找到可调亮度的显示器"}
    return getattr(rows[0], "CurrentBrightness", None)


def _write_wmi(percent: int) -> Any:
    try:
        import wmi  # type: ignore
        client = wmi.WMI(namespace="wmi")
        methods = client.WmiMonitorBrightnessMethods()
    except Exception as exc:
        return {"error": "设置亮度失败：{}".format(exc)}
    if not methods:
        return {"error": "没有找到可调亮度的显示器"}
    try:
        methods[0].WmiSetBrightness(1, percent)
    except Exception as exc:
        return {"error": "设置亮度失败：{}".format(exc)}
    return {"ok": True}
