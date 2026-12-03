# -*- coding: utf-8 -*-
"""Windows 打印客户端：为打印服务器的标准 TCP/IP RAW 端口创建本机打印队列。

不需要写驱动：使用 Windows 自带的「Standard TCP/IP Port」，由本机原机驱动把
文档渲染成 PDL，经 9100 直接送到打印服务器；服务器再 RAW 直写 USB 打印机。
所有变更动作都走 TOOL_ACTIONS 白名单 + Helper 提权，界面层不拼命令。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from core.collectors import run_ps

PORT_PREFIX = "PA-"
_HOST_RE = re.compile(r"^(?:\d{1,3}(?:\.\d{1,3}){3}|[A-Za-z0-9][A-Za-z0-9._-]{0,62})$")


def _host(value: str) -> str:
    text = (value or "").strip()
    if not _HOST_RE.match(text):
        raise ValueError("服务端地址格式不正确：{}".format(text or "（空）"))
    if text.count(".") == 3:
        for part in text.split("."):
            if int(part) > 255:
                raise ValueError("IP 地址超出范围：{}".format(text))
    return text


def _port(value: Any) -> int:
    try:
        port = int(value)
    except Exception:
        raise ValueError("端口必须是数字")
    if port < 1 or port > 65535:
        raise ValueError("端口范围 1-65535")
    return port


def _printer_name(value: str) -> str:
    name = (value or "").strip()
    if not name:
        raise ValueError("打印机名称不能为空")
    if len(name) > 80:
        raise ValueError("打印机名称过长（最多 80 字符）")
    if re.search(r"['\"`;|&\r\n\\/]", name):
        raise ValueError("打印机名称含非法字符")
    return name


def _driver_name(value: str) -> str:
    name = (value or "").strip()
    if not name:
        raise ValueError("请选择本机已安装的驱动")
    if len(name) > 128:
        raise ValueError("驱动名称过长")
    if re.search(r"['\"`;|&\r\n]", name):
        raise ValueError("驱动名称含非法字符")
    return name


def port_name(host: str, port: int) -> str:
    return "{}{}-{}".format(PORT_PREFIX, _host(host), _port(port))


def _as_list(value: Any) -> List[Dict[str, Any]]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def _json(raw: Any) -> Any:
    if not raw or not str(raw).strip() or str(raw).startswith("[采集失败]"):
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


# ------------------------------------------------------------------ 只读
def list_drivers() -> List[str]:
    raw = run_ps(
        "Get-PrinterDriver -ErrorAction SilentlyContinue | "
        "Select-Object -ExpandProperty Name | ConvertTo-Json -Compress", timeout=30)
    data = _json(raw)
    if isinstance(data, str):
        return [data]
    if isinstance(data, list):
        return [str(item) for item in data if str(item).strip()]
    return []


def list_printers() -> List[Dict[str, Any]]:
    raw = run_ps(
        "Get-Printer -ErrorAction SilentlyContinue | "
        "Where-Object { $_.PortName -like 'PA-*' } | "
        "Select-Object Name,DriverName,PortName,PrinterStatus | ConvertTo-Json -Compress",
        timeout=30)
    printers = _as_list(_json(raw))
    result = []
    for item in printers:
        result.append({
            "name": str(item.get("Name") or ""),
            "driver": str(item.get("DriverName") or ""),
            "port": str(item.get("PortName") or ""),
            "status": str(item.get("PrinterStatus") or ""),
        })
    return sorted(result, key=lambda item: item["name"].lower())


def test_connection(host: str, port: Any = 9100) -> Dict[str, Any]:
    from core.silent_print import test_connection as tcp_test
    try:
        target = _host(host)
        number = _port(port)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    return tcp_test(target, number)


# ------------------------------------------------------------------ 变更
def _require_verified(result: Any) -> Dict[str, Any]:
    """Helper 的 execute_payload 即使命令报错也返回 ok=True，这里以回读验证为准。"""
    if not isinstance(result, dict):
        return {"ok": False, "error": "提权进程未返回结果"}
    verify = str(result.get("verify") or "")
    if result.get("ok") and verify and not verify.startswith("✅"):
        output = str(result.get("result") or "").strip()
        brief = ""
        for line in reversed(output.splitlines()):
            if line.strip():
                brief = line.strip()[:220]
                break
        return {
            "ok": False,
            "error": "执行后验证未通过：{}{}".format(verify, "；" + brief if brief else ""),
            "verify": verify,
            "output": result.get("result"),
            "snapshot_id": result.get("snapshot_id"),
        }
    return result


def add_printer(host: str, port: Any, driver: str, name: str) -> Dict[str, Any]:
    from core.toolbox import run_elevated_tool
    try:
        target = _host(host)
        number = _port(port)
        driver_name = _driver_name(driver)
        printer_name = _printer_name(name)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    return _require_verified(run_elevated_tool("client_raw_printer_add", {
        "host": target,
        "port": number,
        "driver": driver_name,
        "name": printer_name,
    }))


def remove_printer(name: str) -> Dict[str, Any]:
    from core.toolbox import run_elevated_tool
    try:
        printer_name = _printer_name(name)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    return _require_verified(run_elevated_tool("client_raw_printer_remove",
                                               {"name": printer_name}))
