# -*- coding: utf-8 -*-
"""运行环境体检：结论结构与阻塞项（不打 PowerShell / 不连网络）。"""
import pytest

import core.env_check as env_check


@pytest.fixture(autouse=True)
def _clear_cache():
    env_check.clear_cache()
    yield
    env_check.clear_cache()


def _stub(monkeypatch, *, portable=True, wv=True, ai_ready=True, spooler=True):
    monkeypatch.setattr(env_check, "_data", lambda: {
        "mode": "portable" if portable else "local",
        "root": r"E:\PrinterAgent\PortableData",
        "reason": "自动便携（程序不在系统盘）" if portable else "",
        "fallback": False,
        "writable": True,
        "config_path": r"E:\PrinterAgent\PortableData\config.json",
        "config_exists": True,
        "portable_home": r"E:\PrinterAgent",
    })
    monkeypatch.setattr(env_check, "_webview2", lambda: {
        "available": wv, "detail": "系统已安装 WebView2 运行时" if wv else "未检测到运行时", "dir": ""})
    monkeypatch.setattr(env_check, "_ai", lambda: {
        "mode": "cloud", "model": "agnes-2.5-flash", "ready": ai_ready,
        "message": "云端 API 已配置" if ai_ready else "云端模式未填 API Key",
        "hint": "" if ai_ready else "到「设置 → AI 引擎」填写 Key",
        "has_key": ai_ready})
    monkeypatch.setattr(env_check, "_print", lambda: {
        "spooler": "Running" if spooler else "Stopped", "start": "Automatic",
        "spool_files": 0, "printers": 2, "jobs": 0, "ok": spooler})
    monkeypatch.setattr(env_check, "_machine", lambda: {
        "hostname": "PC-TEST", "user": "tester", "os_name": "Windows",
        "os_version": "10.0", "os_release": "10", "arch": "AMD64", "admin": True})


def test_all_ok_ready(monkeypatch):
    _stub(monkeypatch)
    data = env_check.check(force=True)
    assert data["ok"] is True
    assert data["ready"] is True
    assert data["blocking"] == []
    assert {c["key"] for c in data["checks"]} == {"portable", "webview2", "ai", "spooler"}


def test_ai_missing_blocks_and_points_to_settings(monkeypatch):
    _stub(monkeypatch, ai_ready=False)
    data = env_check.check(force=True)
    assert data["ready"] is False
    assert data["blocking"] == ["ai"]
    ai_check = next(c for c in data["checks"] if c["key"] == "ai")
    assert ai_check["status"] == "bad"
    assert ai_check["route"] == "/settings"
    assert "API Key" in ai_check["detail"]


def test_local_mode_warns_about_moving_machines(monkeypatch):
    _stub(monkeypatch, portable=False)
    data = env_check.check(force=True)
    portable_check = next(c for c in data["checks"] if c["key"] == "portable")
    assert portable_check["label"] == "本机模式"
    assert "换机" in portable_check["fix_hint"]


def test_spooler_down_is_blocking(monkeypatch):
    _stub(monkeypatch, spooler=False)
    data = env_check.check(force=True)
    assert "spooler" in data["blocking"]
    item = next(c for c in data["checks"] if c["key"] == "spooler")
    assert item["status"] == "bad"
    assert item["route"] == "/capabilities/diagnose"


def test_cache_reused_until_forced(monkeypatch):
    _stub(monkeypatch)
    first = env_check.check(force=True)
    _stub(monkeypatch, ai_ready=False)
    cached = env_check.check()
    assert cached["at"] == first["at"]
    fresh = env_check.check(force=True)
    assert fresh["blocking"] == ["ai"]