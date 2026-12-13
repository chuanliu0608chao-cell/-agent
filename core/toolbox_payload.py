# -*- coding: utf-8 -*-
"""工具箱参数化动作：参数消毒、命令拼装与提权执行。

从 core/toolbox.py 拆出：IP 设置 / 共享创建等带参数动作在此消毒后才落命令行，
再由 Elevated Helper 提权执行并回读验证。"""

import os
import re
from typing import Any, Dict, List, Optional

from core.paths import data_root


# ==========================================================================
# 四、参数化动作（IP 地址修改 / 恢复 DHCP）
# ==========================================================================
_IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")

def _safe(value: str, label: str, pattern: Optional[str] = None) -> str:
    """参数消毒：白名单字符 + 长度上限，绝不让引号进入命令行。"""
    value = (value or "").strip()
    if not value:
        raise ValueError("{}不能为空".format(label))
    if len(value) > 64:
        raise ValueError("{}过长".format(label))
    if pattern and not re.match(pattern, value):
        raise ValueError("{}格式不正确：{}".format(label, value))
    if re.search(r"['\"`;|&\r\n]", value):
        raise ValueError("{}含非法字符".format(label))
    return value

def _prefix_len(mask: str) -> int:
    """点分掩码 → 前缀长度；掩码非法直接报错。"""
    if not _IP_RE.match(mask or ""):
        raise ValueError("子网掩码格式不正确")
    parts = [int(x) for x in mask.split(".")]
    bits = "".join(bin(p)[2:].zfill(8) for p in parts)
    if "01" in bits:
        raise ValueError("子网掩码不连续：{}".format(mask))
    return bits.count("1")

def build_ip_plan(adapter: str, ip: str, mask: str, gateway: str, dns: str) -> Dict[str, Any]:
    """消毒并生成一份可读的变更计划（界面先展示，用户确认后才执行）。"""
    adapter = _safe(adapter, "网卡名")
    ip = _safe(ip, "IP 地址", r"^\d{1,3}(\.\d{1,3}){3}$")
    mask = _safe(mask, "子网掩码", r"^\d{1,3}(\.\d{1,3}){3}$")
    gateway = (gateway or "").strip()
    if gateway:
        gateway = _safe(gateway, "默认网关", r"^\d{1,3}(\.\d{1,3}){3}$")
    dns_list = [d.strip() for d in (dns or "").replace("，", ",").split(",") if d.strip()]
    for d in dns_list:
        _safe(d, "DNS", r"^\d{1,3}(\.\d{1,3}){3}$")
    return {
        "adapter": adapter,
        "ip": ip,
        "mask": mask,
        "prefix_len": _prefix_len(mask),
        "gateway": gateway,
        "dns": dns_list,
    }

def _ps_single_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"

def _safe_abs_path(value: Any, label: str) -> str:
    text = str(value or "").strip()
    if not text or len(text) > 240:
        raise ValueError(label + "为空或过长")
    if any(ch in text for ch in "\"'`;\r\n"):
        raise ValueError(label + "包含非法字符")
    if not re.match(r"^[A-Za-z]:\\", text):
        raise ValueError(label + "必须是绝对路径")
    return text

_SHARE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")

def _share_name(value: Any, label: str = "共享名") -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError("{}不能为空".format(label))
    if len(text) > 32:
        raise ValueError("{}过长（最多 32 字符）".format(label))
    if not _SHARE_NAME_RE.match(text):
        raise ValueError("{}含非法字符：{}".format(label, text))
    return text

def build_tool_payload(tool_id: str, params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """参数化动作 payload 的唯一生成来源（主程序与提权 Helper 共用）。

    Helper 侧会重新调用本函数生成命令，而不是执行外部传入的 command，
    因此即使临时 payload 文件被替换，也只能执行这里登记的动作。
    """
    params = params if isinstance(params, dict) else {}
    if tool_id == "apply_static_ip":
        dns_value = params.get("dns", "")
        if isinstance(dns_value, (list, tuple)):
            dns_value = ",".join(str(x) for x in dns_value)
        plan = build_ip_plan(params.get("adapter", ""), params.get("ip", ""),
                             params.get("mask", ""), params.get("gateway", ""),
                             dns_value)
        addr = _ps_single_quote(plan["adapter"])
        cmd = (
            "$a = Get-NetAdapter -Name {a} -ErrorAction SilentlyContinue; "
            "if (-not $a) {{ 'ADAPTER_NOT_FOUND'; exit 0 }}; "
            "$idx = $a.ifIndex; "
            "Remove-NetIPAddress -InterfaceIndex $idx -AddressFamily IPv4 -Confirm:$false -ErrorAction SilentlyContinue; "
            "Remove-NetRoute -InterfaceIndex $idx -Confirm:$false -ErrorAction SilentlyContinue; "
            "New-NetIPAddress -InterfaceIndex $idx -IPAddress {ip} -PrefixLength {plen}{gw} -ErrorAction SilentlyContinue | Out-Null; "
            "Set-DnsClientServerAddress -InterfaceIndex $idx -ServerAddresses {dns} -ErrorAction SilentlyContinue; "
            "(Get-NetIPAddress -InterfaceIndex $idx -AddressFamily IPv4 -ErrorAction SilentlyContinue).IPAddress -join ','"
        ).format(
            a=addr,
            ip=plan["ip"],
            plen=plan["prefix_len"],
            gw=(" -DefaultGateway " + plan["gateway"]) if plan["gateway"] else "",
            dns=(",".join(plan["dns"]) if plan["dns"] else "$null"),
        )
        verify = "(Get-NetIPAddress -InterfaceIndex (Get-NetAdapter -Name {}).ifIndex -AddressFamily IPv4).IPAddress -join ','".format(addr)
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": plan["ip"], "plan": plan,
                "params": {"adapter": plan["adapter"], "ip": plan["ip"],
                           "mask": plan["mask"], "gateway": plan["gateway"],
                           "dns": ",".join(plan["dns"])}}
    if tool_id == "restore_dhcp":
        adapter = _safe(params.get("adapter", ""), "网卡名")
        addr = _ps_single_quote(adapter)
        cmd = (
            "$a = Get-NetAdapter -Name {a} -ErrorAction SilentlyContinue; "
            "if (-not $a) {{ 'ADAPTER_NOT_FOUND'; exit 0 }}; "
            "$idx = $a.ifIndex; "
            "Set-NetIPInterface -InterfaceIndex $idx -Dhcp Enabled -ErrorAction SilentlyContinue; "
            "Set-DnsClientServerAddress -InterfaceIndex $idx -ResetServerAddresses -ErrorAction SilentlyContinue; "
            "ipconfig /renew | Out-Null; "
            "(Get-NetIPInterface -InterfaceIndex $idx -AddressFamily IPv4).Dhcp"
        ).format(a=addr)
        verify = "(Get-NetIPInterface -InterfaceIndex (Get-NetAdapter -Name {}).ifIndex -AddressFamily IPv4).Dhcp".format(addr)
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": "Enabled", "plan": {"adapter": adapter},
                "params": {"adapter": adapter}}
    if tool_id == "share_printer":
        printer = str(params.get("printer") or "").strip()
        share = str(params.get("share") or "").strip()
        if not printer:
            raise ValueError("未选择要共享的打印机")
        if not share or len(share) > 80 or any(ch in share for ch in '\\/[]:|<>+=;,?*"'):
            raise ValueError("共享名不合法（1-80 字符，不能包含 \\ / [ ] : | < > + = ; , ? * \"）")
        name_q = _ps_single_quote(printer)
        share_q = _ps_single_quote(share)
        cmd = (
            "Set-Printer -Name {n} -Shared $true -ShareName {s} -ErrorAction Stop; "
            "Set-Service LanmanServer -StartupType Automatic -ErrorAction SilentlyContinue; "
            "Start-Service LanmanServer -ErrorAction SilentlyContinue; "
            "foreach ($g in @('文件和打印机共享','File and Printer Sharing')) {{ "
            "Get-NetFirewallRule -DisplayGroup $g -ErrorAction SilentlyContinue | "
            "Enable-NetFirewallRule -ErrorAction SilentlyContinue }}; "
            "(Get-Printer -Name {n}).ShareName"
        ).format(n=name_q, s=share_q)
        verify = "(Get-Printer -Name {}).ShareName".format(name_q)
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": share, "plan": {"printer": printer, "share": share},
                "params": {"printer": printer, "share": share}}
    if tool_id == "pause_windows_update":
        try:
            days = int(params.get("days") or 30)
        except Exception:
            days = 30
        days = max(1, min(35, days))
        cmd = (
            "$p = 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings'; "
            "New-Item -Path $p -Force | Out-Null; "
            "$start = (Get-Date).ToUniversalTime(); $end = $start.AddDays({days}); "
            "$fmt = 'yyyy-MM-ddTHH:mm:ssZ'; "
            "Set-ItemProperty -Path $p -Name PauseUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseUpdatesExpiryTime -Value $end.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseFeatureUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseFeatureUpdatesEndTime -Value $end.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseQualityUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseQualityUpdatesEndTime -Value $end.ToString($fmt) -Force; "
            "(Get-ItemProperty -Path $p -Name PauseUpdatesExpiryTime).PauseUpdatesExpiryTime"
        ).format(days=days)
        verify = ("(Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings' "
                  "-Name PauseUpdatesExpiryTime -ErrorAction SilentlyContinue).PauseUpdatesExpiryTime")
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": None, "plan": {"days": days}, "params": {"days": days}}
    if tool_id == "resume_windows_update":
        cmd = (
            "$p = 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings'; "
            "foreach ($n in @('PauseUpdatesStartTime','PauseUpdatesExpiryTime',"
            "'PauseFeatureUpdatesStartTime','PauseFeatureUpdatesEndTime',"
            "'PauseQualityUpdatesStartTime','PauseQualityUpdatesEndTime')) { "
            "Remove-ItemProperty -Path $p -Name $n -Force -ErrorAction SilentlyContinue }; "
            "'resumed'"
        )
        verify = ("(Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings' "
                  "-Name PauseUpdatesExpiryTime -ErrorAction SilentlyContinue).PauseUpdatesExpiryTime")
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": "", "plan": {}, "params": {}}
    if tool_id == "remove_print_driver_package":
        published = str(params.get("published") or "").strip().lower()
        if not re.fullmatch(r"oem\d+\.inf", published):
            raise ValueError("发布名称不合法（应为 oemXX.inf 格式）")
        pub = _ps_single_quote(published)
        cmd = (
            "$out = (& pnputil.exe /delete-driver {pub} /uninstall /force 2>&1) | Out-String; "
            "if ($LASTEXITCODE -eq 0) {{ Write-Output ('DELETE_OK ' + $out.Trim()) }} "
            "else {{ Write-Output ('DELETE_FAIL ' + $out.Trim()) }}"
        ).format(pub=pub)
        verify = ("@(pnputil.exe /enum-drivers | Select-String -SimpleMatch {pub}).Count"
                  ).format(pub=pub)
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": "0", "plan": {"published": published},
                "params": {"published": published}}
    if tool_id == "export_driver_package":
        published = params.get("published") or []
        if isinstance(published, str):
            published = [published]
        clean: List[str] = []
        for name in published:
            text = str(name or "").strip().lower()
            if not re.fullmatch(r"oem\d+\.inf", text):
                raise ValueError("发布名称不合法（应为 oemXX.inf 格式）")
            clean.append(text)
        if not clean:
            raise ValueError("未选择要导出的驱动")
        base = _safe_abs_path(params.get("work_dir", ""), "导出工作目录")
        base_q = _ps_single_quote(base)
        loops = []
        for name in clean:
            loops.append(
                ("$dest = Join-Path {base} {pub}; "
                 "New-Item -ItemType Directory -Force -Path $dest | Out-Null; "
                 "$p = Start-Process -FilePath pnputil.exe "
                 "-ArgumentList @('/export-driver', {pub}, $dest) "
                 "-Wait -PassThru -NoNewWindow; "
                 "if ($p.ExitCode -eq 0) {{ Write-Output ('EXPORT_OK ' + {pub}) }} "
                 "else {{ Write-Output ('EXPORT_FAIL ' + {pub} + ' rc=' + $p.ExitCode) }}").format(
                    base=base_q, pub=_ps_single_quote(name))
            )
        cmd = "; ".join(loops) + (
            "; (Get-ChildItem -Path {base} -Directory -ErrorAction SilentlyContinue "
            "| Measure-Object).Count").format(base=base_q)
        verify = ("(Get-ChildItem -Path {base} -Directory -ErrorAction SilentlyContinue "
                  "| Measure-Object).Count").format(base=base_q)
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": str(len(clean)),
                "plan": {"published": clean, "work_dir": base},
                "params": {"published": clean, "work_dir": base}}
    if tool_id == "import_driver_package":
        entries = params.get("entries") or []
        base = _safe_abs_path(params.get("extract_dir", ""), "解压目录")
        clean_entries: List[Dict[str, str]] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            published = str(entry.get("published") or "").strip().lower()
            rel = str(entry.get("inf_rel") or "").strip()
            if not re.fullmatch(r"oem\d+\.inf", published):
                raise ValueError("发布名称不合法（应为 oemXX.inf 格式）")
            if not rel or ".." in rel or rel.startswith(("/", "\\")):
                raise ValueError("包内路径不合法")
            clean_entries.append({"published": published, "inf_rel": rel})
        if not clean_entries:
            raise ValueError("未选择要安装的驱动")
        base_q = _ps_single_quote(base)
        loops = []
        for entry in clean_entries:
            loops.append(
                ("$inf = Join-Path {base} {rel}; "
                 "if (-not (Test-Path $inf)) {{ Write-Output 'ADD_MISS {pub}' }} "
                 "else {{ $p = Start-Process -FilePath pnputil.exe "
                 "-ArgumentList @('/add-driver', $inf, '/install') "
                 "-Wait -PassThru -NoNewWindow; "
                 "if ($p.ExitCode -eq 0) {{ Write-Output ('ADD_OK ' + {pub}) }} "
                 "else {{ Write-Output ('ADD_FAIL ' + {pub} + ' rc=' + $p.ExitCode) }} }}").format(
                    base=base_q, rel=_ps_single_quote(entry["inf_rel"]),
                    pub=_ps_single_quote(entry["published"]))
            )
        cmd = "; ".join(loops) + (
            "; (Get-PrinterDriver -ErrorAction SilentlyContinue | Measure-Object).Count")
        return {"id": tool_id, "command": cmd, "verify": "",
                "expect": None,
                "plan": {"entries": clean_entries, "extract_dir": base},
                "params": {"entries": clean_entries, "extract_dir": base}}
    if tool_id == "set_default_printer":
        printer = _safe(params.get("printer", ""), "打印机名")
        name_q = _ps_single_quote(printer)
        cmd = (
            "$p = Get-Printer -Name {n} -ErrorAction Stop; "
            "$w = New-Object -ComObject WScript.Network; "
            "$w.SetDefaultPrinter($p.Name); "
            "(Get-CimInstance Win32_Printer | Where-Object {{ $_.Default }} | "
            "Select-Object -First 1).Name"
        ).format(n=name_q)
        verify = ("(Get-CimInstance Win32_Printer | Where-Object {{ $_.Default }} | "
                  "Select-Object -First 1).Name")
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": printer, "plan": {"printer": printer},
                "params": {"printer": printer}}
    if tool_id == "set_print_config":
        printer = _safe(params.get("printer", ""), "打印机名")
        paper = str(params.get("paper") or "").strip()
        duplex = str(params.get("duplex") or "").strip()
        color = str(params.get("color") or "").strip()
        if paper and paper not in ("A3", "A4", "A5", "Letter", "Legal"):
            raise ValueError("纸张只允许 A3/A4/A5/Letter/Legal")
        if duplex and duplex not in ("OneSided", "TwoSidedLongEdge", "TwoSidedShortEdge"):
            raise ValueError("双面模式不合法")
        if color and color not in ("Color", "Monochrome"):
            raise ValueError("颜色模式不合法")
        if not (paper or duplex or color):
            raise ValueError("至少选择一项：纸张 / 双面 / 颜色")
        name_q = _ps_single_quote(printer)
        extra = []
        if paper:
            extra.append("-PaperSize '{}'".format(paper))
        if duplex:
            extra.append("-DuplexingMode {}".format(duplex))
        if color:
            extra.append("-Color {}".format(color))
        cmd = (
            "Set-PrintConfiguration -PrinterName {n} {args} -ErrorAction Stop; "
            "Get-PrintConfiguration -PrinterName {n} | "
            "Select-Object PaperSize,DuplexingMode,Color | ConvertTo-Json -Compress"
        ).format(n=name_q, args=" ".join(extra))
        if paper:
            verify = ("Get-PrintConfiguration -PrinterName {} | "
                      "Select-Object -ExpandProperty PaperSize").format(name_q)
            expect = paper
        elif duplex:
            verify = ("Get-PrintConfiguration -PrinterName {} | "
                      "Select-Object -ExpandProperty DuplexingMode").format(name_q)
            expect = duplex
        else:
            verify = ("Get-PrintConfiguration -PrinterName {} | "
                      "Select-Object -ExpandProperty Color").format(name_q)
            expect = color
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": expect,
                "plan": {"printer": printer, "paper": paper,
                         "duplex": duplex, "color": color},
                "params": {"printer": printer, "paper": paper,
                           "duplex": duplex, "color": color}}
    if tool_id == "read_printer_acl":
        cmd = (
            "$rows = @(Get-Printer | ForEach-Object { [ordered]@{ "
            "name = [string]$_.Name; sddl = [string]$_.PermissionSDDL } }); "
            "$rows | ConvertTo-Json -Depth 3 -Compress"
        )
        return {"id": tool_id, "command": cmd, "verify": "", "expect": None,
                "plan": {}, "params": {}}
    if tool_id == "share_scan_folder":
        folder = _safe_abs_path(params.get("path", ""), "共享路径")
        share = _share_name(params.get("share", ""))
        share_q = _ps_single_quote(share)
        folder_q = _ps_single_quote(folder)
        cmd = (
            "$n = {n}; $p = {p}; "
            "if (Get-SmbShare -Name $n -ErrorAction SilentlyContinue) {{ "
            "Remove-SmbShare -Name $n -Force -ErrorAction SilentlyContinue }}; "
            "New-SmbShare -Name $n -Path $p -ContinuouslyAvailable:$false -ErrorAction Stop; "
            "Grant-SmbShareAccess -Name $n -AccountName 'BUILTIN\\Users' -AccessRight Change "
            "-ErrorAction SilentlyContinue; "
            "(Get-SmbShare -Name $n -ErrorAction SilentlyContinue).Name"
        ).format(n=share_q, p=folder_q)
        verify = "(Get-SmbShare -Name {n} -ErrorAction SilentlyContinue).Name".format(n=share_q)
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": share,
                "plan": {"folder": folder, "share": share},
                "params": {"path": folder, "share": share}}
    if tool_id == "unshare_scan_folder":
        share = _share_name(params.get("share", ""))
        share_q = _ps_single_quote(share)
        cmd = (
            "$n = {n}; "
            "Remove-SmbShare -Name $n -Force -ErrorAction SilentlyContinue; "
            "(Get-SmbShare -Name $n -ErrorAction SilentlyContinue | Measure-Object).Count"
        ).format(n=share_q)
        verify = ("(Get-SmbShare -Name {n} -ErrorAction SilentlyContinue | "
                  "Measure-Object).Count").format(n=share_q)
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": "0",
                "plan": {"share": share},
                "params": {"share": share}}
    if tool_id == "client_raw_printer_add":
        from core import print_client as _print_client
        host = _print_client._host(str(params.get("host", "")))
        port = _print_client._port(params.get("port"))
        driver = _print_client._driver_name(str(params.get("driver", "")))
        name = _print_client._printer_name(str(params.get("name", "")))
        port_name = _print_client.port_name(host, port)
        port_q = _ps_single_quote(port_name)
        host_q = _ps_single_quote(host)
        driver_q = _ps_single_quote(driver)
        name_q = _ps_single_quote(name)
        cmd = (
            "if (-not (Get-PrinterPort -Name {port} -ErrorAction SilentlyContinue)) {{ "
            "Add-PrinterPort -Name {port} -PrinterHostAddress {host} -ErrorAction Stop }}; "
            "if (-not (Get-Printer -Name {name} -ErrorAction SilentlyContinue)) {{ "
            "Add-Printer -Name {name} -DriverName {driver} -PortName {port} -ErrorAction Stop }}; "
            "(Get-Printer -Name {name} -ErrorAction SilentlyContinue).PortName"
        ).format(port=port_q, host=host_q, name=name_q, driver=driver_q)
        verify = "(Get-Printer -Name {name} -ErrorAction SilentlyContinue).PortName".format(name=name_q)
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": port_name,
                "plan": {"host": host, "port": port, "driver": driver,
                         "name": name, "port_name": port_name},
                "params": {"host": host, "port": port, "driver": driver, "name": name}}
    if tool_id == "client_raw_printer_remove":
        from core import print_client as _print_client
        name = _print_client._printer_name(str(params.get("name", "")))
        name_q = _ps_single_quote(name)
        cmd = (
            "$p = (Get-Printer -Name {name} -ErrorAction SilentlyContinue).PortName; "
            "Remove-Printer -Name {name} -ErrorAction SilentlyContinue; "
            "if ($p) {{ Remove-PrinterPort -Name $p -ErrorAction SilentlyContinue }}; "
            "(Get-Printer | Where-Object {{ $_.Name -eq {name} }} | Measure-Object).Count"
        ).format(name=name_q)
        verify = ("(Get-Printer | Where-Object {{ $_.Name -eq {name} }} | "
                  "Measure-Object).Count").format(name=name_q)
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": "0",
                "plan": {"name": name},
                "params": {"name": name}}
    if tool_id == "set_classic_context_menu":
        mode = str(params.get("mode") or "").strip()
        if mode not in ("classic", "modern"):
            raise ValueError("模式不合法（classic/modern）")
        cmd = (
            "$key = 'HKCU:\\Software\\Classes\\CLSID\\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}'; "
            "if ('" + mode + "' -eq 'classic') { "
            "New-Item -Path ($key + '\\InprocServer32') -Force | Out-Null } "
            "else { Remove-Item -Path $key -Recurse -Force -ErrorAction SilentlyContinue }; "
            "Stop-Process -Name explorer -Force -ErrorAction SilentlyContinue; "
            "Start-Process explorer.exe; "
            "if (Test-Path ($key + '\\InprocServer32')) { 'classic' } else { 'modern' }"
        )
        verify = (
            "$key = 'HKCU:\\Software\\Classes\\CLSID\\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}'; "
            "if (Test-Path ($key + '\\InprocServer32')) { 'classic' } else { 'modern' }"
        )
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": mode,
                "plan": {"mode": mode}, "params": {"mode": mode}}
    if tool_id == "schedule_shutdown":
        minutes = int(params.get("minutes") or 0)
        if not (1 <= minutes <= 1440):
            raise ValueError("关机时间只允许 1-1440 分钟")
        cmd = (
            "shutdown /s /t {m} /c 'PrinterAgent scheduled shutdown - cancel with shutdown /a'; "
            "Get-Date -Format 'yyyy-MM-dd HH:mm:ss'"
        ).format(m=minutes)
        verify = ""
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": None,
                "plan": {"minutes": minutes}, "params": {"minutes": minutes}}
    if tool_id == "cancel_shutdown":
        cmd = "shutdown /a 2>&1 | Out-String; 'CANCELLED'"
        verify = ""
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": None,
                "plan": {}, "params": {}}
    if tool_id == "detect_windows_version":
        cmd = (
            "$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue; "
            "[ordered]@{ caption=$os.Caption; version=$os.Version; build=$os.BuildNumber; "
            "product_type=$os.ProductType; arch=$os.OSArchitecture } | ConvertTo-Json -Compress"
        )
        verify = "$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue; $os.Caption"
        return {"id": tool_id, "command": cmd, "verify": verify, "expect": None,
                "plan": {}, "params": {}}
    if tool_id == "pause_windows_update_prolonged":
        days = 35
        cmd = (
            "$p = 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings'; "
            "New-Item -Path $p -Force | Out-Null; "
            "$start = (Get-Date).ToUniversalTime(); $end = $start.AddDays({days}); "
            "$fmt = 'yyyy-MM-ddTHH:mm:ssZ'; "
            "Set-ItemProperty -Path $p -Name PauseUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseUpdatesExpiryTime -Value $end.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseFeatureUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseFeatureUpdatesEndTime -Value $end.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseQualityUpdatesStartTime -Value $start.ToString($fmt) -Force; "
            "Set-ItemProperty -Path $p -Name PauseQualityUpdatesEndTime -Value $end.ToString($fmt) -Force; "
            "(Get-ItemProperty -Path $p -Name PauseUpdatesExpiryTime).PauseUpdatesExpiryTime"
        ).format(days=days)
        verify = ("(Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings' "
                  "-Name PauseUpdatesExpiryTime -ErrorAction SilentlyContinue).PauseUpdatesExpiryTime")
        return {"id": tool_id, "command": cmd, "verify": verify,
                "expect": None, "plan": {"days": days}, "params": {"days": days}}
    if tool_id == "replace_print_service_file":
        source = _safe_abs_path(params.get("source", ""), "替换源文件路径")
        target = str(params.get("target", "")).strip().lower()
        allowed_targets = {"spoolsv.exe", "printfilterpipelinesvc.exe", "printconfig.dll"}
        if target not in allowed_targets:
            raise ValueError("目标文件不在替换白名单内：{}".format(target))
        sysdir = os.environ.get("SystemRoot", r"C:\Windows") + r"\System32"
        target_path = os.path.join(sysdir, target)
        target_q = _ps_single_quote(target_path)
        source_q = _ps_single_quote(source)
        backup_dir = str(data_root() / "backup" / "print_files")
        backup_q = _ps_single_quote(backup_dir)
        cmd = (
            "$src = {s}; $dst = {t}; $bdir = {b}; "
            "if (-not (Test-Path $src)) {{ Write-Output 'SOURCE_MISSING'; exit 0 }}; "
            "if (-not (Test-Path $dst)) {{ Write-Output 'TARGET_MISSING'; exit 0 }}; "
            "New-Item -ItemType Directory -Force -Path $bdir | Out-Null; "
            "$bak = Join-Path $bdir ($target + '.bak_' + (Get-Date -Format 'yyyyMMdd_HHmmss')); "
            "Copy-Item -Path $dst -Destination $bak -Force -ErrorAction Stop; "
            "$srcHash = (Get-FileHash $src -Algorithm SHA256).Hash; "
            "$dstHash = (Get-FileHash $dst -Algorithm SHA256).Hash; "
            "$bakHash = (Get-FileHash $bak -Algorithm SHA256).Hash; "
            "if ($bakHash -ne $dstHash) {{ Write-Output 'BACKUP_VERIFY_FAIL'; exit 0 }}; "
            "if ($srcHash -eq $dstHash) {{ Write-Output 'ALREADY_SAME'; exit 0 }}; "
            "Copy-Item -Path $src -Destination $dst -Force -ErrorAction Stop; "
            "Write-Output ('REPLACED ' + $bak)"
        ).format(s=source_q, t=target_q, b=backup_q)
        verify = ("if (Test-Path {t}) {{ 'EXISTS' }} else {{ 'MISSING' }}".format(t=target_q))
        return {"id": tool_id, "command": cmd, "verify": verify,
                "fail_marker": ("SOURCE_MISSING", "TARGET_MISSING",
                                "BACKUP_VERIFY_FAIL"),
                "expect": "EXISTS", "plan": {"source": source, "target": target,
                                             "backup_dir": backup_dir},
                "params": {"source": source, "target": target}}
    if tool_id == "restore_print_service_file":
        target = str(params.get("target", "")).strip().lower()
        allowed_targets = {"spoolsv.exe", "printfilterpipelinesvc.exe", "printconfig.dll"}
        if target not in allowed_targets:
            raise ValueError("目标文件不在还原白名单内：{}".format(target))
        backup_dir = str(data_root() / "backup" / "print_files")
        backup_q = _ps_single_quote(backup_dir)
        sysdir = os.environ.get("SystemRoot", r"C:\Windows") + r"\System32"
        target_path = os.path.join(sysdir, target)
        target_q = _ps_single_quote(target_path)
        cmd = (
            "$bdir = {b}; $dst = {t}; "
            "$bak = Get-ChildItem $bdir -Filter ($target + '.bak_*') -ErrorAction SilentlyContinue | "
            "Sort-Object LastWriteTime -Descending | Select-Object -First 1; "
            "if (-not $bak) {{ Write-Output 'NO_BACKUP'; exit 0 }}; "
            "Copy-Item -Path $bak.FullName -Destination $dst -Force -ErrorAction Stop; "
            "$h1 = (Get-FileHash $dst -Algorithm SHA256).Hash; "
            "$h2 = (Get-FileHash $bak.FullName -Algorithm SHA256).Hash; "
            "if ($h1 -eq $h2) {{ Write-Output ('RESTORED_FROM ' + $bak.Name + ' VERIFIED') }} "
            "else {{ Write-Output ('RESTORE_MISMATCH ' + $bak.Name) }}"
        ).format(b=backup_q, t=target_q)
        verify = ("if (Test-Path {t}) {{ 'EXISTS' }} else {{ 'MISSING' }}".format(t=target_q))
        return {"id": tool_id, "command": cmd, "verify": verify,
                "fail_marker": ("NO_BACKUP", "RESTORE_MISMATCH"),
                "expect": "EXISTS", "plan": {"target": target, "backup_dir": backup_dir},
                "params": {"target": target}}
    return None

def run_elevated_tool(tool_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """参数化动作的统一入口：消毒 → 组命令 → 交给 Helper 提权执行 → 回读验证。"""
    from core.elevation import run_elevated_payload
    payload = build_tool_payload(tool_id, params)
    if payload is None:
        return {"ok": False, "error": "未知工具动作: {}".format(tool_id)}
    return run_elevated_payload(payload)
