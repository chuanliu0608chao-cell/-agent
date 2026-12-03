# -*- coding: utf-8 -*-
"""配置还原计划：把备份内容与本机现状比对成可预览的变更清单。

本模块是纯函数，不执行任何系统命令，所有现状由调用方显式传入，便于单元测试。
备份 JSON 由 Get-Printer / Get-PrinterPort / Get-PrinterDriver 导出。
"""
from typing import Any, Dict, List, Optional, Sequence, Set

ACTIONS = ("create", "skip", "conflict", "warn")

ACTION_LABELS = {
    "create": "新建",
    "skip": "跳过",
    "conflict": "冲突",
    "warn": "提示",
}


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _names(items: Optional[Sequence[Any]]) -> Set[str]:
    names: Set[str] = set()
    for item in items or []:
        if isinstance(item, dict):
            name = _text(item.get("Name"))
            if name:
                names.add(name.lower())
    return names


def _address_index(ports: Optional[Sequence[Any]]) -> Dict[str, str]:
    index: Dict[str, str] = {}
    for port in ports or []:
        if not isinstance(port, dict):
            continue
        address = _text(port.get("PrinterHostAddress"))
        name = _text(port.get("Name"))
        if address and name and address not in index:
            index[address] = name
    return index


def _quote(value: Any) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _item(kind: str, name: str, action: str, reason: str,
          detail: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {
        "kind": kind,
        "name": name,
        "action": action,
        "reason": reason,
        "detail": detail or {},
        "key": "{}:{}".format(kind, name),
    }


def summarize(items: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    summary = {action: 0 for action in ACTIONS}
    for item in items or []:
        action = item.get("action")
        if action in summary:
            summary[action] += 1
    summary["total"] = len(items or [])
    summary["executable"] = summary["create"]
    return summary


def plan_restore(payload: Any,
                 current_printers: Optional[Sequence[Any]] = None,
                 current_ports: Optional[Sequence[Any]] = None,
                 installed_drivers: Optional[Sequence[Any]] = None) -> Dict[str, Any]:
    """生成还原计划。

    返回：
        {"ok": bool, "items": [...], "summary": {...}, "error": str?}
    action 取值：create（将执行）/ skip（已存在或字段不全）/
    conflict（依赖缺失或地址占用）/ warn（打印机可建但驱动未见）。
    """
    if not isinstance(payload, dict):
        return {"ok": False, "error": "备份内容不是有效的 JSON 对象",
                "items": [], "summary": summarize([])}

    ports = payload.get("ports") or []
    printers = payload.get("printers") or []
    if not isinstance(ports, list) or not isinstance(printers, list):
        return {"ok": False, "error": "备份中的 ports / printers 结构不正确",
                "items": [], "summary": summarize([])}

    local_ports = _names(current_ports)
    local_printers = _names(current_printers)
    local_drivers = _names(installed_drivers)
    address_index = _address_index(current_ports)

    items: List[Dict[str, Any]] = []
    planned_ports: Set[str] = set()

    for port in ports:
        if not isinstance(port, dict):
            continue
        name = _text(port.get("Name"))
        address = _text(port.get("PrinterHostAddress"))
        if not name:
            items.append(_item("port", address or "未命名端口", "skip",
                               "备份项缺少端口名称，无法创建", port))
            continue
        key = name.lower()
        planned_ports.add(key)
        if key in local_ports:
            items.append(_item("port", name, "skip", "本机已存在同名端口", port))
            continue
        if address and address in address_index:
            items.append(_item("port", name, "conflict",
                               "地址 {} 已被本机端口 {} 占用".format(
                                   address, address_index[address]), port))
            continue
        if not address:
            items.append(_item("port", name, "skip",
                               "该端口不是 TCP/IP 端口，无法按地址重建", port))
            continue
        items.append(_item("port", name, "create",
                           "将新建 TCP/IP 端口 {}".format(address), port))

    for printer in printers:
        if not isinstance(printer, dict):
            continue
        name = _text(printer.get("Name"))
        driver = _text(printer.get("DriverName"))
        port = _text(printer.get("PortName"))
        if not name:
            items.append(_item("printer", "未命名打印机", "skip",
                               "备份项缺少打印机名称，无法创建", printer))
            continue
        if not driver or not port:
            items.append(_item("printer", name, "skip",
                               "缺少驱动名或端口名，无法创建", printer))
            continue
        if name.lower() in local_printers:
            items.append(_item("printer", name, "skip",
                               "本机已存在同名打印机", printer))
            continue
        if port.lower() not in planned_ports and port.lower() not in local_ports:
            items.append(_item("printer", name, "conflict",
                               "依赖的端口 {} 既不在备份中也不在本机".format(port),
                               printer))
            continue
        if local_drivers and driver.lower() not in local_drivers:
            items.append(_item("printer", name, "warn",
                               "本机驱动库未见 {}；可先建端口/打印机，再单独安装驱动".format(driver),
                               printer))
            continue
        items.append(_item("printer", name, "create",
                           "将用驱动 {} / 端口 {} 创建".format(driver, port), printer))

    return {"ok": True, "items": items, "summary": summarize(items)}


def build_apply_commands(items: Sequence[Dict[str, Any]],
                         selected: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    """把计划中的 create 项转成待执行的 PowerShell 命令，不执行。

    selected 为 None 表示全选；否则只取 key 命中且 action=create 的项。
    """
    chosen: Optional[Set[str]] = None
    if selected is not None:
        chosen = {str(key).lower() for key in selected}

    commands: List[Dict[str, Any]] = []
    for item in items or []:
        if item.get("action") != "create":
            continue
        if chosen is not None and str(item.get("key", "")).lower() not in chosen:
            continue
        detail = item.get("detail") or {}
        name = _text(detail.get("Name"))
        if not name:
            continue
        quoted_name = _quote(name)
        if item.get("kind") == "port":
            address = _text(detail.get("PrinterHostAddress"))
            if not address:
                continue
            command = (
                "if (-not (Get-PrinterPort -Name {name} -ErrorAction SilentlyContinue)) "
                "{{ Add-PrinterPort -Name {name} -PrinterHostAddress {addr} }}"
            ).format(name=quoted_name, addr=_quote(address))
        elif item.get("kind") == "printer":
            driver = _text(detail.get("DriverName"))
            port = _text(detail.get("PortName"))
            if not driver or not port:
                continue
            command = (
                "if (-not (Get-Printer -Name {name} -ErrorAction SilentlyContinue)) "
                "{{ Add-Printer -Name {name} -DriverName {drv} -PortName {port} }}"
            ).format(name=quoted_name, drv=_quote(driver), port=_quote(port))
        else:
            continue
        commands.append({"key": item.get("key"), "kind": item.get("kind"),
                         "name": name, "command": command})
    return commands