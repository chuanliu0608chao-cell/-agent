# -*- coding: utf-8 -*-
"""unc / bsod / event_ai 纯逻辑测试（网络与 Windows API 调用打桩）。"""
import os
import struct
import tempfile
import time

import pytest

from core import unc, bsod, event_ai


# ── unc ─────────────────────────────────────────────

def test_unc_safe_arg_empty():
    with pytest.raises(ValueError, match="主机名 不能为空"):
        unc._safe_arg("", "主机名")
    with pytest.raises(ValueError):
        unc._safe_arg("   ", "主机名")


def test_unc_safe_arg_injection():
    for bad in ("host; rm x", "ho'st", "a\"b", "a|b", "a$b", "`x", "a\r\nb"):
        with pytest.raises(ValueError, match="非法字符"):
            unc._safe_arg(bad, "字段")


def test_unc_safe_arg_ok():
    assert unc._safe_arg("  printer-srv01  ", "主机名") == "printer-srv01"
    assert unc._safe_arg("a.b-c_d e", "共享名") == "a.b-c_d e"


def test_unc_map_rejects_bad_args(monkeypatch):
    for kwargs in (
        dict(host="h;drop", share="s", driver="d", printer_name="p"),
        dict(host="h", share="", driver="d", printer_name="p"),
        dict(host="h", share="s", driver="d|e", printer_name="p"),
        dict(host="h", share="s", driver="d", printer_name="`p`"),
    ):
        result = unc.map_unc(**kwargs)
        assert result["ok"] is False
        assert result["error"]


def test_unc_map_success(monkeypatch):
    calls = []

    def fake_run_ps(cmd):
        calls.append(cmd)
        return "端口创建成功" if "PrinterPort" in cmd else "打印机创建成功"

    monkeypatch.setattr(unc, "run_ps", fake_run_ps)
    monkeypatch.setattr(unc, "create_snapshot", lambda label: ("snap-1", "/tmp/x"))

    result = unc.map_unc("printer-srv01", "HP-Laser", "HP LaserJet P1100", "HP-Laser-Jet")
    assert result["ok"] is True
    assert result["unc_path"] == "\\\\printer-srv01\\HP-Laser"
    assert result["snapshot_id"] == "snap-1"
    assert result["message"] == "映射完成"
    assert len(calls) == 2
    # 消毒后的路径进入命令
    assert "\\\\printer-srv01\\HP-Laser" in calls[0]
    assert "HP-Laser-Jet" in calls[1]


def test_unc_map_partial_failure(monkeypatch):
    monkeypatch.setattr(unc, "run_ps", lambda cmd: "端口创建成功" if "PrinterPort" in cmd else "打印机创建失败")
    monkeypatch.setattr(unc, "create_snapshot", lambda label: ("snap-1", "/tmp/x"))
    result = unc.map_unc("h", "s", "d", "p")
    assert result["ok"] is False
    assert "未完全成功" in result["message"]


def test_unc_map_snapshot_failure_not_fatal(monkeypatch):
    def boom(label):
        raise RuntimeError("no admin")

    monkeypatch.setattr(unc, "run_ps", lambda cmd: "成功")
    monkeypatch.setattr(unc, "create_snapshot", boom)
    result = unc.map_unc("h", "s", "d", "p")
    assert result["ok"] is True
    assert result["snapshot_id"] is None


# ── bsod ─────────────────────────────────────────────

def test_bsod_hint_known():
    info = bsod._hint(0xA)
    assert info["name"] == "IRQL_NOT_LESS_OR_EQUAL"
    assert info["hint"]


def test_bsod_hint_unknown():
    info = bsod._hint(0xFFFF)
    assert info["name"] == "UNKNOWN_BUGCHECK"


@pytest.mark.parametrize("name,expected", [
    ("\\Device\\Driver\\ntoskrnl.exe", "ntoskrnl.exe"),
    ("C:\\Windows\\System32\\drivers\\netio.sys", "netio.sys"),
    ("  ntfs.sys  ", "ntfs.sys"),
    ("", ""),
    (None, ""),
])
def test_bsod_module_basename(name, expected):
    assert bsod._module_basename(name) == expected


def test_bsod_pagedump_header_du64():
    head = bytearray(0x60)
    head[4:8] = b"DU64"
    struct.pack_into("<I", head, 0x38, 0xD1)
    params = [0x1, 0x2, 0x3, 0x4]
    for i, p in enumerate(params):
        struct.pack_into("<Q", head, 0x40 + i * 8, p)
    with tempfile.NamedTemporaryFile(suffix=".dmp", delete=False) as f:
        f.write(bytes(head))
        path = f.name
    try:
        info = bsod._pagedump_header(path)
        assert info["valid"] == "DU64"
        assert info["code"] == 0xD1
        assert info["params"] == params
    finally:
        os.unlink(path)


def test_bsod_pagedump_header_page():
    head = bytearray(0x60)
    head[4:8] = b"PAGE"
    struct.pack_into("<I", head, 0x28, 0x7E)
    params = [0x11, 0x22, 0x33, 0x44]
    for i, p in enumerate(params):
        struct.pack_into("<I", head, 0x30 + i * 4, p)
    with tempfile.NamedTemporaryFile(suffix=".dmp", delete=False) as f:
        f.write(bytes(head))
        path = f.name
    try:
        info = bsod._pagedump_header(path)
        assert info["valid"] == "PAGE"
        assert info["code"] == 0x7E
        assert info["params"] == params
    finally:
        os.unlink(path)


def test_bsod_list_dumps_from_tmpdir(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        dump_dir = os.path.join(tmp, "minidump")
        os.makedirs(dump_dir)
        for i in range(3):
            p = os.path.join(dump_dir, f"120{i}12000000{i}.dmp")
            with open(p, "wb") as f:
                f.write(b"\x00" * 2048)
        # MEMORY.DMP 与 Minidump 目录分离：Windows 下 *.dmp 大小写不敏感，
        # 同目录会被 glob 重复命中
        mem = os.path.join(tmp, "MEMORY.DMP")
        with open(mem, "wb") as f:
            f.write(b"\x00" * 4096)
        monkeypatch.setattr(bsod, "DUMP_DIR", dump_dir)
        monkeypatch.setattr(bsod, "MEMORY_DUMP", mem)
        items = bsod.list_dumps()
        kinds = [it["kind"] for it in items]
        assert kinds.count("minidump") == 3
        assert kinds.count("memory") == 1
        assert all(it["size_mb"] >= 0 for it in items)


def test_bsod_list_dumps_missing_dir(monkeypatch):
    def boom(pattern):
        raise RuntimeError("access denied")

    monkeypatch.setattr(bsod.glob, "glob", boom)
    items = bsod.list_dumps()
    assert items and "error" in items[0]


# ── event_ai ─────────────────────────────────────────────

@pytest.mark.parametrize("raw,expected", [
    ('{"a": 1}', {"a": 1}),
    ('[1, 2, 3]', [1, 2, 3]),
    ("", None),
    ("[采集失败] xxx", None),
    ("not-json", None),
])
def test_event_ai_json(raw, expected):
    assert event_ai._json(raw) == expected


def _evt(provider, id, ts, message="m", level="Warning"):
    return {"provider": provider, "id": id, "time": ts, "message": message, "level": level}


def test_event_ai_aggregate_counts_and_order():
    events = [
        _evt("Svc", 7036, "2026-12-01 10:00", "a"),
        _evt("Svc", 7036, "2026-12-02 09:00", "b"),
        _evt("Svc", 7036, "2026-12-03 08:00", "c"),
        _evt("W32", 1001, "2026-12-03 09:00", "x"),
    ]
    rows = event_ai.aggregate_events(events)
    assert rows[0]["provider"] == "Svc"
    assert rows[0]["id"] == 7036
    assert rows[0]["count"] == 3
    assert rows[0]["last"] == "2026-12-03 08:00"
    assert rows[1]["count"] == 1


def test_event_ai_aggregate_samples_capped():
    events = [_evt("P", 1, f"t{i}", message=f"m{i}") for i in range(6)]
    rows = event_ai.aggregate_events(events)
    assert rows[0]["count"] == 6
    assert len(rows[0]["samples"]) == 3
    assert rows[0]["samples"] == ["m0", "m1", "m2"]


def test_event_ai_aggregate_dedup_samples():
    events = [_evt("P", 1, "t0", message="same"), _evt("P", 1, "t1", message="same"),
             _evt("P", 1, "t2", message="other")]
    rows = event_ai.aggregate_events(events)
    assert rows[0]["samples"] == ["same", "other"]


def test_event_ai_aggregate_limit():
    events = [_evt(f"P{i}", 1, "t", message="") for i in range(30)]
    rows = event_ai.aggregate_events(events, limit=10)
    assert len(rows) == 10


def test_event_ai_aggregate_defaults():
    rows = event_ai.aggregate_events([{"foo": "bar"}])
    assert rows[0]["provider"] == ""
    assert rows[0]["id"] == 0
    assert rows[0]["level"] == ""
    assert rows[0]["samples"] == []
