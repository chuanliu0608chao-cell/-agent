# -*- coding: utf-8 -*-
"""打印体检：本地打印、依赖服务、驱动闭环。

体检只读；修复动作仍回到智能修复中心或驱动库确认执行。
"""
import subprocess
from typing import Any, Dict, List

from core.collectors import run_ps


def _text(value: Any) -> str:
    return str(value or "").strip()


def _running(value: Any) -> bool:
    return _text(value).lower() == "running"


def _check(name: str, status: str, detail: str, action_id: str = "") -> Dict[str, Any]:
    return {"name": name, "status": status, "detail": detail, "action_id": action_id}


def collect_extra() -> Dict[str, Any]:
    """补充采集：默认打印机、脱机、PnP 问题设备、驱动签名、服务与监听端口。"""
    command = r'''
$out = [ordered]@{}
$out.default_printer = [string](Get-CimInstance Win32_Printer -Filter "Default='TRUE'" -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Name)
$out.offline = @(Get-CimInstance Win32_Printer -ErrorAction SilentlyContinue | Where-Object {$_.WorkOffline -eq $true -or $_.PrinterStatus -eq 7} | Select-Object Name,WorkOffline,PrinterStatus,DriverName,PortName)
$out.pnp_errors = @(Get-PnpDevice -Status Error -ErrorAction SilentlyContinue | Select-Object -First 20 -Property Status,Class,FriendlyName,InstanceId,Problem)
$out.driver_signed = @(Get-CimInstance Win32_PnPSignedDriver -Filter "DeviceClass='PRINTER'" -ErrorAction SilentlyContinue | Select-Object -First 30 -Property DeviceName,DriverVersion,IsSigned)
$out.services = [ordered]@{}
foreach ($svc in @("Spooler","RPCSS","RpcEptMapper","DcomLaunch","LanmanServer","LanmanWorkstation","FDResPub","fdPHost","SSDPSRV","upnphost","PlugPlay")) {
    $s = Get-Service $svc -ErrorAction SilentlyContinue
    $out.services[$svc] = [ordered]@{ status = [string]$s.Status; start_mode = [string]$s.StartType }
}
$out.shares = @(Get-SmbShare -ErrorAction SilentlyContinue | Select-Object Name,Path,Description)
$out.share_access = @(Get-SmbShare -ErrorAction SilentlyContinue | ForEach-Object { Get-SmbShareAccess -Name $_.Name -ErrorAction SilentlyContinue } | Select-Object Name,AccountName,AccessControlType,AccessRight)
$out.system_errors = @(Get-WinEvent -LogName System -MaxEvents 50 -ErrorAction SilentlyContinue | Where-Object {$_.LevelDisplayName -in @('Error','Critical','错误','严重')} | Select-Object TimeCreated,Id,LevelDisplayName,Message)
$out.print_operational = @(Get-WinEvent -LogName 'Microsoft-Windows-PrintService/Operational' -MaxEvents 30 -ErrorAction SilentlyContinue | Select-Object TimeCreated,Id,LevelDisplayName,Message)
$out.listen_ports = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object {$_.LocalPort -in @(135,139,445,631,9100,5357)} | Select-Object -ExpandProperty LocalPort -Unique)
$out | ConvertTo-Json -Depth 5 -Compress
'''
    raw = run_ps(command, timeout=45)
    import json
    try:
        data = json.loads(raw) if raw and not raw.startswith("[采集失败]") else {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    return data


def assess_local(data: Any, extra: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks = []
    spooler = getattr(data, "spooler", {}) or {}
    status = _text(spooler.get("status"))
    checks.append(_check(
        "Print Spooler",
        "PASS" if _running(status) else "FAIL",
        "当前状态：{}".format(status or "未知"),
        "" if _running(status) else "restart_spooler",
    ))

    jobs = getattr(data, "jobs", []) or []
    bad_jobs = [j for j in jobs if isinstance(j, dict)
                and any(word in _text(j.get("JobStatus")).lower()
                        for word in ("error", "paused", "blocked"))]
    checks.append(_check(
        "打印队列",
        "WARN" if jobs else "PASS",
        "队列作业 {} 个{}".format(
            len(jobs), "；异常/暂停 {} 个".format(len(bad_jobs)) if bad_jobs else ""),
        "clear_queue" if jobs else "",
    ))

    default = _text(extra.get("default_printer"))
    if not default:
        printers = getattr(data, "printers", []) or []
        default = next((_text(p.get("Name") or p.get("name"))
                        for p in printers if isinstance(p, dict)
                        and (p.get("Default") or p.get("default"))), "")
    checks.append(_check(
        "默认打印机",
        "PASS" if default else "WARN",
        "当前默认：{}".format(default or "未设置；部分程序会无法直接打印"),
    ))

    offline = extra.get("offline") or []
    if isinstance(offline, dict):
        offline = [offline]
    checks.append(_check(
        "脱机打印机",
        "FAIL" if offline else "PASS",
        "、".join(_text(p.get("Name")) for p in offline if isinstance(p, dict))
        if offline else "未发现脱机打印机",
    ))

    ports = getattr(data, "ports", []) or []
    tcp_ports = [p for p in ports if isinstance(p, dict)
                 and _text(p.get("PrinterHostAddress"))]
    checks.append(_check(
        "打印机端口",
        "PASS" if ports else "WARN",
        "共 {} 个端口，其中 TCP/IP {} 个".format(len(ports), len(tcp_ports)),
    ))

    drivers = getattr(data, "drivers", []) or []
    arch = _text((getattr(data, "system", {}) or {}).get("arch"))
    is_64 = ("64" in arch.lower()) or ("x64" in arch.lower())
    wrong = [d for d in drivers if isinstance(d, dict)
             and is_64 and "x86" in _text(d.get("PrinterEnvironment")).lower()]
    checks.append(_check(
        "打印驱动架构",
        "WARN" if wrong else "PASS",
        "系统 {}，驱动 {} 个{}".format(
            arch or "未知", len(drivers),
            "；检测到 {} 个 x86 驱动".format(len(wrong)) if wrong else ""),
    ))
    return checks


def assess_deps(data: Any, extra: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks = []
    services = extra.get("services") or {}
    if not isinstance(services, dict):
        services = {}
    if not services:
        checks.append(_check("打印依赖服务", "UNKNOWN", "未采集到服务状态"))
    else:
        missing = [name for name, value in services.items()
                   if isinstance(value, dict) and not _running(value.get("status"))]
        checks.append(_check(
            "打印依赖服务",
            "PASS" if not missing else "WARN",
            "未运行：{}".format("、".join(missing)) if missing else "全部关键服务运行中",
            "" if not missing else "restart_spooler",
        ))

    ports = extra.get("listen_ports") or []
    try:
        ports = sorted({int(p) for p in ports})
    except Exception:
        ports = []
    checks.append(_check(
        "共享/打印端口",
        "PASS" if any(p in (445, 9100, 631) for p in ports) else "WARN",
        "监听中：{}".format("、".join(str(p) for p in ports) if ports
                          else "未检测到 135/139/445/631/9100/5357"),
    ))

    firewall = getattr(data, "firewall", {}) or {}
    try:
        count = int(firewall.get("enabled_count") or 0)
    except Exception:
        count = 0
    checks.append(_check(
        "防火墙共享规则",
        "PASS" if count > 0 else "FAIL",
        "已启用 {} 条文件和打印机共享规则".format(count),
        "" if count > 0 else "enable_firewall_rules",
    ))

    discovery = getattr(data, "discovery", {}) or {}
    running = [k for k, v in discovery.items()
               if isinstance(v, dict) and _running(v.get("status"))]
    checks.append(_check(
        "网络发现",
        "PASS" if len(running) >= 2 else "WARN",
        "运行中：{}".format("、".join(running) if running else "无"),
        "" if len(running) >= 2 else "enable_discovery",
    ))

    registry = getattr(data, "registry", {}) or {}
    rpc = _text(registry.get("RpcAuthnLevelPrivacyEnabled"))
    checks.append(_check(
        "RPC 认证等级",
        "WARN" if rpc == "0" else "PASS",
        "RpcAuthnLevelPrivacyEnabled = {}".format(rpc or "未设置"),
        "set_rpc_auth_level" if rpc == "0" else "",
    ))

    signed = extra.get("driver_signed") or []
    unsigned = [d for d in signed if isinstance(d, dict)
                and str(d.get("IsSigned")).lower() in ("false", "0")]
    if not signed:
        signed_status, signed_detail = "UNKNOWN", "未采集到打印驱动签名"
    elif unsigned:
        signed_status = "WARN"
        signed_detail = "已检测 {} 个，未签名 {} 个".format(len(signed), len(unsigned))
    else:
        signed_status, signed_detail = "PASS", "已检测 {} 个，全部已签名".format(len(signed))
    checks.append(_check("驱动签名", signed_status, signed_detail))

    events = getattr(data, "events", []) or []
    errors = [e for e in events if isinstance(e, dict)
              and _text(e.get("LevelDisplayName")).lower() in
              ("error", "critical", "错误", "严重")]
    checks.append(_check(
        "打印事件日志",
        "WARN" if errors else "PASS",
        "最近 {} 条打印事件，其中错误 {} 条".format(len(events), len(errors)),
    ))

    shares = extra.get("shares") or []
    if isinstance(shares, dict):
        shares = [shares]
    access = extra.get("share_access") or []
    if isinstance(access, dict):
        access = [access]
    risky = [item for item in access if isinstance(item, dict)
             and str(item.get("AccountName", "")).lower() in ("everyone", "所有人", "anonymous logon")
             and str(item.get("AccessRight", "")).lower() in ("full", "change")]
    if not shares:
        checks.append(_check("共享权限", "UNKNOWN",
                             "未采集到共享信息；可能没有共享，或读取权限不足"))
    else:
        checks.append(_check(
            "共享权限",
            "WARN" if risky else "PASS",
            "共享 {} 个；宽权限（Everyone Full/Change）{} 条".format(len(shares), len(risky)),
        ))

    system_errors = extra.get("system_errors") or []
    if isinstance(system_errors, dict):
        system_errors = [system_errors]
    checks.append(_check(
        "系统事件日志",
        "WARN" if system_errors else "PASS",
        "最近 System 错误/严重事件 {} 条".format(len(system_errors)),
    ))

    ops = extra.get("print_operational") or []
    if isinstance(ops, dict):
        ops = [ops]
    ops_errors = [item for item in ops if isinstance(item, dict)
                  and str(item.get("LevelDisplayName", "")).lower() in ("error", "critical", "错误", "严重")]
    checks.append(_check(
        "打印操作日志",
        "WARN" if ops_errors else "PASS",
        "PrintService/Operational 最近 {} 条，错误 {} 条".format(len(ops), len(ops_errors)),
    ))
    return checks


def assess_drivers(data: Any, extra: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks = []
    pnp = extra.get("pnp_errors") or []
    if isinstance(pnp, dict):
        pnp = [pnp]
    printer_pnp = [p for p in pnp if isinstance(p, dict)
                   and _text(p.get("Class")).lower() in ("printer", "usb", "ports", "system")]
    checks.append(_check(
        "问题设备",
        "WARN" if printer_pnp else "PASS",
        "，".join("{}（{}）".format(_text(p.get("FriendlyName")), _text(p.get("Class")))
                 for p in printer_pnp[:5])
        if printer_pnp else "未发现打印机/端口类异常设备",
    ))

    drivers = getattr(data, "drivers", []) or []
    arch = _text((getattr(data, "system", {}) or {}).get("arch"))
    is_64 = ("64" in arch.lower()) or ("x64" in arch.lower())
    wrong = [d for d in drivers if isinstance(d, dict)
             and is_64 and "x86" in _text(d.get("PrinterEnvironment")).lower()]
    checks.append(_check(
        "驱动架构匹配",
        "WARN" if wrong else "PASS",
        "系统 {}，x86 驱动 {} 个".format(arch or "未知", len(wrong)),
    ))

    return checks


def assess_converters(extra: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Office/PDF 转换器兼容性：Filee、Office COM、LibreOffice。"""
    checks: List[Dict[str, Any]] = []
    try:
        from core.office_convert import find_filee, find_soffice, office_com_available
    except Exception as exc:
        return [_check("转换器", "UNKNOWN", "无法加载转换器模块：{}".format(exc))]

    filee = find_filee()
    checks.append(_check(
        "Filee CLI",
        "PASS" if filee else "WARN",
        "已找到：{}".format(filee) if filee else
        "未配置 Filee；可在打印工具 → 手机扫码打印中选择 filee-cli.exe",
    ))

    if filee:
        safe = filee.replace("'", "''")
        version = ""
        try:
            version = (run_ps(
                "(Get-Item -LiteralPath '{}').VersionInfo.FileVersion".format(safe),
                timeout=10) or "").strip()
        except Exception:
            version = ""
        runnable = None
        if filee.lower().endswith("cli.exe"):
            try:
                proc = subprocess.run([filee, "--help"], capture_output=True,
                                      timeout=8, creationflags=0x08000000)
                runnable = proc.returncode in (0, 1)
            except Exception:
                runnable = False
        dotnet = "未在 PATH 检测到 dotnet 命令"
        try:
            runtimes = run_ps("dotnet --list-runtimes", timeout=15) or ""
            if "Microsoft.NETCore.App 10." in runtimes:
                dotnet = "10.x"
            elif "Microsoft.NETCore.App" in runtimes:
                dotnet = "已安装，但未检测到 10.x"
        except Exception:
            pass
        ready = runnable is True or (runnable is None and bool(version))
        checks.append(_check(
            "Filee 运行环境",
            "PASS" if ready else "WARN",
            "版本：{}；CLI 自检：{}；.NET：{}（self-contained 发布可忽略 .NET 提示）".format(
                version or "未知",
                "通过" if runnable is True else ("失败" if runnable is False else "GUI 版未自检"),
                dotnet),
        ))

    office_ok = office_com_available()
    checks.append(_check(
        "Microsoft Office COM",
        "PASS" if office_ok else "WARN",
        "可用" if office_ok else
        "未检测到 Office；DOCX/XLSX/PPTX 将回退到 Filee 或 LibreOffice",
    ))

    soffice = find_soffice()
    checks.append(_check(
        "LibreOffice",
        "PASS" if soffice else "WARN",
        "已找到：{}".format(soffice) if soffice else
        "未找到 soffice.exe；旧格式 DOC/XLS/PPT 需要 LibreOffice",
    ))
    return checks


def assess(data: Any, extra: Dict[str, Any]) -> Dict[str, Any]:
    if data is None:
        return {"local": [], "deps": [], "drivers": [], "extra": extra or {}}
    deps = assess_deps(data, extra or {})
    deps.extend(assess_converters(extra or {}))
    return {
        "local": assess_local(data, extra or {}),
        "deps": deps,
        "drivers": assess_drivers(data, extra or {}),
        "extra": extra or {},
    }