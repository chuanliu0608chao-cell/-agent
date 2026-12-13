# -*- coding: utf-8 -*-
"""WebView2 固定版运行时识别：目录名兼容 + Win7 版本保护。"""
from pathlib import Path

import webview2_check as wv


def _make_runtime(base: Path, name: str, exe: bool = True) -> Path:
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    if exe:
        (d / "msedgewebview2.exe").write_bytes(b"exe")
    return d


def test_runtime_major(tmp_path):
    p = tmp_path / "Microsoft.WebView2.FixedVersionRuntime.159.0.4402.55.x64"
    assert wv.runtime_major(p) == 159
    assert wv.runtime_major(tmp_path / "WebView2Runtime") is None


def test_env_runtime_honored(tmp_path, monkeypatch):
    runtime = _make_runtime(tmp_path, "Microsoft.WebView2.FixedVersionRuntime.159.0.4402.55.x64")
    monkeypatch.setenv("PRINTER_AGENT_WEBVIEW2_RUNTIME", str(runtime))
    monkeypatch.setattr(wv, "_legacy_windows", lambda: False)
    assert wv.fixed_runtime_dir() == runtime.resolve()


def test_scan_recognizes_official_dir_name(tmp_path, monkeypatch):
    """直接双击解压后的 exe 时，也能发现同级的微软默认命名运行时。"""
    runtime = _make_runtime(tmp_path, "Microsoft.WebView2.FixedVersionRuntime.159.0.4402.55.x64")
    monkeypatch.delenv("PRINTER_AGENT_WEBVIEW2_RUNTIME", raising=False)
    monkeypatch.setattr(wv, "_exe_dir", lambda: tmp_path)
    monkeypatch.setattr(wv, "_legacy_windows", lambda: False)
    assert wv.fixed_runtime_dir() == runtime


def test_empty_dir_not_treated_as_runtime(tmp_path, monkeypatch):
    _make_runtime(tmp_path, "Microsoft.WebView2.FixedVersionRuntime.159.0.4402.55.x64", exe=False)
    monkeypatch.delenv("PRINTER_AGENT_WEBVIEW2_RUNTIME", raising=False)
    monkeypatch.setattr(wv, "_exe_dir", lambda: tmp_path)
    assert wv.fixed_runtime_dir() is None


def test_win7_rejects_runtime_above_109(tmp_path, monkeypatch):
    """Win7/8.x 上高于 109 的固定版运行时会被忽略，避免启动即失败。"""
    runtime = _make_runtime(tmp_path, "Microsoft.WebView2.FixedVersionRuntime.159.0.4402.55.x64")
    monkeypatch.setattr(wv, "_legacy_windows", lambda: True)
    assert wv._usable_runtime(runtime) is False
    monkeypatch.setenv("PRINTER_AGENT_WEBVIEW2_RUNTIME", str(runtime))
    monkeypatch.setattr(wv, "_exe_dir", lambda: tmp_path.parent)
    assert wv.fixed_runtime_dir() is None


def test_win7_accepts_runtime_109(tmp_path, monkeypatch):
    runtime = _make_runtime(tmp_path, "Microsoft.WebView2.FixedVersionRuntime.109.0.1518.78.x64")
    monkeypatch.setattr(wv, "_legacy_windows", lambda: True)
    assert wv._usable_runtime(runtime) is True


def test_configure_prefers_system_runtime(tmp_path, monkeypatch):
    """系统已有 WebView2 时，即使旁边有固定版也不设置固定版路径（避免 E_ABORT）。"""
    runtime = _make_runtime(tmp_path, "Microsoft.WebView2.FixedVersionRuntime.159.0.4402.55.x64")
    monkeypatch.setenv("PRINTER_AGENT_WEBVIEW2_RUNTIME", str(runtime))
    monkeypatch.setattr(wv, "_system_runtime_present", lambda: True)
    settings = {}
    wv.configure_runtime(settings)
    assert settings.get("WEBVIEW2_RUNTIME_PATH", "") == ""


def test_configure_uses_fixed_when_no_system(tmp_path, monkeypatch):
    """系统没有 WebView2（Win7）时，使用本地固定版目录。"""
    runtime = _make_runtime(tmp_path, "Microsoft.WebView2.FixedVersionRuntime.109.0.1518.78.x64")
    monkeypatch.setenv("PRINTER_AGENT_WEBVIEW2_RUNTIME", str(runtime))
    monkeypatch.setattr(wv, "_system_runtime_present", lambda: False)
    monkeypatch.setattr(wv, "_legacy_windows", lambda: True)
    settings = {}
    wv.configure_runtime(settings)
    assert settings["WEBVIEW2_RUNTIME_PATH"] == str(runtime)
