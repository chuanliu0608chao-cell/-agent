# -*- coding: utf-8 -*-
"""打印机高级配置（只读）：端口与监视器、Point and Print 策略、队列参数、ACL、打印处理器。

安全约束：
- 只使用 Get-* / 注册表读取，不含任何 Set-/Remove-/New- 命令；
- 结果仅用于呈现与解释，不提供一键修改；
- ACL 只回显 SDDL 与简单标记，不做权限改写。
"""
import json
import time
from typing import Any, Dict, List

from core.collectors import run_ps

EXTRA_SERVICES = [
    "PrintNotify", "Http", "LPDSVC", "SNMP", "bthserv", "PrintWorkflowUserSvc",
]

POLICY_FIELDS = {
    "RestrictDriverInstallationToAdministrators": "仅管理员可安装打印驱动",
    "RpcAuthnLevelPrivacyEnabled": "RPC 认证等级隐私（0=兼容旧客户端）",
    "EnabledProtocols": "打印服务器启用协议（SMB/RPC/HTTP）",
    "CopyFilesPolicy": "驱动文件下发策略",
    "RegisterSpoolerRemoteRpcEndPoint": "远程 Spooler RPC 端点注册",
    "UseSharedSpooler": "共享 Spooler（打印服务器模式）",
    "PointAndPrint_Restricted": "Point and Print 限制安装",
    "PointAndPrint_TrustedServers": "Point and Print 仅信任服务器",
    "PointAndPrint_InForest": "Point and Print 仅限林内",
    "PointAndPrint_NoWarningNoElevationOnInstall": "安装时不警告不提权",
}


def _json(command: str, timeout: int = 45) -> Any:
    raw = run_ps(command, timeout=timeout)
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
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def collect_ports_and_policies() -> Dict[str, Any]:
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$ports = @(Get-PrinterPort | Select-Object Name,Description,PrinterHostAddress,"
        "PrinterPortNumber,SNMPEnabled,SNMPCommunity,LprQueueName); "
        "$mons = @(Get-ChildItem 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Print\\Monitors' "
        "| ForEach-Object { [ordered]@{ name = $_.PSChildName; "
        "driver = [string](Get-ItemProperty $_.PSPath).Driver } }); "
        "$procs = @(Get-ChildItem "
        "'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Print\\Environments\\Windows x64\\Print Processors' "
        "| ForEach-Object { [ordered]@{ name = $_.PSChildName; "
        "driver = [string](Get-ItemProperty $_.PSPath).Driver } }); "
        "$pol = 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows NT\\Printers'; "
        "$pp = $pol + '\\PointAndPrint'; "
        "$ctl = 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Print'; "
        "function Rd($path, $name) { "
        "$v = (Get-ItemProperty -Path $path -Name $name -ErrorAction SilentlyContinue).$name; "
        "if ($null -eq $v) { '' } else { [string]$v } }; "
        "$policies = [ordered]@{ "
        "RestrictDriverInstallationToAdministrators = Rd $ctl 'RestrictDriverInstallationToAdministrators'; "
        "RpcAuthnLevelPrivacyEnabled = Rd $ctl 'RpcAuthnLevelPrivacyEnabled'; "
        "EnabledProtocols = Rd $pol 'EnabledProtocols'; "
        "CopyFilesPolicy = Rd $pol 'CopyFilesPolicy'; "
        "RegisterSpoolerRemoteRpcEndPoint = Rd $pol 'RegisterSpoolerRemoteRpcEndPoint'; "
        "UseSharedSpooler = Rd $pol 'UseSharedSpooler'; "
        "PointAndPrint_Restricted = Rd $pp 'Restricted'; "
        "PointAndPrint_TrustedServers = Rd $pp 'TrustedServers'; "
        "PointAndPrint_InForest = Rd $pp 'InForest'; "
        "PointAndPrint_NoWarningNoElevationOnInstall = Rd $pp 'NoWarningNoElevationOnInstall' }; "
        "[ordered]@{ ports = $ports; monitors = $mons; processors = $procs; "
        "policies = $policies } | ConvertTo-Json -Depth 5 -Compress"
    )
    data = _json(cmd, timeout=40)
    if not isinstance(data, dict):
        return {"ports": [], "monitors": [], "processors": [], "policies": {},
                "error": "端口/策略采集失败"}
    return {
        "ports": _as_list(data.get("ports")),
        "monitors": _as_list(data.get("monitors")),
        "processors": _as_list(data.get("processors")),
        "policies": data.get("policies") if isinstance(data.get("policies"), dict) else {},
    }


def collect_printers() -> Dict[str, Any]:
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$rows = @(Get-CimInstance Win32_Printer | ForEach-Object { [ordered]@{ "
        "name = [string]$_.Name; driver = [string]$_.DriverName; port = [string]$_.PortName; "
        "shared = [bool]$_.Shared; share_name = [string]$_.ShareName; "
        "default = [bool]$_.Default; processor = [string]$_.PrintProcessor; "
        "data_type = [string]$_.DataType; keep_jobs = [bool]$_.KeepPrintedJobs; "
        "priority = [int]$_.Priority; separator = [string]$_.SeparatorFile; "
        "work_offline = [bool]$_.WorkOffline; status = [int]$_.ExtendedPrinterStatus } }); "
        "$acl = @(Get-Printer | ForEach-Object { [ordered]@{ name = [string]$_.Name; "
        "sddl = [string]$_.PermissionSDDL } }); "
        "[ordered]@{ printers = $rows; acl = $acl } | ConvertTo-Json -Depth 4 -Compress"
    )
    data = _json(cmd, timeout=50)
    if not isinstance(data, dict):
        return {"printers": [], "acl": [], "error": "打印机参数采集失败"}
    return {"printers": _as_list(data.get("printers")), "acl": _as_list(data.get("acl"))}


def collect_extra_services() -> List[Dict[str, Any]]:
    names = ",".join("'{}'".format(n) for n in EXTRA_SERVICES)
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$names = @(" + names + "); "
        "$rows = @(); "
        "foreach ($n in $names) { "
        "$s = Get-Service $n -ErrorAction SilentlyContinue; "
        "if ($s) { $rows += [ordered]@{ name = $n; display = [string]$s.DisplayName; "
        "status = [string]$s.Status; start = [string]$s.StartType } } "
        "else { $rows += [ordered]@{ name = $n; display = ''; status = '未安装'; start = '' } } }; "
        "$rows | ConvertTo-Json -Depth 3 -Compress"
    )
    data = _json(cmd, timeout=25)
    return _as_list(data)


def acl_flags(sddl: str) -> List[str]:
    text = str(sddl or "")
    flags = []
    if "WD" in text:
        flags.append("含 Everyone")
    if "AU" in text:
        flags.append("含 Authenticated Users")
    if "BA" in text:
        flags.append("含 Administrators")
    return flags


def collect(days: int = 7) -> Dict[str, Any]:
    started = time.time()
    first = collect_ports_and_policies()
    second = collect_printers()
    services = collect_extra_services()
    acl = []
    for item in second.get("acl") or []:
        acl.append({
            "name": item.get("name") or "",
            "sddl": item.get("sddl") or "",
            "flags": acl_flags(item.get("sddl") or ""),
        })
    policies = []
    for key, label in POLICY_FIELDS.items():
        raw = (first.get("policies") or {}).get(key, "")
        policies.append({
            "key": key,
            "label": label,
            "value": "" if raw is None else str(raw),
            "set": str(raw).strip() != "",
        })
    return {
        "ok": True,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "ports": first.get("ports") or [],
        "monitors": first.get("monitors") or [],
        "processors": first.get("processors") or [],
        "policies": policies,
        "printers": second.get("printers") or [],
        "acl": acl,
        "services": services,
        "errors": [e for e in (first.get("error"), second.get("error")) if e],
        "elapsed_ms": int((time.time() - started) * 1000),
    }