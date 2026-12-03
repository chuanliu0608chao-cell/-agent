# -*- coding: utf-8 -*-
"""共享诊断 WPP（Windows 受保护打印）与 legacy 兼容检查项（只读）逻辑测试。"""
from core.models import DiagnosisData
from core import share_wizard as sw


def _mk(reg):
    d = DiagnosisData()
    d.spooler = {"status": "Running", "dependencies": {}}
    d.registry = reg
    return d


def _by_name(result):
    return {c["name"]: c for c in result["checks"]}


def test_wpp_enabled_warns_on_host():
    d = _mk({"WPP_GroupPolicyState": "1", "WPP_Mode": "(未设置/默认)", "LmCompatibilityLevel": "5"})
    by = _by_name(sw.assess(d, "printer_host"))
    wpp = by.get("Windows 受保护打印 (WPP)")
    assert wpp is not None
    assert wpp["status"] == "WARN"


def test_wpp_not_enabled_passes():
    d = _mk({"WPP_GroupPolicyState": "(未设置/默认)", "WPP_Mode": "(未设置/默认)"})
    by = _by_name(sw.assess(d, "printer_host"))
    wpp = by.get("Windows 受保护打印 (WPP)")
    assert wpp is not None
    assert wpp["status"] == "PASS"


def test_wpp_enabled_by_mode_only():
    d = _mk({"WPP_GroupPolicyState": "0", "WPP_Mode": "1"})
    by = _by_name(sw.assess(d, "printer_host"))
    assert by["Windows 受保护打印 (WPP)"]["status"] == "WARN"


def test_wpp_not_shown_on_client_role():
    d = _mk({"WPP_GroupPolicyState": "1"})
    by = _by_name(sw.assess(d, "client"))
    assert "Windows 受保护打印 (WPP)" not in by


def test_legacy_host_lm_low_is_warn():
    d = _mk({"LmCompatibilityLevel": "2"})
    by = _by_name(sw.assess(d, "printer_host"))
    assert by["Legacy：LanManager 认证级别"]["status"] == "WARN"


def test_legacy_host_lm_default_pass():
    d = _mk({"LmCompatibilityLevel": "(未设置/默认)"})
    by = _by_name(sw.assess(d, "printer_host"))
    assert by["Legacy：LanManager 认证级别"]["status"] == "PASS"


def test_legacy_client_rpc_pipe_on_pass():
    d = _mk({"RpcUseNamedPipeProtocol": "1", "LmCompatibilityLevel": "5"})
    by = _by_name(sw.assess(d, "client"))
    assert by["Legacy：RPC Named Pipe 回退"]["status"] == "PASS"


def test_legacy_client_rpc_pipe_off_warn():
    d = _mk({"RpcUseNamedPipeProtocol": "(未设置/默认)"})
    by = _by_name(sw.assess(d, "client"))
    assert by["Legacy：RPC Named Pipe 回退"]["status"] == "WARN"


def test_legacy_rpc_pipe_not_shown_on_host():
    d = _mk({"RpcUseNamedPipeProtocol": "1"})
    by = _by_name(sw.assess(d, "printer_host"))
    assert "Legacy：RPC Named Pipe 回退" not in by


def test_no_registry_no_extra_checks():
    d = _mk({})
    for role in ("printer_host", "client"):
        by = _by_name(sw.assess(d, role))
        assert "Windows 受保护打印 (WPP)" not in by
        assert not any(n.startswith("Legacy") for n in by)
