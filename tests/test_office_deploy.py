# -*- coding: utf-8 -*-
"""办公室打印机发现和三款通用驱动。测试不探测网络，不打开安装包。"""


def test_discover_uses_injected_rows_and_drops_other_nets():
    from core.office_deploy import discover

    def boom(_ip):
        raise AssertionError("injected addresses must not probe")

    result = discover(
        prefix="192.168.8.",
        usb_rows=[{"name": "HP USB", "instance_id": "USBPRINT\\HP", "status": "OK"}],
        addresses=["192.168.8.15", "8.8.8.8", "192.168.9.1"],
        probe=boom,
        local_ips=["192.168.8.10"],
    )
    assert result["ok"] is True
    assert result["usb"][0]["name"] == "HP USB"
    assert [row["ip"] for row in result["network"]] == ["192.168.8.15"]
    assert result["scan_share"]["share"] == "PrinterScan"
    assert result["scan_share"]["protocol"] == "SMB"


def test_discover_refuses_public_prefix_without_probing():
    from core.office_deploy import discover

    def boom(_ip):
        raise AssertionError("public prefix must not probe")

    result = discover(prefix="8.8.8.", usb_rows=[], addresses=None, probe=boom)
    assert result["ok"] is False
    assert "私网" in result["error"]


def test_probe_stays_inside_one_private_prefix_and_skips_self():
    from core.office_deploy import discover

    seen = []

    def probe(ip):
        seen.append(ip)
        return ip.endswith(".20")

    result = discover(
        prefix="10.1.2.",
        usb_rows=[],
        addresses=None,
        probe=probe,
        local_ips=["10.1.2.5"],
    )
    assert [row["ip"] for row in result["network"]] == ["10.1.2.20"]
    assert "10.1.2.5" not in seen
    assert seen
    assert all(ip.startswith("10.1.2.") for ip in seen)
    assert all(not ip.startswith("10.1.2.0") for ip in seen)


def test_empty_prefix_uses_first_private_lan_only():
    from core.office_deploy import discover

    result = discover(
        usb_rows=[],
        addresses=[],
        local_ips=[{"ipv4": "169.254.1.8/16, 192.168.3.9/24, 10.0.0.4/24"}],
    )
    assert result["ok"] is True
    assert result["prefix"] == "192.168.3."
    assert "10.0.0." in result["note"]
    assert result["network"] == []


def test_driver_status_matches_only_the_three_universal_names():
    from core.office_deploy import universal_driver_status

    status = universal_driver_status([
        {"Name": "TOSHIBA Universal Printer 2"},
        {"Name": "HP Universal Printing PCL 6"},
        {"Name": "Microsoft PCL6 Class Driver"},
        {"Name": "HP Universal Printing PS"},
    ])
    by_id = {row["id"]: row for row in status["drivers"]}
    assert by_id["toshiba"]["installed"] is True
    assert by_id["toshiba"]["name"] == "TOSHIBA Universal Printer 2"
    assert by_id["hp"]["installed"] is True
    assert "PCL" in by_id["hp"]["name"]
    assert by_id["brother"]["installed"] is False
    assert "installer" in status


def test_raw_printer_accepts_only_installed_private_9100():
    from core.office_deploy import prepare_raw_printer

    installed = ["HP Universal Printing PCL 6"]
    ready = prepare_raw_printer(
        "192.168.1.20", 9100, "hp universal printing pcl 6", "办公室惠普", installed,
    )
    assert ready["ok"] is True
    assert ready["printer"]["driver"] == "HP Universal Printing PCL 6"
    assert ready["printer"]["port"] == 9100
    missing = prepare_raw_printer(
        "192.168.1.20", 9100, "HP Universal Printing PCL 6", "办公室惠普",
        ["Microsoft Print To PDF"],
    )
    assert missing["ok"] is False
    public = prepare_raw_printer(
        "8.8.8.8", 9100, "HP Universal Printing PCL 6", "A", installed,
    )
    assert public["ok"] is False
    other_port = prepare_raw_printer(
        "192.168.1.20", 445, "HP Universal Printing PCL 6", "A", installed,
    )
    assert other_port["ok"] is False
    named = prepare_raw_printer(
        "printer.local", 9100, "HP Universal Printing PCL 6", "A", installed,
    )
    assert named["ok"] is False


def test_open_installer_prefers_the_shelf_copy(tmp_path):
    from core.office_deploy import open_installer

    shelf = tmp_path / "02-打印扫描" / "打印软件" / "打印机复印扫描工具"
    shelf.mkdir(parents=True)
    shelf_exe = shelf / "printer-install-v4.0.3-x64.exe"
    shelf_exe.write_bytes(b"SHELF")
    legacy = tmp_path / "【1026】打印机复印扫描工具"
    legacy.mkdir()
    (legacy / "printer-install-v4.0.3-x64.exe").write_bytes(b"OLD")
    called = []
    opened = open_installer(root=tmp_path, start=lambda path: called.append(path))
    assert opened["ok"] is True
    assert called == [str(shelf_exe.resolve())]


def test_open_installer_only_the_known_file(tmp_path):
    from core.office_deploy import open_installer

    folder = tmp_path / "【1026】打印机复印扫描工具"
    folder.mkdir()
    (folder / "other.exe").write_bytes(b"MZ")
    called = []
    missing = open_installer(root=tmp_path, start=lambda path: called.append(path))
    assert missing["ok"] is False
    assert called == []

    target = folder / "printer-install-v4.0.3-x64.exe"
    target.write_bytes(b"MZ")
    opened = open_installer(root=tmp_path, start=lambda path: called.append(path))
    assert opened["ok"] is True
    assert opened["args"] == []
    assert called == [str(target.resolve())]


def test_office_deploy_skill_does_not_steal_other_jobs():
    from core.skill_desk import load_skill

    loaded = load_skill(query="帮我扫一下网络打印机并装东芝通用驱动")
    assert loaded["id"] == "office-deploy"
    assert "open_printer_installer" in loaded["body"]
    assert "share_scan_folder" in loaded["body"]
    assert "sdsml" not in loaded["body"].lower()
    assert load_skill(query="我需要链接我们办公室的惠普1020打印机")["id"] == "connect-office-printer"
    assert load_skill(query="扫描件上的字帮我识别一下")["id"] == "office-equipment"
    assert load_skill(query="东芝美版大容量纸盒 LT改A4")["id"] == "toshiba-lcf-lt-a4"


def test_agent_registers_office_deploy_tools():
    from ai.agent import SYSTEM_PROMPT, TOOL_INDEX

    assert len(SYSTEM_PROMPT) < 1880
    assert TOOL_INDEX["office_printer_discover"].readonly is True
    assert TOOL_INDEX["universal_driver_status"].readonly is True
    assert TOOL_INDEX["open_printer_installer"].readonly is False
    assert TOOL_INDEX["open_printer_installer"].auto_confirm is None
    assert TOOL_INDEX["add_raw_printer"].readonly is False
    assert TOOL_INDEX["add_raw_printer"].auto_confirm is None
