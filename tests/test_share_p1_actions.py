# -*- coding: utf-8 -*-
"""P1：主机端来宾共享成对动作 + 局域网主机发现（只读）。"""
import core.toolbox as tb
import core.toolbox_query as tbq  # 打桩要落在符号真正被查找的模块上
from core.actions import HIGH_ACTIONS, MEDIUM_ACTIONS, get_action_by_id, list_all_actions


def test_enable_lan_guest_action_shape():
    action = get_action_by_id("enable_lan_guest_access")
    assert action is not None
    assert action in HIGH_ACTIONS
    assert action["risk"] == "high"
    assert action["requires_elevation"] is True
    assert action["reversible"] is True
    assert action["verify_expected_min"] == "5"


def test_enable_lan_guest_backs_up_before_writes():
    command = get_action_by_id("enable_lan_guest_access")["command"]
    for token in ("lan_auth_", "restrictanonymous", "limitblankpassworduse",
                  "forceguest", "Guest", "LocalSubNet",
                  "PA-SMB-445", "PA-SMB-135", "PA-SMB-139", "PA-SMB-137", "PA-SMB-138"):
        assert token in command, token
    assert command.index("lan_auth_") < command.index("Set-ItemProperty")
    assert command.index("net user Guest /active:yes") > command.index("lan_auth_")


def test_enable_lan_guest_avoids_legacy_xp_registry_layout():
    command = get_action_by_id("enable_lan_guest_access")["command"]
    assert "GloballyOpenPorts" not in command
    assert "xpsp2res" not in command
    assert "ControlSet001" not in command
    assert "CurrentControlSet" in command


def test_restore_lan_auth_action_shape_and_snapshot_restore():
    action = get_action_by_id("restore_lan_auth_default")
    assert action is not None
    assert action in MEDIUM_ACTIONS
    assert action["risk"] == "medium"
    assert action["requires_elevation"] is True
    assert action["reversible"] is True
    command = action["command"]
    assert "lan_auth_" in command
    assert "NO_BACKUP" in command
    assert "Remove-NetFirewallRule" in command
    assert "RESTORED_FROM=" in command
    assert "$s.$k" in command
    assert "Set-ItemProperty" in command


def test_lan_auth_actions_are_paired():
    enable = get_action_by_id("enable_lan_guest_access")
    restore = get_action_by_id("restore_lan_auth_default")
    assert "restore_lan_auth_default" in enable["security_impact"]
    assert "lan_auth_" in restore["description"]
    assert enable.get("note") and restore.get("note")


def test_p1_actions_visible_in_global_whitelist():
    ids = {action["id"] for action in list_all_actions()}
    assert {"enable_lan_guest_access", "restore_lan_auth_default"}.issubset(ids)


def test_lan_hosts_merges_hostname_mac_and_shares(monkeypatch):
    monkeypatch.setattr(tbq, "scan_lan", lambda prefix, timeout_ms=350: ["192.168.1.10", "192.168.1.20"])
    monkeypatch.setattr(tbq, "neighbors", lambda: [
        {"IPAddress": "192.168.1.10", "LinkLayerAddress": "AA-BB-CC-DD-EE-FF"},
    ])
    captured = {}

    def fake_json(cmd, timeout=40):
        captured["cmd"] = cmd
        return [
            {"ip": "192.168.1.10", "hostname": "PC-A", "shares": ["HP-Laser"]},
            {"ip": "192.168.1.20", "hostname": "", "shares": []},
        ]

    monkeypatch.setattr(tbq, "_json", fake_json)
    rows = tb.lan_hosts("192.168.1.")
    assert rows == [
        {"ip": "192.168.1.10", "hostname": "PC-A",
         "mac": "AA-BB-CC-DD-EE-FF", "shares": ["HP-Laser"]},
        {"ip": "192.168.1.20", "hostname": "", "mac": "", "shares": []},
    ]
    assert "GetHostEntryAsync" in captured["cmd"]
    assert "Win32_Share" in captured["cmd"]
    assert "OperationTimeoutSec 2" in captured["cmd"]


def test_lan_hosts_returns_empty_when_no_host_alive(monkeypatch):
    monkeypatch.setattr(tbq, "scan_lan", lambda prefix, timeout_ms=350: [])
    assert tb.lan_hosts("192.168.1.") == []


def test_lan_hosts_rejects_non_ip_scan_results(monkeypatch):
    monkeypatch.setattr(tbq, "scan_lan", lambda prefix, timeout_ms=350: [
        "192.168.1.10'; Remove-Item C:\\ -Recurse; '", "not-an-ip",
    ])
    called = {"json": False}

    def fake_json(cmd, timeout=40):
        called["json"] = True
        return []

    monkeypatch.setattr(tbq, "_json", fake_json)
    assert tb.lan_hosts("192.168.1.") == []
    assert called["json"] is False


def test_lan_hosts_without_shares_uses_zero_limit(monkeypatch):
    monkeypatch.setattr(tbq, "scan_lan", lambda prefix, timeout_ms=350: ["192.168.1.10"])
    monkeypatch.setattr(tbq, "neighbors", lambda: [])
    captured = {}

    def fake_json(cmd, timeout=40):
        captured["cmd"] = cmd
        return [{"ip": "192.168.1.10", "hostname": "PC-A", "shares": []}]

    monkeypatch.setattr(tbq, "_json", fake_json)
    rows = tb.lan_hosts("192.168.1.", with_shares=False)
    assert rows[0]["shares"] == []
    assert "$tried -lt 0" in captured["cmd"]
