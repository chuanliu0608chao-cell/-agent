# -*- coding: utf-8 -*-
"""Windows 打印客户端：参数消毒、只读解析与提权入口。"""
import json

import pytest

import core.print_client as client
import core.toolbox as toolbox


def test_port_name_format():
    assert client.port_name("192.168.1.10", 9100) == "PA-192.168.1.10-9100"
    assert client.port_name("print-server", 9101) == "PA-print-server-9101"


@pytest.mark.parametrize("host", ["", "999.1.1.1", "a b", "-bad", "x" * 70])
def test_invalid_host_rejected(host):
    with pytest.raises(ValueError):
        client.port_name(host, 9100)


@pytest.mark.parametrize("port", [0, 70000, "abc"])
def test_invalid_port_rejected(port):
    with pytest.raises(ValueError):
        client.port_name("10.0.0.2", port)


def test_add_printer_validates_before_elevation(monkeypatch):
    called = {}
    monkeypatch.setattr(toolbox, "run_elevated_tool",
                        lambda tool_id, params: called.update({"id": tool_id}) or {"ok": True})
    assert client.add_printer("bad host", 9100, "驱动", "名称")["ok"] is False
    assert "id" not in called

    result = client.add_printer("10.0.0.2", 9100, "HP LaserJet", "打印服务器")
    assert result["ok"] is True
    assert called["id"] == "client_raw_printer_add"


def test_add_printer_rejects_quotes(monkeypatch):
    monkeypatch.setattr(toolbox, "run_elevated_tool",
                        lambda tool_id, params: {"ok": True})
    assert client.add_printer("10.0.0.2", 9100, "drive'r", "打印")["ok"] is False
    assert client.add_printer("10.0.0.2", 9100, "驱动", "名;称")["ok"] is False


def test_remove_printer_uses_whitelist(monkeypatch):
    captured = {}
    monkeypatch.setattr(toolbox, "run_elevated_tool",
                        lambda tool_id, params: captured.update({"id": tool_id, "params": params})
                        or {"ok": True})
    assert client.remove_printer("打印服务器")["ok"] is True
    assert captured["id"] == "client_raw_printer_remove"
    assert captured["params"]["name"] == "打印服务器"
    assert client.remove_printer("")["ok"] is False


def test_add_printer_fails_when_verify_mismatch(monkeypatch):
    monkeypatch.setattr(toolbox, "run_elevated_tool",
                        lambda tool_id, params: {"ok": True,
                                                 "verify": "验证结果: （期望 PA-10.0.0.2-9100）"})
    result = client.add_printer("10.0.0.2", 9100, "驱动", "打印服务器")
    assert result["ok"] is False
    assert "验证未通过" in result["error"]


def test_add_printer_succeeds_when_verify_passes(monkeypatch):
    monkeypatch.setattr(toolbox, "run_elevated_tool",
                        lambda tool_id, params: {"ok": True,
                                                 "verify": "✅ 验证通过: PA-10.0.0.2-9100"})
    assert client.add_printer("10.0.0.2", 9100, "驱动", "打印服务器")["ok"] is True


def test_remove_printer_fails_when_still_present(monkeypatch):
    monkeypatch.setattr(toolbox, "run_elevated_tool",
                        lambda tool_id, params: {"ok": True, "verify": "验证结果: 1（期望 0）"})
    assert client.remove_printer("打印服务器")["ok"] is False


def test_tool_actions_include_client_entries():
    ids = {item["id"] for item in toolbox.TOOL_ACTIONS}
    assert "client_raw_printer_add" in ids
    assert "client_raw_printer_remove" in ids


def test_build_add_payload_contains_port_and_verify():
    payload = toolbox.build_tool_payload("client_raw_printer_add", {
        "host": "192.168.1.20", "port": 9100,
        "driver": "HP Universal Printing PCL 6", "name": "打印服务器",
    })
    assert payload is not None
    assert "Add-PrinterPort" in payload["command"]
    assert "Add-Printer" in payload["command"]
    assert payload["expect"] == "PA-192.168.1.20-9100"
    assert "Get-Printer -Name" in payload["verify"]
    assert payload["params"]["port"] == 9100


@pytest.mark.parametrize("params", [
    {"host": "1.2.3.4", "port": 9100, "driver": "", "name": "x"},
    {"host": "1.2.3.4", "port": 0, "driver": "d", "name": "x"},
    {"host": "bad host", "port": 9100, "driver": "d", "name": "x"},
    {"host": "1.2.3.4", "port": 9100, "driver": "d", "name": "a;b"},
])
def test_build_add_rejects_invalid(params):
    with pytest.raises(ValueError):
        toolbox.build_tool_payload("client_raw_printer_add", params)


def test_build_remove_payload_expects_zero():
    payload = toolbox.build_tool_payload("client_raw_printer_remove", {"name": "打印服务器"})
    assert payload is not None
    assert "Remove-Printer" in payload["command"]
    assert payload["expect"] == "0"


def test_list_drivers_parses_json(monkeypatch):
    monkeypatch.setattr(client, "run_ps",
                        lambda cmd, timeout=30: json.dumps(["驱动A", "驱动B"], ensure_ascii=False))
    assert client.list_drivers() == ["驱动A", "驱动B"]


def test_list_printers_parses_and_sorts(monkeypatch):
    raw = json.dumps([
        {"Name": "B", "DriverName": "d", "PortName": "PA-1.1.1.1-9100", "PrinterStatus": "Normal"},
        {"Name": "A", "DriverName": "d", "PortName": "PA-1.1.1.2-9100", "PrinterStatus": "Normal"},
    ], ensure_ascii=False)
    monkeypatch.setattr(client, "run_ps", lambda cmd, timeout=30: raw)
    items = client.list_printers()
    assert [item["name"] for item in items] == ["A", "B"]
    assert items[0]["port"].startswith("PA-")


def test_list_printers_handles_empty(monkeypatch):
    monkeypatch.setattr(client, "run_ps", lambda cmd, timeout=30: "[采集失败] powershell 不可用")
    assert client.list_printers() == []


def test_test_connection_validates_host():
    assert client.test_connection("bad host", 9100)["ok"] is False
    assert client.test_connection("10.0.0.1", 0)["ok"] is False
