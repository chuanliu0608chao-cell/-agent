# -*- coding: utf-8 -*-
"""软件分发/卸载：静默安装、卸载、软件清单导出。

安全边界：
- 只接受白名单扩展名（.msi/.exe/.msu）与显式传入的静默参数；
- 路径必须绝对路径且存在，禁止网络路径（防止恶意共享）；
- 高风险操作（卸载/强制）由界面二次确认，不在本模块内自动执行。
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.collectors import run_ps

_ALLOWED_EXT = {".msi", ".exe", ".msu"}
_SILENT_FLAGS = {
    ".msi": ["/quiet", "/norestart", "ALLUSERS=1"],
    ".exe": ["/S"],  # NSIS 默认静默
    ".msu": ["/quiet", "/norestart"],
}


def _validate_path(path: str) -> Path:
    p = Path(path or "").expanduser()
    if not p.is_absolute():
        raise ValueError("必须使用绝对路径")
    if str(p).startswith(("\\\\", "//")):
        raise ValueError("不支持网络路径")
    if not p.is_file():
        raise ValueError("文件不存在: {}".format(p))
    ext = p.suffix.lower()
    if ext not in _ALLOWED_EXT:
        raise ValueError("不支持的安装包类型: {}（仅支持 msi/exe/msu）".format(ext))
    return p


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def list_installed(limit: int = 300) -> Dict[str, Any]:
    """列出已安装软件（注册表 Uninstall 键，只读）。"""
    limit = max(1, min(1000, int(limit or 300)))
    cmd = r'''
$paths = @(
  'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
)
$rows = @()
foreach ($p in $paths) {
  Get-ItemProperty $p -ErrorAction SilentlyContinue | ForEach-Object {
    if ($_.DisplayName -and $_.DisplayName -notmatch '^$') {
      $rows += [ordered]@{
        name = [string]$_.DisplayName
        version = [string]$_.DisplayVersion
        publisher = [string]$_.Publisher
        install_date = [string]$_.InstallDate
        uninstall = [string]$_.UninstallString
      }
    }
  }
}
$rows | Select-Object -First {limit} | ConvertTo-Json -Depth 3 -Compress
'''.replace("{limit}", str(limit))
    raw = run_ps(cmd, timeout=60)
    try:
        rows = json.loads(raw) if raw and not raw.startswith("[采集失败]") else []
    except Exception:
        rows = []
    if not isinstance(rows, list):
        rows = []
    return {"ok": True, "total": len(rows), "items": rows}


def install_silent(path: str, extra_args: str = "") -> Dict[str, Any]:
    """静默安装。extra_args 仅接受安全字符。"""
    try:
        pkg = _validate_path(path)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    extra = ""
    if extra_args:
        if not re.fullmatch(r"[\w\s\-=/\.]+", extra_args):
            return {"ok": False, "error": "附加参数含非法字符"}
        extra = " " + extra_args.strip()

    ext = pkg.suffix.lower()
    flags = " ".join(_SILENT_FLAGS.get(ext, []))
    cmd = '& "{pkg}" {flags}{extra}; "exit=$LASTEXITCODE"'.format(
        pkg=str(pkg), flags=flags, extra=extra)
    try:
        r = run_ps(cmd, timeout=600)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    ok = "exit=0" in r or "exit=3010" in r or "exit=1641" in r
    return {"ok": ok, "message": "安装完成" if ok else "安装返回非零",
            "output": (r or "")[:500], "package": str(pkg)}


def uninstall_by_name(name: str) -> Dict[str, Any]:
    """按显示名称静默卸载（通过注册表 UninstallString）。"""
    if not name.strip() or len(name) > 200:
        return {"ok": False, "error": "软件名称无效"}
    name_q = _ps_quote(name.strip())
    cmd = (
        "$target = Get-ItemProperty "
        "'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*',"
        "'HKLM:\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*',"
        "'HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*' "
        "-ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -eq {n} } | "
        "Select-Object -First 1; "
        "if ($target -and $target.UninstallString) {{ "
        "$u = $target.UninstallString; "
        "if ($u -match 'msiexec') {{ & cmd /c $u /quiet /norestart } } "
        "elseif ($u -match '\\.exe') {{ $u = $u -replace '/[a-zA-Z]', ''; & cmd /c $u } } "
        "else {{ Write-Output 'NO_SUPPORT' }} "
        "}} else {{ Write-Output 'NOT_FOUND' }}"
    ).format(n=name_q)
    r = run_ps(cmd, timeout=600)
    out = (r or "").strip()
    if "NOT_FOUND" in out:
        return {"ok": False, "error": "未找到软件: {}".format(name)}
    if "NO_SUPPORT" in out:
        return {"ok": False, "error": "该软件不支持静默卸载"}
    return {"ok": True, "message": "已发起卸载", "output": out[:300]}


def export_inventory_csv(limit: int = 300) -> Dict[str, Any]:
    """导出软件清单为 CSV。"""
    data = list_installed(limit)
    if not data.get("ok"):
        return data
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["名称", "版本", "发行商", "安装日期"])
    for item in data.get("items") or []:
        writer.writerow([
            item.get("name", ""), item.get("version", ""),
            item.get("publisher", ""), item.get("install_date", ""),
        ])
    return {"ok": True, "csv": buf.getvalue(), "total": data.get("total", 0)}


def export_inventory_csv_remote(host: str, user: str, password: str,
                                port: int = 5985, limit: int = 300) -> Dict[str, Any]:
    """远程机器软件清单导出。"""
    try:
        from core.remote_core import run_remote_ps
    except Exception:
        return {"ok": False, "error": "pywinrm 不可用"}
    limit = max(1, min(1000, int(limit or 300)))
    cmd = r'''
$paths = @(
  'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
)
$rows = @()
foreach ($p in $paths) {
  Get-ItemProperty $p -ErrorAction SilentlyContinue | ForEach-Object {
    if ($_.DisplayName) {
      $rows += [ordered]@{ name=[string]$_.DisplayName; version=[string]$_.DisplayVersion; publisher=[string]$_.Publisher }
    }
  }
}
$rows | Select-Object -First {limit} | ConvertTo-Json -Depth 3 -Compress
'''.replace("{limit}", str(limit))
    r = run_remote_ps(host, user, password, cmd, port)
    if not r.get("ok"):
        return {"ok": False, "error": r.get("error", "采集失败"), "host": host}
    try:
        rows = json.loads(r["stdout"])
    except Exception:
        return {"ok": False, "error": "解析失败", "host": host}
    return {"ok": True, "host": host, "total": len(rows), "items": rows}
