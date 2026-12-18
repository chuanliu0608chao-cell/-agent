# -*- coding: utf-8 -*-
"""办公室打印机：连接计划（只读）和共享链路状态（只读）。

不在这里安装驱动、不改防火墙。安装包交给 software_launch，
共享修复交给已有的白名单动作。
"""
from __future__ import annotations

import subprocess
from typing import Any, Dict, List

_SHARE_ACTIONS = [
    {"id": "lan_share_full_fix", "when": "网上邻居看不到打印机，或文件和打印机共享没开"},
    {"id": "fix_error_709_rpc", "when": "连接共享打印机报 0x00000709"},
    {"id": "fix_error_11b", "when": "连接共享打印机报 0x0000011b"},
    {"id": "restart_spooler", "when": "队列卡住，或打印后台服务不是正在运行"},
]

_HP_DRIVERS = "https://support.hp.com/cn-zh/drivers"


def _service_state(name: str) -> Dict[str, Any]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["sc", "query", name],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=flags,
        )
    except Exception as exc:
        return {"name": name, "state": "unknown", "running": False, "error": str(exc)}
    state = "unknown"
    for line in (proc.stdout or "").splitlines():
        if "STATE" in line.upper():
            state = line.split(":", 1)[-1].strip()
            break
    return {"name": name, "state": state, "running": "RUNNING" in state.upper()}


def share_status() -> Dict[str, Any]:
    """三个服务，加上已经写好的共享评估和只读结论。不改策略，不改纸张。"""
    from core.share_desk import build_share_view, read_share_extras, render_share

    services = [_service_state(name) for name in ("Spooler", "LanmanServer", "LanmanWorkstation")]
    down = [row["name"] for row in services if not row.get("running")]
    data = None
    wizard_error = ""
    try:
        from core.collectors import collect_all
        data = collect_all(role="client")
    except Exception as exc:
        wizard_error = str(exc)
    extras: Dict[str, Any] = {}
    try:
        extras = read_share_extras()
    except Exception as exc:
        if wizard_error:
            wizard_error = wizard_error + "；" + str(exc)
        else:
            wizard_error = str(exc)
    tools: List[Dict[str, Any]] = []
    try:
        from core.external import recommended_tools
        tools = recommended_tools()
    except Exception:
        tools = []
    view = build_share_view(data, extras, tools)
    return {
        "ok": True,
        "services": services,
        "down": down,
        "actions": list(_SHARE_ACTIONS),
        "checks": view.get("checks") or [],
        "external": view.get("external") or "",
        "text": render_share(services, view, wizard_error),
        "note": "这次只读。不改 Point and Print，不把 RPC 认证写成 0，不改纸张，不删除映射。",
    }


def _is_1020(model: str) -> bool:
    text = str(model or "").lower().replace(" ", "")
    return "1020" in text


def _hits(model: str) -> List[Dict[str, str]]:
    from core import software_shelf

    queries = [model]
    if _is_1020(model):
        queries.extend(["1020", "惠普1020", "lj1020"])
    seen = set()
    rows: List[Dict[str, str]] = []
    for query in queries:
        found = software_shelf.search(query=query, kind="installer", limit=8)
        for item in found.get("items") or []:
            path = str(item.get("path") or "")
            if not path or path in seen:
                continue
            seen.add(path)
            rows.append({
                "name": str(item.get("name") or ""),
                "path": path,
                "rel": str(item.get("rel") or ""),
            })
            if len(rows) >= 8:
                return rows
    return rows


def connect_plan(model: str = "") -> Dict[str, Any]:
    """给出连接一台办公室打印机的只读计划。默认按惠普 1020 理解。"""
    from core.new_printer import guide

    text = str(model or "").strip() or "HP LaserJet 1020"
    try:
        guided = guide(text)
    except Exception as exc:
        guided = {"ok": False, "error": str(exc), "installed": [], "official_link": "", "matches": []}

    installed = []
    needle = text.lower()
    tokens = [part for part in needle.replace("-", " ").split() if len(part) >= 3]
    if _is_1020(text):
        tokens.append("1020")
    for row in guided.get("installed") or []:
        if not isinstance(row, dict):
            continue
        blob = "{} {}".format(row.get("name") or "", row.get("driver") or "").lower()
        if tokens and any(token in blob for token in tokens):
            installed.append({
                "name": row.get("name") or "",
                "driver": row.get("driver") or "",
                "port": row.get("port") or "",
                "shared": bool(row.get("shared")),
            })

    shelf = _hits(text)
    official = str(guided.get("official_link") or "") or _HP_DRIVERS
    usb_note = ""
    if _is_1020(text):
        usb_note = (
            "HP LaserJet 1020 是 USB 主机型，没有网口。"
            "插在这台电脑上就装驱动再添加本地打印机；"
            "办公室共用时，它接在另一台电脑上，用那台电脑的共享名映射，不要按 IP 去找。"
        )
    steps = []
    if installed:
        steps.append("这台电脑已经有匹配的打印机，把名称和端口告诉用户，先打测试页。")
    if shelf:
        steps.append("软件库里有安装包。用户确认后用 software_launch 打开，装完再添加打印机。")
    else:
        steps.append("软件库没有对上的安装包。把官网链接给用户，不要编造其他下载地址。")
    steps.append("如果是连别人已经共享的打印机，问清主机名和共享名，再用 map_unc_printer。")
    steps.append("共享报错时先 share_printer_status，再按它给的 action id 调用 run_action。")
    return {
        "ok": True,
        "model": text,
        "installed": installed,
        "shelf": shelf,
        "official_link": official,
        "library_matches": guided.get("matches") or [],
        "note": usb_note or str(guided.get("note") or ""),
        "steps": steps,
        "share_actions": list(_SHARE_ACTIONS),
    }
