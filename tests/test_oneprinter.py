# -*- coding: utf-8 -*-
"""OnePrinter 状态探测（只读）测试：不启动、不安装。"""
import core.oneprinter as op


def test_status_installed_and_running(monkeypatch):
    monkeypatch.setattr(op, "_find_exe", lambda: "F:/收藏软件库/13-优质软件/OnePrinter/onePrinter.exe")
    monkeypatch.setattr(op, "_probe", lambda: {"process": "onePrinter", "pid": 4321, "ports": [10081]})
    monkeypatch.setattr(op, "_http_probe", lambda: {"reachable": True, "port": 10081, "status": 200})

    result = op.status()
    assert result["ok"] is True
    assert result["installed"] is True
    assert result["running"] is True
    assert result["pid"] == 4321
    assert 10081 in result["ports"]
    assert result["http_reachable"] is True
    assert result["note"]


def test_status_not_installed(monkeypatch):
    monkeypatch.setattr(op, "_find_exe", lambda: "")
    monkeypatch.setattr(op, "_probe", lambda: {})
    monkeypatch.setattr(op, "_http_probe", lambda: {"reachable": False, "port": 0, "status": 0})

    result = op.status()
    assert result["ok"] is True
    assert result["installed"] is False
    assert result["running"] is False
    assert result["ports"] == []


def test_status_never_launches(monkeypatch):
    """探测不得调用启动/安装。"""
    monkeypatch.setattr(op, "_find_exe", lambda: "")
    monkeypatch.setattr(op, "_probe", lambda: {})
    monkeypatch.setattr(op, "_http_probe", lambda: {"reachable": False, "port": 0, "status": 0})

    def _boom(*_a, **_k):
        raise AssertionError("状态探测不应启动软件")

    import core.software_shelf as shelf
    monkeypatch.setattr(shelf, "launch", _boom)
    assert op.status()["ok"] is True
