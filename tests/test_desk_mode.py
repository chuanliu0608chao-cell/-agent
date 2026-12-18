# -*- coding: utf-8 -*-
"""本机单机：没有 API Key、也没有 Ollama 时仍能查磁盘，且不改分区。"""
import socket

import config as app_config


class _Engine:
    def __init__(self, config):
        self.config = config
        self.calls = 0

    def chat(self, **_kwargs):
        self.calls += 1
        raise AssertionError("本机单机不应调用模型")


def test_cloud_without_key_scans_disk_and_does_not_delete(monkeypatch):
    from ai.agent import TOOL_INDEX

    seen = []

    def layout(_args):
        seen.append("disk_layout")
        return {
            "ok": True,
            "volumes": [{
                "letter": "C:", "kind": "fixed", "used_text": "40 GB",
                "total_text": "100 GB", "free_text": "60 GB", "used_percent": 40,
            }],
            "disks": [],
            "health_ok": False,
            "note": "只读。扫描不改磁盘。",
        }

    def space(_args):
        seen.append("disk_space")
        return {"ok": True, "summary": "系统盘剩余 60 GB", "folders": []}

    def scan(_args):
        seen.append("system_cleanup_scan")
        return {
            "ok": True,
            "summary": "可清理 12 MB",
            "categories": [{"id": "browser_cache", "label": "浏览器缓存", "files": 3, "bytes": 12000000}],
        }

    def apply(_args):
        seen.append("system_cleanup_apply")
        return {"ok": True, "summary": "不应执行"}

    monkeypatch.setattr(TOOL_INDEX["disk_layout"], "handler", layout)
    monkeypatch.setattr(TOOL_INDEX["disk_space"], "handler", space)
    monkeypatch.setattr(TOOL_INDEX["system_cleanup_scan"], "handler", scan)
    monkeypatch.setattr(TOOL_INDEX["system_cleanup_apply"], "handler", apply)

    engine = _Engine({"mode": "cloud", "api_key": "", "model": "agnes-2.5-flash"})
    from ai.agent import Agent

    events = Agent(engine).chat("C盘满了，帮我清理")
    text = "\n".join(
        str(item.get("content") or "")
        for item in events
        if item.get("type") == "message" and item.get("role") == "assistant"
    )
    assert engine.calls == 0
    assert seen[:3] == ["disk_layout", "disk_space", "system_cleanup_scan"]
    assert "system_cleanup_apply" not in seen
    assert "本机单机" in text
    assert "还没删除" in text
    assert "暂时读不到磁盘健康数据" in text


def test_cleanup_apply_waits_for_confirm(monkeypatch):
    from ai.agent import TOOL_INDEX, Agent

    called = []
    monkeypatch.setattr(
        TOOL_INDEX["system_cleanup_apply"],
        "handler",
        lambda _args: called.append("apply") or {"ok": True, "summary": "删了"},
    )
    events = Agent(_Engine({"mode": "desk"})).chat("开始清理")
    text = "\n".join(str(item.get("content") or "") for item in events)
    assert any(
        item.get("tool") == "system_cleanup_apply" and item.get("cancelled")
        for item in events
    )
    assert called == []
    assert "已取消" in text
    assert "没有改系统" in text


def test_quick_prompts_hit_the_matching_tool():
    from ai.desk import plan

    expected = (
        ("打印机脱机，打印队列卡住", "spooler_status"),
        ("共享打印机报错 0x0000011b", "share_printer_status"),
        ("连接办公室的惠普 1020", "connect_printer"),
        ("新打印机装不上，帮我装驱动", "new_printer_guide"),
        ("复合机扫描到电脑", "office_printer_discover"),
        ("柯尼卡复合机扫描到电脑", "konica_ftp_status"),
        ("电脑蓝屏，帮我看看", "bsod_scan"),
        ("C盘满了，电脑很卡，先看看能清理多少", "disk_layout"),
        ("看看磁盘健康和分区情况", "disk_layout"),
        ("这台电脑上不了网", "network_info"),
        ("屏幕亮度现在是多少", "monitor_brightness"),
        ("软件库里找打印机驱动安装包", "software_search"),
        ("新电脑要装常用软件，先看本机软件库", "essential_software"),
        ("把桌面和下载改到 D 盘，先看现在在哪", "user_folders_status"),
        ("柯尼卡扫描通讯录", "konica_ftp_status"),
        ("看看这台电脑什么情况", "hardware_overview"),
        ("打开 MangoDisk", "launch_ext_tool"),
    )
    for text, tool in expected:
        calls = plan(text, [])["tool_calls"]
        assert calls and calls[0]["name"] == tool, text


def test_format_and_open_mangodisk_stay_in_bounds():
    from ai.desk import plan

    danger = plan("把D盘格式化", [])
    assert danger["tool_calls"] == []
    assert "不做这些" in danger["content"]

    opened = plan("打开 MangoDisk", [])
    assert [item["name"] for item in opened["tool_calls"]] == ["launch_ext_tool"]
    assert opened["tool_calls"][0]["arguments"] == {"key": "mangodisk"}


def test_desk_connection_does_not_open_a_socket(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("不应访问网络")

    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr("urllib.request.urlopen", boom)
    from ai.engine import AIEngine

    ok, message = AIEngine({"mode": "desk"}).test_connection()
    assert ok is True
    assert "API Key" in message
    assert AIEngine({"mode": "desk"}).analyze({}) == (
        "当前是本机单机，不调用模型。请在对话里说明现象，程序会直接查本机。"
    )


def test_layout_reads_health_without_powershell(monkeypatch):
    import core.disk_space as disk_space

    monkeypatch.setattr(disk_space, "volumes", lambda: [{
        "letter": "C:",
        "kind": "fixed",
        "used_percent": 80,
        "used_text": "80 GB",
        "total_text": "100 GB",
        "free_text": "20 GB",
    }])
    monkeypatch.setattr(
        "core.checkup_collect.collect_disk_health",
        lambda: {"ok": False, "disks": [], "source": ""},
    )
    data = disk_space.layout()
    assert data["ok"] is True
    assert data["volumes"][0]["letter"] == "C:"
    assert data["health_ok"] is False
    assert "不格式化" in data["note"]
    assert "不克隆整盘" in data["note"]


def test_volumes_lists_fixed_drives_without_writing():
    from core.disk_space import volumes

    rows = volumes()
    assert rows
    assert all(row["kind"] in ("fixed", "removable") for row in rows)
    assert any(row["letter"].upper().startswith("C") for row in rows)
    assert all(row["total_bytes"] >= row["free_bytes"] for row in rows)


def test_missing_backend_stays_ready(monkeypatch):
    import core.env_check as env_check

    monkeypatch.setattr(env_check, "get_ai_config", lambda: {
        "mode": "cloud", "api_key": "", "model": "agnes-2.5-flash",
        "base_url": "https://example.invalid/v1",
    })
    cloud = env_check._ai()
    assert cloud["ready"] is True
    assert cloud["effective"] == "desk"
    assert cloud["fallback"] is True

    monkeypatch.setattr(env_check, "get_ai_config", lambda: {
        "mode": "offline", "ollama_url": "http://127.0.0.1:9", "ollama_model": "llama3.2",
    })
    monkeypatch.setattr(env_check, "_ollama_reachable", lambda _url, timeout=1.5: (False, "down"))
    local = env_check._ai()
    assert local["ready"] is True
    assert local["effective"] == "desk"


def test_save_desk_mode_keeps_existing_key(monkeypatch):
    from web_api.bridge import Bridge

    stored = {"ai": {"mode": "cloud", "api_key": "saved-key", "model": "agnes-2.5-flash"}}

    def load():
        return {"ai": dict(stored["ai"])}

    def save(cfg):
        stored["ai"] = dict(cfg["ai"])

    monkeypatch.setattr(app_config, "load_config", load)
    monkeypatch.setattr(app_config, "save_config", save)
    monkeypatch.setattr("core.provision.unlocked", lambda: True)
    bridge = Bridge()
    rejected = bridge.save_ai_config({"mode": "clone"})
    assert rejected["ok"] is False
    assert stored["ai"]["mode"] == "cloud"
    saved = bridge.save_ai_config({"mode": "desk"})
    assert saved["ok"] is True
    assert stored["ai"]["mode"] == "desk"
    assert stored["ai"]["api_key"] == "saved-key"


def test_prompt_still_fits():
    from ai.agent import SYSTEM_PROMPT

    assert len(SYSTEM_PROMPT) < 1880
    assert "disk_layout" in SYSTEM_PROMPT
    assert "打开 MangoDisk" in SYSTEM_PROMPT
