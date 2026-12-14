# -*- coding: utf-8 -*-
"""柯美触摸屏：本机 FTP 接收目录和扫描通讯录字段。

手册是网页里手工登记，两代页面的路径字符不一样。这里不向打印机提交表单，
不猜管理密码，不改打印机网口，不开防火墙，也不给 Everyone 权限。
安装程序只打开软件库里那个固定文件，不传参数。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.office_deploy import _is_private

SETUP_NAME = "FTPUtilitySetup.exe"
SETUP_REL = (
    Path("02-打印扫描") / "打印机驱动" / "数码复合机" / "柯美" / "触摸屏机器FTP扫描设置步骤"
)
PORT = 21
_WALK_DEPTH = 6
_WIRELESS = ("wi-fi", "wifi", "wlan", "wireless", "无线")


def _shelf_root(root: Any = None) -> Path:
    if root is not None:
        return Path(root)
    from core.software_shelf import get_root
    return Path(get_root() or "")


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        return False
    return True


def _walk_setup(base: Path, depth: int) -> Optional[Path]:
    if depth < 0 or not base.is_dir():
        return None
    try:
        children = list(base.iterdir())
    except OSError:
        return None
    for child in children:
        if child.is_file() and child.name == SETUP_NAME:
            return child
    for child in children:
        if child.is_dir():
            found = _walk_setup(child, depth - 1)
            if found is not None:
                return found
    return None


def find_setup(root: Any = None) -> Dict[str, Any]:
    """只在软件库里找 FTPUtilitySetup.exe。先看手册目录，再在打印扫描分类里按文件名找。"""
    shelf = _shelf_root(root)
    expected = shelf / SETUP_REL / SETUP_NAME
    found: Optional[Path] = expected if expected.is_file() else None
    if found is None:
        found = _walk_setup(shelf / "02-打印扫描", _WALK_DEPTH)
    if found is None or found.name != SETUP_NAME or not _inside(found, shelf):
        return {"path": str(expected), "present": False}
    return {"path": str(found.resolve()), "present": True}


def _wireless(alias: str) -> bool:
    folded = (alias or "").casefold()
    return any(token in folded for token in _WIRELESS)


def addresses_from_payload(payload: Any) -> List[Dict[str, Any]]:
    rows = payload if isinstance(payload, list) else [payload] if isinstance(payload, dict) else []
    found: List[Dict[str, Any]] = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        ip = str(row.get("ip") or "").strip()
        if not _is_private(ip) or ip in seen:
            continue
        origin = str(row.get("origin") or "").strip().casefold()
        if origin == "dhcp":
            dhcp: Optional[bool] = True
        elif origin == "manual":
            dhcp = False
        elif "dhcp" in row and isinstance(row.get("dhcp"), bool):
            dhcp = bool(row.get("dhcp"))
        else:
            dhcp = None
        alias = str(row.get("alias") or "").strip()
        seen.add(ip)
        found.append({
            "ip": ip,
            "alias": alias,
            "dhcp": dhcp,
            "wireless": _wireless(alias),
        })
    return found


def read_addresses() -> List[Dict[str, Any]]:
    """读本机私网 IPv4。失败时退回网卡名未知、是否固定也未知的地址。"""
    from core.collectors import run_ps

    script = (
        "Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | "
        "Where-Object { $_.IPAddress -notlike '127.*' } | "
        "ForEach-Object { [ordered]@{ ip=[string]$_.IPAddress; "
        "alias=[string]$_.InterfaceAlias; origin=[string]$_.PrefixOrigin } } | "
        "ConvertTo-Json -Compress"
    )
    raw = run_ps(script, timeout=12)
    if raw and not raw.startswith("[采集失败]"):
        try:
            return addresses_from_payload(json.loads(raw))
        except Exception:
            pass
    import socket
    fallback: List[Dict[str, Any]] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if _is_private(ip) and ip not in [row["ip"] for row in fallback]:
                fallback.append({"ip": ip, "alias": "", "dhcp": None, "wireless": False})
    except Exception:
        pass
    return fallback


def _suggest(addresses: List[Dict[str, Any]]) -> Dict[str, Any]:
    warnings: List[str] = []
    private = [row for row in addresses if _is_private(str(row.get("ip") or ""))]
    if any(row.get("dhcp") is None for row in private):
        warnings.append("没能确认这些地址是固定的还是自动获取的。")
    if any(row.get("dhcp") is True for row in private):
        warnings.append(
            "有网卡是自动获取 IP。手册要求用固定地址，这里不会改。"
            "经常换 Wi-Fi 的笔记本不适合，除非路由器已经绑定这台电脑的 MAC。"
        )
    wired_fixed = [
        row for row in private
        if not row.get("wireless") and row.get("dhcp") is False
    ]
    wired = [row for row in private if not row.get("wireless")]
    if len(wired_fixed) == 1:
        return {"host": wired_fixed[0]["ip"], "warnings": warnings}
    if len(wired_fixed) > 1:
        warnings.append("有多块有线网卡是固定 IP，先确认哪一块对着打印机。")
        return {"host": "", "warnings": warnings}
    if any(row.get("wireless") for row in private) and not wired:
        warnings.append("当前私网地址在无线网卡上。手册认为经常换网络的笔记本不适合做扫描接收。")
    if len(wired) == 1:
        return {"host": wired[0]["ip"], "warnings": warnings}
    if len(wired) > 1:
        warnings.append("有多块有线网卡，先确认哪一块对着打印机。")
        return {"host": "", "warnings": warnings}
    if len(private) == 1:
        return {"host": private[0]["ip"], "warnings": warnings}
    if len(private) > 1:
        warnings.append("有多个私网地址，先确认哪一个对着打印机。")
        return {"host": "", "warnings": warnings}
    warnings.append("没有读到私网 IPv4，主机地址先空着。")
    return {"host": "", "warnings": warnings}


def _clean_name(name: str) -> str:
    text = str(name or "").strip()
    if any(char in text for char in ("\r", "\n", "\t", "/", "\\")):
        return ""
    return text[:32]


def address_card(host: str, name: str = "") -> Dict[str, Any]:
    """两代网页共用的字段。路径字符按手册：较新用 / ，较早用 \\ 。"""
    return {
        "name": _clean_name(name),
        "function": "FTP",
        "blank_number": True,
        "primary": True,
        "host": host if _is_private(host) else "",
        "hostname_off": True,
        "user": "",
        "password": "",
        "anonymous": True,
        "port": PORT,
        "pasv": False,
        "proxy": False,
        "path_newer": "/",
        "path_older": "\\",
    }


def status(name: str = "", addresses: Any = None, root: Any = None) -> Dict[str, Any]:
    """只读。返回安装程序位置、本机私网地址和通讯录字段。不建目录，不打开程序。"""
    rows = addresses_from_payload(addresses) if addresses is not None else read_addresses()
    picked = _suggest(rows)
    host = str(picked["host"] or "")
    setup = find_setup(root)
    return {
        "ok": True,
        "setup_present": bool(setup["present"]),
        "setup_path": setup["path"],
        "host": host,
        "addresses": rows,
        "warnings": list(picked["warnings"]),
        "card": address_card(host, name),
        "written": False,
    }


def _blocked(path: Path) -> bool:
    try:
        resolved = path.resolve(strict=False)
    except OSError:
        return True
    if resolved.parent == resolved:
        return True
    roots: List[Path] = []
    windir = os.environ.get("SystemRoot") or r"C:\Windows"
    roots.append(Path(windir))
    for key in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        value = os.environ.get(key)
        if value:
            roots.append(Path(value))
    for root in roots:
        try:
            resolved.relative_to(Path(root).resolve())
            return True
        except (ValueError, OSError):
            continue
    return False


def prepare_folder(path: str) -> Dict[str, Any]:
    """新建用户指定的本机扫描目录。已存在的目录留着，不删除里面的文件。"""
    raw = str(path or "").strip().strip('"')
    if raw.startswith("\\\\") or raw.startswith("//"):
        return {"ok": False, "error": "要本机磁盘上的目录，不要用网络路径"}
    if not raw or not Path(raw).is_absolute():
        return {"ok": False, "error": "要本机绝对路径，例如 E:\\扫描"}
    candidate = Path(raw)
    if _blocked(candidate):
        return {"ok": False, "error": "这个位置不能当扫描目录", "path": raw}
    try:
        resolved = candidate.resolve(strict=False)
    except OSError as exc:
        return {"ok": False, "error": str(exc), "path": raw}
    if resolved.exists() and not resolved.is_dir():
        return {"ok": False, "error": "这个路径是文件", "path": str(resolved)}
    created = not resolved.exists()
    try:
        resolved.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "error": str(exc), "path": str(resolved)}
    return {"ok": True, "path": str(resolved), "created": created}


def open_setup(root: Any = None, start: Any = None) -> Dict[str, Any]:
    """打开软件库里的 FTP Utility 安装程序，不传参数。"""
    found = find_setup(root)
    if not found["present"]:
        return {"ok": False, "error": "软件库里没有 FTP Utility 安装程序。", "path": found["path"]}
    path = Path(found["path"])
    shelf = _shelf_root(root)
    if path.name != SETUP_NAME or not _inside(path, shelf):
        return {"ok": False, "error": "安装程序路径不对。", "path": str(path)}
    opener = start if start is not None else getattr(os, "startfile", None)
    if opener is None:
        return {"ok": False, "error": "当前系统不能打开这个安装程序。", "path": str(path)}
    try:
        opener(os.fspath(path))
    except OSError as exc:
        return {"ok": False, "error": str(exc), "path": str(path)}
    return {"ok": True, "path": str(path), "args": []}


def open_printer_page(host: str, opener: Any = None) -> Dict[str, Any]:
    """只用浏览器打开私网打印机的 http 首页。不带账号，不忽略证书。"""
    import webbrowser

    ip = str(host or "").strip()
    if not _is_private(ip):
        return {"ok": False, "error": "只打开私网打印机的 http 页面"}
    url = "http://{}/".format(ip)
    browse = opener if opener is not None else webbrowser.open
    try:
        browse(url)
    except Exception as exc:
        return {"ok": False, "error": "打不开打印机页面：{}".format(exc)}
    return {"ok": True, "url": url}
