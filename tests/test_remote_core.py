# -*- coding: utf-8 -*-
"""remote_core（WinRM）测试：会话/连通性全部打桩，不触碰真实网络。"""
import json

import pytest

from core import remote_core as rc


class _Resp:
    def __init__(self, status=0, out="", err=""):
        self.status_code = status
        self.std_out = out
        self.std_err = err


class _Session:
    last = None
    # 每个测试用 monkeypatch.setattr(_Session, "behavior", fn) 覆盖，自动还原
    behavior = None

    def __init__(self, url, auth, transport, server_cert_validation, timeout):
        self.url = url
        self.auth = auth
        self.transport = transport
        self.cert = server_cert_validation
        self.timeout = timeout
        _Session.last = self

    def run_ps(self, cmd):
        self.last_cmd = cmd
        if _Session.behavior is not None:
            return _Session.behavior(self, cmd)
        return _Resp(0, "connected\n", "")


@pytest.fixture()
def winrm_stub(monkeypatch):
    monkeypatch.setattr(rc, "_WINRM_OK", True)
    monkeypatch.setattr(rc.winrm, "Session", _Session)
    return monkeypatch


# ── 连通性原语 ─────────────────────────────────────────────

def test_ping(monkeypatch):
    monkeypatch.setattr(rc.socket, "gethostbyname", lambda host: "1.2.3.4")
    assert rc._ping("host-a") is True

    def boom(host):
        raise OSError("unreachable")

    monkeypatch.setattr(rc.socket, "gethostbyname", boom)
    assert rc._ping("host-a") is False


def test_tcp_port(monkeypatch):
    class GoodSock:
        def __init__(self, *a, **k):
            pass

        def settimeout(self, t):
            pass

        def connect(self, addr):
            pass

        def close(self):
            pass

    monkeypatch.setattr(rc.socket, "socket", GoodSock)
    assert rc._tcp_port("host-a", 5985) is True

    class BadSock:
        def __init__(self, *a, **k):
            raise OSError("no socket")

    monkeypatch.setattr(rc.socket, "socket", BadSock)
    assert rc._tcp_port("host-a", 5985) is False


# ── 会话构建 ─────────────────────────────────────────────

def test_make_session_http(winrm_stub):
    rc._make_session("srv01", "admin", "pw")
    s = _Session.last
    assert s.url == "http://srv01:5985/wsman"
    assert s.auth == ("admin", "pw")
    assert s.transport == "ntlm"
    assert s.cert == "validate"


def test_make_session_ssl(winrm_stub):
    rc._make_session("srv01", "admin", "pw", port=5986, use_ssl=True)
    s = _Session.last
    assert s.url == "https://srv01:5986/wsman"
    assert s.cert == "ignore"


# ── check_host 各路径 ─────────────────────────────────────────────

def test_check_host_ping_fail(monkeypatch):
    monkeypatch.setattr(rc, "_ping", lambda *a, **k: False)
    r = rc.check_host("dead")
    assert r["ok"] is False
    assert "ping failed" in r["details"]


def test_check_host_winrm_port_closed(monkeypatch):
    monkeypatch.setattr(rc, "_ping", lambda *a, **k: True)
    monkeypatch.setattr(rc, "_tcp_port", lambda *a, **k: False)
    r = rc.check_host("srv01")
    assert r["ok"] is False
    assert "WinRM:5985 unreachable" in r["details"]


def test_check_host_no_credentials(monkeypatch):
    monkeypatch.setattr(rc, "_ping", lambda *a, **k: True)
    monkeypatch.setattr(rc, "_tcp_port", lambda *a, **k: True)
    r = rc.check_host("srv01")
    assert r["ok"] is True
    assert "no credentials, connectivity only" in r["details"]


def test_check_host_auth_ok(winrm_stub, monkeypatch):
    monkeypatch.setattr(rc, "_ping", lambda *a, **k: True)
    monkeypatch.setattr(rc, "_tcp_port", lambda *a, **k: True)
    r = rc.check_host("srv01", "admin", "pw")
    assert r["ok"] is True
    assert "authentication OK" in r["details"]
    assert _Session.last.last_cmd == "Write-Output 'connected'"


def test_check_host_auth_fail(winrm_stub, monkeypatch):
    monkeypatch.setattr(rc, "_ping", lambda *a, **k: True)
    monkeypatch.setattr(rc, "_tcp_port", lambda *a, **k: True)

    monkeypatch.setattr(_Session, "behavior",
                        lambda self, cmd: _Resp(1, "", "Access is denied"))
    r = rc.check_host("srv01", "admin", "bad")
    assert r["ok"] is False
    assert any(d.startswith("auth failed") for d in r["details"])


def test_check_host_session_exception(winrm_stub, monkeypatch):
    monkeypatch.setattr(rc, "_ping", lambda *a, **k: True)
    monkeypatch.setattr(rc, "_tcp_port", lambda *a, **k: True)

    def boom(self, cmd):
        raise RuntimeError("connection reset")

    monkeypatch.setattr(_Session, "behavior", boom)
    r = rc.check_host("srv01", "admin", "pw")
    assert r["ok"] is False
    assert any(d.startswith("connection error") for d in r["details"])


def test_batch_check_aggregates(monkeypatch):
    monkeypatch.setattr(rc, "_ping", lambda *a, **k: False)
    results = rc.batch_check(["a", "b", "c"], "u", "p")
    # 线程池完成顺序不保证
    assert sorted(r["host"] for r in results) == ["a", "b", "c"]
    assert all(r["ok"] is False for r in results)


# ── run_remote_ps ─────────────────────────────────────────────

def test_run_remote_ps_missing_winrm(monkeypatch):
    monkeypatch.setattr(rc, "_WINRM_OK", False)
    r = rc.run_remote_ps("h", "u", "p", "Get-Service")
    assert r == {"ok": False, "error": "pywinrm not installed"}


def test_run_remote_ps_success(winrm_stub):
    r = rc.run_remote_ps("h", "u", "p", "Get-Service")
    assert r["ok"] is True
    assert r["stdout"] == "connected"
    assert r["stderr"] == ""


def test_run_remote_ps_nonzero_status(winrm_stub, monkeypatch):
    monkeypatch.setattr(_Session, "behavior",
                        lambda self, cmd: _Resp(1, "partial", "boom" * 200))
    r = rc.run_remote_ps("h", "u", "p", "x")
    assert r["ok"] is False
    assert r["stdout"] == "partial"
    assert len(r["error"]) == 500  # stderr 截断上限


def test_run_remote_ps_exception(winrm_stub, monkeypatch):
    def boom(self, cmd):
        raise OSError("timeout")

    monkeypatch.setattr(_Session, "behavior", boom)
    r = rc.run_remote_ps("h", "u", "p", "x")
    assert r["ok"] is False
    assert r["error"] == "timeout"


# ── 诊断 / 资产 / 服务 / 进程 / 磁盘 / 网络 解析 ─────────────────────────────────────────────

def test_run_diagnosis_remote_ok(winrm_stub, monkeypatch):
    payload = {"system": {"caption": "Win11"}, "spooler": {"status": "Running"},
               "printers": [], "drivers": [], "ports": [], "jobs": [], "wmi_ok": True}
    monkeypatch.setattr(_Session, "behavior",
                        lambda self, cmd: _Resp(0, json.dumps(payload), ""))

    r = rc.run_diagnosis_remote("srv01", "u", "p")
    assert r["ok"] is True
    assert r["host"] == "srv01"
    assert r["data"]["system"]["caption"] == "Win11"


def test_run_diagnosis_remote_parse_fail(winrm_stub, monkeypatch):
    monkeypatch.setattr(_Session, "behavior", lambda self, cmd: _Resp(0, "not-json", ""))
    r = rc.run_diagnosis_remote("srv01", "u", "p")
    assert r["ok"] is False
    assert r["error"] == "parse failed"
    assert r["raw"] == "not-json"


def test_run_diagnosis_remote_exec_fail(winrm_stub, monkeypatch):
    monkeypatch.setattr(_Session, "behavior", lambda self, cmd: _Resp(1, "", "denied"))
    r = rc.run_diagnosis_remote("srv01", "u", "p")
    assert r == {"ok": False, "error": "denied", "stdout": ""}


def test_run_asset_inventory_ok_and_parse_fail(winrm_stub, monkeypatch):
    monkeypatch.setattr(_Session, "behavior",
                        lambda self, cmd: _Resp(0, json.dumps({"os": {}, "computer": {}, "disks": []}), ""))
    r = rc.run_asset_inventory("srv01", "u", "p")
    assert r["ok"] is True and r["data"]["computer"] == {}

    monkeypatch.setattr(_Session, "behavior", lambda self, cmd: _Resp(0, "{broken", ""))
    r = rc.run_asset_inventory("srv01", "u", "p")
    assert r["ok"] is False
    assert r["error"] == "parse inventory failed"


def test_run_service_list_counts(winrm_stub, monkeypatch):
    services = [
        {"Name": "Spooler", "DisplayName": "Print", "Status": "Running", "StartType": "Automatic"},
        {"Name": "BITS", "DisplayName": "BITS", "Status": "Stopped", "StartType": "Manual"},
        {"Name": "W32Time", "DisplayName": "Time", "Status": "Running", "StartType": "Automatic"},
    ]
    monkeypatch.setattr(_Session, "behavior",
                        lambda self, cmd: _Resp(0, json.dumps(services), ""))
    r = rc.run_service_list("srv01", "u", "p")
    assert r["ok"] is True
    assert r["total"] == 3
    assert r["running"] == 2
    assert r["stopped"] == 1


def test_run_service_list_parse_fail(winrm_stub, monkeypatch):
    monkeypatch.setattr(_Session, "behavior", lambda self, cmd: _Resp(0, "oops", ""))
    r = rc.run_service_list("srv01", "u", "p")
    assert r["ok"] is False
    assert r["error"] == "parse services failed"


def test_run_process_list(winrm_stub, monkeypatch):
    procs = [{"Name": "spoolsv", "ID": 1}, {"Name": "explorer", "ID": 2}]
    monkeypatch.setattr(_Session, "behavior",
                        lambda self, cmd: _Resp(0, json.dumps(procs), ""))
    r = rc.run_process_list("srv01", "u", "p")
    assert r["ok"] is True
    assert r["count"] == 2
    assert r["processes"][0]["Name"] == "spoolsv"


def test_run_process_list_parse_fail(winrm_stub, monkeypatch):
    monkeypatch.setattr(_Session, "behavior", lambda self, cmd: _Resp(0, "x", ""))
    r = rc.run_process_list("srv01", "u", "p")
    assert r["ok"] is False
    assert r["error"] == "parse processes failed"


def test_run_disk_health(winrm_stub, monkeypatch):
    payload = {"disks": [{"device": "\\\\.\\PHYSICALDRIVER0"}],
               "volumes": [{"letter": "C:", "status": "OK"}]}
    monkeypatch.setattr(_Session, "behavior",
                        lambda self, cmd: _Resp(0, json.dumps(payload), ""))
    r = rc.run_disk_health("srv01", "u", "p")
    assert r["ok"] is True
    assert r["data"]["volumes"][0]["letter"] == "C:"


def test_run_disk_health_parse_fail(winrm_stub, monkeypatch):
    monkeypatch.setattr(_Session, "behavior", lambda self, cmd: _Resp(0, "bad", ""))
    r = rc.run_disk_health("srv01", "u", "p")
    assert r["ok"] is False
    assert r["error"] == "parse disk health failed"


def test_run_net_test(winrm_stub, monkeypatch):
    captured = {}

    def run_ps(self, cmd):
        captured["cmd"] = cmd
        return _Resp(0, json.dumps([{"target": "p1", "ping": True, "tcp445": True}]), "")

    monkeypatch.setattr(_Session, "behavior", run_ps)
    r = rc.run_net_test("srv01", "u", "p", ["p1", "p2"])
    assert r["ok"] is True
    assert r["tests"][0]["target"] == "p1"
    assert json.dumps(["p1", "p2"]) in captured["cmd"]


def test_run_net_test_parse_fail(winrm_stub, monkeypatch):
    monkeypatch.setattr(_Session, "behavior", lambda self, cmd: _Resp(0, "bad", ""))
    r = rc.run_net_test("srv01", "u", "p", ["p1"])
    assert r["ok"] is False
    assert r["error"] == "parse net test failed"
