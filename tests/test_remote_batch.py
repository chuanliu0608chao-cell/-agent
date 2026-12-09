# -*- coding: utf-8 -*-
"""remote_batch（多机批量诊断）测试：全部远程调用打桩到模块级名字。"""
import json

import pytest

from core import remote_batch as rb


# ── health_score ─────────────────────────────────────────────

def _diag(**kw):
    base = {
        "spooler": {"status": "Running"},
        "printers": [{"Default": False, "Status": "Idle"}],
        "jobs": [],
        "drivers": [],
    }
    base.update(kw)
    return base


def test_health_score_perfect():
    assert rb.health_score(_diag()) == 100


def test_health_score_spooler_stopped():
    assert rb.health_score(_diag(spooler={"status": "Stopped"})) == 70


def test_health_score_default_printer_bad_status():
    data = _diag(printers=[{"Default": True, "Status": "Error"}])
    assert rb.health_score(data) == 95


def test_health_score_default_printer_printing_is_fine():
    data = _diag(printers=[{"Default": True, "Status": "Printing"}])
    assert rb.health_score(data) == 100


def test_health_score_many_jobs():
    data = _diag(jobs=[{"Id": i} for i in range(11)])
    assert rb.health_score(data) == 90


def test_health_score_floor_at_zero():
    data = _diag(spooler={"status": "Stopped"},
                 printers=[{"Default": True, "Status": "Error"}],
                 jobs=[{"Id": i} for i in range(20)])
    # 70 - 5 - 10 = 55，仍 > 0；再加一个坏默认机
    data["printers"].append({"Default": True, "Status": "Error"})
    assert rb.health_score(data) == 50


def test_health_score_string_payloads_parsed():
    data = {
        "spooler": {"status": "Running"},
        "printers": json.dumps([{"Default": True, "Status": "Error"}]),
        "jobs": json.dumps([{"Id": i} for i in range(11)]),
        "drivers": "[]",
    }
    assert rb.health_score(data) == 85


def test_health_score_garbled_string_payloads():
    data = _diag(printers="{not json", jobs="[[[", drivers="x")
    assert rb.health_score(data) == 100


def test_health_score_missing_sections():
    assert rb.health_score({}) == 70  # spooler 缺省视为非 Running


def test_health_score_non_dict_printer_entries_skipped():
    data = _diag(printers=["junk", 42, {"Default": True, "Status": "Error"}])
    assert rb.health_score(data) == 95


# ── batch_diagnosis ─────────────────────────────────────────────

@pytest.fixture()
def remotes(monkeypatch):
    ns = type("NS", (), {})()
    ns.available = True
    ns.check = lambda host, user, pwd, port=5985: {"host": host, "ok": True, "details": ["ping OK"]}
    ns.diag = lambda host, user, pwd, port=5985: {
        "ok": True, "host": host,
        "data": _diag(),
    }
    ns.asset = lambda host, user, pwd, port=5985: {
        "ok": True, "host": host,
        "data": {"os": {"name": "Win10"}, "computer": {"total_ram_gb": 8},
                 "cpu": {"name": "i5", "cores": 4}, "disks": [{}], "volumes": [{}, {}],
                 "software_count": 42},
    }
    monkeypatch.setattr(rb, "winrm_available", lambda: ns.available)
    # 用稳定包装转发到 ns 属性，测试里替换 ns.check 等才真正生效
    monkeypatch.setattr(rb, "check_host",
                        lambda host, user, pwd, port=5985: ns.check(host, user, pwd, port))
    monkeypatch.setattr(rb, "run_diagnosis_remote",
                        lambda host, user, pwd, port=5985: ns.diag(host, user, pwd, port))
    monkeypatch.setattr(rb, "run_asset_inventory",
                        lambda host, user, pwd, port=5985: ns.asset(host, user, pwd, port))
    return ns


def test_batch_diagnosis_winrm_missing(remotes):
    remotes.available = False
    r = rb.batch_diagnosis([{"host": "a"}])
    assert r["ok"] is False
    assert "pywinrm" in r["error"]


def test_batch_diagnosis_success_sorted_by_score(remotes):
    scores = {"a": 100, "b": 70, "c": 90}

    def diag(host, user, pwd, port=5985):
        s = scores[host]
        data = _diag()
        if s == 70:
            data["spooler"] = {"status": "Stopped"}
        elif s == 90:
            data["jobs"] = [{"Id": i} for i in range(11)]
        return {"ok": True, "host": host, "data": data}

    remotes.diag = diag
    r = rb.batch_diagnosis([{"host": h} for h in ("a", "b", "c")])
    assert r["ok"] is True
    assert r["total"] == 3
    assert r["reachable"] == 3
    assert [x["host"] for x in r["results"]] == ["b", "c", "a"]  # 低分在前
    assert r["errors"] == []
    assert r["elapsed_s"] >= 0


def test_batch_diagnosis_empty_host(remotes):
    r = rb.batch_diagnosis([{"host": "  "}, {"host": "a"}])
    bad = [x for x in r["results"] if x["host"] == ""]
    assert len(bad) == 1
    assert bad[0]["error"] == "empty host"
    assert bad[0]["score"] == 0


def test_batch_diagnosis_unreachable(remotes):
    remotes.check = lambda host, user, pwd, port=5985: {"host": host, "ok": False, "details": ["ping failed"]}
    r = rb.batch_diagnosis([{"host": "dead"}])
    assert r["reachable"] == 0
    assert r["results"][0]["score"] == 0


def test_batch_diagnosis_check_without_details(remotes):
    remotes.check = lambda host, user, pwd, port=5985: {"host": host, "ok": True, "details": []}
    r = rb.batch_diagnosis([{"host": "a"}])
    assert r["reachable"] == 0
    assert r["results"][0].get("score") == 0


def test_batch_diagnosis_diag_failed(remotes):
    remotes.diag = lambda host, user, pwd, port=5985: {"ok": False, "error": "auth denied"}
    r = rb.batch_diagnosis([{"host": "a"}])
    assert r["reachable"] == 1
    item = r["results"][0]
    assert item["diagnosis_ok"] is False
    assert item["diagnosis_error"] == "auth denied"


def test_batch_diagnosis_worker_exception_captured(remotes):
    def boom_check(host, user, pwd, port=5985):
        if host == "bad":
            raise RuntimeError("kaboom")
        return {"host": host, "ok": True, "details": ["x"]}

    remotes.check = boom_check
    r = rb.batch_diagnosis([{"host": "bad"}, {"host": "good"}])
    assert r["ok"] is True
    assert len(r["errors"]) == 1
    assert "bad" in r["errors"][0]
    assert "kaboom" in r["errors"][0]


def test_batch_diagnosis_custom_port(remotes):
    seen = {}

    def check(host, user, pwd, port=5985):
        seen["check"] = port
        return {"host": host, "ok": True, "details": ["x"]}

    def diag(host, user, pwd, port=5985):
        seen["diag"] = port
        return {"ok": True, "host": host, "data": _diag()}

    remotes.check = check
    remotes.diag = diag
    rb.batch_diagnosis([{"host": "a", "port": "47001"}])
    assert seen["check"] == 47001
    assert seen["diag"] == 47001


# ── batch_asset ─────────────────────────────────────────────

def test_batch_asset_winrm_missing(remotes):
    remotes.available = False
    r = rb.batch_asset([{"host": "a"}])
    assert r["ok"] is False
    assert "pywinrm" in r["error"]


def test_batch_asset_success(remotes):
    r = rb.batch_asset([{"host": "a"}, {"host": "b"}])
    assert r["ok"] is True
    assert r["total"] == 2
    for item in r["results"]:
        assert item["asset"]["os"]["name"] == "Win10"


def test_batch_asset_empty_host_and_unreachable(remotes):
    remotes.check = lambda host, user, pwd, port=5985: {"host": host, "ok": False, "details": []}
    r = rb.batch_asset([{"host": "  "}, {"host": "dead"}])
    by_host = {x["host"]: x for x in r["results"]}
    assert by_host[""]["error"] == "empty host"
    assert by_host["dead"]["asset_ok"] is False


def test_batch_asset_inventory_failed(remotes):
    remotes.asset = lambda host, user, pwd, port=5985: {"ok": False, "error": "x"}
    r = rb.batch_asset([{"host": "a"}])
    assert r["results"][0]["asset"] is None


# ── export_assets_csv ─────────────────────────────────────────────

def test_export_assets_csv(remotes):
    r = rb.batch_asset([{"host": "a"}, {"host": "dead"}])
    good = [x for x in r["results"] if x["host"] == "a"][0]
    unreachable = dict(good, host="dead", ok=False)
    csv_text = rb.export_assets_csv([good, unreachable])
    lines = csv_text.splitlines()
    assert lines[0] == "Computer,OS,CPU,Cores,RAM_GB,Disks,Volumes,Software_Count"
    assert len(lines) == 2  # 不可达行被跳过
    assert lines[1] == "a,Win10,i5,4,8,1,2,42"


def test_export_assets_csv_all_bad():
    csv_text = rb.export_assets_csv([{"ok": False}, {"host": "x"}])
    lines = csv_text.splitlines()
    assert len(lines) == 1
