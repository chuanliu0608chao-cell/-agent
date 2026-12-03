# -*- coding: utf-8 -*-
"""修复动作的展示归一化与一键修复计划（纯函数，不执行任何命令）。"""
from typing import Any, Dict, List

from core.actions import SAFE_ACTIONS, get_action_by_id


def _get(layer: Any, key: str, default: Any = "") -> Any:
    if isinstance(layer, dict):
        return layer.get(key, default)
    return getattr(layer, key, default)


def interpret_action_result(result: Any) -> Dict[str, Any]:
    """把 Helper 返回归一化为 (状态, 标题, 详情)。

    内核 execute_action 在命令失败时也可能返回 ok=True，因此以 verify 文本为准。
    """
    if not isinstance(result, dict):
        return {"state": "fail", "title": "执行结果异常", "detail": str(result)}

    if not result.get("ok"):
        return {"state": "fail", "title": "执行失败",
                "detail": result.get("error") or "提权进程未返回结果（可能取消了 UAC）"}

    verify = str(result.get("verify") or "")
    if "验证通过" in verify:
        state, title = "pass", "执行成功，验证通过"
    elif "未达预期" in verify or "⚠" in verify:
        state, title = "warn", "已执行，但验证未达预期"
    elif verify and verify != "未验证":
        state, title = "warn", "已执行，验证结果需人工确认"
    else:
        state, title = "warn", "已执行，内核未提供验证项"
    return {"state": state, "title": title, "detail": verify or result.get("result", "")}


def plan_auto_fix(layers: List[Any]) -> List[Dict[str, Any]]:
    """一键修复候选：只从低风险白名单里按分层结果挑选。"""
    plan: List[Dict[str, Any]] = []
    for layer in layers or []:
        if _get(layer, "verdict") == "PASS":
            continue
        name = str(_get(layer, "name"))
        detail = str(_get(layer, "detail"))
        if "Spooler" in name and ("停止" in detail or "Stopped" in detail):
            plan.append(SAFE_ACTIONS[0])
        if "网络" in name and ("公用" in detail or "Public" in detail):
            plan.append(get_action_by_id("set_network_private"))
        if "防火墙" in name:
            plan.append(get_action_by_id("enable_firewall_rules"))
        if "发现" in name:
            plan.append(get_action_by_id("enable_discovery"))

    seen, unique = set(), []
    for action in plan:
        if action and action["id"] not in seen:
            seen.add(action["id"])
            unique.append(action)
    return unique