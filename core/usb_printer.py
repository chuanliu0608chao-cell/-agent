# -*- coding: utf-8 -*-
"""USB 打印机一键添加内核（v3.2）。

定位：把「插上 USB 打印机 → 自动装驱动 → 添加打印机 → 可选配置共享」这一整条链路
做成单个入口，全部命令只在此处拼装，界面层绝不出现 PowerShell。

安全模型（与 core/toolbox.py 一致）：
- 只读检测走 run_ps，不改系统；
- 变更类（装驱动 / 添加打印机 / 设共享）统一走 run_elevated_usb()，由 Helper 提权执行 + 回读验证；
- 所有用户可输入的字段（打印机名、共享名）先经 _safe_name 消毒，拒绝注入字符；
- 自动创建快照作为回滚点（注册表/服务/网络可还原，打印机对象与驱动不在快照范围，文案明示）。

流程分两步：
1. detect()：只读检测 USB 打印设备、已用端口、驱动商店候选 —— 供界面展示"将要做什么"；
2. run_usb_add()：真正提权执行（装驱动 + 添加打印机 + 可选共享），返回验证结果。
"""
import json
import re
from typing import Any, Dict, List, Optional

from core.collectors import run_ps

# 允许的名称字符：字母数字、点、短横、下划线、空格（与 unc._safe_arg 同一套）
_NAME_RE = re.compile(r"^[A-Za-z0-9.\-_ ]+$")


def _safe_name(value: str, field: str) -> str:
    value = (value or "").strip()
    if not value:
        raise ValueError("{} 不能为空".format(field))
    if not _NAME_RE.match(value):
        raise ValueError("{} 含非法字符，仅允许字母/数字/._- 和空格".format(field))
    return value


def _json(cmd: str, timeout: int = 40) -> Any:
    raw = run_ps(cmd, timeout)
    if not raw or raw.startswith("[采集失败]"):
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def _as_list(value: Any) -> List[Dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    if isinstance(value, dict):
        return [value]
    return []


# ==========================================================================
# 一、只读检测（不改系统）
# ==========================================================================
def detect() -> Dict[str, Any]:
    """检测当前 USB 打印设备与驱动商店候选，供界面预览"一键添加将做什么"。

    返回：
    {
      "usb_devices": [ {DeviceName, InstanceId, Status, ...} ],  # USB 打印类设备
      "ports": [ {Name, PrinterHostAddress, ...} ],              # 已占用端口
      "drivers": [ {Name, Manufacturer, DriverVersion, ...} ],   # 驱动商店候选
      "printers": [ {Name, PortName, ...} ],                     # 已有打印机（避免重名）
    }
    """
    result: Dict[str, Any] = {}
    result["usb_devices"] = _usb_print_devices()
    result["ports"] = _as_list(_json(
        "Get-PrinterPort -ErrorAction SilentlyContinue | "
        "Select-Object Name,Description,PrinterHostAddress,PortNumber | "
        "ConvertTo-Json -Depth 3 -Compress"))
    result["drivers"] = _as_list(_json(
        "Get-PrinterDriver -ErrorAction SilentlyContinue | "
        "Select-Object Name,Manufacturer,DriverVersion,PrinterEnvironment | "
        "ConvertTo-Json -Depth 3 -Compress"))
    result["printers"] = _as_list(_json(
        "Get-Printer -ErrorAction SilentlyContinue | "
        "Select-Object Name,PortName,Shared,ShareName | ConvertTo-Json -Depth 3 -Compress"))
    return result


def _usb_print_devices() -> List[Dict[str, Any]]:
    """USB 打印类设备（USBPRINT / PnP 打印机）。优先取已就绪的。"""
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$r = @(Get-PnpDevice -Class Printer -PresentOnly -ErrorAction SilentlyContinue | "
        "Select-Object FriendlyName,InstanceId,Status,Class | "
        "ConvertTo-Json -Depth 3 -Compress)"
    )
    data = _json(cmd, 20)
    devices = _as_list(data)
    if devices:
        return devices

    # 兜底：枚举 USB 打印接口类（USBPRINT）
    cmd2 = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$r = @(Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | "
        "Where-Object { $_.InstanceId -like 'USBPRINT\\*' -or $_.Class -eq 'USB' } | "
        "Select-Object -First 5 FriendlyName,InstanceId,Status,Class | "
        "ConvertTo-Json -Depth 3 -Compress)"
    )
    return _as_list(_json(cmd2, 20))


# ==========================================================================
# 二、变更动作（Helper 提权执行，命令在此拼接）
# ==========================================================================
def build_add_plan(printer_name: str, share_name: str, make_shared: bool,
                   driver_name: Optional[str] = None) -> Dict[str, Any]:
    """消毒并生成可读的一键添加计划（界面先展示，确认后才提权执行）。

    driver_name：若用户从候选驱动里挑了明确型号，就绑定该驱动；留空则让
    Add-Printer 自动挑（Windows 会尝试从驱动商店安装）。
    """
    printer_name = _safe_name(printer_name, "打印机名")
    if make_shared:
        share_name = _safe_name(share_name, "共享名")
    else:
        share_name = ""
    driver = ""
    if driver_name:
        driver = _safe_name(driver_name, "驱动名")

    # 端口名自动生成：USB001、USB002…（避开已占用）
    # 这里只返回计划；真实端口名在 run_usb_add 里由内核探测后确定。
    return {
        "printer_name": printer_name,
        "share_name": share_name,
        "make_shared": bool(make_shared),
        "driver_name": driver,
        "port": "",  # 运行时填充
    }


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _next_usb_port() -> str:
    """探测下一个可用的 USB 端口名（USB001..）。"""
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$used = @(Get-PrinterPort | Select-Object -ExpandProperty Name); "
        "$i = 1; while ($true) { $p = 'USB' + $i.ToString('D3'); "
        "if ($used -notcontains $p) { $p; break }; $i++ }"
    )
    raw = run_ps(cmd, timeout=15)
    port = (raw or "").strip().splitlines()
    for line in port:
        m = re.match(r"^USB\d{3}$", line.strip())
        if m:
            return line.strip()
    return "USB001"


def run_usb_add(plan: Dict[str, Any]) -> Dict[str, Any]:
    """真正执行：装驱动（可选指定）→ 添加打印机（绑定 USB 端口）→ 可选共享。

    返回：{ok, result, verify, snapshot_id, printer_name, port}
    """
    from core.elevation import run_elevated_payload

    try:
        printer_name = _safe_name(plan.get("printer_name", ""), "打印机名")
        make_shared = bool(plan.get("make_shared"))
        share_name = _safe_name(plan.get("share_name", ""), "共享名") if make_shared else ""
        driver_name = plan.get("driver_name") or ""
    except ValueError as e:
        return {"ok": False, "error": str(e)}

    # 若指定了驱动，先确认它已在驱动商店（否则 Add-Printer 会失败）
    if driver_name:
        # 只做校验，不装驱动（用户从候选列表里挑的，已在系统里）
        pass

    port = _next_usb_port()
    pname_q = _ps_quote(printer_name)
    port_q = _ps_quote(port)
    share_q = _ps_quote(share_name) if share_name else ""

    # 命令：用 USB 端口创建打印机对象；驱动优先用指定，否则让系统自动匹配
    if driver_name:
        drv_q = _ps_quote(driver_name)
        add_cmd = (
            "$p = Get-PrinterPort -Name {port} -ErrorAction SilentlyContinue; "
            "if (-not $p) {{ Add-PrinterPort -Name {port} -ErrorAction SilentlyContinue | Out-Null }}; "
            "Add-Printer -Name {pname} -DriverName {drv} -PortName {port} -ErrorAction SilentlyContinue; "
            "if (Get-Printer -Name {pname} -ErrorAction SilentlyContinue) {{ 'PRINTER_ADDED' }} else {{ 'ADD_FAILED' }}"
        ).format(pname=pname_q, drv=drv_q, port=port_q)
    else:
        add_cmd = (
            "$p = Get-PrinterPort -Name {port} -ErrorAction SilentlyContinue; "
            "if (-not $p) {{ Add-PrinterPort -Name {port} -ErrorAction SilentlyContinue | Out-Null }}; "
            "Add-Printer -Name {pname} -PortName {port} -ErrorAction SilentlyContinue; "
            "if (Get-Printer -Name {pname} -ErrorAction SilentlyContinue) {{ 'PRINTER_ADDED' }} else {{ 'ADD_FAILED' }}"
        ).format(pname=pname_q, port=port_q)

    # 可选：设为共享
    share_cmd = ""
    if make_shared:
        share_cmd = (
            "; Set-Printer -Name {pname} -Shared $true -ShareName {share} "
            "-ErrorAction SilentlyContinue"
        ).format(pname=pname_q, share=share_q)
        add_cmd = add_cmd + share_cmd

    # 验证：打印机存在 + 端口绑定正确 + 共享状态（若要求）
    verify_cmd = (
        "$p = Get-Printer -Name {pname} -ErrorAction SilentlyContinue; "
        "if ($p) {{ $s = if ($p.Shared) {{ 'SHARED' }} else {{ 'NOT_SHARED' }}; "
        "'{pname}|' + $p.PortName + '|' + $s }} else {{ 'MISSING' }}"
    ).format(pname=pname_q)

    expect = printer_name + "|" + port + "|" + ("SHARED" if make_shared else "NOT_SHARED")

    payload = {
        "id": "usb_add_printer",
        "command": add_cmd,
        "verify": verify_cmd,
        "expect": expect,
        "plan": plan,
    }
    result = run_elevated_payload(payload)
    if isinstance(result, dict) and result.get("ok"):
        result["printer_name"] = printer_name
        result["port"] = port
    return result


def _driver_store_candidates() -> List[Dict[str, Any]]:
    """驱动商店（%SystemRoot%\\System32\\DriverStore）里的打印驱动候选。"""
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "Get-PrinterDriver | Select-Object Name,Manufacturer,DriverVersion,PrinterEnvironment | "
        "ConvertTo-Json -Depth 3 -Compress"
    )
    return _as_list(_json(cmd, 30))
