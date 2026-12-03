# -*- coding: utf-8 -*-
"""批量事件采集（WEC 优先 + WinRM 回退）测试：纯函数与选路逻辑，不连真实主机。"""
import json

from core import remote_events as re_


def test_wec_recommended_threshold():
    assert re_.wec_recommended(21) is True
    assert re_.wec_recommended(20) is False
    assert re_.wec_recommended(0) is False


def test_probe_wec_empty_host():
    assert re_.probe_wec("")["ok"] is False


def test_wec_command_targets_5987_with_credentials():
    cmd = re_._wec_command("10.0.0.1", "admin", "p@ss", ["System"], 50)
    assert "5987" in cmd
    assert "EventLogSession" in cmd
    assert "10.0.0.1" in cmd
    assert "admin" in cmd


def test_winrm_command_uses_get_winevent():
    cmd = re_._winrm_event_command(["System", "Application"], 30)
    assert "Get-WinEvent" in cmd
    assert "System" in cmd and "Application" in cmd


def test_parse_events_ok_dict():
    raw = json.dumps({"ok": True, "events": [
        {"channel": "System", "id": 7011, "level": "Warning",
         "provider": "volmgr", "time": "t", "message": "m"}]})
    events = re_._parse_events(raw)
    assert len(events) == 1
    assert events[0]["channel"] == "System"
    assert events[0]["message"] == "m"


def test_parse_events_ok_false_raises():
    try:
        re_._parse_events(json.dumps({"ok": False, "error": "session failed"}))
        assert False, "should raise"
    except RuntimeError as exc:
        assert "session failed" in str(exc)


def test_parse_events_bad_json_empty():
    assert re_._parse_events("not json at all") == []
    assert re_._parse_events("") == []


def test_collect_host_events_empty_host():
    result = re_.collect_host_events("")
    assert result["ok"] is False
    assert result["method"] == "none"


def test_collect_events_batch_empty_hosts():
    assert re_.collect_events_batch([])["ok"] is False


def test_collect_events_batch_invalid_force_method():
    """非法 force_method 回落到 auto，不抛异常。"""
    result = re_.collect_events_batch(
        [{"host": " ", "user": "", "password": ""}], force_method="bogus")
    assert result["ok"] is False
