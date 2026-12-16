# -*- coding: utf-8 -*-
"""配置变更审计的测试。

底线只有一条：**凭据值绝不进审计文件**。
其次：敏感开关的变更必须被识别出来；没有变更时不写记录。

只断言布尔与键名，不把任何凭据内容打进测试输出。
"""
import json

import pytest

import config as app_config
from core import config_audit as ca


@pytest.fixture()
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.setattr(app_config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(app_config, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(ca, "AUDIT_FILE", tmp_path / "logs" / "config_audit.jsonl")
    return tmp_path


# ── diff ──────────────────────────────────────────────────

def test_diff_reports_changed_keys():
    rows = ca.diff({"a": {"b": 1}}, {"a": {"b": 2}})
    assert len(rows) == 1
    assert rows[0]["key"] == "a.b"
    assert rows[0]["change"] == "changed"


def test_diff_reports_added_and_removed():
    rows = ca.diff({"a": 1}, {"b": 2})
    kinds = {row["key"]: row["change"] for row in rows}
    assert kinds == {"a": "removed", "b": "added"}


def test_diff_empty_when_identical():
    assert ca.diff({"a": {"b": [1, 2]}}, {"a": {"b": [1, 2]}}) == []


# ── 凭据绝不落盘 ──────────────────────────────────────────

def test_secret_values_never_recorded():
    """凭据类键只记 changed，不记新旧值——这是审计能安全存在的前提。"""
    for key in ("api_key", "api_key_enc", "token", "password", "pw_hash"):
        rows = ca.diff({"s": {key: "BEFORE-SECRET"}}, {"s": {key: "AFTER-SECRET"}})
        assert rows, key
        row = rows[0]
        assert row["change"] == "changed"
        assert "old" not in row, "{} 的旧值被记了".format(key)
        assert "new" not in row, "{} 的新值被记了".format(key)
        blob = json.dumps(row, ensure_ascii=False)
        assert "BEFORE-SECRET" not in blob
        assert "AFTER-SECRET" not in blob


def test_non_whitelisted_keys_record_no_values():
    """不在白名单里的键同样只记 changed，避免把任意内容写进审计。"""
    rows = ca.diff({"custom": {"payload": "内部细节"}}, {"custom": {"payload": "新的细节"}})
    assert rows[0].get("old") is None
    assert rows[0].get("new") is None


def test_whitelisted_keys_do_record_values():
    rows = ca.diff({"ai": {"mode": "offline"}}, {"ai": {"mode": "cloud"}})
    assert rows[0]["old"] == "offline"
    assert rows[0]["new"] == "cloud"


def test_long_values_are_truncated():
    rows = ca.diff({"ai": {"base_url": "a" * 500}}, {"ai": {"base_url": "b" * 500}})
    assert len(rows[0]["new"]) <= 120


# ── 敏感开关 ──────────────────────────────────────────────

def test_sensitive_switches_detected():
    rows = ca.diff({"shell_exec": {"enabled": False}}, {"shell_exec": {"enabled": True}})
    assert ca.sensitive_changes(rows) == ["shell_exec.enabled"]


def test_sensitive_includes_update_and_upload():
    rows = ca.diff(
        {"update": {"manifest_url": "", "allow_insecure": False},
         "file_server": {"allow_upload": False}},
        {"update": {"manifest_url": "https://x/m.json", "allow_insecure": True},
         "file_server": {"allow_upload": True}},
    )
    found = set(ca.sensitive_changes(rows))
    assert "update.manifest_url" in found
    assert "update.allow_insecure" in found
    assert "file_server.allow_upload" in found


def test_ordinary_change_is_not_flagged():
    rows = ca.diff({"role": "unknown"}, {"role": "printer_host"})
    assert ca.sensitive_changes(rows) == []


# ── 写盘 ──────────────────────────────────────────────────

def test_record_writes_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(ca, "AUDIT_FILE", tmp_path / "config_audit.jsonl")
    entry = ca.record({"shell_exec": {"enabled": False}},
                      {"shell_exec": {"enabled": True}}, source="test")
    assert entry["count"] == 1
    assert entry["source"] == "test"
    rows = ca.read(10)["items"]
    assert len(rows) == 1
    assert rows[0]["changes"][0]["key"] == "shell_exec.enabled"


def test_record_skips_when_no_change(tmp_path, monkeypatch):
    monkeypatch.setattr(ca, "AUDIT_FILE", tmp_path / "config_audit.jsonl")
    assert ca.record({"a": 1}, {"a": 1}) == {}
    assert not (tmp_path / "config_audit.jsonl").exists()


def test_record_swallows_failures(tmp_path, monkeypatch):
    """审计写不进去不能拖垮配置保存。"""
    monkeypatch.setattr(ca, "AUDIT_FILE", tmp_path / "no_such_dir" / "x" / "a.jsonl")

    def boom(*_a, **_k):
        raise OSError("磁盘满了")

    monkeypatch.setattr(ca, "_rotate", boom)
    assert ca.record({"a": 1}, {"a": 2}) == {}


def test_read_handles_missing_and_corrupt(tmp_path, monkeypatch):
    monkeypatch.setattr(ca, "AUDIT_FILE", tmp_path / "absent.jsonl")
    assert ca.read(10) == {"ok": True, "path": str(tmp_path / "absent.jsonl"), "items": []}

    broken = tmp_path / "broken.jsonl"
    broken.write_text("not json\n\n{}\n", encoding="utf-8")
    monkeypatch.setattr(ca, "AUDIT_FILE", broken)
    assert ca.read(10)["items"] == [{}]


# ── 与 save_config 集成 ───────────────────────────────────

def test_save_config_records_change(isolated_config):
    app_config.load_config()  # 先落一份默认配置
    cfg = app_config.load_config()
    cfg["shell_exec"] = {"enabled": True}
    app_config.save_config(cfg)

    rows = ca.read(10)["items"]
    keys = {row["key"] for item in rows for row in item.get("changes", [])}
    assert "shell_exec.enabled" in keys


def test_save_config_records_nothing_when_unchanged(isolated_config):
    app_config.load_config()
    before = ca.read(50)["items"]
    app_config.save_config(app_config.load_config())
    after = ca.read(50)["items"]
    assert len(after) == len(before)


def test_saved_api_key_never_reaches_audit(isolated_config):
    """端到端：存一个 key，审计文件里不能出现它，也不能出现密文。"""
    probe = "sk-audit-probe-" + "z" * 16
    app_config.set_ai_config({"mode": "cloud", "api_key": probe, "model": "m"})

    text = ca.AUDIT_FILE.read_text(encoding="utf-8") if ca.AUDIT_FILE.exists() else ""
    assert probe not in text
    assert "dpapi:" not in text
