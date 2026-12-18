# -*- coding: utf-8 -*-
"""前端已经在调用、以前 Bridge 上不存在的接口。"""
import os

import pytest

import config as app_config
from web_api.bridge import Bridge


@pytest.fixture()
def bridge():
    return Bridge()


def test_frontend_methods_exist(bridge):
    required = [
        "check_update", "download_update", "get_update_config", "set_update_config",
        "env_check", "system_inventory", "devices_status", "network_detail",
        "error_reports", "optimization_advice", "list_system_tools", "open_system_tool",
        "software_shelf_overview", "software_shelf_search", "software_shelf_root",
        "software_shelf_set_root", "choose_software_root", "software_shelf_launch",
        "software_shelf_pin", "software_shelf_note_use", "software_shelf_detail",
        "software_shelf_reveal", "open_web_page",
        "external_recommended", "lan_hosts", "tool_directory", "tool_launch_plugin",
        "doc_tools_list", "doc_pick", "doc_pick_dir", "doc_tool_run", "doc_open_output",
        "open_data_folder", "remote_check_host", "remote_batch_diagnosis",
        "remote_batch_asset", "remote_collect_events", "remote_probe_wec",
        "remote_list_services", "remote_start_service", "remote_stop_service",
        "remote_restart_service", "remote_list_processes", "remote_kill_process",
        "remote_disk_health", "remote_net_test", "remote_export_assets_csv",
        "agent_status", "agent_start", "new_printer_guide", "bundled_internettest_status",
    ]
    missing = [name for name in required if not callable(getattr(bridge, name, None))]
    assert not missing, missing


def test_update_config_roundtrip(bridge, monkeypatch):
    stored = {"update": {"manifest_url": "", "allow_insecure": False}}

    def load():
        return {"update": dict(stored["update"])}

    def save(cfg):
        stored["update"] = dict(cfg["update"])

    monkeypatch.setattr(app_config, "load_config", load)
    monkeypatch.setattr(app_config, "save_config", save)
    monkeypatch.setattr("core.updater.list_installed", lambda: [])

    rejected = bridge.set_update_config("http://example.com/manifest.json", False)
    assert rejected["ok"] is False
    assert stored["update"]["manifest_url"] == ""

    saved = bridge.set_update_config("https://example.com/manifest.json", False)
    assert saved["ok"] is True
    current = bridge.get_update_config()
    assert current["ok"] is True
    assert current["manifest_url"] == "https://example.com/manifest.json"


def test_check_update_without_source_does_not_raise(bridge, monkeypatch):
    import core.updater as updater

    updater._release_cache["at"] = 0.0
    updater._release_cache["result"] = None
    updater._API_COOLDOWN_UNTIL = 0.0
    monkeypatch.setattr("core.updater._manifest_url", lambda: "")

    def _api_down():
        raise RuntimeError("接口通道不可用")

    # 接口优先。这里让它失败，才能证明没有清单时会落到网页通道。
    monkeypatch.setattr("core.updater._fetch_release_api", _api_down)
    monkeypatch.setattr(
        "core.updater._fetch_release_url",
        lambda: "https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v0.0.1",
    )
    data = bridge.check_update()
    assert data["ok"] is True
    assert data["update_available"] is False
    assert data["latest"] == "0.0.1"
    assert "page_url" not in data
    assert "manifest" not in data


def test_tool_directory_and_doc_tools(bridge):
    directory = bridge.tool_directory()
    assert directory["ok"] is True
    assert directory["plugin_state"] in ("ready", "installer", "missing")
    assert any(item.get("native_action") == "pdf_split" for item in directory["tools"])

    listed = bridge.doc_tools_list()
    assert listed["ok"] is True
    assert any(item["action"] == "pdf_merge" for item in listed["items"])
    assert bridge.doc_tool_run("not_a_tool", {})["ok"] is False


def test_system_tool_list_and_error_report_argument_order(bridge, monkeypatch):
    tools = bridge.list_system_tools()
    assert any(item["key"] == "device_manager" for item in tools["items"])

    seen = {}

    def fake(force=False, days=7):
        seen["force"] = force
        seen["days"] = days
        return {"ok": True, "events": [], "counts": {}}

    monkeypatch.setattr("core.system_insight.error_reports", fake)
    result = bridge.error_reports(14, True)
    assert result["ok"] is True
    assert seen == {"force": True, "days": 14}


def test_dialogs_without_window_fail_clearly(bridge):
    assert bridge.doc_pick("pdf", False)["ok"] is False
    assert bridge.doc_pick_dir()["ok"] is False
    assert bridge.choose_software_root()["ok"] is False
    assert bridge.doc_open_output("")["ok"] is False


def test_remote_guards_do_not_touch_network(bridge):
    assert bridge.remote_batch_diagnosis([], 5)["ok"] is False
    assert bridge.remote_start_service("10.0.0.8", "user", "pw", "bad name", 5985)["ok"] is False
    assert bridge.remote_kill_process("10.0.0.8", "user", "pw", 0, 5985)["ok"] is False
    assert bridge.remote_net_test("10.0.0.8", "user", "pw", ["not a host"], 5985)["ok"] is False


def test_lan_hosts_wraps_rows(bridge, monkeypatch):
    monkeypatch.setattr("core.toolbox_query.default_prefix", lambda: "10.0.0.")
    monkeypatch.setattr(
        "core.toolbox_query.lan_hosts",
        lambda *args, **kwargs: [{"ip": "10.0.0.2", "hostname": "pc", "mac": "", "shares": []}],
    )
    data = bridge.lan_hosts("", 100, False)
    assert data["ok"] is True
    assert data["hosts"][0]["ip"] == "10.0.0.2"
    assert data["prefix"] == "10.0.0."


def test_open_data_folder_uses_data_root(bridge, monkeypatch, tmp_path):
    monkeypatch.setattr("core.paths.data_root", lambda: tmp_path)
    opened = {}
    monkeypatch.setattr(os, "startfile", lambda path: opened.setdefault("path", path), raising=False)
    data = bridge.open_data_folder()
    assert data["ok"] is True
    assert opened["path"] == str(tmp_path)


def test_agent_status_is_bound(bridge):
    data = bridge.agent_status()
    assert data["ok"] is True
    assert "mode" in data


def test_external_recommended_shape(bridge):
    data = bridge.external_recommended()
    assert data["ok"] is True
    assert isinstance(data["items"], list)
