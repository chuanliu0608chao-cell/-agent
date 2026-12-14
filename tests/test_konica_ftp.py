# -*- coding: utf-8 -*-
"""柯美触摸屏 FTP：本机目录和通讯录字段。不打开安装程序，不提交打印机网页。"""
import os
from pathlib import Path

import pytest

from core.konica_ftp import (
    SETUP_NAME,
    SETUP_REL,
    find_setup,
    open_printer_page,
    open_setup,
    prepare_folder,
    status,
)


def _place(root: Path, rel: Path) -> Path:
    folder = root / rel
    folder.mkdir(parents=True)
    target = folder / SETUP_NAME
    target.write_bytes(b"MZ")
    return target


def test_setup_prefers_the_manual_folder_and_stays_inside_the_shelf(tmp_path):
    canonical = _place(tmp_path, SETUP_REL)
    other = tmp_path / "02-打印扫描" / "别处" / SETUP_NAME
    other.parent.mkdir(parents=True)
    other.write_bytes(b"MZ")
    outside = tmp_path.parent / SETUP_NAME
    outside.write_bytes(b"MZ")
    try:
        found = find_setup(root=tmp_path)
        assert found["present"] is True
        assert Path(found["path"]) == canonical.resolve()
        called = []
        opened = open_setup(root=tmp_path, start=lambda *args: called.append(args))
        assert opened["ok"] is True
        assert opened["args"] == []
        assert called == [(str(canonical.resolve()),)]
    finally:
        outside.unlink(missing_ok=True)


def test_setup_can_fall_back_to_the_exact_filename(tmp_path):
    folder = tmp_path / "02-打印扫描" / "打印机驱动" / "柯美"
    folder.mkdir(parents=True)
    target = folder / SETUP_NAME
    target.write_bytes(b"MZ")
    decoy = tmp_path / SETUP_NAME
    decoy.write_bytes(b"MZ")
    found = find_setup(root=tmp_path)
    assert Path(found["path"]) == target.resolve()
    missing = open_setup(root=tmp_path / "empty", start=lambda *args: None)
    assert missing["ok"] is False


def test_status_card_uses_the_manual_fields():
    data = status(
        name="zhang",
        addresses=[{"ip": "192.168.1.201", "alias": "以太网", "origin": "Manual"}],
        root=Path("Z:/missing-shelf"),
    )
    card = data["card"]
    assert data["ok"] is True
    assert data["written"] is False
    assert data["host"] == "192.168.1.201"
    assert card["function"] == "FTP"
    assert card["primary"] is True
    assert card["user"] == ""
    assert card["password"] == ""
    assert card["anonymous"] is True
    assert card["port"] == 21
    assert card["pasv"] is False
    assert card["proxy"] is False
    assert card["hostname_off"] is True
    assert card["path_newer"] == "/"
    assert card["path_older"] == "\\"
    assert card["name"] == "zhang"
    assert data["setup_present"] is False


def test_dhcp_and_several_wired_addresses_do_not_pick_silently():
    root = Path("Z:/missing-shelf")
    dhcp = status(
        addresses=[{"ip": "192.168.1.20", "alias": "以太网", "origin": "Dhcp"}],
        root=root,
    )
    assert dhcp["host"] == "192.168.1.20"
    assert any("自动获取" in item for item in dhcp["warnings"])
    many = status(addresses=[
        {"ip": "192.168.1.11", "alias": "以太网", "origin": "Manual"},
        {"ip": "192.168.0.11", "alias": "以太网 2", "origin": "Manual"},
    ], root=root)
    assert many["host"] == ""
    assert many["card"]["host"] == ""
    wireless = status(
        addresses=[{"ip": "192.168.1.30", "alias": "Wi-Fi", "origin": "Manual"}],
        root=root,
    )
    assert any("无线" in item for item in wireless["warnings"])


def test_prepare_folder_creates_only_the_named_directory(tmp_path):
    target = tmp_path / "扫描"
    made = prepare_folder(str(target))
    assert made["ok"] is True
    assert made["created"] is True
    assert target.is_dir()
    again = prepare_folder(str(target))
    assert again["created"] is False
    taken = tmp_path / "不是目录.txt"
    taken.write_text("x", encoding="utf-8")
    assert prepare_folder(str(taken))["ok"] is False
    assert prepare_folder("扫描")["ok"] is False
    assert prepare_folder(r"\\server\scan")["ok"] is False
    assert prepare_folder(os.environ.get("SystemRoot", r"C:\Windows") + r"\Temp\扫描")["ok"] is False


def test_printer_page_is_only_private_http():
    opened = []
    good = open_printer_page("192.168.1.114", opener=lambda *args: opened.append(args))
    assert good == {"ok": True, "url": "http://192.168.1.114/"}
    assert opened == [("http://192.168.1.114/",)]
    for host in (
        "8.8.8.8",
        "example.com",
        "192.168.1.114/admin",
        "http://192.168.1.114/",
        "127.0.0.1",
        "169.254.1.1",
        "192.168.1.114:80",
        "192.168.001.114",
        "172.32.5.5",
    ):
        assert open_printer_page(host, opener=lambda *args: opened.append(args))["ok"] is False
    assert opened == [("http://192.168.1.114/",)]


def test_konica_skill_does_not_steal_smb_scan():
    from core.skill_desk import load_skill

    loaded = load_skill(query="柯美触摸屏 FTP 扫描通讯录")
    assert loaded["id"] == "konica-ftp-scan"
    assert "path_newer" in loaded["body"]
    assert load_skill(query="扫描到电脑")["id"] == "office-deploy"
    assert load_skill(query="柯美的固件在哪")["id"] == "office-equipment"
    assert "不猜" in loaded["body"]
    assert "konica-ftp-scan" in load_skill(name="office-deploy")["body"]


def test_agent_registers_konica_tools_without_auto_confirm():
    from ai.agent import SYSTEM_PROMPT, TOOL_INDEX

    assert len(SYSTEM_PROMPT) < 1880
    assert "konica-ftp-scan" in SYSTEM_PROMPT
    assert TOOL_INDEX["konica_ftp_status"].readonly is True
    for name in ("konica_ftp_prepare_folder", "open_konica_ftp_utility", "open_printer_page"):
        tool = TOOL_INDEX[name]
        assert tool.readonly is False
        assert tool.auto_confirm is None


def test_live_setup_when_the_shelf_copy_exists():
    from core.software_shelf import get_root

    root = Path(get_root() or "")
    expected = root / SETUP_REL / SETUP_NAME
    if not expected.is_file():
        pytest.skip("这台机器的软件库里没有这份安装程序")
    found = find_setup()
    assert found["present"] is True
    assert Path(found["path"]) == expected.resolve()
