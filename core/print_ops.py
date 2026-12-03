# -*- coding: utf-8 -*-
"""打印运维：配置备份/还原、队列管理、连接共享打印机、资产报告、批量体检。"""
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from app_log import get_logger
from core.collectors import run_ps
from core.paths import data_root
from core.restore_plan import build_apply_commands, plan_restore as build_restore_plan

logger = get_logger("print_ops")
DATA_DIR = data_root()
CONFIG_DIR = DATA_DIR / "printer_configs"
REPORT_DIR = DATA_DIR / "reports"


def _quote(value: Any) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def export_printer_config() -> Dict[str, Any]:
    command = (
        "$out=[ordered]@{"
        "printers=@(Get-Printer -ErrorAction SilentlyContinue | Select-Object "
        "Name,DriverName,PortName,Shared,ShareName,PrinterStatus);"
        "ports=@(Get-PrinterPort -ErrorAction SilentlyContinue | Select-Object "
        "Name,PrinterHostAddress,PortNumber,Description);"
        "drivers=@(Get-PrinterDriver -ErrorAction SilentlyContinue | Select-Object "
        "Name,Manufacturer,MajorVersion,PrinterEnvironment);"
        "shares=@(Get-SmbShare -ErrorAction SilentlyContinue | Select-Object "
        "Name,Path,Description)}; $out | ConvertTo-Json -Depth 6 -Compress"
    )
    raw = run_ps(command, timeout=30)
    try:
        data = json.loads(raw) if raw and not raw.startswith("[采集失败]") else None
    except Exception:
        data = None
    if not isinstance(data, dict):
        return {"ok": False, "error": "无法读取打印机配置：{}".format(raw[:200])}

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    path = CONFIG_DIR / "printers_{}.json".format(datetime.now().strftime("%Y%m%d_%H%M%S"))
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "path": str(path), "data": data}


def list_config_backups() -> List[Dict[str, Any]]:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    for path in sorted(CONFIG_DIR.glob("printers_*.json"), reverse=True):
        try:
            stat = path.stat()
            items.append({"path": str(path), "name": path.name, "size": stat.st_size,
                          "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")})
        except Exception:
            continue
    return items


def import_printer_config(path: str) -> Dict[str, Any]:
    target = Path(path)
    if not target.is_file():
        return {"ok": False, "error": "备份文件不存在"}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "error": "读取备份失败：{}".format(exc)}

    ports = data.get("ports") or []
    printers = data.get("printers") or []
    commands = []
    for port in ports:
        if not isinstance(port, dict) or not port.get("Name"):
            continue
        name = _quote(port["Name"])
        host = port.get("PrinterHostAddress")
        if host:
            commands.append(
                "if (-not (Get-PrinterPort -Name {0} -ErrorAction SilentlyContinue)) "
                "{{ Add-PrinterPort -Name {0} -PrinterHostAddress {1} }}".format(
                    name, _quote(host)))
    for printer in printers:
        if not isinstance(printer, dict) or not printer.get("Name"):
            continue
        if not printer.get("DriverName") or not printer.get("PortName"):
            continue
        commands.append(
            "if (-not (Get-Printer -Name {0} -ErrorAction SilentlyContinue)) "
            "{{ Add-Printer -Name {0} -DriverName {1} -PortName {2} }}".format(
                _quote(printer["Name"]), _quote(printer["DriverName"]),
                _quote(printer["PortName"])))
    if not commands:
        return {"ok": False, "error": "备份中没有可恢复的端口/打印机"}

    raw = run_ps("; ".join(commands), timeout=60)
    return {"ok": True, "output": raw,
            "note": "驱动不会自动安装；请先确保驱动已在本机存在"}


_RESTORE_STATE_SCRIPT = (
    "$out=[ordered]@{"
    "printers=@(Get-Printer -ErrorAction SilentlyContinue | Select-Object Name,DriverName,PortName);"
    "ports=@(Get-PrinterPort -ErrorAction SilentlyContinue | Select-Object Name,PrinterHostAddress);"
    "drivers=@(Get-PrinterDriver -ErrorAction SilentlyContinue | Select-Object Name)};"
    "$out | ConvertTo-Json -Depth 4 -Compress"
)


def local_print_state() -> Dict[str, Any]:
    """只读采集本机打印机/端口/驱动名称，用于还原前比对。"""
    raw = run_ps(_RESTORE_STATE_SCRIPT, timeout=25)
    if not raw or raw.startswith("[采集失败]"):
        return {"ok": False, "error": "无法读取本机打印配置：{}".format((raw or "")[:200]),
                "printers": [], "ports": [], "drivers": []}
    try:
        data = json.loads(raw)
    except Exception as exc:
        return {"ok": False, "error": "解析本机配置失败：{}".format(exc),
                "printers": [], "ports": [], "drivers": []}
    if not isinstance(data, dict):
        return {"ok": False, "error": "本机配置返回格式不正确",
                "printers": [], "ports": [], "drivers": []}
    return {"ok": True,
            "printers": data.get("printers") or [],
            "ports": data.get("ports") or [],
            "drivers": data.get("drivers") or []}


def _read_backup(path: Any) -> Dict[str, Any]:
    target = Path(path)
    if not target.is_file():
        return {"ok": False, "error": "备份文件不存在"}
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "error": "读取备份失败：{}".format(exc)}
    return {"ok": True, "payload": payload, "path": str(target)}


def plan_restore_file(path: Any) -> Dict[str, Any]:
    """读取备份并生成变更计划，不执行任何命令。"""
    loaded = _read_backup(path)
    if not loaded.get("ok"):
        return loaded
    state = local_print_state()
    if not state.get("ok"):
        return state
    plan = build_restore_plan(loaded["payload"], state["printers"],
                              state["ports"], state["drivers"])
    plan["path"] = loaded["path"]
    return plan


def apply_restore(path: Any, selected: Any = None) -> Dict[str, Any]:
    """按计划执行选中的 create 项，逐条隔离失败并回读校验。"""
    loaded = _read_backup(path)
    if not loaded.get("ok"):
        return loaded
    state = local_print_state()
    if not state.get("ok"):
        return state
    plan = build_restore_plan(loaded["payload"], state["printers"],
                              state["ports"], state["drivers"])
    commands = build_apply_commands(plan["items"], selected)
    if not commands:
        return {"ok": False,
                "error": "没有可执行的变更项（可能已全部存在或未勾选）",
                "applied": [], "errors": [], "summary": plan["summary"]}

    results = []
    for command in commands:
        wrapped = ("try {{ {body}; Write-Output 'APPLY_OK' }} "
                   "catch {{ Write-Output ('[失败] ' + $_.Exception.Message) }}"
                   ).format(body=command["command"])
        raw = run_ps(wrapped, timeout=45)
        failed = ("APPLY_OK" not in raw) or raw.startswith("[失败]")
        results.append({"key": command["key"], "name": command["name"],
                        "ok": not failed, "output": (raw or "")[:300]})

    applied = [item for item in results if item["ok"]]
    errors = [item for item in results if not item["ok"]]
    return {"ok": not errors, "applied": applied, "errors": errors,
            "results": results, "summary": plan["summary"],
            "state": local_print_state()}


def list_jobs(printer: str = "") -> Dict[str, Any]:
    command = (
        "Get-PrintJob -ErrorAction SilentlyContinue | Select-Object "
        "PrinterName,Id,DocumentName,JobStatus,Size | ConvertTo-Json -Depth 3 -Compress"
    )
    raw = run_ps(command, timeout=20)
    try:
        data = json.loads(raw) if raw and not raw.startswith("[采集失败]") else []
    except Exception:
        data = []
    if isinstance(data, dict):
        data = [data]
    jobs = [job for job in data if isinstance(job, dict)]
    if printer:
        jobs = [job for job in jobs if str(job.get("PrinterName")) == printer]
    return {"ok": True, "jobs": jobs}


def control_job(printer: str, job_id: int, action: str) -> Dict[str, Any]:
    if action not in ("suspend", "resume", "cancel", "reprint"):
        return {"ok": False, "error": "不支持的动作：{}".format(action)}
    try:
        job_id = int(job_id)
    except Exception:
        return {"ok": False, "error": "作业 ID 无效"}
    cmdlet = {
        "suspend": "Suspend-PrintJob",
        "resume": "Resume-PrintJob",
        "cancel": "Remove-PrintJob",
        "reprint": "Restart-PrintJob",
    }[action]
    command = (
        "$ErrorActionPreference = 'Stop'; "
        "try {{ {} -PrinterName {} -ID {} | Out-Null; Write-Output 'OK' }} "
        "catch {{ Write-Output ('[失败] ' + $_.Exception.Message) }}".format(
            cmdlet, _quote(printer), job_id)
    )
    raw = run_ps(command, timeout=15)
    if raw.startswith("[失败]"):
        return {"ok": False, "error": raw[4:].strip() or "执行失败"}
    if raw.startswith("[采集失败]"):
        return {"ok": False, "error": raw}
    message = {
        "suspend": "作业已暂停",
        "resume": "作业已恢复",
        "cancel": "作业已取消",
        "reprint": "已提交重打，作业将重新从头打印",
    }[action]
    return {"ok": True, "message": message}


def connect_printer(host: str, share: str) -> Dict[str, Any]:
    host = (host or "").strip()
    share = (share or "").strip()
    if not host or not share:
        return {"ok": False, "error": "主机和共享名不能为空"}
    if any(ch in host + share for ch in "\\/[]:|<>+=;,?*\"'"):
        return {"ok": False, "error": "主机或共享名包含非法字符"}
    target = "\\\\{}\\{}".format(host, share)
    raw = run_ps("Add-Printer -ConnectionName {} -ErrorAction Stop".format(
        _quote(target)), timeout=45)
    return {"ok": True, "message": raw or "已连接", "target": target}


def probe_remote_shares(host: str) -> Dict[str, Any]:
    host = (host or "").strip().lstrip("\\")
    if not host:
        return {"ok": False, "error": "主机不能为空", "shares": []}
    if any(ch in host for ch in "\\/[]:|<>+=;,?*\"'"):
        return {"ok": False, "error": "主机包含非法字符", "shares": []}
    raw = run_ps("net view {} /all".format(_quote("\\\\" + host)), timeout=20)
    shares = []
    for line in (raw or "").splitlines():
        text = line.strip()
        if not text or text.startswith("\\\\"):
            continue
        if "共享名" in text or "Share name" in text or set(text) <= {"-"}:
            continue
        parts = re.split(r"\s{2,}", text)
        if len(parts) < 2:
            continue
        kind = parts[1]
        if any(word in kind for word in ("磁盘", "打印", "Disk", "Print")):
            name = parts[0].strip()
            if name and not name.endswith("$"):
                shares.append(name)
    return {"ok": True, "host": host, "shares": sorted(set(shares)),
            "raw": (raw or "")[:1000]}


def get_print_config(printer: str) -> Dict[str, Any]:
    printer = (printer or "").strip()
    if not printer:
        return {"ok": False, "error": "未选择打印机"}
    raw = run_ps(
        "Get-PrintConfiguration -PrinterName {} -ErrorAction Stop | "
        "Select-Object PaperSize,Color,DuplexingMode,Collate | "
        "ConvertTo-Json -Compress".format(_quote(printer)), timeout=20)
    try:
        data = json.loads(raw) if raw and not raw.startswith("[采集失败]") else None
    except Exception:
        data = None
    if not isinstance(data, dict):
        return {"ok": False, "error": "读取打印配置失败：{}".format((raw or "")[:200])}
    color = data.get("Color")
    data["Color"] = "Color" if color is True or str(color).lower() == "true" else "Monochrome"
    return {"ok": True, "config": data, "printer": printer}


def set_print_config(printer: str, paper_size: str = "",
                     color: str = "", duplex: str = "") -> Dict[str, Any]:
    printer = (printer or "").strip()
    if not printer:
        return {"ok": False, "error": "未选择打印机"}
    parts = ["Set-PrintConfiguration -PrinterName {}".format(_quote(printer))]
    if paper_size:
        if not re.fullmatch(r"[A-Za-z0-9_]+", paper_size):
            return {"ok": False, "error": "纸张规格不合法"}
        parts.append("-PaperSize {}".format(_quote(paper_size)))
    if color in ("Color", "Monochrome"):
        parts.append("-Color ${}".format("true" if color == "Color" else "false"))
    if duplex in ("OneSided", "TwoSidedLongEdge", "TwoSidedShortEdge"):
        parts.append("-DuplexingMode {}".format(_quote(duplex)))
    if len(parts) == 1:
        return {"ok": False, "error": "没有需要修改的配置项"}
    parts.append("-ErrorAction Stop")
    raw = run_ps(" ".join(parts), timeout=20)
    return {"ok": True, "message": raw or "已应用", "printer": printer}


def asset_report() -> Dict[str, Any]:
    exported = export_printer_config()
    if not exported.get("ok"):
        return exported
    data = exported.get("data") or {}
    printers = data.get("printers") or []
    drivers = data.get("drivers") or []
    ports = data.get("ports") or []
    shares = data.get("shares") or []

    rows = []
    for printer in printers:
        if not isinstance(printer, dict):
            continue
        rows.append("<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
            _html(printer.get("Name")), _html(printer.get("DriverName")),
            _html(printer.get("PortName")), _html(printer.get("PrinterStatus")),
            "是" if printer.get("Shared") else "否"))

    html = (
        "<!doctype html><html><head><meta charset='utf-8'><title>打印资产清单</title>"
        "<style>body{{font-family:system-ui;margin:24px;color:#0f172a}}"
        "table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #dce3ed;"
        "padding:6px 8px;font-size:13px}}th{{background:#f4f7fb;text-align:left}}"
        "h1{{font-size:20px}}</style></head><body>"
        "<h1>打印资产清单</h1><p>生成时间：{time}</p>"
        "<p>打印机 {pc} 台 · 驱动 {dc} 个 · 端口 {tc} 个 · 共享 {sc} 个</p>"
        "<table><thead><tr><th>打印机</th><th>驱动</th><th>端口</th><th>状态</th><th>共享</th></tr></thead>"
        "<tbody>{rows}</tbody></table></body></html>"
    ).format(time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             pc=len(printers), dc=len(drivers), tc=len(ports), sc=len(shares),
             rows="".join(rows))
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / "assets_{}.html".format(datetime.now().strftime("%Y%m%d_%H%M%S"))
    path.write_text(html, encoding="utf-8")
    return {"ok": True, "path": str(path), "printers": len(printers),
            "drivers": len(drivers), "ports": len(ports), "shares": len(shares)}


def _html(value: Any) -> str:
    return str(value or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def batch_checkup() -> Dict[str, Any]:
    command = (
        "$out=@(); Get-Printer -ErrorAction SilentlyContinue | ForEach-Object {"
        "$p=$_; $jobs=@(Get-PrintJob -PrinterName $p.Name -ErrorAction SilentlyContinue);"
        "$out += [ordered]@{Name=$p.Name; Status=[string]$p.PrinterStatus; "
        "Driver=$p.DriverName; Port=$p.PortName; Shared=[bool]$p.Shared; Jobs=$jobs.Count}"
        "}; $out | ConvertTo-Json -Depth 4 -Compress"
    )
    raw = run_ps(command, timeout=45)
    try:
        data = json.loads(raw) if raw and not raw.startswith("[采集失败]") else []
    except Exception:
        data = []
    if isinstance(data, dict):
        data = [data]
    return {"ok": True, "printers": [item for item in data if isinstance(item, dict)]}