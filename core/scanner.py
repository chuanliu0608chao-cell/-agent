# -*- coding: utf-8 -*-
"""复印机 / 扫描仪：设备探测、扫描配置、WIA 扫描与“扫描到文件夹”共享。

安全与兼容：
- 设备探测与扫描都走 Windows WIA（PowerShell COM），只读取设备并落盘图片，不改系统；
- 共享文件夹是唯一变更类能力，走 core/toolbox.run_elevated_tool 的白名单参数化动作，
  需要用户在界面二次确认后才会创建 SMB 共享；
- Pillow 只用于 PDF/JPEG 转换，缺失时仍会返回 PNG，不阻塞扫描主流程。
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config
from core.collectors import run_ps
from core.paths import data_root, is_portable
from core.toolbox import run_elevated_tool

# 便携模式把扫描件也放进 U 盘，避免换台电脑找不到上次扫的文件
SCAN_DEFAULT_DIR = (data_root() / "scans") if is_portable() \
    else Path.home() / "Documents" / "PrinterAgentScan"
DEFAULT_SHARE_NAME = "PrinterScan"
COLOR_MODES = {"color": "彩色", "gray": "灰度", "bw": "黑白"}
PAPERS = {"auto": "自动", "a4": "A4", "a5": "A5", "letter": "Letter",
          "legal": "Legal", "4x6": "4x6 照片"}
FORMATS = {"pdf": "PDF", "png": "PNG", "jpg": "JPEG"}
DPI_RANGE = (75, 1200)
MAX_PAGES = 20

# 纸张英寸尺寸（宽 × 高），用于计算 WIA 扫描幅面像素
_PAPER_INCH = {
    "a4": (8.27, 11.69),
    "a5": (5.83, 8.27),
    "letter": (8.5, 11.0),
    "legal": (8.5, 14.0),
    "4x6": (4.0, 6.0),
}

_DEFAULT_PROFILES: List[Dict[str, Any]] = [
    {"id": "doc_color_300", "name": "文档 · 彩色 300dpi", "dpi": 300,
     "color": "color", "paper": "a4", "format": "pdf", "duplex": False},
    {"id": "doc_gray_200", "name": "文档 · 灰度 200dpi", "dpi": 200,
     "color": "gray", "paper": "a4", "format": "pdf", "duplex": False},
    {"id": "photo_color_600", "name": "照片 · 彩色 600dpi", "dpi": 600,
     "color": "color", "paper": "4x6", "format": "jpg", "duplex": False},
]


# ------------------------------------------------------------------ 配置
def _default_output_dir() -> str:
    return str(SCAN_DEFAULT_DIR)


def _clamp_int(value: Any, low: int, high: int, default: int = 0) -> int:
    """把任意输入收敛成区间内的整数；非数字直接回落到默认值。"""
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _normalize_profile(raw: Dict[str, Any], profile_id: str = "") -> Dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    try:
        dpi = int(raw.get("dpi") or 300)
    except (TypeError, ValueError):
        dpi = 300
    dpi = max(DPI_RANGE[0], min(DPI_RANGE[1], dpi))
    color = str(raw.get("color") or "color").strip().lower()
    if color not in COLOR_MODES:
        color = "color"
    paper = str(raw.get("paper") or "a4").strip().lower()
    if paper not in PAPERS:
        paper = "a4"
    fmt = str(raw.get("format") or "pdf").strip().lower()
    if fmt not in FORMATS:
        fmt = "pdf"
    name = re.sub(r"\s+", " ", str(raw.get("name") or "")).strip()[:60]
    if not name:
        name = "{} · {}dpi".format(COLOR_MODES[color], dpi)
    pid = str(profile_id or raw.get("id") or "").strip()
    if not pid:
        pid = "profile_{}".format(abs(hash((name, dpi, color, paper, fmt))) % 10 ** 8)
    return {
        "id": re.sub(r"[^A-Za-z0-9_-]", "", pid)[:60] or "profile",
        "name": name,
        "dpi": dpi,
        "color": color,
        "paper": paper,
        "format": fmt,
        "duplex": bool(raw.get("duplex", False)),
        "brightness": _clamp_int(raw.get("brightness"), -100, 100),
        "contrast": _clamp_int(raw.get("contrast"), -100, 100),
    }


def get_scan_config() -> Dict[str, Any]:
    cfg = app_config.load_config()
    scan = cfg.get("scan") if isinstance(cfg.get("scan"), dict) else {}
    profiles = scan.get("profiles")
    if not isinstance(profiles, list) or not profiles:
        profiles = [dict(x) for x in _DEFAULT_PROFILES]
    normalized = []
    seen = set()
    for profile in profiles:
        item = _normalize_profile(profile)
        if item["id"] in seen:
            item["id"] = item["id"] + "_" + str(len(normalized))
        seen.add(item["id"])
        normalized.append(item)
    output_dir = str(scan.get("output_dir") or "").strip() or _default_output_dir()
    return {
        "output_dir": output_dir,
        "profiles": normalized,
        "last_device": str(scan.get("last_device") or ""),
        "share_name": _safe_share_name(scan.get("share_name") or DEFAULT_SHARE_NAME,
                                       strict=False),
    }


def _save_scan_config(scan: Dict[str, Any]) -> None:
    cfg = app_config.load_config()
    cfg["scan"] = scan
    app_config.save_config(cfg)


def save_profile(data: Dict[str, Any]) -> Dict[str, Any]:
    scan = get_scan_config()
    profile = _normalize_profile(data if isinstance(data, dict) else {})
    if not profile["name"]:
        return {"ok": False, "error": "配置名称不能为空"}
    profiles = list(scan.get("profiles") or [])
    for index, item in enumerate(profiles):
        if item.get("id") == profile["id"]:
            profiles[index] = profile
            break
        if item.get("name") == profile["name"]:
            return {"ok": False, "error": "已存在同名扫描配置"}
    else:
        profiles.append(profile)
    scan["profiles"] = profiles
    _save_scan_config(scan)
    return {"ok": True, "profile": profile, "profiles": profiles}


def delete_profile(profile_id: str) -> Dict[str, Any]:
    scan = get_scan_config()
    wanted = str(profile_id or "").strip()
    profiles = [p for p in scan.get("profiles") or [] if p.get("id") != wanted]
    if len(profiles) == len(scan.get("profiles") or []):
        return {"ok": False, "error": "扫描配置不存在"}
    scan["profiles"] = profiles
    _save_scan_config(scan)
    return {"ok": True, "profiles": profiles}


def reset_profiles() -> Dict[str, Any]:
    scan = get_scan_config()
    scan["profiles"] = [dict(x) for x in _DEFAULT_PROFILES]
    _save_scan_config(scan)
    return {"ok": True, "profiles": scan["profiles"]}


def set_output_dir(path: str) -> Dict[str, Any]:
    target = _safe_dir(path)
    scan = get_scan_config()
    scan["output_dir"] = str(target)
    _save_scan_config(scan)
    return {"ok": True, "output_dir": str(target)}


def _safe_dir(path: Any) -> Path:
    text = str(path or "").strip().strip('"')
    if not text:
        text = _default_output_dir()
    target = Path(text).expanduser()
    if not target.is_absolute():
        raise ValueError("目录必须是绝对路径")
    if any(ch in str(target) for ch in "\"'`;\r\n"):
        raise ValueError("目录包含非法字符")
    try:
        target.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        raise ValueError("无法创建目录：{}".format(exc))
    probe = target / ".pa_write_test"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except Exception as exc:
        raise ValueError("目录不可写：{}".format(exc))
    return target


# ------------------------------------------------------------------ 设备探测
def _json_raw(raw: str) -> Any:
    if not raw or raw.startswith("[采集失败]"):
        return None
    text = raw.strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except Exception:
        return None


_DETECT_SCRIPT = r'''
$ErrorActionPreference = 'SilentlyContinue'
$out = [ordered]@{ wia_available = $false; devices = @(); pnp_devices = @();
                   services = @(); error = '' }
try {
    $dm = New-Object -ComObject WIA.DeviceManager
    $out.wia_available = $true
    $wia = @()
    foreach ($info in @($dm.DeviceInfos)) {
        function GetProp($obj, $name) {
            try { return [string]$obj.Properties.Item($name).Value } catch { return '' }
        }
        $wia += [ordered]@{
            id = [string]$info.DeviceID
            name = (GetProp $info 'Name')
            description = (GetProp $info 'Description')
            type = [string]$info.Type
            port = (GetProp $info 'Port')
            server = (GetProp $info 'Server')
            manufacturer = (GetProp $info 'Manufacturer')
            source = 'WIA'
            scannable = $true
        }
    }
    $out.devices = @($wia)
} catch {
    $out.error = [string]$_.Exception.Message
}
$pnp = @()
try {
    $pnp = @(Get-PnpDevice -Class Image -ErrorAction SilentlyContinue |
        Where-Object { $_.Status -eq 'OK' } |
        Select-Object @{n='name';e={[string]$_.FriendlyName}},
                      @{n='id';e={[string]$_.InstanceId}},
                      @{n='status';e={[string]$_.Status}},
                      @{n='manufacturer';e={[string]$_.Manufacturer}},
                      @{n='source';e={'PnP'}},
                      @{n='scannable';e={$false}})
} catch {}
$out.pnp_devices = @($pnp)
$services = @()
foreach ($name in @('stisvc','WiaRpc')) {
    $s = Get-Service $name -ErrorAction SilentlyContinue
    $services += [ordered]@{
        name = [string]$name
        display = if ($s) { [string]$s.DisplayName } else { '' }
        status = if ($s) { [string]$s.Status } else { 'NotFound' }
        start = if ($s) { [string]$s.StartType } else { '' }
    }
}
$out.services = @($services)
$out | ConvertTo-Json -Depth 6 -Compress
'''


def detect_devices() -> Dict[str, Any]:
    raw = run_ps(_DETECT_SCRIPT, timeout=30)
    data = _json_raw(raw)
    if not isinstance(data, dict):
        return {
            "ok": False,
            "error": "无法枚举扫描设备：{}".format(raw[:300] if raw else "WIA 无返回"),
            "wia_available": False, "devices": [], "pnp_devices": [],
            "services": [], "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
    devices = data.get("devices") if isinstance(data.get("devices"), list) else []
    pnp = data.get("pnp_devices") if isinstance(data.get("pnp_devices"), list) else []
    # 只有 WIA 设备能直接扫描；PnP 图像设备用于提示“驱动已装但 WIA 未暴露”
    for item in devices:
        if isinstance(item, dict):
            item["kind"] = _kind_name(item.get("type"), item.get("name"))
            item["scannable"] = True
    for item in pnp:
        if isinstance(item, dict):
            item["kind"] = _kind_name("", item.get("name"))
            item["scannable"] = False
    return {
        "ok": True,
        "wia_available": bool(data.get("wia_available")),
        "devices": devices,
        "pnp_devices": pnp,
        "services": data.get("services") or [],
        "error": str(data.get("error") or ""),
        "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _kind_name(device_type: Any, name: Any = "") -> str:
    text = str(name or "")
    if any(word in text for word in ("一体机", "MFP", "多功能", "All-in-One", "AIO")):
        return "多功能一体机"
    try:
        number = int(str(device_type or "0"))
    except Exception:
        number = 0
    if number == 1:
        return "扫描仪"
    if number == 2:
        return "相机"
    if number == 3:
        return "视频设备"
    if any(word in text for word in ("扫描", "Scan", "scanner")):
        return "扫描仪"
    return "图像设备"


# ------------------------------------------------------------------ 扫描诊断
def _share_state(share_name: str) -> Dict[str, Any]:
    name = _safe_share_name(share_name, strict=False)
    cmd = (
        "$n = {}; "
        "$s = Get-SmbShare -Name $n -ErrorAction SilentlyContinue; "
        "[ordered]@{{exists=[bool]$s; name=[string]$s.Name; path=[string]$s.Path; "
        "description=[string]$s.Description}} | ConvertTo-Json -Compress"
    ).format(_ps_quote(name))
    data = _json_raw(run_ps(cmd, timeout=20))
    if not isinstance(data, dict):
        return {"exists": False, "name": name, "path": "", "error": "无法读取 SMB 共享状态"}
    return data


def _firewall_state() -> Dict[str, Any]:
    cmd = (
        "$groups=@('文件和打印机共享','File and Printer Sharing'); "
        "$rules=@(foreach($g in $groups){ Get-NetFirewallRule -DisplayGroup $g -ErrorAction SilentlyContinue }); "
        "$enabled=@($rules | Where-Object { $_.Enabled -eq 'True' }); "
        "[ordered]@{total=$rules.Count; enabled=$enabled.Count} | ConvertTo-Json -Compress"
    )
    data = _json_raw(run_ps(cmd, timeout=20))
    return data if isinstance(data, dict) else {"total": 0, "enabled": 0, "error": "无法读取防火墙规则"}


def scan_diagnostics() -> Dict[str, Any]:
    info = detect_devices()
    scan = get_scan_config()
    checks: List[Dict[str, Any]] = []

    services = {str(s.get("name")): s for s in info.get("services") or []
                if isinstance(s, dict)}
    stisvc = services.get("stisvc") or {}
    status = str(stisvc.get("status") or "NotFound")
    checks.append({
        "name": "WIA 服务 (stisvc)",
        "status": "PASS" if status == "Running" else "FAIL",
        "detail": "状态 {}，启动类型 {}".format(status, stisvc.get("start") or "未知"),
        "suggestion": "在服务管理器中把 Windows Image Acquisition (WIA) 设为自动并启动。"
                      if status != "Running" else "",
        "action_id": "",
    })
    wia_rpc = services.get("WiaRpc") or {}
    rpc_status = str(wia_rpc.get("status") or "NotFound")
    checks.append({
        "name": "WIA RPC 服务",
        "status": "PASS" if rpc_status in ("Running", "Manual", "Stopped") else "WARN",
        "detail": "状态 {}，启动类型 {}".format(rpc_status, wia_rpc.get("start") or "未知"),
        "suggestion": "WiaRpc 一般由系统按需启动；缺失时重装扫描仪驱动。"
                      if rpc_status == "NotFound" else "",
        "action_id": "",
    })

    devices = info.get("devices") or []
    pnp_devices = info.get("pnp_devices") or []
    # 关键场景：PnP 看得到图像设备但 WIA 枚举为空——驱动装了但 WIA 通道没起来，
    # 指引到知识库「wiasane 兜底」条目（外部工具登记，仅引导不内置）。
    if not devices and pnp_devices:
        wia_suggestion = (
            "PnP 有图像设备但 WIA 枚举为空：多为扫描驱动未装/只有 TWAIN 或 WIA 服务未运行。"
            "先按知识库「WIA 枚举不到 · wiasane 兜底」排查：确认 stisvc/WiaRpc → 补原厂扫描驱动 → 仍无 WIA 时部署 wiasane 兜底。"
        )
    elif not devices:
        wia_suggestion = "检查 USB/网线连接，或在设备管理器确认扫描仪驱动没有黄色感叹号。"
    else:
        wia_suggestion = ""
    checks.append({
        "name": "WIA 扫描设备",
        "status": "PASS" if devices else "FAIL",
        "detail": "发现 {} 个可扫描设备{}".format(
            len(devices), "；WIA 枚举异常：" + info.get("error", "") if info.get("error") else ""),
        "suggestion": wia_suggestion,
        "action_id": "",
    })

    output_dir = scan.get("output_dir") or _default_output_dir()
    try:
        target = _safe_dir(output_dir)
        folder_ok, folder_detail = True, str(target)
    except Exception as exc:
        folder_ok, folder_detail = False, str(exc)
    checks.append({
        "name": "扫描输出目录",
        "status": "PASS" if folder_ok else "FAIL",
        "detail": folder_detail,
        "suggestion": "在扫描页把输出目录改到有写权限的位置。" if not folder_ok else "",
        "action_id": "",
    })

    share = _share_state(scan.get("share_name") or DEFAULT_SHARE_NAME)
    # 未创建共享只代表「没开扫描到文件夹」，不影响本机扫描，不计入告警。
    checks.append({
        "name": "扫描到文件夹共享",
        "status": "PASS",
        "detail": ("共享 {} → {}".format(share.get("name"), share.get("path"))
                   if share.get("exists") else "尚未创建 SMB 共享（可选）；仅本机扫描不受影响"),
        "suggestion": "需要复印机直接写入本机目录时，在扫描页创建共享。" if not share.get("exists") else "",
        "action_id": "",
    })

    fw = _firewall_state()
    if share.get("exists"):
        fw_status = "PASS" if int(fw.get("enabled") or 0) > 0 else "WARN"
        fw_detail = "文件和打印机共享规则已启用 {} / {}".format(
            fw.get("enabled", 0), fw.get("total", 0))
    else:
        # 没有共享就不需要放行 445/139，避免给只用本机扫描的用户制造假告警。
        fw_status = "PASS"
        fw_detail = "文件和打印机共享规则已启用 {} / {}；未创建共享时无需放行".format(
            fw.get("enabled", 0), fw.get("total", 0))
    checks.append({
        "name": "共享防火墙",
        "status": fw_status,
        "detail": fw_detail,
        "suggestion": "在修复中心启用「文件和打印机共享」防火墙规则。" if fw_status != "PASS" else "",
        "action_id": "enable_firewall_rules" if fw_status != "PASS" else "",
    })

    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    for item in checks:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    overall = "FAIL" if counts["FAIL"] else ("WARN" if counts["WARN"] else "PASS")
    return {
        "ok": True,
        "overall": overall,
        "counts": counts,
        "checks": checks,
        "devices": devices,
        "pnp_devices": info.get("pnp_devices") or [],
        "services": info.get("services") or [],
        "config": scan,
        "share": share,
        "firewall": fw,
        "checked_at": info.get("checked_at"),
    }


# ------------------------------------------------------------------ 扫描
def _ps_quote(value: Any) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _safe_share_name(value: Any, strict: bool = True) -> str:
    """共享名校验。

    strict=True（用户显式提交）时先校验原值，非法字符直接报错，不做静默改写，
    避免用户输入「My Scan」却被悄悄改成「MyScan」；
    strict=False（读取本地配置）时按白名单清洗，保证老配置也能用。
    """
    name = str(value or "").strip()
    if not name:
        name = DEFAULT_SHARE_NAME
    if strict and not re.match(r"^[A-Za-z0-9._-]{1,32}$", name):
        raise ValueError("共享名只能包含字母、数字、点、下划线和短横线（最长 32 位）")
    name = re.sub(r"[^A-Za-z0-9._-]", "", name)[:32]
    return name or DEFAULT_SHARE_NAME


def _normalize_scan_request(data: Dict[str, Any]) -> Dict[str, Any]:
    data = data if isinstance(data, dict) else {}
    scan = get_scan_config()
    profile = None
    profile_id = str(data.get("profile_id") or "").strip()
    for item in scan.get("profiles") or []:
        if item.get("id") == profile_id:
            profile = item
            break
    merged = dict(profile or {})
    merged.update({k: v for k, v in data.items() if v is not None})
    profile = _normalize_profile(merged)
    if not profile_id:
        profile_id = profile["id"]
    device_id = str(data.get("device_id") or scan.get("last_device") or "").strip()
    try:
        pages = int(float(data.get("pages") or 1))
    except (TypeError, ValueError):
        pages = 1
    pages = max(1, min(MAX_PAGES, pages))
    try:
        output_dir = _safe_dir(data.get("output_dir") or scan.get("output_dir"))
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    file_name = str(data.get("file_name") or "").strip()
    file_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", file_name)[:80].strip(" .") \
        or "scan_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    return {
        "ok": True,
        "device_id": device_id,
        "profile": profile,
        "profile_id": profile_id,
        "pages": pages,
        "duplex": bool(data.get("duplex", profile.get("duplex", False))),
        "output_dir": str(output_dir),
        "file_name": file_name,
        "format": profile["format"],
        "dpi": profile["dpi"],
        "color": profile["color"],
        "paper": profile["paper"],
        "output_width": _paper_pixels(profile["paper"], profile["dpi"])[0],
        "output_height": _paper_pixels(profile["paper"], profile["dpi"])[1],
    }


def _paper_pixels(paper: str, dpi: int) -> tuple:
    inch = _PAPER_INCH.get(paper)
    if not inch:
        return 0, 0
    return int(inch[0] * dpi), int(inch[1] * dpi)


def _build_scan_script(req_path: str) -> str:
    return r'''
$ErrorActionPreference = 'Stop'
$req = Get-Content -LiteralPath {req} -Raw -Encoding UTF8 | ConvertFrom-Json
$result = [ordered]@{{ ok = $false; files = @(); error = ''; device = '' }}
try {{
    $dm = New-Object -ComObject WIA.DeviceManager
    $info = @($dm.DeviceInfos) | Where-Object {{ [string]$_.DeviceID -eq [string]$req.device_id }} |
            Select-Object -First 1
    if (-not $info) {{
        $info = @($dm.DeviceInfos) | Select-Object -First 1
    }}
    if (-not $info) {{ throw '未找到 WIA 扫描设备' }}
    $result.device = [string]$info.DeviceID
    $dev = $info.Connect()
    if (-not $dev) {{ throw '连接扫描设备失败' }}

    function Set-WiaProp($item, $ids, $names, $value) {{
        foreach ($id in $ids) {{
            try {{
                $p = $item.Properties.Item([int]$id)
                if ($p) {{ $p.Value = $value; return $true }}
            }} catch {{}}
        }}
        foreach ($n in $names) {{
            try {{
                $p = @($item.Properties) | Where-Object {{ $_.Name -eq $n }} | Select-Object -First 1
                if ($p) {{ $p.Value = $value; return $true }}
            }} catch {{}}
        }}
        return $false
    }}

    $format = '{{B96B3CAF-0728-11D3-9D7B-0000F81EF32E}}'  # PNG
    $max = [Math]::Max(1, [int]$req.pages)
    $paths = @()
    for ($i = 1; $i -le $max; $i++) {{
        try {{
            $item = $dev.Items.Item(1)
            $intent = switch ([string]$req.color) {{ 'gray' {{ 2 }} 'bw' {{ 4 }} default {{ 1 }} }}
            $dtype = switch ([string]$req.color) {{ 'gray' {{ 1 }} 'bw' {{ 0 }} default {{ 2 }} }}
            Set-WiaProp $item @(6146) @('Current Intent') $intent | Out-Null
            Set-WiaProp $item @(4104) @('Data Type') $dtype | Out-Null
            Set-WiaProp $item @(6147) @('Horizontal Resolution') ([int]$req.dpi) | Out-Null
            Set-WiaProp $item @(6148) @('Vertical Resolution') ([int]$req.dpi) | Out-Null
            if ([int]$req.width -gt 0 -and [int]$req.height -gt 0) {{
                Set-WiaProp $item @(6151) @('Horizontal Extent') ([int]$req.width) | Out-Null
                Set-WiaProp $item @(6152) @('Vertical Extent') ([int]$req.height) | Out-Null
            }}
            if ($max -gt 1) {{
                $select = if ([bool]$req.duplex) {{ 5 }} else {{ 1 }}
                Set-WiaProp $item @(3088) @('Document Handling Select') $select | Out-Null
            }} else {{
                Set-WiaProp $item @(3088) @('Document Handling Select') 2 | Out-Null
            }}
            $image = $item.Transfer($format)
            if (-not $image) {{ throw '扫描仪没有返回图像' }}
            $p = Join-Path ([string]$req.temp) ('page_' + $i.ToString('000') + '.png')
            $image.SaveFile($p)
            $paths += $p
            Start-Sleep -Milliseconds 180
        }} catch {{
            if ($i -eq 1) {{ throw }}
            break
        }}
    }}
    if (@($paths).Count -eq 0) {{ throw '未获取到扫描页面' }}
    $result.ok = $true
    $result.files = @($paths)
}} catch {{
    $result.ok = $false
    $result.error = [string]$_.Exception.Message
}}
$result | ConvertTo-Json -Depth 5 -Compress
'''.format(req=_ps_quote(req_path))


def scan(data: Dict[str, Any]) -> Dict[str, Any]:
    started = time.time()
    request = _normalize_scan_request(data if isinstance(data, dict) else {})
    if not request.get("ok"):
        return {"ok": False, "error": request.get("error") or "扫描参数不正确"}
    temp_dir = Path(tempfile.mkdtemp(prefix="pa_scan_"))
    req_path = temp_dir / "request.json"
    payload = {
        "device_id": request["device_id"],
        "dpi": request["dpi"],
        "color": request["color"],
        "pages": request["pages"],
        "duplex": request["duplex"],
        "width": request["output_width"],
        "height": request["output_height"],
        "temp": str(temp_dir),
    }
    req_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    script = _build_scan_script(str(req_path))
    raw = run_ps(script, timeout=45 + request["pages"] * 40)
    data_out = _json_raw(raw)
    if not isinstance(data_out, dict) or not data_out.get("ok"):
        message = ""
        if isinstance(data_out, dict):
            message = str(data_out.get("error") or "")
        if not message:
            message = str(raw or "扫描超时或 WIA 无返回")[:400]
        shutil.rmtree(temp_dir, ignore_errors=True)
        return {
            "ok": False,
            "error": "扫描失败：{}".format(message),
            "hint": "确认扫描仪未被其他程序占用，WIA 服务已启动；多功能一体机可先打印测试页确认 USB/网络连接。",
            "elapsed_ms": int((time.time() - started) * 1000),
        }
    pages = [Path(str(p)) for p in (data_out.get("files") or []) if p]
    pages = [p for p in pages if p.is_file()]
    if not pages:
        shutil.rmtree(temp_dir, ignore_errors=True)
        return {"ok": False, "error": "扫描仪没有生成图像文件",
                "elapsed_ms": int((time.time() - started) * 1000)}
    try:
        saved = _export_pages(pages, Path(request["output_dir"]),
                              request["file_name"], request["format"])
    except Exception as exc:
        shutil.rmtree(temp_dir, ignore_errors=True)
        return {"ok": False, "error": "保存扫描结果失败：{}".format(exc),
                "elapsed_ms": int((time.time() - started) * 1000)}
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    # 记录最近设备，下次默认选中
    try:
        scan_cfg = get_scan_config()
        scan_cfg["last_device"] = str(data_out.get("device") or request["device_id"])
        scan_cfg["output_dir"] = request["output_dir"]
        _save_scan_config(scan_cfg)
    except Exception:
        pass
    return {
        "ok": True,
        "files": saved["files"],
        "pages": len(pages),
        "format": saved["format"],
        "warning": saved.get("warning", ""),
        "profile": request["profile"],
        "device": data_out.get("device") or request["device_id"],
        "output_dir": request["output_dir"],
        "elapsed_ms": int((time.time() - started) * 1000),
    }


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    for index in range(1, 1000):
        candidate = path.with_name("{} ({}){}".format(path.stem, index, path.suffix))
        if not candidate.exists():
            return candidate
    return path


def _export_pages(pages: List[Path], output_dir: Path, base: str, fmt: str) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    fmt = fmt if fmt in FORMATS else "pdf"
    if fmt == "pdf":
        target = _unique_path(output_dir / (base + ".pdf"))
        try:
            from PIL import Image
            images = []
            for page in pages:
                image = Image.open(page).convert("RGB")
                images.append(image)
            if not images:
                raise RuntimeError("没有可写入 PDF 的页面")
            images[0].save(target, "PDF", resolution=150.0,
                           save_all=True, append_images=images[1:])
            return {"files": [str(target)], "format": "pdf"}
        except Exception as exc:
            # Pillow 缺失或 PDF 写入失败时保留 PNG，避免用户丢失扫描结果
            files = []
            for index, page in enumerate(pages, 1):
                suffix = "" if len(pages) == 1 else "_{:02d}".format(index)
                dest = _unique_path(output_dir / "{}{}.png".format(base, suffix))
                shutil.copy2(page, dest)
                files.append(str(dest))
            return {"files": files, "format": "png",
                    "warning": "PDF 转换失败，已保留 PNG：{}".format(exc)}
    suffix = "" if len(pages) == 1 else "_{:02d}"
    files: List[str] = []
    for index, page in enumerate(pages, 1):
        ext = ".jpg" if fmt == "jpg" else ".png"
        name = base + ("" if len(pages) == 1 else suffix.format(index)) + ext
        dest = _unique_path(output_dir / name)
        if fmt == "jpg":
            try:
                from PIL import Image
                with Image.open(page) as image:
                    image.convert("RGB").save(dest, "JPEG", quality=92)
            except Exception:
                shutil.copy2(page, dest.with_suffix(".png"))
                files.append(str(dest.with_suffix(".png")))
                continue
        else:
            shutil.copy2(page, dest)
        files.append(str(dest))
    return {"files": files, "format": fmt}


# ------------------------------------------------------------------ 扫描到文件夹
def folder_info() -> Dict[str, Any]:
    scan = get_scan_config()
    share = _share_state(scan.get("share_name") or DEFAULT_SHARE_NAME)
    cmd = (
        "$ips=@(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | "
        "Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } | "
        "Select-Object -ExpandProperty IPAddress -Unique); "
        "[ordered]@{host=[string]$env:COMPUTERNAME; ips=$ips} | ConvertTo-Json -Depth 3 -Compress"
    )
    data = _json_raw(run_ps(cmd, timeout=15)) or {}
    ips = [str(x) for x in (data.get("ips") or []) if x]
    host = str(data.get("host") or "")
    unc = []
    if share.get("exists"):
        for ip in ips:
            unc.append(r"\\{}\{}".format(ip, share.get("name")))
        if host:
            unc.append(r"\\{}\{}".format(host, share.get("name")))
    instructions = [
        "1. 在复印机/一体机的 Web 管理页或面板中新建「扫描到文件夹 / Scan to Folder」目的地。",
        "2. 协议选 SMB，路径填写下方 UNC 路径，用户名填本机 Windows 账户（域账户写 域\\用户名）。",
        "3. 若一体机只支持匿名写入，请确认「Everyone / Users」对该目录有修改权限，且网络为可信内网。",
        "4. 先在复印机面板执行一次扫描，回到本页点「打开文件夹」核对文件是否到达。",
    ]
    return {
        "ok": True,
        "output_dir": scan.get("output_dir"),
        "share_name": scan.get("share_name") or DEFAULT_SHARE_NAME,
        "share": share,
        "host": host,
        "ips": ips,
        "unc_paths": unc,
        "instructions": instructions,
    }


def share_folder(path: str = "", share_name: str = "") -> Dict[str, Any]:
    scan = get_scan_config()
    try:
        target = _safe_dir(path or scan.get("output_dir"))
        name = _safe_share_name(share_name or scan.get("share_name") or DEFAULT_SHARE_NAME)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    result = run_elevated_tool("share_scan_folder", {"path": str(target), "share": name})
    if result.get("ok"):
        scan["output_dir"] = str(target)
        scan["share_name"] = name
        _save_scan_config(scan)
        result["folder"] = folder_info()
    return result


def unshare_folder(share_name: str = "") -> Dict[str, Any]:
    try:
        name = _safe_share_name(share_name or get_scan_config().get("share_name")
                                or DEFAULT_SHARE_NAME)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return run_elevated_tool("unshare_scan_folder", {"share": name})


def desk_prep() -> Dict[str, Any]:
    """扫描到电脑：已有的目录、共享和 WIA 说明。不创建共享，不新建账户。"""
    folder = folder_info()
    diag = scan_diagnostics()
    wia: Dict[str, Any] = {}
    for item in diag.get("checks") or []:
        if isinstance(item, dict) and item.get("name") == "WIA 扫描设备":
            wia = {
                "status": item.get("status") or "",
                "detail": item.get("detail") or "",
                "suggestion": item.get("suggestion") or "",
            }
            break
    share = folder.get("share") if isinstance(folder.get("share"), dict) else {}
    return {
        "ok": True,
        "output_dir": folder.get("output_dir") or "",
        "share_name": folder.get("share_name") or "",
        "share_exists": bool(share.get("exists")),
        "share_path": share.get("path") or "",
        "unc_paths": folder.get("unc_paths") or [],
        "ips": folder.get("ips") or [],
        "wia": wia,
        "branch": (
            "这是 SMB 扫描到文件夹。柯尼卡触摸屏 FTP 请改说「柯尼卡扫描通讯录」。"
            "不新建 Windows 账户，不开放来宾，不给 Everyone 完全控制。"
            "创建共享需要再确认，这一步只看。"
        ),
    }


def prepare_folder(path: str = "") -> Dict[str, Any]:
    try:
        target = _safe_dir(path or get_scan_config().get("output_dir"))
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    try:
        scan = get_scan_config()
        scan["output_dir"] = str(target)
        _save_scan_config(scan)
    except Exception:
        pass
    return {"ok": True, "output_dir": str(target), "folder": folder_info()}
