# -*- coding: utf-8 -*-
"""提权审计与失败兜底（不真正拉 UAC）。"""
import subprocess

import pytest

import core.elevation as elevation


def test_failure_has_reason_and_fallback():
    result = elevation._failure("uac_denied", "被拒绝", "Add-Printer")
    assert result["ok"] is False
    assert result["reason_code"] == "uac_denied"
    assert result["reason_label"]
    assert any(item["id"] == "retry_current_user" for item in result["fallback"])
    assert result["manual_command"] == "Add-Printer"


def test_decorate_failure_keeps_original_fields():
    result = elevation._decorate_failure({"ok": False, "error": "x", "_launched": True})
    assert result["reason_code"] == "unknown"
    assert result["_launched"] is True
    assert result["fallback"]


def test_decorate_success_untouched():
    original = {"ok": True, "message": "done"}
    assert elevation._decorate_failure(original) is original


def test_command_digest_does_not_leak_command():
    digest = elevation._command_digest("New-Item -Path C:\\secret")
    assert len(digest) == 12
    assert "secret" not in digest


def test_audit_roundtrip_is_newest_first(tmp_path, monkeypatch):
    audit = tmp_path / "elevation_audit.jsonl"
    monkeypatch.setattr(elevation, "AUDIT_FILE", audit)
    monkeypatch.setattr(elevation, "_current_user", lambda: "tester")
    monkeypatch.setattr(elevation, "is_admin", lambda: False)

    elevation._audit("restart_spooler", "启动 Print Spooler", True,
                     detail="Running", mode="uac")
    elevation._audit("unc_map", r"\\10.0.0.1\HP", False,
                     error="timeout", reason_code="timeout")

    items = elevation.list_audit(10)["items"]
    assert len(items) == 2
    assert items[0]["action"] == "unc_map"
    assert items[1]["ok"] is True
    assert items[1]["user"] == "tester"
    text = audit.read_text(encoding="utf-8")
    assert "password" not in text.lower()


def test_list_audit_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(elevation, "AUDIT_FILE", tmp_path / "none.jsonl")
    result = elevation.list_audit()
    assert result["ok"] is True and result["items"] == []


def test_launch_helper_uac_denied(monkeypatch):
    class Done:
        returncode = 1

    monkeypatch.setattr(elevation.subprocess, "run", lambda *a, **k: Done())
    result = elevation._launch_helper("--action x")
    assert result["ok"] is False
    assert result["reason_code"] == "uac_denied"
    assert result["fallback"]


def test_launch_helper_timeout(monkeypatch):
    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="x", timeout=1)

    monkeypatch.setattr(elevation.subprocess, "run", boom)
    result = elevation._launch_helper("--action x")
    assert result["reason_code"] == "timeout"


def test_run_elevated_action_audits_local_execution(tmp_path, monkeypatch):
    audit = tmp_path / "audit.jsonl"
    monkeypatch.setattr(elevation, "AUDIT_FILE", audit)
    monkeypatch.setattr(elevation, "is_admin", lambda: True)
    monkeypatch.setattr(elevation, "_current_user", lambda: "tester")
    action = {
        "id": "restart_spooler",
        "name": "重启 Spooler",
        "command": "Restart-Service Spooler",
        "requires_elevation": True,
    }
    monkeypatch.setattr(elevation, "get_action_by_id", lambda aid: action)

    import elevated_helper
    monkeypatch.setattr(elevated_helper, "execute_action",
                        lambda aid: {"ok": True, "verify": "Running"})

    result = elevation.run_elevated_action("restart_spooler")
    assert result["ok"] is True
    items = elevation.list_audit(5)["items"]
    assert items[0]["action"] == "restart_spooler"
    assert items[0]["mode"] == "local"
    assert items[0]["detail"] == "Running"
    assert items[0]["admin"] is True


def test_run_elevated_action_unknown_action_does_not_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(elevation, "AUDIT_FILE", tmp_path / "audit.jsonl")
    monkeypatch.setattr(elevation, "get_action_by_id", lambda aid: None)
    result = elevation.run_elevated_action("missing")
    assert result["ok"] is False
    assert not (tmp_path / "audit.jsonl").exists()