# -*- coding: utf-8 -*-
"""本机单机：没有 API Key、也没有 Ollama 时，仍按现场话术调用已有工具。

不访问云端。扫描只读；删除、打开外部程序仍走原来的确认。
结论按「先看容量和健康，再列出可清理项，确认后才删」来写。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Tuple

_NUDGE = "请基于上面工具返回的真实结果"
_HELP = (
    "本机单机可以做这些，不需要 API Key：\n"
    "- 打印机：队列、共享、报错码、这台电脑上的打印机\n"
    "- 磁盘：每块盘还剩多少、健康状态、临时文件和浏览器缓存\n"
    "- 软件库：按名字找安装包\n"
    "直接说现象。深度清理、大文件和重复文件要说「打开 MangoDisk」，"
    "在它里面勾选后再确认。对话里不做格式化，也不调整分区。"
)
_DANGER = (
    "格式化、调整分区和整盘克隆会动整块磁盘，本机单机不做这些。\n"
    "容量、健康、临时文件和浏览器缓存可以在这里查。"
    "更深的应用缓存、大文件和重复文件，回复「打开 MangoDisk」，"
    "由你在里面勾选。对话不会代替点确认。"
)


def _calls(tools: List[Tuple[str, Dict[str, Any]]]) -> List[Dict[str, Any]]:
    out = []
    for name, args in tools:
        out.append({"name": name, "arguments": args or {}})
    return out


def _user_and_tools(messages: List[Dict[str, Any]]) -> Tuple[str, List[Tuple[str, str]]]:
    start = None
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if message.get("role") != "user":
            continue
        content = str(message.get("content") or "")
        if content.startswith(_NUDGE):
            continue
        start = index
        break
    if start is None:
        return "", []
    user = str(messages[start].get("content") or "")
    pairs: List[Tuple[str, str]] = []
    pending: List[Dict[str, Any]] = []
    for message in messages[start + 1:]:
        if message.get("role") == "assistant" and message.get("tool_calls"):
            pending = list(message.get("tool_calls") or [])
            continue
        if message.get("role") != "tool":
            continue
        name = ""
        if pending:
            call = pending.pop(0)
            function = call.get("function") or {}
            name = str(function.get("name") or call.get("name") or "")
        pairs.append((name, str(message.get("content") or "")))
    return user, pairs


def _only_categories(text: str) -> Any:
    if "只" not in text and "仅" not in text:
        return None
    chosen: List[str] = []
    mapping = (
        ("浏览器", ["browser_cache"]),
        ("缩略图", ["thumbnail_cache"]),
        ("传递优化", ["delivery_cache"]),
        ("临时", ["user_temp", "windows_temp"]),
    )
    for word, ids in mapping:
        if word in text:
            for item in ids:
                if item not in chosen:
                    chosen.append(item)
    return chosen or None


def _prior_cleanup(messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    for message in reversed(messages):
        if message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            name = str(function.get("name") or call.get("name") or "")
            if name != "system_cleanup_scan":
                continue
            raw = function.get("arguments") if function else call.get("arguments")
            if isinstance(raw, str):
                try:
                    raw = json.loads(raw)
                except Exception:
                    raw = {}
            if not isinstance(raw, dict):
                return {}
            categories = raw.get("categories")
            if categories:
                return {"categories": categories}
            return {}
    return {}


def _cleanup_args(text: str) -> Dict[str, Any]:
    categories = _only_categories(text)
    if categories:
        return {"categories": categories}
    return {}


def _search_query(text: str) -> str:
    cleaned = text
    for token in ("找软件", "软件库里", "软件库", "有没有", "安装包", "帮我找", "帮我装"):
        cleaned = cleaned.replace(token, " ")
    cleaned = " ".join(cleaned.split())
    return cleaned or text


def _error_code(text: str) -> str:
    match = re.search(r"0x[0-9a-fA-F]{3,8}", text)
    if match:
        return match.group(0)
    if "11b" in text.lower():
        return "0x0000011b"
    if "709" in text:
        return "0x00000709"
    return ""


def plan(text: str, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    """选出这一轮要调用的工具。没有工具时直接给说明。"""
    raw = str(text or "").strip()
    low = raw.lower()
    if not raw:
        return {"content": "消息为空", "tool_calls": []}
    if any(word in low for word in ("打开mangodisk", "打开芒果盘", "打开芒果")) or (
            "打开" in raw and "mango" in low):
        return {"content": "", "tool_calls": _calls([
            ("launch_ext_tool", {"key": "mangodisk"}),
        ])}
    if any(word in raw for word in ("格式化", "调整分区", "改分区", "删除分区", "合并分区", "新建分区", "整盘克隆", "克隆磁盘", "克隆硬盘")):
        return {"content": _DANGER, "tool_calls": []}
    if any(word in raw for word in ("开始清理", "同意清理", "执行清理", "清掉这些", "删掉这些缓存")):
        return {"content": "", "tool_calls": _calls([
            ("system_cleanup_apply", _prior_cleanup(messages)),
        ])}
    if raw in ("你好", "在吗", "您好", "hi", "hello"):
        return {"content": _HELP, "tool_calls": []}

    code = _error_code(raw)
    if any(key in raw or key in low for key in ("柯美ftp", "柯尼卡", "扫描通讯录", "触摸屏ftp", "ftp utility")):
        return {"content": "", "tool_calls": _calls([("konica_ftp_status", {})])}
    if any(key in raw or key in low for key in ("共享打印", "共享打印机", "0x0000011b", "0x11b", "0x00000709", "找不到共享")):
        tools: List[Tuple[str, Dict[str, Any]]] = [("share_printer_status", {})]
        if code:
            tools.append(("error_code_lookup", {"code": code}))
        return {"content": "", "tool_calls": _calls(tools)}
    if code or "错误码" in raw or "报错" in raw:
        tools = [("spooler_status", {}), ("printer_list", {})]
        if code:
            tools.append(("error_code_lookup", {"code": code}))
        return {"content": "", "tool_calls": _calls(tools[:3])}

    scored: List[Tuple[int, str]] = []

    def add(intent: str, keys: Tuple[str, ...]) -> None:
        score = sum(len(key) for key in keys if key.lower() in low or key in raw)
        if score:
            scored.append((score, intent))

    add("konica", ("柯美ftp", "柯尼卡", "扫描通讯录", "触摸屏ftp", "ftp utility"))
    add("share", ("共享打印", "共享打印机", "0x0000011b", "0x11b", "0x00000709", "找不到共享"))
    add("install", ("装打印机", "装驱动", "新打印机", "添加打印机", "识别打印机"))
    add("scan_to", ("扫描到电脑", "扫到电脑", "扫描到文件夹"))
    add("bsod", ("蓝屏", "自动重启"))
    add("disk_health", ("smart", "硬盘健康", "磁盘健康", "坏道", "看分区", "分区情况"))
    add("disk_clean", ("很卡", "很慢", "卡顿", "c盘", "磁盘满", "空间不足", "空间不够", "清理", "缓存", "临时文件", "电脑卡", "深度清理"))
    add("network", ("上不了网", "没有网", "没网", "断网", "网络不通"))
    add("brightness", ("亮度",))
    add("software", ("找软件", "软件库", "安装包"))
    add("essentials", ("常用软件", "必装软件", "新电脑要装"))
    add("folders", ("桌面和下载", "改到 d 盘", "用户文件夹"))
    add("connect", ("1020",))
    add("printer", ("打印机", "打印队列", "假脱机", "脱机", "打印"))
    add("inventory", ("看看电脑", "电脑什么情况", "全面检查", "这台电脑"))
    if not scored:
        return {"content": _HELP, "tool_calls": []}
    scored.sort(key=lambda item: item[0], reverse=True)
    intent = scored[0][1]
    ids = {item[1] for item in scored}
    tools = _tools_for(intent, raw)
    if "disk_clean" in ids and "disk_health" in ids:
        names = [name for name, _args in tools]
        if "disk_layout" not in names:
            tools.append(("disk_layout", {}))
        if "system_cleanup_scan" not in names:
            tools.append(("system_cleanup_scan", _cleanup_args(raw)))
        tools = tools[:3]
    return {"content": "", "tool_calls": _calls(tools)}


def _tools_for(intent: str, text: str) -> List[Tuple[str, Dict[str, Any]]]:
    if intent == "konica":
        return [("konica_ftp_status", {})]
    if intent == "share":
        return [("share_printer_status", {})]
    if intent == "install":
        return [("new_printer_guide", {}), ("printer_list", {})]
    if intent == "scan_to":
        return [("office_printer_discover", {})]
    if intent == "bsod":
        return [("bsod_scan", {})]
    if intent == "disk_health":
        return [("disk_layout", {})]
    if intent == "disk_clean":
        return [
            ("disk_layout", {}),
            ("disk_space", {}),
            ("system_cleanup_scan", _cleanup_args(text)),
        ]
    if intent == "network":
        return [("network_info", {}), ("internet_test", {})]
    if intent == "brightness":
        return [("monitor_brightness", {})]
    if intent == "software":
        return [("software_search", {"query": _search_query(text)})]
    if intent == "essentials":
        return [("essential_software", {})]
    if intent == "folders":
        return [("user_folders_status", {})]
    if intent == "connect":
        return [("connect_printer", {"model": "HP LaserJet 1020"})]
    if intent == "printer":
        return [("spooler_status", {}), ("printer_list", {}), ("job_list", {})]
    if intent == "inventory":
        return [("hardware_overview", {}), ("spooler_status", {})]
    return []


def _footer(user: str, names: List[str]) -> str:
    if "system_cleanup_apply" in names:
        return "上面是这次实际删掉的数量。回收站没动，注册表和启动项也没改。"
    lines = []
    if "system_cleanup_scan" in names:
        lines.append("这些还没删除。被占用的文件会跳过。回复「开始清理」才会删；只清一类可以说「只清浏览器缓存」。清掉缓存后，对应程序下次打开可能稍慢。")
    if "disk_layout" in names:
        lines.append("健康状态读不到时，不把它当成硬盘损坏。")
    if any(word in user for word in ("深度清理", "大文件", "重复文件", "隐私")):
        lines.append("微信、钉钉、网盘这类应用缓存，以及大文件和重复文件，不在这里删。要看图形界面就说「打开 MangoDisk」，在里面勾选后再确认。")
    if "launch_ext_tool" in names:
        lines.append("MangoDisk 打开后先扫描。扫描不改磁盘，清理要你自己勾选并确认。")
    if "share_printer_status" in names:
        lines.append("上面是只读结论。不改 Point and Print，不把 RPC 认证写成 0，也不改纸张。")
    if "office_printer_discover" in names:
        lines.append("柯尼卡触摸屏请改说「柯尼卡扫描通讯录」。创建扫描共享要再确认。")
    if not lines:
        lines.append("需要改系统时，下一条会先弹出确认。")
    return "".join(lines)


def conclude(user: str, pairs: List[Tuple[str, str]]) -> str:
    chunks = []
    names = []
    cancelled = False
    for name, text in pairs:
        names.append(name)
        body = str(text or "").strip()
        if "取消" in body:
            cancelled = True
        if len(body) > 1200:
            body = body[:1200] + "\n...（已截断）"
        if body:
            chunks.append(body)
    if cancelled:
        return "这个动作已取消，没有改系统。"
    footer = _footer(user, names)
    body = "\n\n".join(chunks) if chunks else "这次没有拿到本机数据。"
    return "本机单机（不需要 API Key）\n\n{}\n\n{}".format(body, footer)


def reply(messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    """给 Agent 循环用，形状与模型返回一致：content + tool_calls。"""
    user, pairs = _user_and_tools(messages or [])
    if pairs:
        return {"content": conclude(user, pairs), "tool_calls": []}
    return plan(user, messages or [])
