# -*- coding: utf-8 -*-
import sys
import os
import json
import tempfile
import subprocess
from pathlib import Path
from core.actions import get_action_by_id


def is_admin() -> bool:
    try:
        import ctypes
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def _launch_helper(arg_list: str, timeout: int = 180) -> dict:
    """通过 Start-Process -Verb RunAs 拉起同目录 Helper（frozen 时 exe，否则 py）。"""
    if getattr(sys, "frozen", False):
        helper = Path(sys.executable).with_name("PrinterAgentHelper.exe")
        if not helper.exists():
            return {"ok": False, "error": f"找不到 Helper: {helper}"}
        file_path = str(helper)
    else:
        helper = Path(__file__).resolve().parent.parent / "elevated_helper.py"
        if not helper.exists():
            helper = Path.cwd() / "elevated_helper.py"
        if not helper.exists():
            return {"ok": False, "error": "找不到 elevated_helper.py"}
        file_path = sys.executable
        arg_list = f'"{helper}" {arg_list}'

    ps = f'''
$p = Start-Process -FilePath '{file_path}' -ArgumentList '{arg_list}' -Verb RunAs -Wait -PassThru -WindowStyle Hidden
if ($null -eq $p) {{ exit 2 }}
exit $p.ExitCode
'''
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            timeout=timeout,
            creationflags=0x08000000,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "提权执行超时"}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "_launched": True}


def _read_out(out_file: str) -> dict:
    try:
        if os.path.exists(out_file):
            with open(out_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            try:
                os.remove(out_file)
            except Exception:
                pass
            return data
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": False, "error": "提权进程未返回结果（可能取消了 UAC）"}


def run_elevated_action(action_id: str) -> dict:
    action = get_action_by_id(action_id)
    if not action:
        return {"ok": False, "error": f"未知动作: {action_id}"}

    if is_admin() or not action.get("requires_elevation", True):
        from elevated_helper import execute_action
        return execute_action(action_id)

    out_file = os.path.join(tempfile.gettempdir(), f"pa_action_{action_id}.json")
    try:
        if os.path.exists(out_file):
            os.remove(out_file)
    except Exception:
        pass

    launch = _launch_helper(f'--action {action_id} --out "{out_file}"')
    if not launch.get("ok"):
        return launch
    return _read_out(out_file)


def run_elevated_payload(payload: dict) -> dict:
    """参数化动作通道（v3.1）。

    IP 修改这类动作命令里带用户输入，塞进命令行会踩引号转义，因此命令与验证串
    统一走临时 JSON 文件传给 Helper，命令行只出现文件路径。
    """
    if not isinstance(payload, dict) or not payload.get("command"):
        return {"ok": False, "error": "payload 缺少 command"}

    if is_admin():
        from elevated_helper import execute_payload
        return execute_payload(payload)

    payload_file = os.path.join(tempfile.gettempdir(), "pa_payload.json")
    out_file = os.path.join(tempfile.gettempdir(), "pa_payload_out.json")
    for p in (payload_file, out_file):
        try:
            if os.path.exists(p):
                os.remove(p)
        except Exception:
            pass

    try:
        with open(payload_file, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
    except Exception as e:
        return {"ok": False, "error": f"写入 payload 失败: {e}"}

    launch = _launch_helper(
        f'--mode payload --payload-file "{payload_file}" --out "{out_file}"', timeout=240)
    if not launch.get("ok"):
        return launch
    return _read_out(out_file)


def run_elevated_unc(host: str, share: str, driver: str, printer_name: str) -> dict:
    """提权执行 UNC → Local Port 映射。"""
    out_file = os.path.join(tempfile.gettempdir(), "pa_unc_map.json")
    try:
        if os.path.exists(out_file):
            os.remove(out_file)
    except Exception:
        pass

    arg_list = (
        f'--mode unc --host "{host}" --share "{share}" '
        f'--driver "{driver}" --name "{printer_name}" --out "{out_file}"'
    )
    launch = _launch_helper(arg_list)
    if not launch.get("ok"):
        return launch
    return _read_out(out_file)
