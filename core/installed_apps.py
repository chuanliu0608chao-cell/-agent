# -*- coding: utf-8 -*-
"""已安装软件清单，以及只针对 MSI 的卸载。

卸载字符串里经常是任意命令。这里不执行那些命令。
只有 msiexec /x {产品代码} 才会真正卸载，其余请用户到「程序和功能」里操作。
"""
from __future__ import annotations

import re
import subprocess
from typing import Any, Callable, Dict, Iterable, List, Optional

_GUID = re.compile(
    r"^\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}$"
)
_MSI = re.compile(
    r"msiexec(?:\.exe)?\s+/[xX]\s*(\{[0-9A-Fa-f-]{36}\})",
    re.IGNORECASE,
)
_KEYS = (
    (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", "HKLM"),
    (r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall", "HKLM"),
    (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", "HKCU"),
)


def msi_code(text: str) -> str:
    match = _MSI.search(str(text or ""))
    if not match:
        return ""
    code = match.group(1).upper()
    return code if _GUID.match(code) else ""


def _keep(row: Dict[str, Any]) -> bool:
    name = str(row.get("name") or "").strip()
    if not name:
        return False
    if str(row.get("system_component") or "") in {"1", "1.0"}:
        return False
    if str(row.get("parent") or "").strip():
        return False
    release = str(row.get("release_type") or "").lower()
    if release in {"update", "hotfix", "security update"}:
        return False
    return True


def normalize(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out: List[Dict[str, Any]] = []
    for raw in rows:
        if not _keep(raw):
            continue
        name = str(raw.get("name") or "").strip()
        code = msi_code(str(raw.get("uninstall") or ""))
        key = name.casefold() + "|" + code
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "name": name,
            "version": str(raw.get("version") or ""),
            "publisher": str(raw.get("publisher") or ""),
            "msi": bool(code),
            "product_code": code,
        })
    out.sort(key=lambda item: item["name"].casefold())
    return out


def _read_registry() -> List[Dict[str, Any]]:
    import winreg

    rows: List[Dict[str, Any]] = []
    roots = (
        (winreg.HKEY_LOCAL_MACHINE, _KEYS[0][0]),
        (winreg.HKEY_LOCAL_MACHINE, _KEYS[1][0]),
        (winreg.HKEY_CURRENT_USER, _KEYS[2][0]),
    )
    for root, path in roots:
        try:
            key = winreg.OpenKey(root, path)
        except OSError:
            continue
        with key:
            count = winreg.QueryInfoKey(key)[0]
            for index in range(count):
                try:
                    sub_name = winreg.EnumKey(key, index)
                    sub = winreg.OpenKey(key, sub_name)
                except OSError:
                    continue
                with sub:
                    def read(value: str, handle=sub) -> str:
                        try:
                            data, _typ = winreg.QueryValueEx(handle, value)
                        except OSError:
                            return ""
                        return str(data or "")

                    rows.append({
                        "name": read("DisplayName"),
                        "version": read("DisplayVersion"),
                        "publisher": read("Publisher"),
                        "uninstall": read("UninstallString"),
                        "system_component": read("SystemComponent"),
                        "parent": read("ParentKeyName"),
                        "release_type": read("ReleaseType"),
                    })
    return rows


def list_installed(query: str = "", rows: Optional[Iterable[Dict[str, Any]]] = None,
                   limit: int = 40) -> Dict[str, Any]:
    items = normalize(_read_registry() if rows is None else rows)
    needle = str(query or "").strip().casefold()
    if needle:
        items = [item for item in items if needle in item["name"].casefold()]
    shown = items[: max(1, int(limit))]
    return {
        "ok": True,
        "count": len(items),
        "shown": len(shown),
        "items": shown,
        "note": "只列出软件名。MSI 可以卸载；其他软件请打开程序和功能，不执行任意卸载命令。",
    }


def _matches(name: str, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    needle = str(name or "").strip().casefold()
    if not needle:
        return []
    exact = [item for item in items if item["name"].casefold() == needle]
    return exact or [item for item in items if needle in item["name"].casefold()]


def uninstall_named(name: str, rows: Optional[Iterable[Dict[str, Any]]] = None,
                    runner: Optional[Callable[[List[str]], int]] = None) -> Dict[str, Any]:
    items = normalize(_read_registry() if rows is None else rows)
    hits = _matches(name, items)
    if not hits:
        return {"ok": False, "error": "没有找到这个软件", "name": name}
    if len(hits) > 1:
        return {
            "ok": False,
            "error": "有多个相近名称，请用完整名称",
            "candidates": [item["name"] for item in hits[:8]],
        }
    chosen = hits[0]
    code = chosen["product_code"]
    if not code:
        return {
            "ok": False,
            "error": "这个软件不是 MSI，请打开程序和功能卸载",
            "name": chosen["name"],
        }
    command = ["msiexec.exe", "/x", code, "/qn", "/norestart"]
    if runner is None:
        try:
            completed = subprocess.run(command, timeout=180, check=False)
            code_return = int(completed.returncode)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"ok": False, "error": "卸载没有跑完：{}".format(exc), "name": chosen["name"]}
    else:
        code_return = int(runner(command))
    ok = code_return in (0, 3010)
    return {
        "ok": ok,
        "name": chosen["name"],
        "product_code": code,
        "exit_code": code_return,
        "reboot": code_return == 3010,
        "summary": "已卸载 {}".format(chosen["name"]) if ok else "卸载返回 {}".format(code_return),
    }
