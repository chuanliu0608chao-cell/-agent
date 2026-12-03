# -*- coding: utf-8 -*-
"""复印机 / 扫描仪测试：配置归一化、设备探测解析、扫描诊断与导出（不触发真实 WIA）。"""
import json
from pathlib import Path

import pytest

import config as app_config
from core import scanner


@pytest.fixture(autouse=True)
def temp_config(tmp_path, monkeypatch):
    """把配置读写换成内存字典，避免写真实 %LOCALAPPDATA%。"""
    state = {"config": dict(app_config.DEFAULT_CONFIG)}
    monkeypatch.setattr(scanner.app_config, "load_config",
                        lambda: json.loads(json.dumps(state["config"])))

    def _save(cfg):
        state["config"] = json.loads(json.dumps(cfg))

    monkeypatch.setattr(scanner.app_config, "save_config", _save)
    monkeypatch.setattr(scanner, "SCAN_DEFAULT_DIR", tmp_path / "scan")
    yield state


# ------------------------------------------------------------------ 配置
def test_normalize_profile_defaults_and_clamps():
    profile = scanner._normalize_profile({
        "dpi": 9999, "color": "purple", "paper": "a9", "format": "tiff",
        "brightness": "bad", "contrast": 250, "name": "  我的   配置  ",
    })
    assert profile["dpi"] == scanner.DPI_RANGE[1]
    assert profile["color"] == "color"
    assert profile["paper"] == "a4"
    assert profile["format"] == "pdf"
    assert profile["brightness"] == 0
    assert profile["contrast"] == 100
    assert profile["name"] == "我的 配置"


def test_normalize_profile_generates_name_and_id():
    profile = scanner._normalize_profile({"dpi": 200, "color": "gray"})
    assert profile["name"] == "灰度 · 200dpi"
    assert profile["id"].startswith("profile_")


def test_normalize_profile_sanitizes_id():
    profile = scanner._normalize_profile({"id": "bad id/../x"}, profile_id="a b;c")
    assert " " not in profile["id"]
    assert "/" not in profile["id"]
    assert ";" not in profile["id"]


def test_get_scan_config_provides_defaults():
    cfg = scanner.get_scan_config()
    assert cfg["share_name"] == "PrinterScan"
    assert cfg["output_dir"]
    assert len(cfg["profiles"]) >= 3
    assert {"id", "name", "dpi", "color", "paper", "format", "duplex"} <= set(cfg["profiles"][0])


def test_save_update_delete_profile(temp_config):
    saved = scanner.save_profile({"name": "A4 灰度", "dpi": 200, "color": "gray"})
    assert saved["ok"] is True
    profile_id = saved["profile"]["id"]

    updated = scanner.save_profile({"id": profile_id, "name": "A4 灰度", "dpi": 400,
                                    "color": "gray"})
    assert updated["ok"] is True
    assert updated["profile"]["dpi"] == 400
    assert len(updated["profiles"]) == len(saved["profiles"])

    assert scanner.delete_profile(profile_id)["ok"] is True
    assert scanner.delete_profile(profile_id)["ok"] is False


def test_save_profile_rejects_duplicate_name(temp_config):
    scanner.save_profile({"name": "同名", "dpi": 200})
    result = scanner.save_profile({"name": "同名", "dpi": 300})
    assert result["ok"] is False
    assert "同名" in result["error"]


def test_reset_profiles(temp_config):
    scanner.save_profile({"name": "自定义", "dpi": 150})
    result = scanner.reset_profiles()
    assert result["ok"] is True
    assert len(result["profiles"]) == len(scanner._DEFAULT_PROFILES)


def test_set_output_dir_and_safe_dir(tmp_path):
    result = scanner.set_output_dir(str(tmp_path / "out"))
    assert result["ok"] is True
    assert Path(result["output_dir"]).is_dir()

    with pytest.raises(ValueError):
        scanner._safe_dir("relative/path")
    with pytest.raises(ValueError):
        scanner._safe_dir('C:\\bad;"x')


# ------------------------------------------------------------------ 工具函数
def test_safe_share_name():
    assert scanner._safe_share_name("PrinterScan") == "PrinterScan"
    assert scanner._safe_share_name("") == "PrinterScan"
    assert scanner._safe_share_name("bad name!", strict=False) == "badname"
    with pytest.raises(ValueError):
        scanner._safe_share_name("bad name!")


def test_paper_pixels():
    width, height = scanner._paper_pixels("a4", 300)
    assert width == int(8.27 * 300)
    assert height == int(11.69 * 300)
    assert scanner._paper_pixels("unknown", 300) == (0, 0)


def test_json_raw_extracts_object():
    assert scanner._json_raw('warning text {"a": 1} trailing') == {"a": 1}
    assert scanner._json_raw("[采集失败] boom") is None
    assert scanner._json_raw("") is None
    assert scanner._json_raw("not json") is None


def test_ps_quote_escapes_single_quotes():
    assert scanner._ps_quote("a'b") == "'a''b'"


# ------------------------------------------------------------------ 设备探测
DETECT_PAYLOAD = {
    "wia_available": True,
    "devices": [
        {"id": "dev1", "name": "HP MFP M428fdw", "type": "1", "port": "USB001",
         "manufacturer": "HP", "server": "", "description": "扫描"},
        {"id": "dev2", "name": "Canon Scanner", "type": "1", "port": "WSD"},
    ],
    "pnp_devices": [{"id": "pnp1", "name": "USB 视频设备", "status": "OK"}],
    "services": [
        {"name": "stisvc", "display": "WIA", "status": "Running", "start": "Auto"},
        {"name": "WiaRpc", "display": "WIA RPC", "status": "Manual", "start": "Manual"},
    ],
    "error": "",
}


def test_detect_devices_parses_and_labels(monkeypatch):
    monkeypatch.setattr(scanner, "run_ps", lambda cmd, timeout=30: json.dumps(DETECT_PAYLOAD))
    info = scanner.detect_devices()
    assert info["ok"] is True
    assert info["wia_available"] is True
    assert [d["id"] for d in info["devices"]] == ["dev1", "dev2"]
    assert info["devices"][0]["kind"] == "多功能一体机"
    assert info["devices"][0]["scannable"] is True
    assert info["devices"][1]["kind"] == "扫描仪"
    assert info["pnp_devices"][0]["scannable"] is False
    assert info["services"][0]["status"] == "Running"


def test_detect_devices_handles_failure(monkeypatch):
    monkeypatch.setattr(scanner, "run_ps", lambda cmd, timeout=30: "[采集失败] no wia")
    info = scanner.detect_devices()
    assert info["ok"] is False
    assert info["devices"] == []
    assert "无法枚举扫描设备" in info["error"]


def test_kind_name_mapping():
    assert scanner._kind_name("", "Scan") == "扫描仪"
    assert scanner._kind_name("2", "Webcam") == "相机"
    assert scanner._kind_name("3", "Cam") == "视频设备"
    assert scanner._kind_name("0", "Unknown") == "图像设备"


# ------------------------------------------------------------------ 扫描诊断
def test_scan_diagnostics_overall_and_checks(monkeypatch, tmp_path):
    monkeypatch.setattr(scanner, "detect_devices", lambda: {
        "ok": True, "wia_available": True,
        "devices": [{"id": "dev1", "name": "MFP", "kind": "多功能一体机"}],
        "pnp_devices": [],
        "services": [
            {"name": "stisvc", "status": "Running", "start": "Auto"},
            {"name": "WiaRpc", "status": "Manual", "start": "Manual"},
        ],
        "checked_at": "2026-11-17 10:00:00",
    })
    monkeypatch.setattr(scanner, "_share_state", lambda name: {
        "exists": True, "name": name, "path": str(tmp_path)})
    monkeypatch.setattr(scanner, "_firewall_state", lambda: {"total": 4, "enabled": 4})

    scanner.set_output_dir(str(tmp_path / "out"))
    result = scanner.scan_diagnostics()
    assert result["ok"] is True
    assert result["overall"] == "PASS"
    names = {c["name"]: c for c in result["checks"]}
    assert names["WIA 服务 (stisvc)"]["status"] == "PASS"
    assert names["WIA 扫描设备"]["status"] == "PASS"
    assert names["扫描到文件夹共享"]["status"] == "PASS"


def test_scan_diagnostics_reports_fail_when_no_device(monkeypatch, tmp_path):
    monkeypatch.setattr(scanner, "detect_devices", lambda: {
        "ok": True, "wia_available": False, "devices": [], "pnp_devices": [],
        "services": [{"name": "stisvc", "status": "Stopped", "start": "Manual"}],
        "checked_at": "",
    })
    monkeypatch.setattr(scanner, "_share_state", lambda name: {"exists": False, "name": name})
    monkeypatch.setattr(scanner, "_firewall_state", lambda: {"total": 0, "enabled": 0})
    result = scanner.scan_diagnostics()
    assert result["overall"] == "FAIL"
    assert result["counts"]["FAIL"] >= 1


def test_scan_diagnostics_pnp_without_wia_points_to_wiasane(monkeypatch, tmp_path):
    """PnP 有图像设备但 WIA 枚举为空时，指引到 wiasane 兜底知识库条目。"""
    monkeypatch.setattr(scanner, "detect_devices", lambda: {
        "ok": True, "wia_available": True, "devices": [],
        "pnp_devices": [{"id": "pnp1", "name": "USB 图像设备", "scannable": False}],
        "services": [
            {"name": "stisvc", "status": "Running", "start": "Auto"},
            {"name": "WiaRpc", "status": "Running", "start": "Manual"},
        ],
        "checked_at": "",
    })
    monkeypatch.setattr(scanner, "_share_state", lambda name: {"exists": False, "name": name})
    monkeypatch.setattr(scanner, "_firewall_state", lambda: {"total": 0, "enabled": 0})
    result = scanner.scan_diagnostics()
    names = {c["name"]: c for c in result["checks"]}
    wia_check = names["WIA 扫描设备"]
    assert wia_check["status"] == "FAIL"
    assert "wiasane" in wia_check["suggestion"]
    assert "stisvc/WiaRpc" in wia_check["suggestion"]
    # 引导性建议不挂修复动作
    assert wia_check["action_id"] == ""


def test_scan_diagnostics_no_device_no_pnp_keeps_generic_hint(monkeypatch, tmp_path):
    """无 WIA 设备且无 PnP 设备时保持通用排查指引，不提 wiasane。"""
    monkeypatch.setattr(scanner, "detect_devices", lambda: {
        "ok": True, "wia_available": False, "devices": [], "pnp_devices": [],
        "services": [{"name": "stisvc", "status": "Running", "start": "Auto"}],
        "checked_at": "",
    })
    monkeypatch.setattr(scanner, "_share_state", lambda name: {"exists": False, "name": name})
    monkeypatch.setattr(scanner, "_firewall_state", lambda: {"total": 0, "enabled": 0})
    result = scanner.scan_diagnostics()
    names = {c["name"]: c for c in result["checks"]}
    assert "wiasane" not in names["WIA 扫描设备"]["suggestion"]
    assert "设备管理器" in names["WIA 扫描设备"]["suggestion"]


def test_scan_diagnostics_no_share_is_not_a_warning(monkeypatch, tmp_path):
    """只用本机扫描时，没有 SMB 共享不应把整体结论拖成 WARN。"""
    monkeypatch.setattr(scanner, "detect_devices", lambda: {
        "ok": True, "wia_available": True,
        "devices": [{"id": "dev1", "name": "MFP", "kind": "多功能一体机"}],
        "pnp_devices": [],
        "services": [
            {"name": "stisvc", "status": "Running", "start": "Auto"},
            {"name": "WiaRpc", "status": "Manual", "start": "Manual"},
        ],
        "checked_at": "",
    })
    monkeypatch.setattr(scanner, "_share_state", lambda name: {"exists": False, "name": name})
    monkeypatch.setattr(scanner, "_firewall_state", lambda: {"total": 4, "enabled": 0})
    scanner.set_output_dir(str(tmp_path / "out"))
    result = scanner.scan_diagnostics()
    assert result["overall"] == "PASS"
    names = {c["name"]: c for c in result["checks"]}
    assert names["扫描到文件夹共享"]["status"] == "PASS"
    assert names["共享防火墙"]["status"] == "PASS"
    assert names["共享防火墙"]["action_id"] == ""


def test_scan_diagnostics_share_without_firewall_warns(monkeypatch, tmp_path):
    monkeypatch.setattr(scanner, "detect_devices", lambda: {
        "ok": True, "wia_available": True,
        "devices": [{"id": "dev1", "name": "MFP", "kind": "多功能一体机"}],
        "pnp_devices": [],
        "services": [
            {"name": "stisvc", "status": "Running", "start": "Auto"},
            {"name": "WiaRpc", "status": "Manual", "start": "Manual"},
        ],
        "checked_at": "",
    })
    monkeypatch.setattr(scanner, "_share_state", lambda name: {
        "exists": True, "name": name, "path": str(tmp_path)})
    monkeypatch.setattr(scanner, "_firewall_state", lambda: {"total": 4, "enabled": 0})
    scanner.set_output_dir(str(tmp_path / "out"))
    result = scanner.scan_diagnostics()
    assert result["overall"] == "WARN"
    names = {c["name"]: c for c in result["checks"]}
    assert names["共享防火墙"]["status"] == "WARN"
    assert names["共享防火墙"]["action_id"] == "enable_firewall_rules"


# ------------------------------------------------------------------ 扫描脚本
def test_scan_script_has_no_unformatted_braces():
    script = scanner._build_scan_script("C:\\Temp\\req.json")
    assert "{{" not in script and "}}" not in script
    assert "WIA.DeviceManager" in script
    assert "req.json" in script
    assert "$item.Transfer" in script


def test_scan_script_escapes_single_quote_path():
    script = scanner._build_scan_script("C:\\Temp\\a'b.json")
    assert "a''b.json" in script


# ------------------------------------------------------------------ 扫描请求
def test_normalize_scan_request_clamps_and_sanitizes(tmp_path):
    scanner.set_output_dir(str(tmp_path / "out"))
    request = scanner._normalize_scan_request({
        "pages": 999, "file_name": 'a/b:c*?"<>|', "dpi": 50,
        "output_dir": str(tmp_path / "out"),
    })
    assert request["ok"] is True
    assert request["pages"] == scanner.MAX_PAGES
    assert "/" not in request["file_name"] and ":" not in request["file_name"]
    assert request["dpi"] == scanner.DPI_RANGE[0]
    assert request["output_width"] > 0


def test_normalize_scan_request_rejects_bad_dir():
    request = scanner._normalize_scan_request({"output_dir": "relative"})
    assert request["ok"] is False
    assert "绝对路径" in request["error"]


def test_normalize_scan_request_defaults_filename(tmp_path):
    scanner.set_output_dir(str(tmp_path / "out"))
    request = scanner._normalize_scan_request({"output_dir": str(tmp_path / "out")})
    assert request["file_name"].startswith("scan_")
    assert request["pages"] == 1


# ------------------------------------------------------------------ 扫描执行
def test_scan_reports_wia_error(monkeypatch, tmp_path):
    scanner.set_output_dir(str(tmp_path / "out"))
    monkeypatch.setattr(scanner, "run_ps", lambda cmd, timeout=60: json.dumps(
        {"ok": False, "error": "设备被占用", "files": [], "device": ""}))
    result = scanner.scan({"output_dir": str(tmp_path / "out")})
    assert result["ok"] is False
    assert "设备被占用" in result["error"]
    assert result["hint"]


def test_scan_reports_json_garbage(monkeypatch, tmp_path):
    scanner.set_output_dir(str(tmp_path / "out"))
    monkeypatch.setattr(scanner, "run_ps", lambda cmd, timeout=60: "完全不是 JSON")
    result = scanner.scan({"output_dir": str(tmp_path / "out")})
    assert result["ok"] is False
    assert "扫描失败" in result["error"]


def test_export_pages_png(tmp_path):
    from PIL import Image

    source = tmp_path / "page.png"
    Image.new("RGB", (10, 10), "white").save(source)
    result = scanner._export_pages([source], tmp_path / "out", "doc", "png")
    assert result["format"] == "png"
    assert Path(result["files"][0]).is_file()
    assert Path(result["files"][0]).name == "doc.png"


def test_export_pages_avoids_overwrite(tmp_path):
    from PIL import Image

    source = tmp_path / "page.png"
    Image.new("RGB", (10, 10), "white").save(source)
    first = scanner._export_pages([source], tmp_path / "out", "doc", "png")
    second = scanner._export_pages([source], tmp_path / "out", "doc", "png")
    assert first["files"] != second["files"]
    assert Path(second["files"][0]).is_file()


def test_export_pages_pdf_or_fallback_png(tmp_path):
    from PIL import Image

    pages = []
    for index in range(2):
        page = tmp_path / "p{}.png".format(index)
        Image.new("RGB", (10, 10), "white").save(page)
        pages.append(page)
    result = scanner._export_pages(pages, tmp_path / "out", "multi", "pdf")
    assert result["format"] in ("pdf", "png")
    assert len(result["files"]) >= 1
    assert all(Path(f).is_file() for f in result["files"])


# ------------------------------------------------------------------ 扫描到文件夹
def test_folder_info_builds_unc_paths(monkeypatch, tmp_path):
    scanner.set_output_dir(str(tmp_path / "out"))
    monkeypatch.setattr(scanner, "_share_state", lambda name: {
        "exists": True, "name": name, "path": str(tmp_path / "out")})
    monkeypatch.setattr(scanner, "run_ps", lambda cmd, timeout=15: json.dumps(
        {"host": "PC01", "ips": ["192.168.1.10", "10.0.0.5"]}))
    info = scanner.folder_info()
    assert info["ok"] is True
    assert "\\\\192.168.1.10\\PrinterScan" in info["unc_paths"]
    assert "\\\\PC01\\PrinterScan" in info["unc_paths"]
    assert info["instructions"]


def test_folder_info_without_share_has_no_unc(monkeypatch, tmp_path):
    scanner.set_output_dir(str(tmp_path / "out"))
    monkeypatch.setattr(scanner, "_share_state", lambda name: {"exists": False, "name": name})
    monkeypatch.setattr(scanner, "run_ps", lambda cmd, timeout=15: json.dumps({"host": "PC01", "ips": []}))
    info = scanner.folder_info()
    assert info["unc_paths"] == []


def test_share_folder_delegates_to_elevated_tool(monkeypatch, tmp_path):
    out = tmp_path / "out"
    scanner.set_output_dir(str(out))
    calls = {}

    def fake(tool_id, params):
        calls["tool"] = tool_id
        calls["params"] = params
        return {"ok": True, "verify": params["share"]}

    monkeypatch.setattr(scanner, "run_elevated_tool", fake)
    monkeypatch.setattr(scanner, "folder_info", lambda: {"ok": True, "unc_paths": []})
    result = scanner.share_folder(str(out), "ScanShare")
    assert result["ok"] is True
    assert calls["tool"] == "share_scan_folder"
    assert calls["params"]["share"] == "ScanShare"
    assert scanner.get_scan_config()["share_name"] == "ScanShare"


def test_share_folder_rejects_bad_share_name(monkeypatch, tmp_path):
    scanner.set_output_dir(str(tmp_path / "out"))
    monkeypatch.setattr(scanner, "run_elevated_tool",
                        lambda tool_id, params: pytest.fail("不应调用提权动作"))
    result = scanner.share_folder(str(tmp_path / "out"), "bad name")
    assert result["ok"] is False


def test_unshare_folder_delegates(monkeypatch):
    calls = {}

    def fake(tool_id, params):
        calls["tool"] = tool_id
        calls["params"] = params
        return {"ok": True, "verify": "0"}

    monkeypatch.setattr(scanner, "run_elevated_tool", fake)
    result = scanner.unshare_folder("ScanShare")
    assert result["ok"] is True
    assert calls["tool"] == "unshare_scan_folder"
    assert calls["params"]["share"] == "ScanShare"


def test_prepare_folder_creates_and_saves(monkeypatch, tmp_path):
    monkeypatch.setattr(scanner, "folder_info", lambda: {"ok": True})
    result = scanner.prepare_folder(str(tmp_path / "prepared"))
    assert result["ok"] is True
    assert Path(result["output_dir"]).is_dir()
    assert scanner.get_scan_config()["output_dir"] == result["output_dir"]
