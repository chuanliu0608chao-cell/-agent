# -*- coding: utf-8 -*-
"""首页「电脑硬件 / 网络信息」采集解析。

这里只测纯函数与缓存/回退逻辑，不依赖真实 PowerShell：
真实采集已在实机验证；单测要保证字段大小写、去重、排序、
百分比边界和失败回退不会回归。
"""
import json

import pytest

import core.machine as machine


@pytest.fixture(autouse=True)
def _clear_cache():
    machine.clear_cache()
    yield
    machine.clear_cache()


# ------------------------------------------------------------------ 基础工具
def test_pick_is_case_insensitive():
    row = {"Name": "以太网", "linkSpeed": "1 Gbps"}
    assert machine._pick(row, "name") == "以太网"
    assert machine._pick(row, "LINKSPEED") == "1 Gbps"
    assert machine._pick(row, "missing", "Name") == "以太网"
    assert machine._pick(row, "missing") is None
    assert machine._pick(None, "name") is None


def test_unique_keeps_first_order():
    assert machine._unique(["a", "b", "a", "", "c", ""]) == ["a", "b", "", "c"]


def test_percent_bounds():
    assert machine._percent(0, 0) == 0
    assert machine._percent(1, 0) == 0
    assert machine._percent(1, 3) == 33
    assert machine._percent(5, 5) == 100
    assert machine._percent(9, 5) == 100
    assert machine._percent(-1, 5) == 0


def test_neighbor_state_maps_numbers_and_english():
    assert machine._neighbor_state("5") == "可达"
    assert machine._neighbor_state("4") == "陈旧"
    assert machine._neighbor_state("6") == "永久"
    assert machine._neighbor_state("Reachable") == "可达"
    assert machine._neighbor_state("stale") == "陈旧"
    assert machine._neighbor_state("自定义") == "自定义"
    assert machine._neighbor_state(None) == ""


# ------------------------------------------------------------------ 卷
def test_volume_rows_normalize_sort_and_skip():
    rows = [
        {"DeviceID": "D:", "VolumeName": "数据", "FileSystem": "NTFS",
         "Size": 200, "FreeSpace": 50},
        {"drive": "C:", "label": "系统", "fs": "NTFS", "total": 100, "free": 100},
        {"DeviceID": "Z:", "Size": 0, "FreeSpace": 0},
        {"DeviceID": "E:", "Size": -5, "FreeSpace": 0},
    ]
    out = machine._volume_rows(rows)
    assert [item["drive"] for item in out] == ["C:", "D:"]
    assert out[0]["percent"] == 0
    assert out[0]["used"] == 0
    assert out[1]["used"] == 150
    assert out[1]["percent"] == 75
    assert out[1]["label"] == "数据"


def test_volume_rows_accepts_single_dict():
    out = machine._volume_rows({"drive": "C:", "total": 10, "free": 4})
    assert len(out) == 1 and out[0]["percent"] == 60


# ------------------------------------------------------------------ 硬件
def _hardware_payload():
    return {
        "os": {
            "caption": "Microsoft Windows 11 专业版",
            "version": "10.0.26200",
            "build": "26200",
            "arch": "64 位",
            "uptime_seconds": 3600,
            "boot_time": "2026-11-16 12:02:52",
        },
        "computer": {"manufacturer": "ASUS", "model": "B660M", "domain": "WORKGROUP",
                     "hostname": "PC"},
        "board": {"manufacturer": "ASUSTeK", "product": "PRIME", "serial": "SN1"},
        "cpu": [{"name": " i5-12600KF ", "cores": 10, "threads": 16,
                 "max_mhz": 3700, "load": 140}],
        "memory": {
            "total": 1000,
            "free": 250,
            "modules": [
                {"slot": "DIMM_A1", "size": 500, "speed": 3200, "manufacturer": "Kingston"},
                {"slot": "DIMM_A2", "size": 0, "speed": 3200, "manufacturer": "Kingston"},
            ],
        },
        "disks": [
            {"model": "Netac SSD", "size": 512, "media": "SSD", "interface": "SCSI", "status": "OK"},
            {"model": "", "size": 0, "media": "", "interface": "", "status": ""},
        ],
        "volumes": [{"DeviceID": "C:", "Size": 1000, "FreeSpace": 250}],
        "gpus": [
            {"name": "RTX 3060", "memory": 4096, "driver": "32.0"},
            {"name": "", "memory": 0, "driver": ""},
        ],
    }


def test_parse_hardware_fields():
    out = machine._parse_hardware(_hardware_payload())
    assert out["ok"] is True
    assert out["os"]["build"] == "26200"
    assert out["computer"]["hostname"] == "PC"
    assert out["cpu"][0]["name"] == "i5-12600KF"
    # LoadPercentage 越界要夹到 0-100
    assert out["cpu"][0]["load"] == 100
    assert out["memory"]["used"] == 750
    assert out["memory"]["percent"] == 75
    assert len(out["memory"]["modules"]) == 1  # 0 容量模块被丢弃
    assert [d["model"] for d in out["disks"]] == ["Netac SSD"]
    assert out["volumes"][0]["percent"] == 75
    assert [g["name"] for g in out["gpus"]] == ["RTX 3060"]
    assert "温度" in out["unsupported"]


def test_parse_hardware_clamps_free_above_total():
    payload = _hardware_payload()
    payload["memory"]["free"] = 5000
    out = machine._parse_hardware(payload)
    assert out["memory"]["free"] == 1000
    assert out["memory"]["used"] == 0


def test_parse_hardware_invalid_input():
    assert machine._parse_hardware(None)["ok"] is False
    assert machine._parse_hardware([])["ok"] is False


# ------------------------------------------------------------------ 网络
def _network_payload():
    return {
        "hostname": "PC",
        "adapters": [
            {"Name": "WLAN", "InterfaceDescription": "Intel AX101", "MacAddress": "aa-bb",
             "LinkSpeed": "0 bps", "Status": "Disconnected", "Virtual": False},
            {"Name": "以太网", "InterfaceDescription": "Realtek 2.5G", "MacAddress": "9c-8c",
             "LinkSpeed": "1 Gbps", "Status": "Up", "Virtual": False},
            {"Name": "vEthernet", "InterfaceDescription": "Hyper-V", "MacAddress": "00-15",
             "LinkSpeed": "10 Gbps", "Status": "Up", "Virtual": True},
        ],
        "config": [
            {"alias": "以太网",
             "ipv4": ["192.168.1.2/24"],
             "ipv6": ["fe80::1/64"],
             "gateway": ["192.168.1.1"],
             "dns": ["1.1.1.1", "1.1.1.1", ""],
             "dhcp": "Enabled"},
            {"Alias": "WLAN",
             "IPv4": ["169.254.1.1/16"],
             "IPv6": [],
             "Gateway": [],
             "DNS": [],
             "Dhcp": "Disabled"},
        ],
        "profiles": [{"name": "网络", "category": "Private", "ipv4": "Internet", "ipv6": "Internet"}],
        "neighbors": [
            {"IPAddress": "192.168.1.10", "LinkLayerAddress": "aa-bb-cc-dd-ee-01",
             "State": "5", "InterfaceAlias": "以太网"},
            {"IPAddress": "192.168.1.2", "LinkLayerAddress": "aa-bb-cc-dd-ee-02",
             "State": "4", "InterfaceAlias": "以太网"},
            {"IPAddress": "192.168.1.10", "LinkLayerAddress": "aa-bb-cc-dd-ee-01",
             "State": "5", "InterfaceAlias": "以太网"},
            {"IPAddress": "", "LinkLayerAddress": "aa-bb-cc-dd-ee-03", "State": "5"},
            {"IPAddress": "192.168.1.11", "LinkLayerAddress": "", "State": "5"},
        ],
        "wifi": {"ssid": "", "state": "disconnected"},
    }


def test_parse_network_adapters():
    out = machine._parse_network(_network_payload())
    assert out["ok"] is True
    names = [a["name"] for a in out["adapters"]]
    # 已连接优先、虚拟网卡靠后
    assert names == ["以太网", "vEthernet", "WLAN"]
    eth = out["adapters"][0]
    assert eth["description"] == "Realtek 2.5G"
    assert eth["ipv4"] == ["192.168.1.2/24"]
    assert eth["gateway"] == ["192.168.1.1"]
    assert eth["dns"] == ["1.1.1.1"]  # 去重 + 去空
    assert eth["dhcp"] is True
    wlan = out["adapters"][2]
    assert wlan["dhcp"] is False
    assert out["counts"] == {"total": 3, "up": 2}
    assert out["profiles"][0]["category"] == "Private"
    assert out["wifi"]["state"] == "disconnected"


def test_parse_network_neighbors_dedupe_and_sort():
    out = machine._parse_network(_network_payload())
    assert [n["ip"] for n in out["neighbors"]] == ["192.168.1.2", "192.168.1.10"]
    assert out["neighbors"][0]["state"] == "陈旧"
    assert out["neighbors"][1]["state"] == "可达"
    assert out["neighbors"][1]["mac"] == "AA-BB-CC-DD-EE-01"


def test_parse_network_invalid_input():
    assert machine._parse_network(None)["ok"] is False
    empty = machine._parse_network({})
    assert empty["ok"] is True
    assert empty["adapters"] == []
    assert empty["counts"] == {"total": 0, "up": 0}


# ------------------------------------------------------------------ overview 缓存
def test_overview_caches_success(monkeypatch):
    calls = {"hardware": 0, "network": 0}

    def fake_hardware():
        calls["hardware"] += 1
        return {"ok": True}

    def fake_network():
        calls["network"] += 1
        return {"ok": True}

    monkeypatch.setattr(machine, "_collect_hardware", fake_hardware)
    monkeypatch.setattr(machine, "_collect_network", fake_network)

    first = machine.overview()
    second = machine.overview()
    assert first["ok"] is True
    assert second is first
    assert calls == {"hardware": 1, "network": 1}

    machine.overview(force=True)
    assert calls == {"hardware": 2, "network": 2}


def test_overview_failure_is_cached_briefly(monkeypatch):
    calls = {"count": 0}

    def fake_hardware():
        calls["count"] += 1
        return {"ok": False, "error": "boom"}

    monkeypatch.setattr(machine, "_collect_hardware", fake_hardware)
    monkeypatch.setattr(machine, "_collect_network", lambda: {"ok": False})

    machine.overview()
    machine.overview()
    assert calls["count"] == 1

    # 失败缓存只有 5 秒：把时间戳前移后应重新采集
    machine._CACHE["at"] -= machine.FAIL_CACHE_SECONDS + 1
    machine.overview()
    assert calls["count"] == 2


def test_overview_partial_success(monkeypatch):
    monkeypatch.setattr(machine, "_collect_hardware", lambda: {"ok": True})
    monkeypatch.setattr(machine, "_collect_network", lambda: {"ok": False, "error": "net"})
    out = machine.overview(force=True)
    assert out["ok"] is True
    assert out["network"]["ok"] is False
    assert out["fetched_at"] > 0


# ------------------------------------------------------------------ metrics
def test_metrics_uses_native_when_available(monkeypatch):
    sample = {"ok": True, "cpu_load": 12, "memory": {"total": 1, "free": 0, "used": 1,
                                                     "percent": 100}, "volumes": [], "at": 1}
    monkeypatch.setattr(machine, "_metrics_native", lambda: sample)
    monkeypatch.setattr(machine, "_metrics_powershell",
                        lambda: pytest.fail("不应回退到 PowerShell"))
    assert machine.metrics() is sample


def test_metrics_falls_back_to_powershell(monkeypatch):
    payload = {
        "cpu_load": 30,
        "memory": {"total": 1000, "free": 400},
        "volumes": [{"drive": "C:", "total": 100, "free": 25}],
    }
    monkeypatch.setattr(machine, "_metrics_native", lambda: None)
    monkeypatch.setattr(machine, "run_ps", lambda *a, **k: json.dumps(payload))
    out = machine.metrics()
    assert out["ok"] is True
    assert out["cpu_load"] == 30
    assert out["memory"]["percent"] == 60
    assert out["volumes"][0]["percent"] == 75


def test_metrics_powershell_failure(monkeypatch):
    monkeypatch.setattr(machine, "_metrics_native", lambda: None)
    monkeypatch.setattr(machine, "run_ps", lambda *a, **k: "[采集失败] timeout")
    assert machine.metrics()["ok"] is False

# ------------------------------------------------------------------ 统一快照 / ETag
def test_overview_has_snapshot_fields_and_etag(monkeypatch):
    monkeypatch.setattr(machine, "_collect_hardware", lambda: {"ok": True})
    monkeypatch.setattr(machine, "_collect_network", lambda: {"ok": True})

    first = machine.overview(force=True)
    assert first["collected_at"] > 0
    assert first["ttl"] == machine.CACHE_SECONDS
    assert first["source"] == "cim+netip"
    assert first["etag"].startswith('W/"')

    second = machine.overview(force=True)
    assert second["etag"] == first["etag"]


def test_overview_etag_changes_with_content(monkeypatch):
    state = {"mark": "a"}
    monkeypatch.setattr(machine, "_collect_hardware",
                        lambda: {"ok": True, "mark": state["mark"]})
    monkeypatch.setattr(machine, "_collect_network", lambda: {"ok": True})

    first = machine.overview(force=True)
    state["mark"] = "b"
    second = machine.overview(force=True)
    assert first["etag"] != second["etag"]


def test_etag_is_stable_for_reordered_dict():
    a = machine._etag({"a": 1, "b": 2})
    b = machine._etag({"b": 2, "a": 1})
    assert a == b


# ------------------------------------------------------------------ 打印占用
def test_parse_print_status_ports_and_jobs():
    out = machine._parse_print_status({
        "spooler": {"status": "Running", "start": "Automatic"},
        "job_count": 2,
        "jobs": [{"PrinterName": "HP", "Id": 3, "DocumentName": "a.docx",
                  "JobStatus": "Printing", "Size": 100}],
        "last_events": [{"time": "2026-11-19 10:00:00", "id": 1,
                         "level": "Error", "message": "失败"}],
        "listening_ports": [{"LocalPort": 445, "LocalAddress": "0.0.0.0"},
                            {"LocalPort": 9100, "LocalAddress": "0.0.0.0"}],
    })
    assert out["ok"] is True
    assert out["spooler"]["status"] == "Running"
    assert out["job_count"] == 2
    assert out["jobs"][0]["document"] == "a.docx"
    assert out["recent_events"][0]["level"] == "Error"
    assert out["ports"]["445"] is True
    assert out["ports"]["9100"] is True
    assert out["ports"]["631"] is False
    assert out["ports"]["135"] is False


def test_parse_print_status_invalid():
    out = machine._parse_print_status(None)
    assert out["ok"] is False
    assert out["ports"] == {}


def test_print_status_caches(monkeypatch):
    calls = {"count": 0}

    def fake():
        calls["count"] += 1
        return {"ok": True, "job_count": calls["count"], "ports": {}}

    monkeypatch.setattr(machine, "_collect_print_status", fake)
    first = machine.print_status()
    second = machine.print_status()
    assert first is second
    assert calls["count"] == 1

    machine.print_status(force=True)
    assert calls["count"] == 2


def test_metrics_includes_print_and_etag(monkeypatch):
    monkeypatch.setattr(machine, "_metrics_native", lambda: {
        "ok": True, "cpu_load": 10,
        "memory": {"total": 1, "free": 0, "used": 1, "percent": 100},
        "volumes": [], "at": 1,
    })
    monkeypatch.setattr(machine, "print_status", lambda: {"ok": True, "job_count": 0})

    out = machine.metrics()
    assert out["print"]["job_count"] == 0
    assert out["ttl"] == machine.METRICS_TTL
    assert out["source"] == "win32"
    assert out["etag"].startswith('W/"')
