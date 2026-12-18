# -*- coding: utf-8 -*-
"""提权通道：UAC 拉起 Helper、参数化 payload、UNC 映射与提权审计。

安全边界：
- 不记录密码或凭据：审计只记动作、目标、结果与时间，payload 只记命令摘要；
- 提权失败（UAC 拒绝、超时、Helper 缺失、无返回）统一带 reason_code 与兜底动作，
  前端可据此提供「以当前用户重试」或「复制命令手动执行」；
- 命令仍只在白名单动作 / 已消毒 payload 内生成，本模块不接收界面自拼命令。
"""
import getpass
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from app_log import get_logger
from core.actions import get_action_by_id
from core.paths import data_root

logger = get_logger("elevation")

AUDIT_FILE = data_root() / "logs" / "elevation_audit.jsonl"
AUDIT_MAX_BYTES = 512 * 1024

REASON_LABELS = {
    "uac_denied": "UAC 授权被拒绝或提权进程异常退出",
    "timeout": "提权执行超时",
    "helper_missing": "找不到提权助手 Helper",
    "no_result": "提权进程未返回结果（可能取消了 UAC）",
    "unknown": "提权执行失败",
}

FALLBACK_ACTIONS = [
    {"id": "retry_current_user", "label": "以当前用户权限重试",
     "note": "不提权执行，权限不足时会继续失败"},
    {"id": "copy_command", "label": "复制命令到管理员终端执行",
     "note": "在「以管理员身份运行」的 PowerShell 中手动粘贴"},
]


def is_admin() -> bool:
    try:
        import ctypes
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


# ------------------------------------------------------------------ 审计
def _current_user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return ""


def _rotate_audit() -> None:
    try:
        if AUDIT_FILE.is_file() and AUDIT_FILE.stat().st_size > AUDIT_MAX_BYTES:
            rotated = AUDIT_FILE.with_name("elevation_audit.1.jsonl")
            os.replace(str(AUDIT_FILE), str(rotated))
    except Exception:
        logger.warning("轮转提权审计文件失败", exc_info=True)


def _audit(action: str, target: str, ok: bool, detail: str = "", error: str = "",
           duration_ms: int = 0, mode: str = "", reason_code: str = "") -> None:
    """追加一条提权审计记录；绝不写入密码、凭据或完整命令行。"""
    entry = {
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "action": str(action or "")[:120],
        "target": str(target or "")[:200],
        "ok": bool(ok),
        "detail": str(detail or "")[:300],
        "error": str(error or "")[:300],
        "reason_code": str(reason_code or "")[:40],
        "duration_ms": max(0, int(duration_ms or 0)),
        "mode": str(mode or "")[:20],
        "user": _current_user()[:80],
        "admin": is_admin(),
    }
    try:
        AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
        _rotate_audit()
        with open(AUDIT_FILE, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        logger.warning("写入提权审计失败", exc_info=True)


def list_audit(limit: int = 50) -> Dict[str, Any]:
    """读取最近的提权审计（新的在前），供界面「运行信息 / 执行记录」展示。"""
    try:
        limit = max(1, min(500, int(limit)))
    except (TypeError, ValueError):
        limit = 50
    if not AUDIT_FILE.is_file():
        return {"ok": True, "path": str(AUDIT_FILE), "items": []}
    items: List[Dict[str, Any]] = []
    try:
        with open(AUDIT_FILE, "r", encoding="utf-8") as handle:
            for line in handle:
                text = line.strip()
                if not text:
                    continue
                try:
                    item = json.loads(text)
                except Exception:
                    continue
                if isinstance(item, dict):
                    items.append(item)
    except Exception as exc:
        return {"ok": False, "error": "读取提权审计失败：{}".format(exc), "items": []}
    return {"ok": True, "path": str(AUDIT_FILE), "items": items[-limit:][::-1]}


# ------------------------------------------------------------------ 失败兜底
def _failure(reason_code: str, message: str = "",
             manual_command: str = "") -> Dict[str, Any]:
    result = {
        "ok": False,
        "error": message or REASON_LABELS.get(reason_code, "提权执行失败"),
        "reason_code": reason_code,
        "reason_label": REASON_LABELS.get(reason_code, reason_code),
        "fallback": [dict(item) for item in FALLBACK_ACTIONS],
    }
    if manual_command:
        result["manual_command"] = manual_command
    return result


def _decorate_failure(result: Any, manual_command: str = "") -> Dict[str, Any]:
    """把任意失败返回补齐 reason_code / fallback，成功结果原样返回。"""
    if not isinstance(result, dict):
        return _failure("unknown", str(result or "提权执行失败"), manual_command)
    if result.get("ok"):
        return result
    reason = str(result.get("reason_code") or "unknown")
    fixed = _failure(reason, str(result.get("error") or ""), manual_command)
    for key, value in result.items():
        if key not in fixed:
            fixed[key] = value
    return fixed


def _command_digest(command: str) -> str:
    try:
        return hashlib.sha256(str(command or "").encode("utf-8")).hexdigest()[:12]
    except Exception:
        return ""


def _portable_env_prefix() -> str:
    """便携模式下把数据根目录显式传给提权 Helper。

    UAC 拉起的新进程不保证继承调用方的环境变量，所以这里在 PowerShell 里先设一次。
    """
    try:
        from core.paths import describe
        info = describe()
    except Exception:
        return ""
    if info.get("mode") != "portable":
        return ""
    root = str(info.get("root") or "")
    if not root:
        return ""
    return "$env:PRINTER_AGENT_HOME='{}'; ".format(root.replace("'", "''"))


def _ps_sq(value: Any) -> str:
    """把任意文本包成 PowerShell 单引号字符串字面量。

    PowerShell 单引号串里没有转义序列，唯一的逃逸手段是把单引号连写两次。
    不做这一步的话，参数里一个 ' 就能提前闭合字符串，让后面的内容变成
    独立语句并以管理员权限执行。
    """
    return "'" + str(value if value is not None else "").replace("'", "''") + "'"


def _launch_helper(arg_list: str, timeout: int = 180) -> dict:
    """通过 Start-Process -Verb RunAs 拉起同目录 Helper（frozen 时 exe，否则 py）。"""
    if getattr(sys, "frozen", False):
        helper = Path(sys.executable).with_name("PrinterAgentHelper.exe")
        if not helper.exists():
            return _failure("helper_missing", "找不到 Helper: {}".format(helper))
        file_path = str(helper)
    else:
        helper = Path(__file__).resolve().parent.parent / "elevated_helper.py"
        if not helper.exists():
            helper = Path.cwd() / "elevated_helper.py"
        if not helper.exists():
            return _failure("helper_missing", "找不到 elevated_helper.py")
        file_path = sys.executable
        arg_list = f'"{helper}" {arg_list}'

    # file_path 与 arg_list 都必须过 _ps_sq：它们被嵌进 PowerShell 的单引号串里，
    # 原始文本里的单引号会提前闭合字符串，把后续内容变成以管理员身份执行的语句。
    ps = f'''
{_portable_env_prefix()}$p = Start-Process -FilePath {_ps_sq(file_path)} -ArgumentList {_ps_sq(arg_list)} -Verb RunAs -Wait -PassThru -WindowStyle Hidden
if ($null -eq $p) {{ exit 2 }}
exit $p.ExitCode
'''
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            timeout=timeout,
            creationflags=0x08000000,
        )
    except subprocess.TimeoutExpired:
        return _failure("timeout", "提权执行超时")
    except Exception as exc:
        return _failure("unknown", str(exc))

    if completed.returncode != 0:
        return _failure(
            "uac_denied",
            "UAC 授权被拒绝或提权进程异常退出（代码 {}）".format(completed.returncode),
        )
    return {"ok": True, "_launched": True}


def _read_out(out_file: str) -> dict:
    try:
        if os.path.exists(out_file):
            with open(out_file, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            try:
                os.remove(out_file)
            except Exception:
                # 删不掉就留在 temp 里。提权输出可能含驱动路径/共享凭据，不能静默。
                logger.warning("清理提权输出文件失败，临时文件可能残留：%s", out_file, exc_info=True)
            return data
    except Exception as exc:
        return _failure("no_result", "读取提权结果失败：{}".format(exc))
    return _failure("no_result", "提权进程未返回结果（可能取消了 UAC）")


# ------------------------------------------------------------------ 执行入口
def run_elevated_action(action_id: str) -> dict:
    action = get_action_by_id(action_id)
    if not action:
        return {"ok": False, "error": f"未知动作: {action_id}"}

    manual_command = str(action.get("command") or "")
    target = str(action.get("name") or action_id)
    started = time.time()

    if is_admin() or not action.get("requires_elevation", True):
        try:
            from elevated_helper import execute_action
            result = execute_action(action_id)
        except Exception as exc:
            result = _failure("unknown", str(exc), manual_command)
        result = _decorate_failure(result, manual_command)
        _audit(action_id, target, bool(result.get("ok")),
               detail=str(result.get("verify") or result.get("message") or ""),
               error="" if result.get("ok") else str(result.get("error") or ""),
               duration_ms=int((time.time() - started) * 1000),
               mode="local",
               reason_code="" if result.get("ok") else str(result.get("reason_code") or "unknown"))
        return result

    out_file = os.path.join(tempfile.gettempdir(), f"pa_action_{action_id}.json")
    try:
        if os.path.exists(out_file):
            os.remove(out_file)
    except Exception:
        # 旧的输出文件没清掉，本次结果可能被上一次的内容顶替 —— 必须留痕。
        logger.warning("清理旧输出文件失败：%s", out_file, exc_info=True)

    launch = _launch_helper(f'--action {action_id} --out "{out_file}"')
    if not launch.get("ok"):
        result = _decorate_failure(launch, manual_command)
        _audit(action_id, target, False, error=str(result.get("error") or ""),
               duration_ms=int((time.time() - started) * 1000), mode="uac",
               reason_code=str(result.get("reason_code") or "unknown"))
        return result

    result = _decorate_failure(_read_out(out_file), manual_command)
    _audit(action_id, target, bool(result.get("ok")),
           detail=str(result.get("verify") or result.get("message") or ""),
           error="" if result.get("ok") else str(result.get("error") or ""),
           duration_ms=int((time.time() - started) * 1000),
           mode="uac",
           reason_code="" if result.get("ok") else str(result.get("reason_code") or "unknown"))
    return result


def run_elevated_payload(payload: dict) -> dict:
    """参数化动作通道（v3.1）。

    IP 修改这类动作命令里带用户输入，塞进命令行会踩引号转义，因此命令与验证串
    统一走临时 JSON 文件传给 Helper，命令行只出现文件路径。
    """
    if not isinstance(payload, dict) or not payload.get("command"):
        return {"ok": False, "error": "payload 缺少 command"}

    manual_command = str(payload.get("command") or "")
    action = str(payload.get("id") or "payload")
    target = str(payload.get("target") or payload.get("id") or "payload")
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
    detail = "cmd_sha256:{}; keys:{}".format(
        _command_digest(manual_command), ",".join(sorted(str(k) for k in params))[:160])
    started = time.time()

    if is_admin():
        try:
            from elevated_helper import execute_payload
            result = execute_payload(payload)
        except Exception as exc:
            result = _failure("unknown", str(exc), manual_command)
        result = _decorate_failure(result, manual_command)
        _audit(action, target, bool(result.get("ok")), detail=detail,
               error="" if result.get("ok") else str(result.get("error") or ""),
               duration_ms=int((time.time() - started) * 1000),
               mode="local-payload",
               reason_code="" if result.get("ok") else str(result.get("reason_code") or "unknown"))
        return result

    nonce = uuid.uuid4().hex
    payload = dict(payload)
    payload["nonce"] = nonce

    payload_file = os.path.join(tempfile.gettempdir(), "pa_payload.json")
    out_file = os.path.join(tempfile.gettempdir(), "pa_payload_out.json")
    for path in (payload_file, out_file):
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            # payload 里可能带 UNC 共享凭据；删不掉就是凭据文件留在 temp。
            logger.warning("清理提权临时文件失败，可能残留凭据：%s", path, exc_info=True)

    try:
        with open(payload_file, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)
    except Exception as exc:
        result = _failure("unknown", "写入 payload 失败: {}".format(exc), manual_command)
        _audit(action, target, False, detail=detail, error=str(result.get("error") or ""),
               duration_ms=int((time.time() - started) * 1000), mode="uac-payload",
               reason_code="unknown")
        return result

    launch = _launch_helper(
        f'--mode payload --payload-file "{payload_file}" --nonce "{nonce}" --out "{out_file}"',
        timeout=240)
    if not launch.get("ok"):
        result = _decorate_failure(launch, manual_command)
        _audit(action, target, False, detail=detail, error=str(result.get("error") or ""),
               duration_ms=int((time.time() - started) * 1000), mode="uac-payload",
               reason_code=str(result.get("reason_code") or "unknown"))
        return result

    result = _decorate_failure(_read_out(out_file), manual_command)
    _audit(action, target, bool(result.get("ok")), detail=detail,
           error="" if result.get("ok") else str(result.get("error") or ""),
           duration_ms=int((time.time() - started) * 1000), mode="uac-payload",
           reason_code="" if result.get("ok") else str(result.get("reason_code") or "unknown"))
    return result


def _validate_unc_args(host: str, share: str, driver: str, printer_name: str) -> str:
    """拼命令前校验 UNC 四个参数，返回空串表示通过，否则返回拒绝原因。

    必须在这里挡住：core.unc._safe_arg 是在提权 Helper 进程里才跑的，
    那时参数已经拼进 PowerShell 并提权执行，校验已经晚了。
    规则与 core.unc._safe_arg 保持一致，直接复用它，避免两处规则漂移。
    """
    try:
        from core.unc import _safe_arg
    except Exception as exc:
        return "UNC 校验模块不可用：{}".format(exc)
    try:
        _safe_arg(host, "主机名")
        _safe_arg(share, "共享名")
        _safe_arg(driver, "驱动")
        _safe_arg(printer_name, "打印机名")
    except ValueError as exc:
        return str(exc)
    except Exception as exc:
        return "UNC 参数校验失败：{}".format(exc)
    return ""


def run_elevated_unc(host: str, share: str, driver: str, printer_name: str) -> dict:
    """提权执行 UNC → Local Port 映射。"""
    target = "\\\\{}\\{}".format(host, share)
    started = time.time()

    # fail-closed：参数不合法就不弹 UAC、不拼命令、不提权。
    invalid = _validate_unc_args(host, share, driver, printer_name)
    if invalid:
        result = _failure("bad_params", invalid)
        _audit("unc_map", target, False, detail="driver={}; printer={}".format(driver, printer_name),
               error=invalid, duration_ms=int((time.time() - started) * 1000),
               mode="unc", reason_code="bad_params")
        return result

    out_file = os.path.join(tempfile.gettempdir(), "pa_unc_map.json")
    try:
        if os.path.exists(out_file):
            os.remove(out_file)
    except Exception:
        logger.warning("清理共享映射输出文件失败：%s", out_file, exc_info=True)

    arg_list = (
        f'--mode unc --host "{host}" --share "{share}" '
        f'--driver "{driver}" --name "{printer_name}" --out "{out_file}"'
    )
    launch = _launch_helper(arg_list)
    if not launch.get("ok"):
        result = _decorate_failure(launch)
        _audit("unc_map", target, False,
               detail="driver={}; printer={}".format(driver, printer_name),
               error=str(result.get("error") or ""),
               duration_ms=int((time.time() - started) * 1000), mode="unc",
               reason_code=str(result.get("reason_code") or "unknown"))
        return result

    result = _decorate_failure(_read_out(out_file))
    _audit("unc_map", target, bool(result.get("ok")),
           detail="driver={}; printer={}".format(driver, printer_name),
           error="" if result.get("ok") else str(result.get("error") or ""),
           duration_ms=int((time.time() - started) * 1000), mode="unc",
           reason_code="" if result.get("ok") else str(result.get("reason_code") or "unknown"))
    return result


# ------------------------------------------------------------------ REA 动作通道
_REA_PARAM_MAX_BYTES = 64 * 1024
_REA_PARAM_MAX_ITEMS = 32


def _validate_rea_params(params: Any) -> Optional[str]:
    """REA 参数校验：必须是标量字典，禁止嵌套对象 / 控制字符 / 超大负载。

    返回 None 表示通过，否则返回可读的拒绝原因。空参数（None 或空 dict）通过。
    """
    if params is None:
        return None
    if not isinstance(params, dict):
        return "REA 参数必须是字典"
    if len(params) > _REA_PARAM_MAX_ITEMS:
        return "REA 参数过多（最多 {} 项）".format(_REA_PARAM_MAX_ITEMS)
    total = 0
    for key, value in params.items():
        if not isinstance(key, str) or not key.strip():
            return "REA 参数键必须是非空字符串"
        if isinstance(value, (dict, list, tuple)):
            return "REA 参数值必须是标量（不允许嵌套对象）"
        if value is None or isinstance(value, (str, int, float, bool)):
            text = str(value)
        else:
            return "REA 参数值类型不支持: {}".format(type(value).__name__)
        if "\x00" in text or "\r" in text or "\n" in text:
            return "REA 参数含非法字符（NUL / 换行）"
        total += len(key) + len(text)
    if total > _REA_PARAM_MAX_BYTES:
        return "REA 参数过大（超过 64KB）"
    return None


def run_elevated_rea(action_id: str, params: Optional[Dict[str, Any]] = None) -> dict:
    """提权执行 REA 动作 —— 统一注册中心的 REA 专用执行通道。

    校验链（与 core.actions.run_rea_action 文档一致）：
      1. registry_status() —— 动作 ID 冲突时 fail-closed 拒绝执行；
      2. get_action_by_id() —— 必须是已登记的 REA 动作（带 handler）；
      3. 参数校验          —— 标量字典、大小与非法字符限制；
      4. 提权闭环          —— requires_elevation 且非管理员时经 UAC 拉起
         提权 Helper（--mode rea，params 文件 + nonce 校验）执行；
         否则本进程内直接执行；两条路径均写提权审计。
    实际执行仍委托 core.rea_print_actions 的专用执行器，本通道只加校验与提权门槛。
    """
    action_id = str(action_id or "")
    params = params if isinstance(params, dict) else {}
    started = time.time()

    try:
        from core.actions import registry_status
        status = registry_status()
    except Exception as exc:
        return _failure("unknown", "注册表一致性校验失败：{}".format(exc))
    if not status.get("ok"):
        return _failure("registry_conflict",
                        "动作注册表校验失败，拒绝执行：{}".format(status.get("error")))

    action = get_action_by_id(action_id)
    if action is None:
        return _failure("unknown", "未知动作: {}".format(action_id))
    if not action.get("handler"):
        return _failure("unknown",
                        "动作 {} 不是 REA 专用动作，请走 Helper 命令路径".format(action_id))

    manual_command = ""
    target = str(action.get("name") or action_id)
    invalid = _validate_rea_params(params)
    if invalid:
        result = _failure("bad_params", invalid)
        _audit(action_id, target, False, error=invalid, mode="rea",
               reason_code="bad_params")
        return result

    detail = "keys:{}".format(",".join(sorted(str(k) for k in params))[:160])

    if is_admin() or not action.get("requires_elevation", True):
        try:
            from core.rea_print_actions import run_rea_action as _rea_run
            result = _rea_run(action_id, params)
        except Exception as exc:
            result = _failure("unknown", str(exc), manual_command)
        result = _decorate_failure(result, manual_command)
        _audit(action_id, target, bool(result.get("ok")),
               detail=detail,
               error="" if result.get("ok") else str(result.get("error") or ""),
               duration_ms=int((time.time() - started) * 1000),
               mode="rea-local",
               reason_code="" if result.get("ok") else str(result.get("reason_code") or "unknown"))
        return result

    nonce = uuid.uuid4().hex
    params_file = os.path.join(tempfile.gettempdir(), "pa_rea_params.json")
    out_file = os.path.join(tempfile.gettempdir(), "pa_rea_out.json")
    for path in (params_file, out_file):
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            # params 里可能带共享口令；删不掉必须能在日志里看到。
            logger.warning("清理共享参数文件失败，可能残留凭据：%s", path, exc_info=True)

    payload = {"action_id": action_id, "params": params, "nonce": nonce}
    try:
        with open(params_file, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)
    except Exception as exc:
        result = _failure("unknown", "写入 REA 参数失败: {}".format(exc), manual_command)
        _audit(action_id, target, False, detail=detail,
               error=str(result.get("error") or ""),
               duration_ms=int((time.time() - started) * 1000), mode="uac-rea",
               reason_code="unknown")
        return result

    launch = _launch_helper(
        '--mode rea --rea-file "{}" --nonce "{}" --out "{}"'.format(
            params_file, nonce, out_file),
        timeout=240)
    if not launch.get("ok"):
        result = _decorate_failure(launch, manual_command)
        _audit(action_id, target, False, detail=detail,
               error=str(result.get("error") or ""),
               duration_ms=int((time.time() - started) * 1000), mode="uac-rea",
               reason_code=str(result.get("reason_code") or "unknown"))
        return result

    result = _decorate_failure(_read_out(out_file), manual_command)
    _audit(action_id, target, bool(result.get("ok")), detail=detail,
           error="" if result.get("ok") else str(result.get("error") or ""),
           duration_ms=int((time.time() - started) * 1000), mode="uac-rea",
           reason_code="" if result.get("ok") else str(result.get("reason_code") or "unknown"))
    return result
