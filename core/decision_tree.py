# -*- coding: utf-8 -*-
"""排障决策树（迁移自 printer_agent_v0.3_backup.py §决策树向导）

两套能力：
1. DECISION_TREE：经典问答树（节点含 question / yes / no / is_conclusion），供 UI 分步导航；
2. build_recommendations(role, layers)：基于最近一次诊断的分层结果，生成可执行的建议步骤，
   每步可关联 core/actions.py 中的 action_id，UI 可一键跳到修复。
"""
from typing import List, Dict, Any

from core.actions import get_action_by_id

# 问答树：节点ID -> {title, question, yes, no} 或 {is_conclusion: True}
DECISION_TREE: Dict[str, Dict[str, Any]] = {
    "start": {
        "title": "无法打印怎么办？",
        "question": "打印机电源是否打开？",
        "yes": "power_check",
        "no": "conclusion_power",
    },
    "power_check": {
        "title": "Step 1: 电源检查",
        "question": "打印机是否有卡纸或缺纸？",
        "yes": "conclusion_paper",
        "no": "network_check",
    },
    "network_check": {
        "title": "Step 2: 网络检查",
        "question": "如果是网络打印机，能否 ping 通打印机 IP？",
        "yes": "driver_check",
        "no": "conclusion_network",
    },
    "driver_check": {
        "title": "Step 3: 驱动检查",
        "question": "打印机驱动是否正常安装？",
        "yes": "spooler_check",
        "no": "conclusion_driver",
    },
    "spooler_check": {
        "title": "Step 4: Spooler 服务",
        "question": "Print Spooler 服务是否正在运行？",
        "yes": "queue_check",
        "no": "conclusion_spooler",
    },
    "queue_check": {
        "title": "Step 5: 队列检查",
        "question": "打印队列是否有卡住的作业？",
        "yes": "conclusion_queue",
        "no": "other_check",
    },
    "other_check": {
        "title": "Step 6: 其他电脑测试",
        "question": "其他电脑能否正常打印？",
        "yes": "conclusion_local",
        "no": "conclusion_printer",
    },
    "conclusion_power": {
        "title": "结论: 电源问题",
        "question": "请先打开打印机电源，确认指示灯正常后再试。",
        "is_conclusion": True,
    },
    "conclusion_paper": {
        "title": "结论: 卡纸/缺纸",
        "question": "请检查打印机是否卡纸或缺纸，处理完成后重新打印。",
        "is_conclusion": True,
    },
    "conclusion_network": {
        "title": "结论: 网络问题",
        "question": "打印机网络不通。请检查：\n1. 打印机网线是否插好\n2. 打印机 IP 是否正确\n3. 防火墙是否阻断\n建议改用 TCP/IP 9100 端口替代 WSD 端口。",
        "is_conclusion": True,
    },
    "conclusion_driver": {
        "title": "结论: 驱动问题",
        "question": "驱动安装异常。建议：\n1. 卸载当前驱动\n2. 清理 DriverStore 残留\n3. 用精确型号驱动重装",
        "is_conclusion": True,
    },
    "conclusion_spooler": {
        "title": "结论: Spooler 服务异常",
        "question": "Print Spooler 服务未运行。建议：\n1. 在修复中心执行「重启 Print Spooler」\n2. 检查依赖服务（RPCSS、DcomLaunch）",
        "is_conclusion": True,
    },
    "conclusion_queue": {
        "title": "结论: 队列卡死",
        "question": "打印队列有卡住的作业。建议：\n1. 在修复中心执行「清空打印队列」\n2. 重启 Spooler 服务",
        "is_conclusion": True,
    },
    "conclusion_local": {
        "title": "结论: 本机问题",
        "question": "其他电脑能打印，说明打印机本身没问题。\n建议：\n1. 删除本机打印机重新添加\n2. 检查网络配置是否为专用\n3. 运行 AI 智能分析定位根因",
        "is_conclusion": True,
    },
    "conclusion_printer": {
        "title": "结论: 打印机硬件问题",
        "question": "所有电脑都无法打印，可能是打印机硬件故障。\n建议：\n1. 重启打印机\n2. 检查打印机屏幕报错信息\n3. 联系打印机售后",
        "is_conclusion": True,
    },
}

# 层级稳定 key → 建议动作 ID（映射到 core/actions.py 现有白名单）
# 匹配一律按 LayerResult.key（analyzers 写入的稳定 id）；
# 老数据（无 key 字段）用 LAYER_NAME_FALLBACK 按层名前缀回退。
LAYER_KEY_ACTION: Dict[str, str] = {
    "spooler": "restart_spooler",
    "dependencies": "restart_spooler",
    "queue": "clear_queue_and_restart",
    "network": "set_network_private",
    "firewall": "enable_firewall_rules",
    "discovery": "enable_discovery",
    # registry / printers / drivers：需要人工判断，无白名单动作
}

# 无 key 字段的旧数据回退映射（层名前缀 → key）
LAYER_NAME_FALLBACK: Dict[str, str] = {
    "1": "spooler", "spooler": "spooler",
    "2": "dependencies", "依赖": "dependencies",
    "9": "queue", "队列": "queue",
    "5": "network", "网络配置": "network",
    "6": "firewall", "防火墙": "firewall",
    "7": "discovery", "发现": "discovery",
}


def layer_key(layer) -> str:
    """取层的稳定 key；老数据没有 key 时按层名前缀回退。"""
    key = getattr(layer, "key", "") or (layer.get("key", "") if isinstance(layer, dict) else "")
    if key:
        return key
    name = getattr(layer, "name", "") or (layer.get("name", "") if isinstance(layer, dict) else "")
    for prefix, k in LAYER_NAME_FALLBACK.items():
        if name.startswith(prefix) or prefix in name:
            return k
    return ""


def _match_action(layer):
    return LAYER_KEY_ACTION.get(layer_key(layer))


def build_recommendations(role: str = "unknown", layers: List[Any] = None) -> List[Dict[str, Any]]:
    """根据角色 + 分层结果生成建议步骤列表。

    每步：{step, verdict, layer, layer_key, action_id, action_name}
    仅对 WARN/FAIL 层给出建议；UNKNOWN 给出提示性建议。
    """
    layers = layers or []
    steps: List[Dict[str, Any]] = []

    for layer in layers:
        if layer.verdict == "PASS":
            continue
        name = getattr(layer, "name", "")
        detail = getattr(layer, "detail", "")
        key = layer_key(layer)
        action_id = _match_action(layer)
        action_name = ""
        if action_id:
            act = get_action_by_id(action_id)
            if act:
                action_name = act["name"]
        steps.append({
            "step": f"{name}：{detail}",
            "verdict": layer.verdict,
            "layer": name,
            "layer_key": key,
            "action_id": action_id,
            "action_name": action_name,
        })

    # 角色补充建议
    if role == "printer_host":
        steps.append({
            "step": "你是打印主机：确认打印机已共享（打印机属性 → 共享此打印机）。",
            "verdict": "INFO", "layer": "角色建议", "action_id": None, "action_name": "",
        })
    elif role == "client":
        steps.append({
            "step": "你是客户机：用 \\\\主机名\\打印机名 重新连接，或在「UNC 映射」建 Local Port。",
            "verdict": "INFO", "layer": "角色建议", "action_id": None, "action_name": "",
        })
    return steps


def get_tree_start() -> str:
    return "start"
