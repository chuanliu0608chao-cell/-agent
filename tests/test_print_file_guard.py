# -*- coding: utf-8 -*-
"""打印服务文件替换/还原的 3 项防护测试（第一阶段 P0-2 收尾）：
(1) 替换前 .bak SHA-256 完整性校验；(2) 还原后内容级哈希核对；
(3) 备份缺失 / 校验失败时经 fail_marker 显式失败，不宣称成功。
纯逻辑测试：build_tool_payload 只组命令，execute_payload 的 run_ps 打桩。
"""
from core import toolbox


def _payload(tool_id, params):
    payload = toolbox.build_tool_payload(tool_id, params)
    assert payload is not None, tool_id
    return payload


def test_replace_has_backup_hash_guard():
    """替换命令必须先校验 .bak 与目标文件哈希一致，失败即中止。"""
    payload = _payload("replace_print_service_file", {
        "source": r"D:\trusted\spoolsv.exe", "target": "spoolsv.exe"})
    cmd = payload["command"]
    assert "Get-FileHash $bak" in cmd
    assert "BACKUP_VERIFY_FAIL" in cmd
    assert "ALREADY_SAME" in cmd  # 源与目标相同视为无需替换（信息性）
    assert "REPLACED" in cmd
    assert payload["fail_marker"] == ("SOURCE_MISSING", "TARGET_MISSING", "BACKUP_VERIFY_FAIL")


def test_replace_rejects_non_whitelist_target():
    import pytest
    with pytest.raises(ValueError):
        toolbox.build_tool_payload("replace_print_service_file", {
            "source": r"D:\x\evil.exe", "target": "cmd.exe"})


def test_restore_has_content_verification():
    """还原命令在复制后对 $dst 与 $bak 做哈希比对。"""
    payload = _payload("restore_print_service_file", {"target": "spoolsv.exe"})
    cmd = payload["command"]
    assert "Get-FileHash $dst" in cmd
    assert "Get-FileHash $bak.FullName" in cmd
    assert "RESTORED_FROM" in cmd and "VERIFIED" in cmd
    assert "RESTORE_MISMATCH" in cmd
    assert payload["fail_marker"] == ("NO_BACKUP", "RESTORE_MISMATCH")


def test_restore_no_backup_fails_explicitly(monkeypatch):
    """备份缺失时 execute_payload 必须返回失败，不得宣称成功。"""
    import elevated_helper

    monkeypatch.setattr(elevated_helper, "run_ps", lambda c, timeout=30: "NO_BACKUP")
    monkeypatch.setattr(elevated_helper, "create_snapshot", lambda reason: ("s", "ok"))
    payload = _payload("restore_print_service_file", {"target": "spoolsv.exe"})
    result = elevated_helper.execute_payload(payload)
    assert result["ok"] is False
    assert "NO_BACKUP" in result["error"]


def test_restore_mismatch_fails_explicitly(monkeypatch):
    """还原后内容不一致同样显式失败。"""
    import elevated_helper

    monkeypatch.setattr(elevated_helper, "run_ps",
                        lambda c, timeout=30: "RESTORE_MISMATCH spoolsv.exe.bak_x")
    monkeypatch.setattr(elevated_helper, "create_snapshot", lambda reason: ("s", "ok"))
    payload = _payload("restore_print_service_file", {"target": "spoolsv.exe"})
    result = elevated_helper.execute_payload(payload)
    assert result["ok"] is False
    assert "RESTORE_MISMATCH" in result["error"]


def test_restore_verified_reports_success(monkeypatch):
    """哈希核对通过时正常返回成功。"""
    import elevated_helper

    monkeypatch.setattr(elevated_helper, "run_ps",
                        lambda c, timeout=30: "RESTORED_FROM spoolsv.exe.bak_x VERIFIED")
    monkeypatch.setattr(elevated_helper, "create_snapshot", lambda reason: ("s", "ok"))
    payload = _payload("restore_print_service_file", {"target": "spoolsv.exe"})
    result = elevated_helper.execute_payload(payload)
    assert result["ok"] is True
    assert "VERIFIED" in result["result"]


def test_fail_marker_does_not_affect_normal_payloads(monkeypatch):
    """无 fail_marker 的普通 payload 行为不变。"""
    import elevated_helper

    monkeypatch.setattr(elevated_helper, "run_ps", lambda c, timeout=30: "DELETE_OK ok")
    monkeypatch.setattr(elevated_helper, "create_snapshot", lambda reason: ("s", "ok"))
    payload = _payload("remove_print_driver_package", {"published": "oem42.inf"})
    assert "fail_marker" not in payload
    result = elevated_helper.execute_payload(payload)
    assert result["ok"] is True
