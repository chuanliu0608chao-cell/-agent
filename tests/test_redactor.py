# -*- coding: utf-8 -*-
"""云端出网脱敏：标识不出网、判断依据保留、占位符可逆、界面仍是原文。

只做布尔断言，不打印真值。
"""
import json

import pytest

from ai.agent import Agent, TOOL_INDEX
from core.redactor import Redactor, make

PRINTER = "前台 HP LaserJet M427"
HOST = "OFFICE-PC01"
IP = "192.168.1.55"
DRIVER = "HP Universal Printing PCL 6"


# ── 基础脱敏 ──────────────────────────────────────────────

def test_registers_from_structured_result():
    r = Redactor()
    r.register_from_result({"printers": [{"Name": PRINTER, "PortName": "IP_" + IP}],
                            "host": HOST})
    masked = r.mask("{} / {} / {}".format(PRINTER, IP, HOST))
    assert PRINTER not in masked
    assert IP not in masked
    assert HOST not in masked
    assert "PRINTER_1" in masked and "IP_1" in masked and "HOST_1" in masked


def test_ip_in_port_name_is_masked():
    """端口名形如 IP_192.168.1.55，下划线不能成为漏脱敏的理由。"""
    r = Redactor()
    masked = r.mask("端口 IP_192.168.1.55")
    assert "192.168.1.55" not in masked


def test_unc_masked_as_one_unit():
    r = Redactor()
    masked = r.mask("\\\\OFFICE-PC01\\HP-M427")
    assert "OFFICE-PC01" not in masked and "HP-M427" not in masked
    assert "UNC_1" in masked


def test_mac_masked():
    r = Redactor()
    assert "00:1B:44:11:3A:B7" not in r.mask("MAC 00:1B:44:11:3A:B7")


@pytest.mark.parametrize("kept", [
    "Normal", "Running", DRIVER, "0x0000011b", "5.2.4",
])
def test_decision_basis_preserved(kept):
    """判断依据不能脱：状态、驱动型号、错误码、版本号。"""
    r = Redactor()
    r.register_from_result({"Name": PRINTER, "PrinterStatus": "Normal"})
    text = "状态 {}，驱动 {}，码 0x0000011b，版本 5.2.4".format(kept, DRIVER)
    assert kept in r.mask(text)


def test_driver_names_never_masked():
    """通用驱动名是产品名，不含本机身份，且是兼容性判断依据。"""
    r = Redactor()
    r.register_from_text("驱动是 " + DRIVER)
    assert DRIVER in r.mask("驱动是 " + DRIVER)
    assert r.size == 0


def test_free_text_extraction():
    r = Redactor()
    line = "帮我看下 {}（{}）为什么不打印".format(PRINTER, IP)
    r.register_from_text(line)
    masked = r.mask(line)
    assert PRINTER not in masked and IP not in masked


def test_hostname_pattern_requires_hyphen():
    """M427 这类型号尾段不能被当成主机名。"""
    r = Redactor()
    r.register_from_text("HP LaserJet M427")
    assert "M427" not in r._to_value.values()


def test_no_fragmenting_of_contained_literals():
    """长串里的短片段不单独登记，否则替换会把长串切碎。"""
    r = Redactor()
    r.register_from_text("前台 HP LaserJet M427")
    assert len(r._to_value) == 1


def test_same_value_maps_to_same_token():
    """同一会话内同名同占位符，模型才能判断"还是不是同一台"。"""
    r = Redactor()
    # 未登记的名字不会被脱敏：脱敏只对已学到的标识生效，宁可漏也不误伤
    assert r.mask("OFFICE-PC01") == "OFFICE-PC01"
    r.register_from_text("A OFFICE-PC01 B OFFICE-PC01")
    assert r.mask("OFFICE-PC01") == "HOST_1"
    assert r.mask("A OFFICE-PC01 B OFFICE-PC01").count("HOST_1") == 2


def test_unmask_restores_real_values():
    r = Redactor()
    r.register_from_result({"Name": PRINTER, "host": HOST})
    r.register("ip", IP)
    assert r.unmask("PRINTER_1 在 HOST_1，IP_1") == "{} 在 {}，{}".format(PRINTER, HOST, IP)


def test_unmask_args_recurses():
    r = Redactor()
    r.register("printer", PRINTER)
    out = r.unmask_args({"a": {"b": ["PRINTER_1", 3, None]}})
    assert out["a"]["b"][0] == PRINTER
    assert out["a"]["b"][1] == 3 and out["a"]["b"][2] is None


def test_unknown_placeholder_left_alone():
    r = Redactor()
    assert r.unmask("PRINTER_99") == "PRINTER_99"


def test_reset_clears_mapping():
    r = Redactor()
    r.register("printer", PRINTER)
    r.reset()
    assert r.size == 0
    assert r.unmask("PRINTER_1") == "PRINTER_1"


def test_make_only_for_cloud():
    assert make("cloud") is not None
    assert make("offline") is None
    assert make("") is None
    assert make(None) is None


# ── 智能体集成 ────────────────────────────────────────────

class _Engine:
    # 云端且有钥匙才走模型。空钥匙会被路由到本机单机，脱敏测不到出网。
    config = {"mode": "cloud", "api_key": "pytest-cloud-placeholder"}

    def __init__(self):
        self.seen = []
        self.n = 0

    def chat(self, messages, tools=None, temperature=0.3):
        self.seen.append(json.dumps(messages, ensure_ascii=False))
        self.n += 1
        if self.n == 1:
            return {"content": "", "tool_calls": [{"id": "c1", "type": "function",
                    "function": {"name": "printer_list", "arguments": "{}"}}]}
        return {"content": "打印机 PRINTER_1 在 HOST_1 上，端口 IP_1。", "tool_calls": []}


class _UI:
    def __init__(self):
        self.events = []

    def confirm_tool_call(self, req):
        return True

    def emit_event(self, ev):
        self.events.append(ev)


@pytest.fixture()
def cloud_agent(monkeypatch):
    engine, ui = _Engine(), _UI()
    original = TOOL_INDEX["printer_list"].handler
    monkeypatch.setattr(TOOL_INDEX["printer_list"], "handler",
                        lambda args: [{"Name": PRINTER, "DriverName": DRIVER,
                                       "PortName": "IP_" + IP,
                                       "PrinterStatus": "Normal",
                                       "ComputerName": HOST}])
    agent = Agent(engine, ui=ui)
    yield agent, engine, ui
    monkeypatch.setattr(TOOL_INDEX["printer_list"], "handler", original)


def test_identifiers_never_reach_model(cloud_agent):
    agent, engine, _ = cloud_agent
    agent.chat("帮我看下 {}（{}）为什么不打印".format(PRINTER, IP))
    blob = " ".join(engine.seen)
    assert PRINTER not in blob
    assert IP not in blob
    assert HOST not in blob


def test_placeholders_do_reach_model(cloud_agent):
    agent, engine, _ = cloud_agent
    agent.chat("帮我看下 {}（{}）为什么不打印".format(PRINTER, IP))
    blob = " ".join(engine.seen)
    assert "PRINTER_1" in blob and "IP_1" in blob and "HOST_1" in blob


def test_decision_basis_reaches_model(cloud_agent):
    agent, engine, _ = cloud_agent
    agent.chat("帮我看下 {}（{}）为什么不打印".format(PRINTER, IP))
    blob = " ".join(engine.seen)
    assert DRIVER in blob and "Normal" in blob


def test_ui_still_sees_real_names(cloud_agent):
    agent, _, ui = cloud_agent
    agent.chat("帮我看下 {}（{}）为什么不打印".format(PRINTER, IP))
    text = json.dumps(ui.events, ensure_ascii=False)
    assert PRINTER in text and IP in text


def test_model_reply_restored_for_user(cloud_agent):
    agent, _, ui = cloud_agent
    agent.chat("帮我看下 {}（{}）为什么不打印".format(PRINTER, IP))
    replies = [e for e in ui.events
               if e.get("type") == "message" and e.get("role") == "assistant"]
    assert replies
    final = replies[-1]["content"]
    # 模型回引的占位符必须还原成真名
    assert "PRINTER_1" not in final and "HOST_1" not in final and "IP_1" not in final
    assert "HP LaserJet M427" in final
    assert HOST in final and IP in final


def test_offline_mode_no_redaction(monkeypatch):
    """本地 Ollama 不出机器，不应脱敏——否则白白降低可读性。"""
    class Local(_Engine):
        config = {"mode": "offline"}

    monkeypatch.setattr(Agent, "_ollama_ready", lambda self, cfg: True)
    engine, ui = Local(), _UI()
    original = TOOL_INDEX["printer_list"].handler
    monkeypatch.setattr(TOOL_INDEX["printer_list"], "handler",
                        lambda args: [{"Name": PRINTER, "PortName": "IP_" + IP}])
    try:
        Agent(engine, ui=ui).chat("看下 {}".format(PRINTER))
    finally:
        monkeypatch.setattr(TOOL_INDEX["printer_list"], "handler", original)
    blob = " ".join(engine.seen)
    assert PRINTER in blob and IP in blob


def test_tool_args_unmasked_before_execution(monkeypatch):
    """模型回传占位符时，工具必须拿到真名，否则功能直接坏掉。"""
    captured = {}

    def spy(args):
        captured.update(args)
        return {"ok": True}

    engine, ui = _Engine(), _UI()
    calls = {"n": 0}

    def chat(messages, tools=None, temperature=0.3):
        engine.seen.append(json.dumps(messages, ensure_ascii=False))
        calls["n"] += 1
        if calls["n"] == 1:
            return {"content": "", "tool_calls": [{"id": "c1", "type": "function",
                    "function": {"name": "share_printer",
                                 "arguments": json.dumps({"printer": "PRINTER_1"})}}]}
        return {"content": "完成。", "tool_calls": []}

    engine.chat = chat
    original = TOOL_INDEX["share_printer"].handler
    monkeypatch.setattr(TOOL_INDEX["share_printer"], "handler", spy)
    try:
        agent = Agent(engine, ui=ui)
        agent._redactor.register("printer", PRINTER)
        agent.chat("共享一下")
    finally:
        monkeypatch.setattr(TOOL_INDEX["share_printer"], "handler", original)

    assert captured.get("printer") == PRINTER
