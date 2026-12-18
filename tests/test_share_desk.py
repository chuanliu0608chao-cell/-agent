# -*- coding: utf-8 -*-
"""单机共享诊断：已有评估接到展示层，纸张只提示，不提供安全降级动作。"""
from core.models import DiagnosisData
from core.share_desk import build_share_view, render_share


def _data():
    data = DiagnosisData()
    data.spooler = {
        "status": "Running",
        "dependencies": {
            "RPCSS": {"status": "Running"},
            "RpcEptMapper": {"status": "Running"},
            "DcomLaunch": {"status": "Running"},
        },
    }
    data.network = {"NetworkCategory": "Private"}
    data.discovery = {
        "FDResPub": {"status": "Running"},
        "fdPHost": {"status": "Running"},
    }
    data.firewall = {"enabled_count": 1}
    data.registry = {
        "RpcAuthnLevelPrivacyEnabled": "0",
        "WPP_GroupPolicyState": "1",
        "WPP_Mode": "0",
        "LmCompatibilityLevel": "(未设置/默认)",
        "RpcUseNamedPipeProtocol": "(未设置/默认)",
        "RestrictDriverInstallationToAdministrators": "(未设置/默认)",
        "HKCU_Connections": "2",
    }
    data.printers = [{
        "Name": "Office",
        "DriverName": "Microsoft IPP Class Driver",
        "PortName": "WSD-1",
        "Shared": False,
    }]
    return data


def test_share_view_shows_existing_checks_without_downgrade_actions():
    view = build_share_view(_data(), {
        "is_admin": False,
        "manage_default": True,
        "default_printer": "Missing",
        "papers": [{"name": "Office", "paper": "Letter"}],
        "package_point_and_print": "1",
        "culture": "zh-CN",
    }, [{
        "key": "driverstoreexplorer",
        "installed": False,
        "homepage": "https://github.com/lostindark/DriverStoreExplorer",
    }])
    by_name = {}
    for row in view["checks"]:
        by_name.setdefault(row["name"], row)
    assert by_name["Windows 受保护打印 (WPP)"]["status"] == "WARN"
    assert by_name["Legacy：RPC Named Pipe 回退"]["status"] == "WARN"
    assert "0x0000011b" in by_name["Point and Print"]["detail"]
    assert "0x00000709" in by_name["Point and Print"]["detail"]
    assert "不改这条策略" in by_name["Point and Print"]["detail"]
    assert "0x00000bcb" in by_name["包感知驱动限制"]["detail"]
    assert "不改纸张" in by_name["纸张"]["detail"]
    assert "Letter" in by_name["纸张"]["detail"]
    assert by_name["默认打印机"]["status"] == "WARN"
    assert by_name["WSD 端口"]["status"] == "WARN"
    assert by_name["映射残留"]["status"] == "WARN"
    assert all(row.get("action_id") not in {
        "set_rpc_auth_level", "allow_insecure_guest", "fix_error_11b", "fix_error_709_rpc",
    } for row in view["checks"])
    assert "DriverStore Explorer" in view["external"]
    assert "不内嵌" in view["external"]
    text = render_share([{"name": "Spooler", "running": True}], view)
    assert "受保护打印" in text
    assert "不把 RPC 认证写成 0" in text
    assert "set_rpc_auth_level" not in text
    assert "fix_error_11b" not in text


def test_external_line_stays_empty_without_a_class_driver():
    data = _data()
    data.printers = [{
        "Name": "Office",
        "DriverName": "HP LaserJet",
        "PortName": "USB001",
        "Shared": False,
    }]
    view = build_share_view(data, {
        "is_admin": True,
        "manage_default": False,
        "default_printer": "Office",
        "papers": [{"name": "Office", "paper": "A4"}],
        "package_point_and_print": "(未设置/默认)",
        "culture": "zh-CN",
    }, [])
    assert view["external"] == ""
    assert "纸张" not in {row["name"] for row in view["checks"]}


def test_desk_prep_keeps_konica_on_its_own_path(monkeypatch):
    import core.scanner as scanner

    monkeypatch.setattr(scanner, "folder_info", lambda: {
        "ok": True,
        "output_dir": r"D:\scan",
        "share_name": "PrinterScan",
        "share": {"exists": False, "name": "PrinterScan", "path": ""},
        "unc_paths": [],
        "ips": ["192.168.1.5"],
        "instructions": ["请给 Everyone 完全控制"],
    })
    monkeypatch.setattr(scanner, "scan_diagnostics", lambda: {
        "checks": [{
            "name": "WIA 扫描设备",
            "status": "FAIL",
            "detail": "发现 0 个可扫描设备",
            "suggestion": "仍无 WIA 时部署 wiasane 兜底",
        }],
    })
    data = scanner.desk_prep()
    assert "instructions" not in data
    assert "请给 Everyone" not in data["branch"]
    assert "不给 Everyone 完全控制" in data["branch"]
    assert "柯尼卡扫描通讯录" in data["branch"]
    assert data["wia"]["suggestion"].startswith("仍无 WIA")
    assert data["share_exists"] is False


def test_konica_phrase_does_not_take_the_smb_path():
    from ai.desk import plan

    konica = plan("柯尼卡复合机扫描到电脑", [])["tool_calls"]
    assert konica and konica[0]["name"] == "konica_ftp_status"
    smb = plan("复合机扫描到电脑", [])["tool_calls"]
    assert smb and smb[0]["name"] == "office_printer_discover"
