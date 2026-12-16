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

# ── 提权命令行注入回归（2026-12-15 修复）─────────────────────
# 背景：run_elevated_unc 把 host/share/driver/name 原文拼进命令行，
# _launch_helper 再整段塞进 PowerShell 单引号串。参数里一个 ' 就能提前
# 闭合字符串，让后续内容变成以管理员身份执行的独立语句；而 core.unc
# 的白名单校验是在提权 Helper 进程里才跑，那时命令已经执行过了。

INJECTION_HOSTS = [
    "HOST'; Start-Process calc.exe; '",
    "a' -Verb RunAs; Remove-Item C:\\ -Recurse; '",
    "x'; net user pwned P@ss /add; '",
    "ho'st",
    'a"b',
    "a; calc",
    "a|calc",
    "a$b",
    "`x",
    "a\r\nb",
]


@pytest.mark.parametrize("host", INJECTION_HOSTS)
def test_unc_injection_never_reaches_powershell(host, tmp_path, monkeypatch):
    """含注入字符的主机名必须在拼命令前被拒绝：不弹 UAC、不提权。"""
    calls = []

    def spy(*args, **kwargs):
        calls.append(args)
        raise AssertionError("不应拉起提权进程：{}".format(host))

    monkeypatch.setattr(elevation, "AUDIT_FILE", tmp_path / "audit.jsonl")
    monkeypatch.setattr(elevation.subprocess, "run", spy)
    monkeypatch.setattr(elevation, "_read_out", lambda p: {"ok": True})

    result = elevation.run_elevated_unc(host, "share", "drv", "name")
    assert result["ok"] is False
    assert result["reason_code"] == "bad_params"
    assert not calls


def test_unc_injection_in_other_fields_rejected(tmp_path, monkeypatch):
    """四个参数都要挡，不能只防 host。"""
    monkeypatch.setattr(elevation, "AUDIT_FILE", tmp_path / "audit.jsonl")
    monkeypatch.setattr(elevation.subprocess, "run",
                        lambda *a, **k: pytest.fail("不应提权"))
    for field in ("share", "driver", "printer_name"):
        kwargs = {"host": "srv01", "share": "share",
                  "driver": "drv", "printer_name": "name"}
        kwargs[field] = "x'; Start-Process calc.exe; '"
        result = elevation.run_elevated_unc(**kwargs)
        assert result["reason_code"] == "bad_params", field


def test_unc_rejection_is_audited(tmp_path, monkeypatch):
    """被拒绝的调用也要留审计痕迹。"""
    audit = tmp_path / "audit.jsonl"
    monkeypatch.setattr(elevation, "AUDIT_FILE", audit)
    monkeypatch.setattr(elevation.subprocess, "run", lambda *a, **k: pytest.fail("不应提权"))

    elevation.run_elevated_unc("HOST'; calc; '", "share", "drv", "name")
    items = elevation.list_audit(5)["items"]
    assert items and items[0]["action"] == "unc_map"
    assert items[0]["ok"] is False
    assert items[0]["reason_code"] == "bad_params"


def test_unc_valid_args_still_elevate(tmp_path, monkeypatch):
    """合法参数行为不变，仍走提权。"""
    captured = {}

    class Done:
        returncode = 0

    def spy(cmd, **kwargs):
        captured["cmd"] = cmd
        return Done()

    monkeypatch.setattr(elevation, "AUDIT_FILE", tmp_path / "audit.jsonl")
    monkeypatch.setattr(elevation.subprocess, "run", spy)
    monkeypatch.setattr(elevation, "_read_out", lambda p: {"ok": True})

    result = elevation.run_elevated_unc("printer-srv01", "share",
                                        "HP Universal", "Front Printer")
    assert result["ok"] is True
    assert "cmd" in captured


def test_ps_sq_neutralizes_quote_breakout():
    """转义层本身必须把单引号翻倍，保证字符串不被提前闭合。"""
    assert elevation._ps_sq("a'b") == "'a''b'"
    assert elevation._ps_sq("') ; calc ; ('") == "''') ; calc ; ('''"
    assert elevation._ps_sq(None) == "''"
    assert elevation._ps_sq("") == "''"


def test_launch_helper_quotes_are_balanced(monkeypatch):
    """即便绕过上层校验，注入文本也只能困在字符串里。

    检查 -ArgumentList 那个单引号串：扫描时连续两个单引号算字面量里的一个，
    串必须恰好闭合一次，且闭合后紧跟的是 -Verb RunAs 这类正常参数。
    """
    captured = {}

    class Done:
        returncode = 0

    def spy(cmd, **kwargs):
        captured["cmd"] = cmd
        return Done()

    monkeypatch.setattr(elevation.subprocess, "run", spy)
    elevation._launch_helper("--mode unc --host \"HOST'; Start-Process calc.exe; '\"")

    ps = captured["cmd"][-1]
    line = next(l for l in ps.splitlines() if "Start-Process -FilePath" in l)
    marker = "-ArgumentList "
    start = line.index(marker) + len(marker)

    inside = False
    end = -1
    k = start
    while k < len(line):
        if line[k] == "'":
            if inside and k + 1 < len(line) and line[k + 1] == "'":
                k += 2
                continue
            inside = not inside
            if not inside:
                end = k
                break
        k += 1

    assert not inside, "单引号串没有闭合"
    assert end != -1
    tail = line[end + 1:].strip()
    assert tail.startswith("-Verb RunAs"), "串闭合后紧跟了注入内容：{}".format(tail[:60])
