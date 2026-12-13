# -*- coding: utf-8 -*-
"""无边框窗口控制：最小化 / 最大化(工作区) / 还原 / 关闭。

pywebview 的 frameless 窗口在 Windows 上没有标题栏和系统按钮，也没有原生
最大化行为（FormBorderStyle.None 直接 Maximized 会盖住任务栏）。这里用
「工作区矩形」实现最大化：可见任务栏、可还原到原位置与尺寸。

所有函数都接受 pywebview Window 对象，未就绪时返回 ok=False 而不抛异常，
避免前端窗口按钮把 JS 事件链打崩。
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Any, Dict, Optional, Tuple

_GEOM_ATTR = "_pa_restore_geom"
_SPI_GETWORKAREA = 0x0030


def _fallback_area(window: Any) -> Tuple[int, int, int, int]:
    """拿不到工作区时退回主屏尺寸，保证最大化仍然可用。"""
    try:
        width = int(window.width or 1440)
        height = int(window.height or 900)
    except Exception:
        width, height = 1440, 900
    screen = 0
    try:
        screen = int(ctypes.windll.user32.GetSystemMetrics(0))
        vertical = int(ctypes.windll.user32.GetSystemMetrics(1))
    except Exception:
        return 0, 0, width, height
    return 0, 0, screen or width, vertical or height


def work_area() -> Tuple[int, int, int, int]:
    """当前显示器工作区（left, top, right, bottom）：不含任务栏。"""
    try:
        rect = wintypes.RECT()
        ok = ctypes.windll.user32.SystemParametersInfoW(
            _SPI_GETWORKAREA, 0, ctypes.byref(rect), 0
        )
        if ok and rect.right > rect.left and rect.bottom > rect.top:
            return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
    except Exception:
        pass
    return _fallback_area(None)


def _geometry(window: Any) -> Optional[Tuple[int, int, int, int]]:
    try:
        return int(window.x), int(window.y), int(window.width), int(window.height)
    except Exception:
        return None


def minimize(window: Any) -> Dict[str, Any]:
    if window is None:
        return {"ok": False, "error": "窗口未就绪"}
    try:
        window.minimize()
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def close(window: Any) -> Dict[str, Any]:
    if window is None:
        return {"ok": False, "error": "窗口未就绪"}
    try:
        window.destroy()
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def is_maximized(window: Any) -> bool:
    return bool(getattr(window, _GEOM_ATTR, None))


def restore(window: Any) -> Dict[str, Any]:
    """从工作区最大化状态还原到保存的位置与尺寸。"""
    if window is None:
        return {"ok": False, "error": "窗口未就绪"}
    geom = getattr(window, _GEOM_ATTR, None)
    if not geom:
        return {"ok": True, "maximized": False}
    left, top, width, height = geom
    try:
        window.resize(max(200, width), max(150, height))
        window.move(left, top)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    setattr(window, _GEOM_ATTR, None)
    return {"ok": True, "maximized": False}


def maximize(window: Any) -> Dict[str, Any]:
    """最大化到工作区（不盖任务栏），并记住原几何用于还原。"""
    if window is None:
        return {"ok": False, "error": "窗口未就绪"}
    if is_maximized(window):
        return {"ok": True, "maximized": True}
    geom = _geometry(window)
    area = work_area()
    try:
        window.move(area[0], area[1])
        window.resize(max(200, area[2] - area[0]), max(150, area[3] - area[1]))
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    if geom:
        setattr(window, _GEOM_ATTR, geom)
    return {"ok": True, "maximized": True}


def toggle_maximize(window: Any) -> Dict[str, Any]:
    if window is None:
        return {"ok": False, "error": "窗口未就绪"}
    if is_maximized(window):
        return restore(window)
    return maximize(window)


def state(window: Any) -> Dict[str, Any]:
    geom = getattr(window, _GEOM_ATTR, None)
    return {"ok": True, "maximized": bool(geom),
            "geometry": list(geom) if geom else None}