# -*- coding: utf-8 -*-
"""print_ops 测试：run_ps 全打桩，文件落点指向临时目录。"""
import json

import pytest

from core import print_ops


@pytest.fixture()
def ops(tmp_path, monkeypatch):
    """把配置/报告目录重定向到临时目录，返回带 run_ps 路由器的命名空间。"""
    ns = type("NS", (), {})()
    ns.config_dir = tmp_path / "configs"
    ns.report_dir = tmp_path / "reports"
    monkeypatch.setattr(print_ops, "CONFIG_DIR", ns.config_dir)
    monkeypatch.setattr(print_ops, "REPORT_DIR", ns.report_dir)

    state = {"printers": [], "ports": [], "drivers": []}

    def route(cmd, timeout=None):
        if "ConvertTo-Json" in cmd:
            return json.dumps(state)
        if "APPLY_OK" in cmd:
            return "APPLY_OK"
        return "OK"

    ns.state = state
    ns.run_ps = route
    ns.calls = []

    def recording(cmd, timeout=None):
        ns.calls.append(cmd)
        return ns.run_ps(cmd, timeout)

    monkeypatch.setattr(print_ops, "run_ps", recording)
    return ns


PAYLOAD = {
    "printers": [
        {"Name": "HP M404", "DriverName": "HP PCL6", "PortName": "IP_10.0.0.5",
         "Shared": True, "PrinterStatus": "Ready"},
    ],
    "ports": [{"Name": "IP_10.0.0.5", "PrinterHostAddress": "10.0.0.5"}],
    "drivers": [{"Name": "HP PCL6"}],
    "shares": [{"Name": "printers"}],
}


# ── 原语 ─────────────────────────────────────────────

def test_quote_escapes_single_quote():
    assert print_ops._quote("abc") == "'abc'"
    assert print_ops._quote("a'b") == "'a''b'"


def test_html_escaping():
    assert print_ops._html("<b>&x") == "&lt;b&gt;&amp;x"
    assert print_ops._html(None) == ""


# ── 配置导出 / 备份列表 / 导入 ─────────────────────────────────────────────

def test_export_printer_config_ok(ops):
    ops.run_ps = lambda cmd, timeout=None: json.dumps(PAYLOAD)
    r = print_ops.export_printer_config()
    assert r["ok"] is True
    assert r["data"]["printers"] == PAYLOAD["printers"]
    from pathlib import Path
    assert Path(r["path"]).is_file()


def test_export_printer_config_garbled(ops):
    ops.run_ps = lambda cmd, timeout=None: "[采集失败] denied"
    r = print_ops.export_printer_config()
    assert r["ok"] is False
    assert "无法读取打印机配置" in r["error"]


def test_list_config_backups(ops):
    ops.config_dir.mkdir(parents=True)
    (ops.config_dir / "printers_20260101_000000.json").write_text("{}", encoding="utf-8")
    (ops.config_dir / "printers_20260102_000000.json").write_text("{}", encoding="utf-8")
    items = print_ops.list_config_backups()
    assert len(items) == 2
    # 新备份在前（reverse 排序）
    assert items[0]["name"] == "printers_20260102_000000.json"
    assert items[0]["size"] == 2
    assert items[0]["mtime"]


def test_list_config_backups_empty_dir(ops):
    assert print_ops.list_config_backups() == []


def test_import_printer_config(ops):
    ops.config_dir.mkdir(parents=True)
    p = ops.config_dir / "printers_import.json"
    p.write_text(json.dumps(PAYLOAD), encoding="utf-8")
    r = print_ops.import_printer_config(str(p))
    assert r["ok"] is True
    assert "驱动不会自动安装" in r["note"]
    cmd = ops.calls[-1]
    assert "Add-PrinterPort -Name 'IP_10.0.0.5' -PrinterHostAddress '10.0.0.5'" in cmd
    assert "Add-Printer -Name 'HP M404' -DriverName 'HP PCL6' -PortName 'IP_10.0.0.5'" in cmd


def test_import_printer_config_missing_file(ops):
    r = print_ops.import_printer_config(r"Z:\nope.json")
    assert r["ok"] is False
    assert "不存在" in r["error"]


def test_import_printer_config_bad_json(ops, tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    r = print_ops.import_printer_config(str(p))
    assert r["ok"] is False
    assert "读取备份失败" in r["error"]


def test_import_printer_config_nothing_restorable(ops, tmp_path):
    p = tmp_path / "empty.json"
    p.write_text(json.dumps({"printers": [{"Name": "X"}], "ports": []}), encoding="utf-8")
    r = print_ops.import_printer_config(str(p))
    assert r["ok"] is False
    assert "没有可恢复" in r["error"]


# ── 本机状态 / 还原计划 / 应用 ─────────────────────────────────────────────

def test_local_print_state_ok(ops):
    r = print_ops.local_print_state()
    assert r["ok"] is True
    assert r["printers"] == []
    assert r["ports"] == []
    assert r["drivers"] == []


def test_local_print_state_empty_raw(ops):
    ops.run_ps = lambda cmd, timeout=None: ""
    r = print_ops.local_print_state()
    assert r["ok"] is False
    assert r["printers"] == []


def test_local_print_state_parse_fail(ops):
    ops.run_ps = lambda cmd, timeout=None: "broken{"
    r = print_ops.local_print_state()
    assert r["ok"] is False
    assert "解析本机配置失败" in r["error"]


def test_local_print_state_non_dict(ops):
    ops.run_ps = lambda cmd, timeout=None: "[1,2]"
    r = print_ops.local_print_state()
    assert r["ok"] is False
    assert "格式不正确" in r["error"]


def test_plan_restore_file(ops, tmp_path):
    p = tmp_path / "backup.json"
    p.write_text(json.dumps(PAYLOAD), encoding="utf-8")
    r = print_ops.plan_restore_file(p)
    assert r["ok"] is True
    assert r["path"] == str(p)
    actions = {it["action"] for it in r["items"]}
    assert "create" in actions  # 本机全空，端口与打印机都应 create


def test_plan_restore_file_bad_backup(ops, tmp_path):
    p = tmp_path / "nope.json"
    r = print_ops.plan_restore_file(p)
    assert r["ok"] is False
    assert "不存在" in r["error"]


def test_apply_restore_all_ok(ops, tmp_path):
    p = tmp_path / "backup.json"
    p.write_text(json.dumps(PAYLOAD), encoding="utf-8")
    r = print_ops.apply_restore(p)
    assert r["ok"] is True
    assert len(r["applied"]) == 2
    assert r["errors"] == []
    names = sorted(it["name"] for it in r["results"])
    assert names == ["HP M404", "IP_10.0.0.5"]
    assert r["state"]["ok"] is True
    # 每条命令都包了 try/catch 回读
    apply_cmds = [c for c in ops.calls if "APPLY_OK" in c]
    assert len(apply_cmds) == 2


def test_apply_restore_partial_failure(ops, tmp_path):
    p = tmp_path / "backup.json"
    p.write_text(json.dumps(PAYLOAD), encoding="utf-8")

    def router(cmd, timeout=None):
        if "ConvertTo-Json" in cmd:
            return json.dumps(ops.state)
        if "Add-PrinterPort" in cmd:
            return "APPLY_OK"
        return "[失败] 驱动未找到"

    ops.run_ps = router
    r = print_ops.apply_restore(p)
    assert r["ok"] is False
    assert len(r["applied"]) == 1
    assert len(r["errors"]) == 1
    assert r["errors"][0]["name"] == "HP M404"


def test_apply_restore_nothing_to_apply(ops, tmp_path):
    # 本机已存在同名端口/打印机 → 全部 skip
    ops.state["ports"] = [{"Name": "IP_10.0.0.5"}]
    ops.state["printers"] = [{"Name": "HP M404"}]
    p = tmp_path / "backup.json"
    p.write_text(json.dumps(PAYLOAD), encoding="utf-8")
    r = print_ops.apply_restore(p)
    assert r["ok"] is False
    assert "没有可执行" in r["error"]


def test_apply_restore_missing_backup(ops, tmp_path):
    r = print_ops.apply_restore(tmp_path / "missing.json")
    assert r["ok"] is False


# ── 作业 ─────────────────────────────────────────────

def test_list_jobs_all_and_filter(ops):
    jobs = [
        {"PrinterName": "HP M404", "Id": 1, "DocumentName": "a.pdf", "JobStatus": 3, "Size": 10},
        {"PrinterName": "HP M404", "Id": 2, "DocumentName": "b.pdf", "JobStatus": 3, "Size": 20},
        {"PrinterName": "Other", "Id": 3, "DocumentName": "c.pdf", "JobStatus": 3, "Size": 30},
    ]
    ops.run_ps = lambda cmd, timeout=None: json.dumps(jobs)
    r = print_ops.list_jobs()
    assert r["ok"] is True and len(r["jobs"]) == 3
    r2 = print_ops.list_jobs(printer="HP M404")
    assert [j["Id"] for j in r2["jobs"]] == [1, 2]


def test_list_jobs_single_dict_and_garbled(ops):
    ops.run_ps = lambda cmd, timeout=None: json.dumps({"PrinterName": "X", "Id": 1})
    r = print_ops.list_jobs()
    assert len(r["jobs"]) == 1
    ops.run_ps = lambda cmd, timeout=None: ""
    assert print_ops.list_jobs()["jobs"] == []


@pytest.mark.parametrize("action,cmdlet", [
    ("suspend", "Suspend-PrintJob"),
    ("resume", "Resume-PrintJob"),
    ("cancel", "Remove-PrintJob"),
    ("reprint", "Restart-PrintJob"),
])
def test_control_job_success(ops, action, cmdlet):
    r = print_ops.control_job("HP M404", 7, action)
    assert r["ok"] is True
    assert cmdlet in ops.calls[-1]
    assert "-ID 7" in ops.calls[-1]
    assert r["message"]


def test_control_job_invalid_action_and_id(ops):
    assert print_ops.control_job("P", 1, "restart")["ok"] is False
    assert print_ops.control_job("P", "abc", "cancel")["ok"] is False


def test_control_job_failure_outputs(ops):
    ops.run_ps = lambda cmd, timeout=None: "[失败] 作业不存在"
    r = print_ops.control_job("P", 1, "cancel")
    assert r["ok"] is False
    assert r["error"] == "作业不存在"
    ops.run_ps = lambda cmd, timeout=None: "[采集失败] no ps"
    r = print_ops.control_job("P", 1, "cancel")
    assert r["ok"] is False


# ── 连接共享打印机 / 共享探测 ─────────────────────────────────────────────

def test_connect_printer(ops):
    r = print_ops.connect_printer("srv01", "HP1100")
    assert r["ok"] is True
    assert r["target"] == "\\\\srv01\\HP1100"
    assert "-ConnectionName '\\\\srv01\\HP1100'" in ops.calls[-1]


def test_connect_printer_rejects(ops):
    assert print_ops.connect_printer("", "s")["ok"] is False
    assert print_ops.connect_printer("h", "")["ok"] is False
    assert print_ops.connect_printer("h|x", "s")["ok"] is False
    assert print_ops.connect_printer("h", "s'x")["ok"] is False


def test_probe_remote_shares_parses_net_view(ops):
    raw = (
        "共享名         类型        注释\n"
        "---------      ----        ----\n"
        "HP-Share       打印机      前台\n"
        "ADMIN$         磁盘        隐藏\n"
        "IPC$           磁盘\n"
        "files          磁盘        文档\n"
    )
    ops.run_ps = lambda cmd, timeout=None: raw
    r = print_ops.probe_remote_shares("srv01")
    assert r["ok"] is True
    assert r["host"] == "srv01"
    assert r["shares"] == ["HP-Share", "files"]
    assert "net view" in ops.calls[-1]


def test_probe_remote_shares_english_header(ops):
    raw = (
        "Share name     Type    Comment\n"
        "---------      ----    -------\n"
        "Printers       Print   c\n"
    )
    ops.run_ps = lambda cmd, timeout=None: raw
    r = print_ops.probe_remote_shares("srv01")
    assert r["shares"] == ["Printers"]


def test_probe_remote_shares_rejects(ops):
    assert print_ops.probe_remote_shares("  ")["ok"] is False
    assert print_ops.probe_remote_shares("a\\b")["ok"] is False


# ── 打印配置读写 ─────────────────────────────────────────────

def test_get_print_config_color_normalization(ops):
    ops.run_ps = lambda cmd, timeout=None: json.dumps({"Color": True, "PaperSize": "A4"})
    r = print_ops.get_print_config("HP M404")
    assert r["ok"] is True
    assert r["config"]["Color"] == "Color"
    assert r["printer"] == "HP M404"

    ops.run_ps = lambda cmd, timeout=None: json.dumps({"Color": False})
    assert print_ops.get_print_config("P")["config"]["Color"] == "Monochrome"

    ops.run_ps = lambda cmd, timeout=None: json.dumps({"Color": "True"})
    assert print_ops.get_print_config("P")["config"]["Color"] == "Color"


def test_get_print_config_errors(ops):
    assert print_ops.get_print_config("  ")["ok"] is False
    ops.run_ps = lambda cmd, timeout=None: "[采集失败] x"
    assert print_ops.get_print_config("P")["ok"] is False


def test_set_print_config_valid(ops):
    r = print_ops.set_print_config("P", paper_size="A4", color="Color",
                                   duplex="TwoSidedLongEdge")
    assert r["ok"] is True
    cmd = ops.calls[-1]
    assert "-PaperSize 'A4'" in cmd
    assert "-Color $true" in cmd
    assert "-DuplexingMode 'TwoSidedLongEdge'" in cmd
    assert "-ErrorAction Stop" in cmd


def test_set_print_config_rejections(ops):
    assert print_ops.set_print_config("  ")["ok"] is False
    assert print_ops.set_print_config("P")["ok"] is False  # 无选项
    assert print_ops.set_print_config("P", paper_size="A4;rm")["ok"] is False
    assert print_ops.set_print_config("P", color="Black")["ok"] is False
    assert print_ops.set_print_config("P", duplex="Crazy")["ok"] is False
    # 非法选项全部被丢弃后无有效项
    r = print_ops.set_print_config("P", color="Black", duplex="Crazy")
    assert r["ok"] is False


# ── 资产报告 / 批量体检 ─────────────────────────────────────────────

def test_asset_report_writes_html(ops):
    ops.run_ps = lambda cmd, timeout=None: json.dumps(PAYLOAD)
    r = print_ops.asset_report()
    assert r["ok"] is True
    assert r["printers"] == 1 and r["drivers"] == 1
    assert r["ports"] == 1 and r["shares"] == 1
    from pathlib import Path
    html = Path(r["path"]).read_text(encoding="utf-8")
    assert "HP M404" in html
    assert "<table>" in html


def test_asset_report_export_failure(ops):
    ops.run_ps = lambda cmd, timeout=None: "garbled"
    r = print_ops.asset_report()
    assert r["ok"] is False


def test_asset_report_html_escaping(ops):
    data = dict(PAYLOAD, printers=[{"Name": "<script>", "DriverName": "d&d",
                                    "PortName": "p", "Shared": False, "PrinterStatus": "s"}])
    ops.run_ps = lambda cmd, timeout=None: json.dumps(data)
    r = print_ops.asset_report()
    from pathlib import Path
    html = Path(r["path"]).read_text(encoding="utf-8")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "d&amp;d" in html


def test_batch_checkup(ops):
    rows = [
        {"Name": "A", "Status": "Ready", "Driver": "d", "Port": "p", "Shared": True, "Jobs": 0},
        {"Name": "B", "Status": "Error", "Driver": "d", "Port": "p", "Shared": False, "Jobs": 2},
    ]
    ops.run_ps = lambda cmd, timeout=None: json.dumps(rows)
    r = print_ops.batch_checkup()
    assert r["ok"] is True
    assert [x["Name"] for x in r["printers"]] == ["A", "B"]


def test_batch_checkup_single_dict_and_garbled(ops):
    ops.run_ps = lambda cmd, timeout=None: json.dumps({"Name": "solo"})
    assert [x["Name"] for x in print_ops.batch_checkup()["printers"]] == ["solo"]
    ops.run_ps = lambda cmd, timeout=None: ""
    assert print_ops.batch_checkup()["printers"] == []
