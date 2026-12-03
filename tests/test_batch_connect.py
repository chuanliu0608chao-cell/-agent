# -*- coding: utf-8 -*-
import core.batch_connect as batch_connect
from core.batch_connect import classify_error, plan_targets, run_batch

DEVICES = [
    {
        "ip": "192.168.1.10",
        "print_shares": ["HP404", "CanonG"],
        "ports": [445, 9100],
    },
    {
        "ip": "192.168.1.11",
        "print_shares": [],
        "needs_credentials": True,
        "share_error": "登录失败，需要凭据",
    },
    {
        "ip": "192.168.1.12",
        "print_shares": [],
        "share_error": "找不到网络路径",
    },
]


def test_classify_error():
    assert classify_error("需要凭据") == "need_credentials"
    assert classify_error("登录失败：用户名或密码错误") == "need_credentials"
    assert classify_error("0x8007052e") == "need_credentials"
    assert classify_error("拒绝访问") == "permission_denied"
    assert classify_error("Access is denied") == "permission_denied"
    assert classify_error("0x80070005") == "permission_denied"
    assert classify_error("找不到网络名") == "share_not_found"
    assert classify_error("0x80070043") == "share_not_found"
    assert classify_error("来宾访问被阻止 0x800704f8") == "smb_incompatible"
    assert classify_error("账号被锁定") == "account_locked"
    assert classify_error("防火墙拦截") == "firewall_blocked"
    assert classify_error("找不到网络路径") == "unreachable"
    assert classify_error("0x80070035") == "unreachable"
    assert classify_error("找不到打印机驱动") == "driver_missing"
    assert classify_error("0x00000bcb") == "driver_missing"
    assert classify_error("未知错误") == "failed"


def test_plan_targets_expands_shares():
    targets = plan_targets(DEVICES)
    assert len(targets) == 4
    assert targets[0]["label"] == "\\\\192.168.1.10\\HP404"
    assert targets[1]["label"] == "\\\\192.168.1.10\\CanonG"
    assert targets[2]["status"] == "need_credentials"
    assert targets[3]["status"] == "unreachable"


def test_plan_targets_filters_selection():
    targets = plan_targets(DEVICES, ["192.168.1.12"])
    assert len(targets) == 1
    assert targets[0]["ip"] == "192.168.1.12"


def test_plan_targets_ignores_blank_ip():
    assert plan_targets([{"ip": "", "print_shares": ["x"]}]) == []


def test_run_batch_continues_after_failure():
    calls = []

    def connect(host, share):
        calls.append((host, share))
        if share == "Bad":
            return {"ok": False, "error": "找不到网络路径"}
        if share == "NoDriver":
            return {"ok": False, "error": "找不到打印机驱动"}
        return {"ok": True, "message": "已连接"}

    def probe(host):
        return {"ok": True, "shares": ["Good"]}

    targets = plan_targets([
        {"ip": "10.0.0.1", "print_shares": ["Good"]},
        {"ip": "10.0.0.2", "print_shares": ["Bad"]},
        {"ip": "10.0.0.3", "print_shares": ["NoDriver"]},
    ])
    result = run_batch(targets, connect, probe)
    assert len(calls) == 3
    assert [item["status"] for item in result["results"]] == [
        "success", "unreachable", "driver_missing",
    ]
    assert result["summary"]["success"] == 1
    assert result["summary"]["unreachable"] == 1
    assert result["summary"]["driver_missing"] == 1


def test_run_batch_probes_when_share_missing():
    def connect(host, share):
        return {"ok": True, "message": share}

    def probe(host):
        return {"ok": True, "shares": ["ProbedShare"]}

    targets = [{"ip": "10.0.0.9", "share": "", "host": "10.0.0.9",
                "label": "10.0.0.9", "status": "pending"}]
    result = run_batch(targets, connect, probe)
    assert result["results"][0]["status"] == "success"
    assert result["results"][0]["share"] == "ProbedShare"


def test_run_batch_marks_credential_target_without_connecting():
    called = []

    def connect(host, share):
        called.append(host)
        return {"ok": True}

    targets = plan_targets([{"ip": "10.0.0.5", "needs_credentials": True,
                             "share_error": "需要凭据"}])
    result = run_batch(targets, connect, lambda host: {"ok": False, "shares": []})
    assert called == []
    assert result["results"][0]["status"] == "need_credentials"


def test_run_batch_failed_items_carry_actionable_advice():
    """失败项必须带可执行处理方向（prinstall「错误必须带下一步」思路）。"""
    def connect(host, share):
        return {"ok": False, "error": "登录失败 0x8007052e"}

    targets = [{"ip": "10.0.0.6", "share": "PRINT", "host": "10.0.0.6",
                "label": "\\\\10.0.0.6\\PRINT", "status": "pending"}]
    result = run_batch(targets, connect, lambda host: {"ok": True, "shares": []})
    item = result["results"][0]
    assert item["status"] == "need_credentials"
    assert item["advice"]
    assert "凭据" in item["advice"]


def test_run_batch_success_items_have_empty_advice():
    targets = [{"ip": "10.0.0.7", "share": "PRINT", "host": "10.0.0.7",
                "label": "\\\\10.0.0.7\\PRINT", "status": "pending"}]
    result = run_batch(targets, lambda h, s: {"ok": True},
                       lambda host: {"ok": True, "shares": []})
    assert result["results"][0]["advice"] == ""


def test_status_advice_covers_all_fail_states():
    for status in batch_connect.STATUS_ADVICE:
        assert status in batch_connect.STATUS_LABELS


def test_run_batch_caps_targets():
    targets = [{"ip": "10.0.0.{}".format(i), "share": "S", "label": "x",
                "status": "pending"} for i in range(40)]
    result = run_batch(targets, lambda h, s: {"ok": True}, lambda h: {"ok": True, "shares": []},
                       max_targets=5)
    assert result["total"] == 5
