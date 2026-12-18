# -*- coding: utf-8 -*-
"""单机共享诊断的展示层。

评估用已经写好的 share_wizard.assess，纸张和端口结论只读。
不改 Point and Print，不把 RPC 认证写成 0，不改纸张，不删映射。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.models import DiagnosisData
from core.share_wizard import assess

_HIDE_ACTIONS = {
    "set_rpc_auth_level",
    "allow_insecure_guest",
    "fix_error_11b",
    "fix_error_709_rpc",
}
_RANK = {"FAIL": 0, "WARN": 1, "UNKNOWN": 2, "INFO": 3, "PASS": 4}
_EXTRAS_PS = r'''
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$mode = Get-ItemProperty 'HKCU:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Windows' -Name LegacyDefaultPrinterMode -ErrorAction SilentlyContinue
$manage = $true
if ($mode -and [int]$mode.LegacyDefaultPrinterMode -eq 1) { $manage = $false }
$def = ''
$cur = Get-CimInstance Win32_Printer -Filter "Default=True" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($cur) { $def = [string]$cur.Name }
$papers = @(Get-PrintConfiguration -ErrorAction SilentlyContinue | ForEach-Object { [ordered]@{ name=[string]$_.PrinterName; paper=[string]$_.PaperSize } })
$pkg = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Printers\PointAndPrint' -Name PackagePointAndPrintOnly -ErrorAction SilentlyContinue
$pkgText = if ($pkg) { [string]$pkg.PackagePointAndPrintOnly } else { '(未设置/默认)' }
[ordered]@{
  is_admin = [bool]$admin
  manage_default = [bool]$manage
  default_printer = [string]$def
  papers = @($papers)
  package_point_and_print = $pkgText
  culture = [string](Get-Culture).Name
} | ConvertTo-Json -Depth 4 -Compress
'''


def _rows(value: Any) -> List[Dict[str, Any]]:
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def _check(name: str, status: str, detail: str, tool_key: str = "") -> Dict[str, Any]:
    row = {"name": name, "status": status, "detail": detail, "action_id": ""}
    if tool_key:
        row["tool_key"] = tool_key
    return row


def _strip_downgrade(check: Dict[str, Any]) -> Dict[str, Any]:
    row = dict(check)
    if row.get("name") == "共享打印机" and row.get("status") == "FAIL":
        row["status"] = "WARN"
        row["detail"] = "本机没有对外共享的打印机。如果是来连接别人的共享，这不是这台电脑没开共享。"
        row["action_id"] = ""
        return row
    if row.get("action_id") in _HIDE_ACTIONS:
        row["action_id"] = ""
        detail = str(row.get("detail") or "")
        note = "这里只报告，不把认证或来宾登录写进系统。"
        if note not in detail:
            row["detail"] = (detail + note).strip()
    return row


def _merge(host: Dict[str, Any], client: Dict[str, Any]) -> List[Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for source in (host, client):
        for item in source.get("checks") or []:
            if not isinstance(item, dict):
                continue
            row = _strip_downgrade(item)
            name = str(row.get("name") or "")
            if not name:
                continue
            current = merged.get(name)
            if current is None:
                merged[name] = row
                order.append(name)
                continue
            if _RANK.get(str(row.get("status")), 9) < _RANK.get(str(current.get("status")), 9):
                merged[name] = row
    return [merged[name] for name in order]


def _expect_paper(culture: str) -> str:
    name = str(culture or "").strip().lower()
    if name.startswith("zh") or name.startswith("ja"):
        return "A4"
    if name.startswith("en-us") or name.startswith("en-ca"):
        return "Letter"
    return ""


def paper_findings(papers: Any, culture: str) -> List[Dict[str, Any]]:
    expect = _expect_paper(culture)
    if expect not in ("A4", "Letter"):
        return []
    found = []
    for row in _rows(papers):
        paper = str(row.get("paper") or "")
        if paper not in ("A4", "Letter") or paper == expect:
            continue
        found.append(_check(
            "纸张",
            "WARN",
            "队列「{}」纸张是 {}，这台电脑区域 {} 常见用 {}。只提示，不改纸张。".format(
                row.get("name") or "未命名", paper, culture or "未知", expect),
        ))
        if len(found) >= 4:
            break
    return found


def local_findings(printers: Any, registry: Any, extras: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """用已采集的打印机、注册表，加上纸张和默认打印机，写出只读结论。"""
    rows = _rows(printers)
    reg = registry if isinstance(registry, dict) else {}
    extra = extras if isinstance(extras, dict) else {}
    found: List[Dict[str, Any]] = []

    names = {str(row.get("Name") or row.get("name") or "") for row in rows}
    names.discard("")
    default_name = str(extra.get("default_printer") or "").strip()
    if default_name and default_name not in names:
        found.append(_check(
            "默认打印机",
            "WARN",
            "默认打印机「{}」不在当前队列里，常见表现是 0x00000709。不在这里改默认。".format(default_name),
        ))
    if extra.get("manage_default") is True:
        found.append(_check(
            "默认打印机由 Windows 管理",
            "WARN",
            "Windows 会自己换默认打印机，默认可能被改回去。不在这里关这个开关。",
        ))

    restrict = str(reg.get("RestrictDriverInstallationToAdministrators") or "").strip()
    unset = restrict in ("", "(未设置/默认)")
    if restrict == "0":
        found.append(_check(
            "Point and Print",
            "WARN",
            "驱动安装已经放宽到普通用户。这里只报告，不继续放宽，也不自动收紧。",
        ))
    elif restrict == "1" or unset:
        who = "未设置，较新的 Windows 默认只允许管理员安装驱动" if unset else "已设为仅管理员可安装驱动"
        user = "当前这个用户不是管理员。" if extra.get("is_admin") is False else "当前这个用户是管理员；普通用户来连时仍会碰到。"
        found.append(_check(
            "Point and Print",
            "WARN",
            "{}。{}连接共享可能报 0x0000011b 或 0x00000709。这里不改这条策略。".format(who, user),
        ))

    package = str(extra.get("package_point_and_print") or "").strip()
    if package == "1":
        found.append(_check(
            "包感知驱动限制",
            "WARN",
            "Package Point and Print 只允许包感知驱动。不是这类驱动时，连接会报 0x00000bcb。这里不改策略。",
        ))

    try:
        ghosts = int(str(reg.get("HKCU_Connections") or "0").strip() or "0")
    except ValueError:
        ghosts = 0
    unc = [
        row for row in rows
        if str(row.get("PortName") or row.get("port") or "").startswith("\\\\")
    ]
    if ghosts > len(unc):
        found.append(_check(
            "映射残留",
            "WARN",
            "用户映射记录 {} 条，能对上的共享队列 {} 台。可能有已经不存在的映射。不在这里删除。".format(
                ghosts, len(unc)),
        ))

    for row in rows:
        port = str(row.get("PortName") or row.get("port") or "")
        driver = str(row.get("DriverName") or row.get("driver") or "")
        name = str(row.get("Name") or row.get("name") or "未命名")
        if port.upper().startswith("WSD"):
            found.append(_check(
                "WSD 端口",
                "WARN",
                "队列「{}」用的是 WSD 端口，可能间歇掉线。不在这里改端口。".format(name),
            ))
        folded = driver.lower()
        if "ipp class" in folded or "microsoft ipp" in folded:
            found.append(_check(
                "通用 IPP 类驱动",
                "WARN",
                "队列「{}」用的是通用 IPP 类驱动，纸盒和双面可能不可用。".format(name),
                tool_key="driverstoreexplorer",
            ))
    found.extend(paper_findings(extra.get("papers"), str(extra.get("culture") or "")))
    return found


def external_line(findings: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]] = None) -> str:
    if not any(item.get("tool_key") == "driverstoreexplorer" for item in findings):
        return ""
    for tool in tools or []:
        if not isinstance(tool, dict) or tool.get("key") != "driverstoreexplorer":
            continue
        if tool.get("installed"):
            return "通用 IPP 类驱动可以到工具箱打开 DriverStore Explorer 查看旧驱动。本程序不内嵌。"
        home = str(tool.get("homepage") or "").strip()
        text = "通用 IPP 类驱动可以自行安装 DriverStore Explorer，再从工具箱打开。本程序不内嵌。"
        return text + (" " + home if home else "")
    return "通用 IPP 类驱动可以到工具箱查看 DriverStore Explorer。本程序不内嵌。"


def build_share_view(data: Optional[DiagnosisData], extras: Optional[Dict[str, Any]],
                     tools: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    printers: Any = []
    registry: Any = {}
    if data is not None:
        checks.extend(_merge(assess(data, "printer_host"), assess(data, "client")))
        printers = getattr(data, "printers", []) or []
        registry = getattr(data, "registry", {}) or {}
    checks.extend(local_findings(printers, registry, extras))
    return {
        "checks": checks,
        "external": external_line(checks, tools),
    }


def render_share(services: List[Dict[str, Any]], view: Dict[str, Any], wizard_error: str = "") -> str:
    lines = []
    if services:
        bits = []
        for row in services:
            state = "在运行" if row.get("running") else "没在运行"
            bits.append("{} {}".format(row.get("name") or "", state))
        lines.append("服务：" + "，".join(bits))
    if wizard_error:
        lines.append("共享评估这次没读全：{}".format(wizard_error))
    ranked = sorted(
        view.get("checks") or [],
        key=lambda item: _RANK.get(str(item.get("status")), 9),
    )
    shown = 0
    for item in ranked:
        status = str(item.get("status") or "")
        name = str(item.get("name") or "")
        keep = status in ("FAIL", "WARN") or name.startswith("Windows 受保护打印") or name.startswith("Legacy")
        if not keep:
            continue
        lines.append("[{}] {}：{}".format(status, name, item.get("detail") or ""))
        shown += 1
        if shown >= 12:
            break
    if not shown and not wizard_error:
        lines.append("共享评估没有需要处理的项。")
    if view.get("external"):
        lines.append(str(view["external"]))
    lines.append("这次只读。不改 Point and Print，不把 RPC 认证写成 0，不改纸张，不删除映射。")
    return "\n".join(lines)


def read_share_extras() -> Dict[str, Any]:
    from core.collectors import _parse_json, run_ps

    data = _parse_json(run_ps(_EXTRAS_PS, timeout=25))
    if not isinstance(data, dict):
        return {}
    papers = data.get("papers")
    data["papers"] = _rows(papers)
    return data
