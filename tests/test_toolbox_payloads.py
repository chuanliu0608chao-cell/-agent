# -*- coding: utf-8 -*-
"""toolbox 参数消毒与 payload 构建纯逻辑测试（不触碰 PowerShell）。"""
import pytest

from core import toolbox
from core.toolbox import (
    _safe,
    _prefix_len,
    _ps_single_quote,
    _safe_abs_path,
    _share_name,
    build_ip_plan,
    build_tool_payload,
)


# ── 消毒原语 ─────────────────────────────────────────────

def test_safe_empty_and_long():
    with pytest.raises(ValueError, match="不能为空"):
        _safe("", "网卡名")
    with pytest.raises(ValueError, match="过长"):
        _safe("a" * 65, "网卡名")


def test_safe_rejects_injection_chars():
    for bad in ("a'b", 'a"b', "a`b", "a;b", "a|b", "a&b", "a\rb", "a\nb"):
        with pytest.raises(ValueError, match="非法字符"):
            _safe(bad, "字段")


def test_safe_pattern_mismatch():
    with pytest.raises(ValueError, match="格式不正确"):
        _safe("1.2.3", "IP 地址", r"^\d{1,3}(\.\d{1,3}){3}$")


def test_safe_ok():
    assert _safe("  Ethernet0  ", "网卡名") == "Ethernet0"


@pytest.mark.parametrize("mask,expected", [
    ("255.255.255.0", 24),
    ("255.255.0.0", 16),
    ("255.0.0.0", 8),
    ("255.255.255.128", 25),
    ("255.255.255.255", 32),
])
def test_prefix_len_valid(mask, expected):
    assert _prefix_len(mask) == expected


@pytest.mark.parametrize("mask", ["", "abc", "255.0.255.0", "255.255.0.127", "10.0.0.1/24"])
def test_prefix_len_invalid(mask):
    with pytest.raises(ValueError):
        _prefix_len(mask)


def test_ps_single_quote():
    assert _ps_single_quote("abc") == "'abc'"
    assert _ps_single_quote("a'b") == "'a''b'"


@pytest.mark.parametrize("path", ["", "   ", "C:foo", "c\\no", "C:\\a'b", "C:\\a;b", "C:\\a\rb", "C:\\" + "a" * 241])
def test_safe_abs_path_rejects(path):
    with pytest.raises(ValueError):
        _safe_abs_path(path, "目录")


def test_safe_abs_path_ok():
    assert _safe_abs_path(r"C:\Users\Public\Scan", "目录") == r"C:\Users\Public\Scan"


def test_share_name_rules():
    assert _share_name("Printers-01", "共享名") == "Printers-01"
    with pytest.raises(ValueError, match="不能为空"):
        _share_name("", "共享名")
    with pytest.raises(ValueError, match="过长"):
        _share_name("a" * 33, "共享名")
    # 首字符允许字母或数字；仅首字符符号、空格、斜杠、中文被拒
    for bad in ("-lead", "_lead", "a b", "a/b", "中"):
        with pytest.raises(ValueError, match="非法字符"):
            _share_name(bad, "共享名")


# ── build_ip_plan ─────────────────────────────────────────────

def test_build_ip_plan_basic():
    plan = build_ip_plan("Ethernet0", "192.168.1.50", "255.255.255.0", "192.168.1.1", "8.8.8.8,114.114.114.114")
    assert plan["adapter"] == "Ethernet0"
    assert plan["ip"] == "192.168.1.50"
    assert plan["prefix_len"] == 24
    assert plan["gateway"] == "192.168.1.1"
    assert plan["dns"] == ["8.8.8.8", "114.114.114.114"]


def test_build_ip_plan_no_gateway_empty_dns():
    plan = build_ip_plan("Wi-Fi", "10.0.0.2", "255.255.0.0", "", "")
    assert plan["gateway"] == ""
    assert plan["dns"] == []


def test_build_ip_plan_fullwidth_comma():
    plan = build_ip_plan("a", "1.2.3.4", "255.255.255.0", "", "8.8.8.8，1.1.1.1")
    assert plan["dns"] == ["8.8.8.8", "1.1.1.1"]


def test_build_ip_plan_bad_ip():
    with pytest.raises(ValueError):
        build_ip_plan("a", "999.1.1.1x", "255.255.255.0", "", "")


def test_build_ip_plan_bad_dns():
    with pytest.raises(ValueError):
        build_ip_plan("a", "1.2.3.4", "255.255.255.0", "", "bad-dns")


# ── build_tool_payload 各分支 ─────────────────────────────────────────────

def test_payload_apply_static_ip():
    p = build_tool_payload("apply_static_ip", {
        "adapter": "Ethernet0", "ip": "192.168.1.50",
        "mask": "255.255.255.0", "gateway": "192.168.1.1",
        "dns": ["8.8.8.8"],
    })
    assert p["id"] == "apply_static_ip"
    assert p["expect"] == "192.168.1.50"
    assert "New-NetIPAddress" in p["command"]
    assert "-DefaultGateway 192.168.1.1" in p["command"]
    assert "8.8.8.8" in p["command"]
    assert "Get-NetIPAddress" in p["verify"]


def test_payload_apply_static_ip_no_gateway_dns_null():
    p = build_tool_payload("apply_static_ip", {
        "adapter": "a", "ip": "1.2.3.4", "mask": "255.255.255.0",
        "gateway": "", "dns": "",
    })
    assert "-DefaultGateway" not in p["command"]
    assert "$null" in p["command"]


def test_payload_restore_dhcp():
    p = build_tool_payload("restore_dhcp", {"adapter": "Ethernet0"})
    assert p["expect"] == "Enabled"
    assert "Set-NetIPInterface" in p["command"]
    assert "-Dhcp Enabled" in p["command"]


def test_payload_restore_dhcp_missing_adapter():
    with pytest.raises(ValueError, match="网卡名"):
        build_tool_payload("restore_dhcp", {})


def test_payload_share_printer():
    p = build_tool_payload("share_printer", {"printer": "HP 1100", "share": "HP1100"})
    assert p["expect"] == "HP1100"
    assert "Set-Printer" in p["command"]
    assert "'HP 1100'" in p["command"]


def test_payload_share_printer_rejects():
    with pytest.raises(ValueError, match="打印机"):
        build_tool_payload("share_printer", {"printer": "", "share": "S"})
    for bad in ("a/b", "a:b", "a" * 81):
        with pytest.raises(ValueError):
            build_tool_payload("share_printer", {"printer": "P", "share": bad})


def test_payload_pause_windows_update_clamped():
    assert build_tool_payload("pause_windows_update", {"days": 99})["params"]["days"] == 35
    # 注意：days=0 被 or 30 兜底为 30，不走 max(1,..) 截断
    assert build_tool_payload("pause_windows_update", {"days": 0})["params"]["days"] == 30
    assert build_tool_payload("pause_windows_update", {"days": "x"})["params"]["days"] == 30
    p = build_tool_payload("pause_windows_update", {"days": 10})
    assert "AddDays(10)" in p["command"]


def test_payload_resume_windows_update():
    p = build_tool_payload("resume_windows_update", {})
    assert p["expect"] == ""
    assert "Remove-ItemProperty" in p["command"]


def test_payload_remove_driver_package():
    p = build_tool_payload("remove_print_driver_package", {"published": "oem12.inf"})
    assert p["expect"] == "0"
    assert "pnputil.exe /delete-driver 'oem12.inf'" in p["command"]
    assert "oem12.inf" in p["verify"]


def test_payload_remove_driver_package_bad_name():
    for bad in ("oem.inf", "oem12", "oem12.inf; rm"):
        with pytest.raises(ValueError, match="发布名称"):
            build_tool_payload("remove_print_driver_package", {"published": bad})


def test_payload_export_driver_package():
    p = build_tool_payload("export_driver_package", {
        "published": ["oem3.inf", "oem4.inf"], "work_dir": r"D:\drv",
    })
    assert p["expect"] == "2"
    assert p["command"].count("/export-driver") == 2
    assert "'D:\\drv'" in p["command"]


def test_payload_export_driver_package_errors():
    with pytest.raises(ValueError, match="未选择"):
        build_tool_payload("export_driver_package", {"published": [], "work_dir": r"D:\drv"})
    with pytest.raises(ValueError, match="发布名称"):
        build_tool_payload("export_driver_package", {"published": ["bad"], "work_dir": r"D:\drv"})
    with pytest.raises(ValueError, match="工作目录"):
        build_tool_payload("export_driver_package", {"published": ["oem1.inf"], "work_dir": "relative"})


def test_payload_import_driver_package():
    p = build_tool_payload("import_driver_package", {
        "extract_dir": r"D:\pkg",
        "entries": [{"published": "oem5.inf", "inf_rel": "sub\\prn05.inf"}],
    })
    assert "/add-driver" in p["command"]
    assert p["plan"]["entries"] == [{"published": "oem5.inf", "inf_rel": "sub\\prn05.inf"}]


def test_payload_import_driver_package_errors():
    with pytest.raises(ValueError, match="未选择"):
        build_tool_payload("import_driver_package", {"extract_dir": r"D:\pkg", "entries": []})
    with pytest.raises(ValueError, match="不合法"):
        build_tool_payload("import_driver_package", {
            "extract_dir": r"D:\pkg",
            "entries": [{"published": "x.inf", "inf_rel": "a.inf"}],
        })
    with pytest.raises(ValueError, match="包内路径"):
        build_tool_payload("import_driver_package", {
            "extract_dir": r"D:\pkg",
            "entries": [{"published": "oem1.inf", "inf_rel": "..\\evil.inf"}],
        })
    with pytest.raises(ValueError, match="包内路径"):
        build_tool_payload("import_driver_package", {
            "extract_dir": r"D:\pkg",
            "entries": [{"published": "oem1.inf", "inf_rel": "/abs.inf"}],
        })


def test_payload_set_default_printer():
    p = build_tool_payload("set_default_printer", {"printer": "HP 1100"})
    assert p["expect"] == "HP 1100"
    assert "SetDefaultPrinter" in p["command"]


def test_payload_unknown_tool_returns_none():
    assert build_tool_payload("no_such_tool", {}) is None
    assert build_tool_payload("", {"x": 1}) is None
