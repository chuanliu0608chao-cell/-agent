# -*- coding: utf-8 -*-
r"""REA 逆向借鉴：打印机系统级操作动作。

借鉴自 setup_decrypted.exe 逆向成果 (G:\11-6\REA)：
  - VBS 端口创建 (prnport.vbs) + PowerShell Add-PrinterPort 回退
  - 设置默认打印机 (PrintUIEntry /y /n)
  - inf 驱动安装 (PrintUIEntryWithHwnd /if /w /r /b /f /m)
  - WMI 打印机/驱动枚举兜底
  - 下载 + 7za 解压驱动
  - 命名管道 IPC 入口 (可选)

所有动作均通过 core.collectors.run_ps 调用 PowerShell，与现有 core/actions.py 风格一致。
"""
from __future__ import annotations

import json
import os
import tempfile
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.collectors import run_ps

SEVEN_ZIP_DEFAULT = r"tools/Filee/engines/7zip/7z.exe"

REA_ACTIONS: List[Dict[str, Any]] = []


def _quote(value: Any) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _find_7za() -> str:
    """优先使用项目内置 7z.exe，其次 PATH 上的 7z/7za。"""
    candidates = [
        SEVEN_ZIP_DEFAULT,
        r"%LOCALAPPDATA%\PrinterAgent\tools\Filee\engines\7zip\7z.exe",
        "7z",
        "7za",
    ]
    for c in candidates:
        p = os.path.expandvars(c)
        if os.path.isfile(p):
            return p
    return "7z"


# ---------------------------------------------------------------------------
# 动作 1: VBS 端口创建 + PowerShell 回退
# ---------------------------------------------------------------------------
def _create_printer_port_vbs(params: Dict[str, Any]) -> Dict[str, Any]:
    host = str(params.get("host") or "").strip()
    port_name = str(params.get("port_name") or "").strip()
    port_number = int(params.get("port_number") or 9100)

    if not host or not port_name:
        return {"ok": False, "error": "host 和 port_name 不能为空"}

    vbs = r"C:\Windows\System32\Printing_Admin_Scripts\zh-CN\prnport.vbs"
    addr = "{}:{}".format(host, port_number)

    # 主路径：VBS prnport
    cmd_vbs = (
        'if (-not (Get-PrinterPort -Name {} -ErrorAction SilentlyContinue)) {{ '
        'cscript //NoReset "{}" -a -h {} -n {} -o raw -r {} }}'
    ).format(_quote(port_name), vbs, _quote(host), _quote(port_name), _quote(addr))

    raw = run_ps(cmd_vbs, timeout=30)
    if raw and not raw.startswith("[采集失败]") and "error" not in raw.lower():
        return {
            "ok": True,
            "method": "vbs",
            "host": host,
            "port_name": port_name,
            "port_number": port_number,
        }

    # 回退：PowerShell Add-PrinterPort
    cmd_ps = (
        'Add-PrinterPort -Name {} -PrinterHostAddress {} -PortNumber {} -ErrorAction Stop'
    ).format(_quote(port_name), _quote(host), port_number)
    raw = run_ps(cmd_ps, timeout=30)
    if raw and raw.startswith("[采集失败]"):
        return {"ok": False, "error": raw, "method": "powershell_fallback"}
    return {
        "ok": True,
        "method": "powershell",
        "host": host,
        "port_name": port_name,
        "port_number": port_number,
    }


# ---------------------------------------------------------------------------
# 动作 2: 设置默认打印机
# ---------------------------------------------------------------------------
def _set_default_printer(params: Dict[str, Any]) -> Dict[str, Any]:
    name = str(params.get("printer_name") or "").strip()
    if not name:
        return {"ok": False, "error": "printer_name 不能为空"}
    cmd = 'rundll32 printui.dll,PrintUIEntry /y /n {}'.format(_quote(name))
    raw = run_ps(cmd, timeout=20)
    if raw and raw.startswith("[采集失败]"):
        return {"ok": False, "error": raw}
    return {"ok": True, "printer_name": name}


# ---------------------------------------------------------------------------
# 动作 3: inf 驱动安装 (PrintUIEntryWithHwnd)
# ---------------------------------------------------------------------------
def _install_printer_driver_inf(params: Dict[str, Any]) -> Dict[str, Any]:
    port_name = str(params.get("port_name") or "").strip()
    printer_name = str(params.get("printer_name") or "").strip()
    inf_path = str(params.get("inf_path") or "").strip()
    model = str(params.get("model") or "").strip()

    if not inf_path or not os.path.isfile(inf_path):
        return {"ok": False, "error": "inf_path 不存在"}
    if not port_name or not printer_name:
        return {"ok": False, "error": "port_name 和 printer_name 不能为空"}
    if not model:
        model = printer_name

    cmd = (
        'rundll32 printui.dll,PrintUIEntryWithHwnd /if /w /r {} /b {} /f {} /m {}'
    ).format(_quote(port_name), _quote(printer_name), _quote(inf_path), _quote(model))
    raw = run_ps(cmd, timeout=60)
    if raw and raw.startswith("[采集失败]"):
        return {"ok": False, "error": raw}
    return {
        "ok": True,
        "printer_name": printer_name,
        "inf_path": inf_path,
        "model": model,
    }


# ---------------------------------------------------------------------------
# 动作 4: WMI 打印机枚举兜底
# ---------------------------------------------------------------------------
def _wmi_enumerate_printers(params: Dict[str, Any]) -> Dict[str, Any]:
    cmd = (
        'Get-CimInstance Win32_Printer -ErrorAction SilentlyContinue | '
        'Select-Object Name,DriverName,PortName,Shared,WorkOffline,PrinterStatus | '
        'ConvertTo-Json -Depth 3 -Compress'
    )
    raw = run_ps(cmd, timeout=30)
    if raw and raw.startswith("[采集失败]"):
        cmd2 = (
            'Get-WmiObject Win32_Printer -ErrorAction SilentlyContinue | '
            'Select-Object Name,DriverName,PortName,Shared,WorkOffline,PrinterStatus | '
            'ConvertTo-Json -Depth 3 -Compress'
        )
        raw = run_ps(cmd2, timeout=30)
    try:
        data = json.loads(raw) if raw and not raw.startswith("[采集失败]") else []
    except Exception:
        data = []
    if isinstance(data, dict):
        data = [data]
    return {"ok": True, "printers": [d for d in data if isinstance(d, dict)]}


# ---------------------------------------------------------------------------
# 动作 5: 下载 + 7za 解压驱动
# ---------------------------------------------------------------------------
def _download_driver_7z(params: Dict[str, Any]) -> Dict[str, Any]:
    url = str(params.get("url") or "").strip()
    out_dir = str(params.get("out_dir") or "").strip()
    if not url:
        return {"ok": False, "error": "url 不能为空"}
    if not out_dir:
        out_dir = os.path.join(tempfile.gettempdir(), "lianke", "drivers")

    Path(out_dir).mkdir(parents=True, exist_ok=True)
    archive = os.path.join(out_dir, "driver.7z")

    try:
        with urllib.request.urlopen(url, timeout=60) as resp, open(archive, "wb") as f:
            f.write(resp.read())
    except Exception as exc:
        return {"ok": False, "error": "下载失败: {}".format(exc), "url": url}

    seven_zip = _find_7za()
    cmd = '"{}" x -y "{}" -o"{}"'.format(seven_zip, archive, out_dir)
    raw = run_ps(cmd, timeout=120)
    if raw and raw.startswith("[采集失败]"):
        return {"ok": False, "error": raw, "archive": archive, "out_dir": out_dir}

    extracted = []
    for root, _dirs, files in os.walk(out_dir):
        for fn in files:
            extracted.append(os.path.join(root, fn))
    return {
        "ok": True,
        "archive": archive,
        "out_dir": out_dir,
        "extracted": extracted[:50],
    }


# ---------------------------------------------------------------------------
# 动作 6: 命名管道 IPC 入口 (可选)
# ---------------------------------------------------------------------------
def _pipe_send(params: Dict[str, Any]) -> Dict[str, Any]:
    pipe_name = str(params.get("pipe_name") or r"\\.\pipe\lk-localserver-agent")
    message = str(params.get("message") or "agent")
    cmd = (
        '$client = New-Object System.IO.Pipes.NamedPipeClientStream("{}"); '
        '$client.Connect(1000); $writer = New-Object System.IO.StreamWriter($client); '
        '$writer.WriteLine("{}"); $writer.Flush(); $client.Close()'
    ).format(pipe_name, message.replace('"', '`"'))
    raw = run_ps(cmd, timeout=10)
    if raw and raw.startswith("[采集失败]"):
        return {"ok": False, "error": raw}
    return {"ok": True, "pipe": pipe_name, "message": message}


# 注册动作定义（供 list_all_actions 合并）
REA_ACTIONS = [
    {
        "id": "create_printer_port_vbs",
        "name": "创建 TCP/IP 打印端口 (VBS prnport + PS 回退)",
        "risk": "medium",
        "description": "使用 prnport.vbs 创建标准 TCP/IP 端口，失败自动回退 PowerShell Add-PrinterPort。参数: host, port_name, port_number",
        "command": None,
        "handler": "rea_create_printer_port_vbs",
        "requires_elevation": True,
        "reversible": False,
    },
    {
        "id": "set_default_printer",
        "name": "设置默认打印机",
        "risk": "low",
        "description": "rundll32 printui.dll,PrintUIEntry /y /n。参数: printer_name",
        "command": None,
        "handler": "rea_set_default_printer",
        "requires_elevation": True,
        "reversible": True,
    },
    {
        "id": "install_printer_driver_inf",
        "name": "基于 inf 安装打印机驱动",
        "risk": "medium",
        "description": "PrintUIEntryWithHwnd /if /w /r /b /f /m。参数: port_name, printer_name, inf_path, model",
        "command": None,
        "handler": "rea_install_printer_driver_inf",
        "requires_elevation": True,
        "reversible": False,
    },
    {
        "id": "wmi_enumerate_printers",
        "name": "WMI 枚举打印机 (兜底)",
        "risk": "low",
        "description": "Get-CimInstance/Get-WmiObject Win32_Printer，当 Get-Printer 失效时兜底。",
        "command": None,
        "handler": "rea_wmi_enumerate_printers",
        "requires_elevation": False,
        "reversible": True,
    },
    {
        "id": "download_driver_7z",
        "name": "下载 + 7za 解压驱动",
        "risk": "medium",
        "description": "下载 .7z 到本地，使用内置 7za.exe 解压。参数: url, out_dir",
        "command": None,
        "handler": "rea_download_driver_7z",
        "requires_elevation": False,
        "reversible": False,
    },
    {
        "id": "pipe_send",
        "name": "命名管道发送控制消息",
        "risk": "low",
        "description": "向 \\\\.\\pipe\\lk-localserver-agent 发送控制消息（REA IPC 模式）。参数: pipe_name, message",
        "command": None,
        "handler": "rea_pipe_send",
        "requires_elevation": False,
        "reversible": True,
    },
]

_HANDLERS = {
    "rea_create_printer_port_vbs": _create_printer_port_vbs,
    "rea_set_default_printer": _set_default_printer,
    "rea_install_printer_driver_inf": _install_printer_driver_inf,
    "rea_wmi_enumerate_printers": _wmi_enumerate_printers,
    "rea_download_driver_7z": _download_driver_7z,
    "rea_pipe_send": _pipe_send,
}


def list_rea_actions() -> List[Dict[str, Any]]:
    return list(REA_ACTIONS)


def run_rea_action(action_id: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    params = params or {}
    for action in REA_ACTIONS:
        if action["id"] == action_id:
            handler = _HANDLERS.get(action["handler"])
            if not handler:
                return {"ok": False, "error": "动作 {} 未绑定处理器".format(action_id)}
            return handler(params)
    return {"ok": False, "error": "未知动作: {}".format(action_id)}
