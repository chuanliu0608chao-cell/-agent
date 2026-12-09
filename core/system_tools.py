# -*- coding: utf-8 -*-
"""打开 Windows 自带维护工具。

边界：
- 只允许白名单里的工具键，不接受任意命令或路径；
- 只启动系统界面，不代替用户做任何修改；
- 关闭工具由用户自己操作，程序不注入参数。
"""
from __future__ import annotations

import os
from typing import Any, Dict, List

TOOLS: Dict[str, Dict[str, str]] = {
    "startup": {"label": "启动项设置", "target": "ms-settings:startupapps"},
    "power": {"label": "电源与睡眠", "target": "ms-settings:powersleep"},
    "windows_update": {"label": "Windows 更新", "target": "ms-settings:windowsupdate"},
    "disk_cleanup": {"label": "磁盘清理", "target": "cleanmgr.exe"},
    "device_manager": {"label": "设备管理器", "target": "devmgmt.msc"},
    "services": {"label": "服务", "target": "services.msc"},
    "task_manager": {"label": "任务管理器", "target": "taskmgr.exe"},
    "event_viewer": {"label": "事件查看器", "target": "eventvwr.msc"},
    "system_info": {"label": "系统信息", "target": "msinfo32.exe"},
    "dxdiag": {"label": "DirectX 诊断", "target": "dxdiag.exe"},
    "programs": {"label": "程序和功能", "target": "appwiz.cpl"},
    "temp_folder": {"label": "临时文件夹", "target": ""},
}


def list_tools() -> List[Dict[str, str]]:
    return [{"key": key, "label": item["label"]} for key, item in TOOLS.items()]


def open_tool(key: str) -> Dict[str, Any]:
    item = TOOLS.get(str(key or "").strip())
    if not item:
        return {"ok": False, "error": "不支持的系统工具：{}".format(key)}
    target = item["target"] or os.environ.get("TEMP", "")
    if not target:
        return {"ok": False, "error": "没有找到可打开的路径"}
    try:
        os.startfile(target)  # type: ignore[attr-defined]
    except Exception as exc:
        return {"ok": False, "error": "打开失败：{}".format(exc), "key": key}
    return {"ok": True, "key": key, "label": item["label"], "target": target}
