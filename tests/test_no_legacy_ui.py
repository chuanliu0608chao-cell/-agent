# -*- coding: utf-8 -*-
"""回归测试：4.6.0 起只保留 Web 界面，旧版 Tkinter 入口与产物不得回流。"""
from pathlib import Path

import launcher
import version

ROOT = Path(__file__).resolve().parents[1]


def test_legacy_ui_files_removed():
    assert not (ROOT / "ui").exists()
    assert not (ROOT / "main.py").exists()
    assert not (ROOT / "PrinterAgent.spec").exists()


def test_launcher_only_ships_web_and_helper():
    assert launcher.FILES == ("PrinterAgentWeb.exe", "PrinterAgentHelper.exe")
    assert "PrinterAgent.exe" not in launcher.FILES


def test_launcher_has_no_legacy_fallback():
    source = (ROOT / "launcher.py").read_text(encoding="utf-8")
    assert "legacy" not in source
    assert 'PrinterAgent.exe"' not in source


def test_bridge_has_no_legacy_window_entry():
    from web_api.bridge import Bridge

    assert not hasattr(Bridge, "open_legacy_window")
    source = (ROOT / "web_api" / "bridge.py").read_text(encoding="utf-8")
    assert "open_legacy_window" not in source


def test_installer_upgrades_from_legacy_build():
    text = (ROOT / "installer" / "installer.iss").read_text(encoding="utf-8")
    # 不再分发旧 exe，但升级时要主动清理旧版本残留
    assert 'Source: "..\\dist\\PrinterAgent.exe"' not in text
    assert 'Name: "{app}\\PrinterAgent.exe"' in text
    assert "PrinterAgentWeb.exe" in text


def test_version_resource_names_web_binary():
    text = (ROOT / "version_info.txt").read_text(encoding="utf-8")
    assert "PrinterAgentWeb.exe" in text
    assert "u'OriginalFilename', u'PrinterAgent.exe'" not in text


def test_build_script_does_not_build_legacy():
    text = (ROOT / "build.ps1").read_text(encoding="utf-8")
    assert "collect-submodules ui" not in text
    assert "--name PrinterAgent " not in text
    assert "\n    main.py" not in text
    assert "PrinterAgentWeb.exe" in text


def test_frontend_has_no_legacy_button():
    # 5.0 起前端为 React（frontend-react/src），旧 Vue 源码已删除。
    assert not (ROOT / "frontend" / "src").exists()
    react_src = ROOT / "frontend-react" / "src"
    assert react_src.is_dir()
    offenders = []
    for path in react_src.rglob("*"):
        if path.suffix not in {".ts", ".tsx", ".css", ".html"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "openLegacy" in text or "open_legacy_window" in text or "打开旧版界面" in text:
            offenders.append(str(path.relative_to(react_src)))
    assert not offenders, offenders
    assert (ROOT / "frontend" / "dist" / "index.html").is_file()


def test_version_still_reported():
    assert version.APP_VERSION
    assert version.APP_NAME
