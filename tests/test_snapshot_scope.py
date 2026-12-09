# -*- coding: utf-8 -*-
"""快照备份范围扩展测试（第一阶段 P0-2）：
SMB 共享清单、驱动包清单、打印服务文件 SHA-256 基线，以及恢复时的重建与内容级校验。
纯逻辑测试：不执行真实 PowerShell（run_ps 打桩）。
"""
import json

from core import snapshot


SMB_JSON = json.dumps([
    {"Name": "scan", "Path": "D:\\scan", "Description": "扫描共享",
     "Access": [{"AccountName": "BUILTIN\\Users", "AccessRight": "Change"}]}
], ensure_ascii=False)


def _fake_run_ps(recorder=None):
    def fake(command, timeout=30):
        if recorder is not None:
            recorder.append(command)
        if "Get-SmbShare" in command and "ConvertTo-Json" in command:
            return SMB_JSON
        if "Get-SmbShare -Name" in command and "Count" in command:
            return "0"
        if "pnputil" in command:
            return "发布名称 : oem42.inf\n发布名称 : oem71.inf"
        return ""
    return fake


def _fixed_baseline():
    return {"spoolsv.exe": "a" * 64,
            "printfilterpipelinesvc.exe": "",
            "printconfig.dll": "b" * 64}


def test_create_snapshot_metadata_includes_extended_scope(monkeypatch, tmp_path):
    """create_snapshot 元数据包含 smb_shares / driver_packages / print_service_files。"""
    monkeypatch.setattr(snapshot, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(snapshot, "run_ps", _fake_run_ps())
    monkeypatch.setattr(snapshot, "_collect_print_service_files", _fixed_baseline)

    snap_id, snap_path = snapshot.create_snapshot("test-扩展范围")
    meta = json.loads((tmp_path / snap_id / "metadata.json").read_text(encoding="utf-8"))
    assert meta["reason"] == "test-扩展范围"
    assert "smb_shares" in meta and "scan" in meta["smb_shares"]
    assert "driver_packages" in meta and "oem42.inf" in meta["driver_packages"]
    assert meta["print_service_files"] == _fixed_baseline()
    assert (tmp_path / snap_id).is_dir()


def test_restore_recreates_missing_smb_share_with_acl(monkeypatch, tmp_path):
    """恢复时按快照重建缺失共享，并补授原 ACL。"""
    snap_dir = tmp_path / "snap_x1"
    snap_dir.mkdir()
    meta = {
        "snapshot_id": "snap_x1",
        "services_state": {},
        "net_profile": "",
        "smb_shares": SMB_JSON,
        "driver_packages": "发布名称 : oem42.inf",
        "print_service_files": _fixed_baseline(),
    }
    (snap_dir / "metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    recorder = []
    monkeypatch.setattr(snapshot, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(snapshot, "run_ps", _fake_run_ps(recorder))
    monkeypatch.setattr(snapshot, "_collect_print_service_files", _fixed_baseline)

    ok, msg = snapshot.restore_snapshot("snap_x1")
    assert ok is True
    assert "共享 scan" in msg
    assert "spoolsv.exe: 内容一致" in msg
    assert "驱动包清单" in msg
    cmds = " | ".join(recorder)
    assert "New-SmbShare -Name 'scan' -Path 'D:\\scan'" in cmds
    assert "Grant-SmbShareAccess" in cmds


def test_restore_skips_existing_share(monkeypatch, tmp_path):
    """已存在的共享不重复创建。"""
    snap_dir = tmp_path / "snap_x2"
    snap_dir.mkdir()
    meta = {"snapshot_id": "snap_x2", "services_state": {}, "net_profile": "",
            "smb_shares": SMB_JSON, "driver_packages": "", "print_service_files": {}}
    (snap_dir / "metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    recorder = []
    fake = _fake_run_ps(recorder)

    def fake_with_existing(command, timeout=30):
        if "Get-SmbShare -Name" in command and "Count" in command:
            return "1"
        return fake(command, timeout)

    monkeypatch.setattr(snapshot, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(snapshot, "run_ps", fake_with_existing)

    ok, msg = snapshot.restore_snapshot("snap_x2")
    assert ok is True
    assert "共享 scan" not in msg
    cmds = " | ".join(recorder)
    assert "New-SmbShare" not in cmds


def test_restore_reports_print_file_mismatch(monkeypatch, tmp_path):
    """恢复后打印服务文件与快照基线不一致时明确报告，不静默。"""
    snap_dir = tmp_path / "snap_x3"
    snap_dir.mkdir()
    meta = {"snapshot_id": "snap_x3", "services_state": {}, "net_profile": "",
            "smb_shares": "", "driver_packages": "",
            "print_service_files": {"spoolsv.exe": "expected" * 16}}
    (snap_dir / "metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(snapshot, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(snapshot, "run_ps", _fake_run_ps())
    monkeypatch.setattr(snapshot, "_collect_print_service_files",
                        lambda: {"spoolsv.exe": "changed" * 14,
                                 "printfilterpipelinesvc.exe": "",
                                 "printconfig.dll": ""})

    ok, msg = snapshot.restore_snapshot("snap_x3")
    assert ok is True
    assert "spoolsv.exe: 内容不一致" in msg


def test_restore_tolerates_bad_json(monkeypatch, tmp_path):
    """smb_shares 损坏不影响整体恢复（吞错不崩溃）。"""
    snap_dir = tmp_path / "snap_x4"
    snap_dir.mkdir()
    meta = {"snapshot_id": "snap_x4", "services_state": {}, "net_profile": "",
            "smb_shares": "{broken", "driver_packages": "", "print_service_files": {}}
    (snap_dir / "metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(snapshot, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(snapshot, "run_ps", _fake_run_ps())

    ok, msg = snapshot.restore_snapshot("snap_x4")
    assert ok is True
