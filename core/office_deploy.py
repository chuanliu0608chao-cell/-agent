# -*- coding: utf-8 -*-
"""办公室打印机：发现 USB 和私网 9100，核对三款通用驱动。

只读发现不登录打印机、不改 IP、不下载驱动、不装 FTP、不开防火墙。
安装包只按固定相对路径打开，不传参数。建队列只接受已经装好的通用驱动，
并且只连私网地址的 9100 端口。
"""
from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

INSTALLER_NAME = "printer-install-v4.0.3-x64.exe"
# 软件库里的正式位置。旧目录只在文件还没搬走时兜底。
SHELF_PARENT = "打印机复印扫描工具"
LEGACY_PARENT = "【1026】打印机复印扫描工具"
_INSTALLER_RELS = (
    Path("02-打印扫描") / "打印软件" / SHELF_PARENT,
    Path(LEGACY_PARENT),
)
PRINT_PORT = 9100
_PREFIX_RE = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.$")

# 名字来自安装包里的三款通用驱动。匹配已安装驱动的全名，不用来下载。
_DRIVERS = (
    {"id": "toshiba", "label": "东芝通用 PCL6", "needle": "toshiba universal printer"},
    {"id": "hp", "label": "惠普通用 PCL6", "needle": "hp universal printing pcl"},
    {"id": "brother", "label": "兄弟通用驱动", "needle": "brother universal printer"},
)

_USB_SCRIPT = r"""
$rows = @()
try {
  Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue |
    Where-Object {
      $_.InstanceId -like 'USBPRINT*' -or
      ($_.Class -eq 'Printer' -and $_.InstanceId -like 'USB*')
    } |
    ForEach-Object {
      $rows += [ordered]@{
        name = [string]$_.FriendlyName
        instance_id = [string]$_.InstanceId
        status = [string]$_.Status
        source = 'pnp'
      }
    }
} catch {}
try {
  Get-Printer -ErrorAction SilentlyContinue |
    Where-Object { [string]$_.PortName -like 'USB*' } |
    ForEach-Object {
      $rows += [ordered]@{
        name = [string]$_.Name
        instance_id = [string]$_.PortName
        status = 'queue'
        source = 'queue'
      }
    }
} catch {}
$rows | ConvertTo-Json -Depth 3 -Compress
"""


def _ipv4(text: str) -> Optional[List[int]]:
    raw = (text or "").strip()
    parts = raw.split(".")
    if len(parts) != 4:
        return None
    nums: List[int] = []
    for part in parts:
        if not part.isdigit() or (len(part) > 1 and part.startswith("0")):
            return None
        number = int(part)
        if number > 255:
            return None
        nums.append(number)
    return nums


def _is_private(text: str) -> bool:
    nums = _ipv4(text)
    if nums is None:
        return False
    first, second = nums[0], nums[1]
    if first == 10:
        return True
    if first == 172 and 16 <= second <= 31:
        return True
    return first == 192 and second == 168


def _prefix_of(ip: str) -> str:
    nums = _ipv4(ip)
    if nums is None:
        return ""
    return "{}.{}.{}.".format(nums[0], nums[1], nums[2])


def _valid_prefix(prefix: str) -> bool:
    text = (prefix or "").strip()
    if not _PREFIX_RE.match(text):
        return False
    return _is_private(text + "1")


def prefixes_from_adapters(rows: Sequence[Any]) -> List[str]:
    """从网卡地址里取出私网 /24，保持出现顺序。"""
    found: List[str] = []
    for row in rows or []:
        if isinstance(row, str):
            text = row
        elif isinstance(row, dict):
            text = str(row.get("ipv4") or row.get("ip") or "")
        else:
            continue
        for part in text.replace(";", ",").split(","):
            ip = part.strip().split("/")[0].strip()
            if not _is_private(ip):
                continue
            prefix = _prefix_of(ip)
            if prefix and prefix not in found:
                found.append(prefix)
    return found


def _driver_names(drivers: Sequence[Any]) -> List[str]:
    names: List[str] = []
    for row in drivers or []:
        if isinstance(row, str):
            name = row.strip()
        elif isinstance(row, dict):
            name = str(row.get("Name") or row.get("name") or "").strip()
        else:
            name = ""
        if name:
            names.append(name)
    return names


def _which(name: str) -> str:
    folded = (name or "").casefold()
    for row in _DRIVERS:
        if row["needle"] in folded:
            return row["id"]
    return ""


def _search_bases(root: Any = None) -> List[Path]:
    if root is not None:
        return [Path(root)]
    bases: List[Path] = []
    try:
        from core.software_shelf import get_root
        shelf = (get_root() or "").strip()
        if shelf:
            bases.append(Path(shelf))
    except Exception:
        pass
    from core.paths import app_root
    bases.append(app_root())
    uniq: List[Path] = []
    seen = set()
    for base in bases:
        key = os.path.normcase(str(base))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(base)
    return uniq


def _installer_candidates(root: Any = None) -> List[Path]:
    paths: List[Path] = []
    for base in _search_bases(root):
        for rel in _INSTALLER_RELS:
            paths.append(base / rel / INSTALLER_NAME)
    return paths


def installer_info(root: Any = None) -> Dict[str, Any]:
    path = _installer_path(root)
    return {"path": str(path), "present": path.is_file()}


def _installer_path(root: Any = None) -> Path:
    candidates = _installer_candidates(root)
    for path in candidates:
        if path.is_file():
            return path
    if candidates:
        return candidates[0]
    return Path(INSTALLER_NAME)


def universal_driver_status(drivers: Optional[Sequence[Any]] = None,
                            root: Any = None) -> Dict[str, Any]:
    if drivers is None:
        from core.toolbox import drivers as load_drivers
        drivers = load_drivers()
    names = _driver_names(drivers)
    rows = []
    for spec in _DRIVERS:
        hit = ""
        for name in names:
            if spec["needle"] in name.casefold():
                hit = name
                break
        rows.append({
            "id": spec["id"],
            "label": spec["label"],
            "installed": bool(hit),
            "name": hit,
        })
    return {"ok": True, "drivers": rows, "installer": installer_info(root)}


def _usb_row(row: Any) -> Optional[Dict[str, str]]:
    if not isinstance(row, dict):
        return None
    name = str(row.get("name") or row.get("FriendlyName") or row.get("Name") or "").strip()
    instance = str(
        row.get("instance_id") or row.get("InstanceId") or row.get("instance") or ""
    ).strip()
    status = str(row.get("status") or row.get("Status") or "").strip()
    source = str(row.get("source") or "pnp").strip() or "pnp"
    if not name and not instance:
        return None
    return {"name": name, "instance_id": instance, "status": status, "source": source}


def _json_rows(raw: str) -> List[Any]:
    import json
    text = (raw or "").strip()
    if not text or text.startswith("[采集失败]"):
        return []
    try:
        data = json.loads(text)
    except Exception:
        return []
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return [data]
    return []


def _live_usb() -> List[Dict[str, str]]:
    from core.collectors import run_ps
    raw = run_ps(_USB_SCRIPT, timeout=25)
    rows = []
    seen = set()
    for item in _json_rows(raw):
        row = _usb_row(item)
        if row is None:
            continue
        key = (row["name"].casefold(), row["instance_id"].casefold())
        if key in seen:
            continue
        seen.add(key)
        rows.append(row)
    return rows


def _live_adapters() -> List[Dict[str, Any]]:
    from core.toolbox import ip_config
    try:
        rows = ip_config()
    except Exception:
        return []
    return rows if isinstance(rows, list) else []


def _port_open(ip: str, timeout: float = 0.25) -> bool:
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((ip, PRINT_PORT))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def _hosts(prefix: str, skip: Iterable[str]) -> List[str]:
    skipped = {ip for ip in skip if ip}
    hosts = []
    for number in range(1, 255):
        ip = "{}{}".format(prefix, number)
        if ip in skipped or not _is_private(ip):
            continue
        hosts.append(ip)
    return hosts


def _scan(prefix: str, skip: Iterable[str],
          probe: Callable[[str], bool]) -> List[str]:
    hosts = _hosts(prefix, skip)

    def safe(ip: str) -> bool:
        try:
            return bool(probe(ip))
        except Exception:
            return False

    if not hosts:
        return []
    workers = min(32, len(hosts))
    hits: List[str] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for ip, opened in zip(hosts, pool.map(safe, hosts)):
            if opened:
                hits.append(ip)
    return hits


def _scan_share() -> Dict[str, str]:
    from core.scanner import DEFAULT_SHARE_NAME, SCAN_DEFAULT_DIR
    return {
        "path": str(SCAN_DEFAULT_DIR),
        "share": DEFAULT_SHARE_NAME,
        "protocol": "SMB",
    }


def _adapter_ips(rows: Sequence[Any]) -> List[str]:
    found: List[str] = []
    for row in rows or []:
        if isinstance(row, str):
            text = row
        elif isinstance(row, dict):
            text = str(row.get("ipv4") or row.get("ip") or "")
        else:
            continue
        for part in text.replace(";", ",").split(","):
            ip = part.strip().split("/")[0].strip()
            if _ipv4(ip) is not None and ip not in found:
                found.append(ip)
    return found


def discover(prefix: str = "",
             usb_rows: Optional[Sequence[Any]] = None,
             addresses: Optional[Sequence[str]] = None,
             probe: Optional[Callable[[str], bool]] = None,
             local_ips: Optional[Sequence[Any]] = None,
             root: Any = None) -> Dict[str, Any]:
    """发现 USB 打印机和一段私网里的 9100。

    测试传入 usb_rows 和 addresses 时不访问设备和网络。
    addresses 为 None 才探测；prefix 为空时用本机第一段私网。
    """
    chosen = (prefix or "").strip()
    extra: List[str] = []
    adapters = list(local_ips) if local_ips is not None else None
    if chosen and not _valid_prefix(chosen):
        return {
            "ok": False,
            "error": "只扫描本机所在的私网段，写成 192.168.1. 这种。",
        }
    if not chosen:
        if adapters is None:
            adapters = _live_adapters()
        found = prefixes_from_adapters(adapters)
        chosen = found[0] if found else ""
        extra = found[1:]
    if adapters is None and chosen and addresses is None:
        adapters = _live_adapters()
    own = [
        ip for ip in _adapter_ips(adapters or [])
        if chosen and _prefix_of(ip) == chosen
    ]

    if usb_rows is None:
        usb = _live_usb()
    else:
        usb = []
        seen = set()
        for item in usb_rows:
            row = _usb_row(item)
            if row is None:
                continue
            key = (row["name"].casefold(), row["instance_id"].casefold())
            if key in seen:
                continue
            seen.add(key)
            usb.append(row)

    network: List[Dict[str, Any]] = []
    if chosen and addresses is not None:
        for item in addresses:
            ip = str(item or "").strip()
            if _prefix_of(ip) == chosen and _is_private(ip):
                network.append({"ip": ip, "port": PRINT_PORT})
    elif chosen:
        checker = probe or _port_open
        for ip in _scan(chosen, own, checker):
            network.append({"ip": ip, "port": PRINT_PORT})

    note = "只探测 TCP 9100。不下载驱动，不登录打印机，不改 IP。"
    if not chosen:
        note = "没有私网地址，只列出了 USB 打印机。"
    elif extra:
        note += "还有其他私网段未扫：{}。".format("、".join(extra))
    return {
        "ok": True,
        "prefix": chosen,
        "usb": usb,
        "network": network,
        "scan_share": _scan_share(),
        "installer": installer_info(root),
        "note": note,
    }


def prepare_raw_printer(host: str, port: Any, driver: str, name: str,
                        installed: Sequence[Any]) -> Dict[str, Any]:
    """校验后才允许建队列。不提权，不访问网络。"""
    target = (host or "").strip()
    if not _is_private(target):
        return {"ok": False, "error": "只接受私网 IPv4，不接受公网地址或主机名。"}
    try:
        number = int(port if port not in (None, "") else PRINT_PORT)
    except (TypeError, ValueError):
        return {"ok": False, "error": "端口只能是 9100。"}
    if number != PRINT_PORT:
        return {"ok": False, "error": "端口只能是 9100。"}
    wanted = (driver or "").strip()
    canonical = ""
    for installed_name in _driver_names(installed):
        if not _which(installed_name):
            continue
        if installed_name.casefold() == wanted.casefold():
            canonical = installed_name
            break
    if not canonical:
        return {
            "ok": False,
            "error": "驱动还没装好，或名字和已安装的通用驱动不一致。",
        }
    from core.print_client import _driver_name, _printer_name
    try:
        driver_name = _driver_name(canonical)
        printer_name = _printer_name(name)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "printer": {
            "host": target,
            "port": number,
            "driver": driver_name,
            "name": printer_name,
        },
    }


def open_installer(root: Any = None,
                   start: Optional[Callable[[str], Any]] = None) -> Dict[str, Any]:
    """打开软件库里那个固定安装包，不传参数。"""
    path = None
    for candidate in _installer_candidates(root):
        if candidate.is_file():
            path = candidate.resolve()
            break
    if path is None:
        expected = _installer_path(root)
        return {"ok": False, "error": "安装包不在软件库里。", "path": str(expected)}
    if path.name != INSTALLER_NAME or path.parent.name not in (SHELF_PARENT, LEGACY_PARENT):
        return {"ok": False, "error": "安装包路径不对。", "path": str(path)}
    allowed = False
    for base in _search_bases(root):
        try:
            path.relative_to(base.resolve())
            allowed = True
            break
        except ValueError:
            continue
    if not allowed:
        return {"ok": False, "error": "安装包不在软件库里。", "path": str(path)}
    opener = start if start is not None else getattr(os, "startfile", None)
    if opener is None:
        return {"ok": False, "error": "当前系统不能打开这个安装包。", "path": str(path)}
    try:
        opener(os.fspath(path))
    except OSError as exc:
        return {"ok": False, "error": str(exc), "path": str(path)}
    return {"ok": True, "path": str(path), "args": []}
