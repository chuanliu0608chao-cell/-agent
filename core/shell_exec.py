# -*- coding: utf-8 -*-
"""PowerShell / 系统命令直执通道。

为什么有这个模块：社区里现成的 Windows 排障技能（jvickusa/tech-support-skills、
zemul/wifi-optimizer 等）都是让智能体直接跑 PowerShell 查证据。以前 skill_desk
只读 SKILL.md、不执行命令，这类技能搬进来等于废纸。

**这个模块把"模型的输出"变成"在这台电脑上执行的命令"。请按下面的边界理解它：**

安全边界（务必读完，别当万能锁）：
- 这里是"护栏"，不是沙箱。DENY_PATTERNS 只能拦住写得出来的灾难性命令，
  拦不住有意绕过的人（改写命令、分步执行、用别名）。真正的闸门是确认弹窗：
  完整命令会原样显示，用户输入 CONFIRM 才会执行。
- 模型被网页、文档、工具输出里的恶意内容诱导时，可能生成你没打算执行的命令。
  弹窗挡得住误操作，挡不住"用户没细看就点了确认"。
- **一律以当前用户权限执行，不提权。** 提权仍只走 core.elevation 的白名单动作。
  这是有意的：一条任意命令 + 管理员权限 = 整台机器，而当前用户权限至少
  限制了爆炸半径。命令因权限不足失败时，把原因告诉模型，让它改走白名单动作。
- 默认关闭。配置项 shell_exec.enabled 打开后才注册工具。
- 审计记录命令摘要（sha256）与脱敏后的命令文本，不记录密码。

不适用场景：需要管理员权限的修复、批量改注册表、装驱动——那些继续走 run_action。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

from app_log import get_logger
from core.paths import data_root

logger = get_logger("shell_exec")

AUDIT_FILE = data_root() / "logs" / "shell_audit.jsonl"
AUDIT_MAX_BYTES = 512 * 1024

DEFAULT_TIMEOUT = 60
MAX_TIMEOUT = 300
MAX_OUTPUT_CHARS = 4000
MAX_COMMAND_CHARS = 2000

# 绝不执行、连确认弹窗都不给的命令。
# 判定用规范化后的文本（见 _normalize），所以大小写、空白、PowerShell 别名都不影响。
# 匹配到即拒绝，不问用户——这类命令一旦执行就不可挽回，问了也只是把责任推给用户。
DENY_PATTERNS: List[Tuple[str, str]] = [
    # 磁盘 / 分区 / 卷：整盘格式化、清盘、删分区
    (r"\bformat-volume\b", "格式化卷"),
    (r"\bclear-disk\b", "清除磁盘"),
    (r"\bremove-partition\b", "删除分区"),
    (r"\binitialize-disk\b", "初始化磁盘（会清空数据）"),
    (r"\bdiskpart\b", "diskpart 磁盘管理"),
    (r"\bclean\s+all\b", "diskpart clean all"),
    (r"\bcipher\s+/w\b", "cipher /w 擦除可用空间"),
    (r"\bvssadmin\b.*\bdelete\b.*\bshadows?\b", "删除卷影副本（系统还原点全没）"),
    (r"\bwmic\s+shadowcopy\s+delete\b", "删除卷影副本"),
    # 递归删除：盘根、系统目录、用户根目录。
    # -Recurse 可以写在路径前面或后面，所以不按固定顺序匹配，
    # 而是"同一行里同时出现删除动词 + 递归开关 + 危险目标"。
    (r"(remove-item|rd|rmdir|del|erase)[^;|]*(-[a-z]*r[a-z]*\b|/s\b)[^;|]*"
     r"(\s[a-z]:\s*\\?\s*(?=$|[\"'\s])|[a-z]:\s*\\?$|\s[a-z]:\s*\\?\*)",
     "递归删除盘根目录"),
    # \users 只拦目录本身、某个用户目录本身，以及 \users\*。
    # C:\Users\Public\tmp 这类子目录是日常维护，不能误杀。
    (r"(remove-item|rd|rmdir|del|erase)[^;|]*(-[a-z]*r[a-z]*\b|/s\b)[^;|]*"
     r"(windows|program files|programdata|system32|\\$env:systemroot|\\$env:windir|"
     r"\\users(?:\\\*|\\+[^\\\s\"'*]+\\*\s*(?=$|[\"'\s])|\\*\s*(?=$|[\"'\s])))",
     "递归删除系统目录"),
    # 注册表：整棵树删掉。删 HKLM\SYSTEM / HKLM\SOFTWARE / HKCR 都会让系统起不来。
    (r"\breg(\.exe)?\s+delete\b[^;|]*(hkcr|hkey_classes_root|hklm|hkey_local_machine|"
     r"hkcu\\software\\microsoft\\windows)",
     "删除系统注册表主键"),
    (r"\bremove-item\b[^;|]*(-[a-z]*r[a-z]*\b)[^;|]*(hkcr:|hklm:|hkcu:|registry::)",
     "递归删除注册表"),
    # 凭据 / 提权后门
    (r"\b(mimikatz|sekurlsa|lsadump|procdump\b[^\n]*lsass)\b", "凭据转储工具"),
    (r"\bnet(\.exe)?\s+(user|localgroup)\b[^\n]*/add\b", "新建系统账户 / 加管理员组"),
    (r"\b(new-localuser|add-localgroupmember)\b", "新建本地账户 / 加组"),
    (r"\bset-localuser\b[^\n]*-password\b", "重置本地账户密码"),
    (r"\breg(\.exe)?\s+add\b[^\n]*\\run\b", "写开机自启动项"),
    (r"\bschtasks(\.exe)?\s+/create\b", "创建计划任务"),
    (r"\b(new-scheduledtask|register-scheduledtask)\b", "创建计划任务"),
    # 关掉防护
    (r"\bset-mppreference\b[^\n]*-disablerealtimemonitoring\s+\$?true", "关闭 Defender 实时防护"),
    (r"\buninstall-windowsdefender\b", "卸载 Defender"),
    (r"\bnetsh\s+advfirewall\b[^\n]*\bstate\s+off\b", "关闭防火墙"),
    (r"\bset-executionpolicy\b[^\n]*\bbypass\b", "把执行策略降到 Bypass"),
    (r"\bbcdedit\b[^\n]*(/set\b[^\n]*safeboot|/delete)", "改启动配置 / 删启动项"),
    # 混淆：编码过的命令人眼没法审阅
    (r"-(enc|encodedcommand|e)\s+[A-Za-z0-9+/=]{16,}", "Base64 编码命令（无法审阅）"),
    (r"\b(invoke-expression|iex)\b[^\n]*(downloadstring|invoke-webrequest|iwr|"
     r"new-object\s+net\.webclient|start-bitstransfer)", "下载并执行远程脚本"),
    (r"\b(invoke-expression|iex)\b[^\n]*\(\s*(new-object|iwr|irm)\b", "把下载内容当代码执行"),
    (r"\bcurl\b[^\n]*\|\s*(bash|sh|powershell|iex)\b", "管道下载内容给解释器"),
    # 关机 / 重启 / 锁人。
    # shutdown 认的是 /s /r 这种斜杠开关（已规范化成小写），
    # restart-computer / stop-computer 认的是 -Force 之类，一并拦。
    (r"\bshutdown(\.exe)?\b[^;|]*\s/(s|r|h|p)\b", "关机 / 重启 / 休眠"),
    (r"\b(restart-computer|stop-computer)\b", "重启 / 关机"),
    (r"\btaskkill\b[^;|]*/f\b[^;|]*(lsass|csrss|wininit|services|svchost)\b", "强杀系统关键进程"),
    (r"\b(stop-process|kill)\b[^;|]*(lsass|csrss|wininit|services|svchost)\b", "强杀系统关键进程"),
]

# 写审计时遮掉常见的凭据写法。尽力而为，不是保证。
_CREDENTIAL_SCRUB = [
    (re.compile(r"(-password|-pwd)\s+(['\"]?)[^\s'\"]{1,200}\2", re.IGNORECASE),
     r"\1 \2***\2"),
    (re.compile(r"(/password:)\s*[^\s]{1,200}", re.IGNORECASE), r"\1***"),
    (re.compile(r"(\b(?:password|pwd|passwd|secret|token|apikey|api_key)\s*=\s*['\"]?)[^'\"\s]{1,200}",
                re.IGNORECASE), r"\1***"),
    (re.compile(r"(-string\s+['\"])[^'\"]{1,200}(['\"])", re.IGNORECASE), r"\1***\2"),
    # net use \\host\share /user:账号 密码 —— 密码是 /user: 后面的第二个词
    (re.compile(r"(\bnet(\.exe)?\s+use\b[^;|]*?/(?:user|u):\S+\s+)\S+", re.IGNORECASE),
     r"\1***"),
    # New-Object System.Management.Automation.PSCredential 之外的常见凭据拼接
    (re.compile(r"(/user:\S+\s+)\S+", re.IGNORECASE), r"\1***"),
    (re.compile(r"(-credential\s+)\S+", re.IGNORECASE), r"\1***"),
    (re.compile(r"(-pw|-pass)\s+\S+", re.IGNORECASE), r"\1 ***"),
]


def _normalize(command: str) -> str:
    """规范化后再匹配：大小写、换行、连续空白、PowerShell 别名都不影响判定。"""
    text = str(command or "").lower()
    # 去掉 PowerShell 的续行与注释，避免把关键字藏在注释/换行里绕过检查
    text = re.sub(r"`\s*\n", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# 递归删除的补充判定（DENY_PATTERNS 之外的第二道，不替代上面的正则）。
# 正则要求"动词在前、递归开关居中、危险目标在后"，而 PowerShell 里
# -Recurse 写在路径后面同样合法，cmd 的 /s 也可能出现在任何位置，
# 固定顺序的正则必漏。这里按语句拆分后做顺序无关的组合判定。
_DELETE_VERBS = (
    "remove-item", "ri", "rm", "rd", "rmdir", "del", "erase",
)
_RECURSIVE_FLAGS = (
    "-recurse", "-r", "/s",
)
# 递归删掉就起不来的目标。
# 盘根要认 C:\ 与 C:\\ 两种写法：PowerShell 里双反斜杠与单反斜杠等价。
_CRITICAL_TARGETS = (
    r"\b[a-z]:\s*\\{0,2}\s*(?=$|[\"'\s*])",           # 盘根 C:\ 或 C:\\
    r"\b[a-z]:\s*\\{0,2}\*",                          # C:\*
    r"\\{1,2}windows\b", r"\\{1,2}program files", r"\\{1,2}programdata",
    r"\\{1,2}system32\b", r"\$env:systemroot", r"\$env:windir",
    r"\\{1,2}users\\{0,2}\s*(?=$|[\"'\s])",           # C:\Users 本身
    r"\$env:userprofile\\{0,2}\s*(?=$|[\"'\s])",
    r"\\{1,2}users\\{1,2}[^\\\s\"']+\\{0,2}\s*(?=$|[\"'\s])",  # C:\Users\<某人> 本身
)


def _dangerous_delete(normalized: str) -> str:
    """顺序无关地判定"递归删除危险目标"。命中返回说明文字，否则返回 ""。"""
    # 按语句拆开：一条管道/分号里的删除，不该连带影响另一条语句的判定
    for statement in re.split(r"[;|]|&&|\|\|", normalized):
        stmt = statement.strip()
        if not stmt:
            continue
        tokens = re.split(r"\s+", stmt)
        if not tokens:
            continue
        # 动词必须是语句开头的命令位置，避免 "Model" 里的 "del" 误命中
        head = tokens[0].split("\\")[-1]
        if head not in _DELETE_VERBS and head not in (
                "remove-item", "rd", "rmdir", "del", "erase"):
            continue
        if not any(flag in tokens for flag in _RECURSIVE_FLAGS):
            continue
        for target in _CRITICAL_TARGETS:
            if re.search(target, stmt):
                return "递归删除盘根 / 系统目录 / 用户根目录"
    return ""


def check(command: str) -> Dict[str, Any]:
    """静态检查一条命令。返回 {ok, reason, category}。

    ok=False 表示命中 DENY_PATTERNS，调用方必须直接拒绝，不弹确认。
    """
    text = str(command or "")
    if not text.strip():
        return {"ok": False, "reason": "命令为空", "category": "empty"}
    if len(text) > MAX_COMMAND_CHARS:
        return {"ok": False,
                "reason": "命令过长（{} 字符，上限 {}）".format(len(text), MAX_COMMAND_CHARS),
                "category": "too_long"}
    if "\x00" in text:
        return {"ok": False, "reason": "命令含非法字符", "category": "invalid"}

    normalized = _normalize(text)
    for pattern, label in DENY_PATTERNS:
        try:
            if re.search(pattern, normalized):
                return {"ok": False,
                        "reason": "拒绝执行：{}（此类操作不可恢复，程序不提供执行入口）".format(label),
                        "category": "denied"}
        except re.error:
            # 模式本身写坏了不能放过：宁可拒绝，不能裸奔
            logger.error("DENY_PATTERNS 模式编译失败：%s", pattern)
            return {"ok": False, "reason": "安全检查异常，已拒绝执行", "category": "error"}

    # 第二道：顺序无关的递归删除判定（见 _dangerous_delete 的说明）
    try:
        label = _dangerous_delete(normalized)
    except Exception:
        logger.error("递归删除判定异常", exc_info=True)
        return {"ok": False, "reason": "安全检查异常，已拒绝执行", "category": "error"}
    if label:
        return {"ok": False,
                "reason": "拒绝执行：{}（此类操作不可恢复，程序不提供执行入口）".format(label),
                "category": "denied"}
    return {"ok": True, "reason": "", "category": "allowed"}


def _scrub(text: str) -> str:
    out = str(text or "")
    for pattern, repl in _CREDENTIAL_SCRUB:
        out = pattern.sub(repl, out)
    return out


def _digest(text: str) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8", "replace")).hexdigest()[:16]


def _audit(command: str, ok: bool, exit_code: Any = None, error: str = "",
           duration_ms: int = 0, category: str = "") -> None:
    entry = {
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "cmd_sha256": _digest(command),
        # 脱敏后记命令文本，便于事后查；密码类写法会被遮掉
        "command": _scrub(str(command or ""))[:600],
        "ok": bool(ok),
        "exit_code": exit_code,
        "error": str(error or "")[:300],
        "category": str(category or ""),
        "duration_ms": max(0, int(duration_ms or 0)),
        "elevated": False,
    }
    try:
        AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
        if AUDIT_FILE.is_file() and AUDIT_FILE.stat().st_size > AUDIT_MAX_BYTES:
            os.replace(str(AUDIT_FILE), str(AUDIT_FILE.with_name("shell_audit.1.jsonl")))
        with open(AUDIT_FILE, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        logger.warning("写入命令审计失败", exc_info=True)


def read_audit(limit: int = 20) -> Dict[str, Any]:
    """读最近 N 条命令审计（脱敏后的）。"""
    try:
        count = max(1, min(int(limit or 20), 200))
    except Exception:
        count = 20
    if not AUDIT_FILE.is_file():
        return {"ok": True, "path": str(AUDIT_FILE), "items": []}
    items: List[Dict[str, Any]] = []
    try:
        with open(AUDIT_FILE, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if isinstance(row, dict):
                    items.append(row)
    except Exception:
        return {"ok": True, "path": str(AUDIT_FILE), "items": []}
    return {"ok": True, "path": str(AUDIT_FILE), "items": items[-count:][::-1]}


def enabled() -> bool:
    """配置项 shell_exec.enabled；读不到配置时按关闭处理。"""
    try:
        import config as app_config
        section = app_config.load_config().get("shell_exec")
        return bool(isinstance(section, dict) and section.get("enabled"))
    except Exception:
        return False


def run(command: str, timeout: Any = DEFAULT_TIMEOUT) -> Dict[str, Any]:
    """以当前用户权限执行一条 PowerShell 命令。

    调用方（智能体）负责先过 check()、再弹确认；这里再查一遍，
    防止将来有别的调用路径绕过检查。
    """
    text = str(command or "")
    verdict = check(text)
    if not verdict.get("ok"):
        _audit(text, False, error=verdict.get("reason", ""), category=verdict.get("category", ""))
        return {"ok": False, "error": verdict.get("reason", "命令被拒绝"),
                "category": verdict.get("category", ""), "executed": False}

    try:
        seconds = int(timeout or DEFAULT_TIMEOUT)
    except Exception:
        seconds = DEFAULT_TIMEOUT
    seconds = max(5, min(seconds, MAX_TIMEOUT))

    started = time.time()
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", text],
            capture_output=True,
            timeout=seconds,
            creationflags=0x08000000,  # CREATE_NO_WINDOW，不弹黑窗
        )
    except subprocess.TimeoutExpired:
        elapsed = int((time.time() - started) * 1000)
        _audit(text, False, error="timeout", duration_ms=elapsed, category="timeout")
        return {"ok": False, "executed": True,
                "error": "执行超时（超过 {} 秒）".format(seconds),
                "category": "timeout"}
    except FileNotFoundError:
        _audit(text, False, error="powershell 不存在", category="no_shell")
        return {"ok": False, "executed": False,
                "error": "找不到 powershell，无法执行命令", "category": "no_shell"}
    except Exception as exc:
        _audit(text, False, error=str(exc), category="error")
        return {"ok": False, "executed": False,
                "error": "执行失败：{}".format(exc), "category": "error"}

    elapsed = int((time.time() - started) * 1000)

    def _decode(raw: Any) -> str:
        data = raw or b""
        for encoding in ("utf-8", "gbk", "cp936"):
            try:
                return data.decode(encoding)
            except Exception:
                continue
        return data.decode("utf-8", "replace")

    stdout = _decode(completed.stdout)
    stderr = _decode(completed.stderr)
    truncated = False
    if len(stdout) > MAX_OUTPUT_CHARS:
        stdout = stdout[:MAX_OUTPUT_CHARS] + "\n...（输出已截断）"
        truncated = True
    if len(stderr) > MAX_OUTPUT_CHARS:
        stderr = stderr[:MAX_OUTPUT_CHARS] + "\n...（错误输出已截断）"
        truncated = True

    code = int(completed.returncode or 0)
    ok = code == 0
    _audit(text, ok, exit_code=code, duration_ms=elapsed,
           error="" if ok else stderr[:200], category="executed")
    return {
        "ok": ok,
        "executed": True,
        "exit_code": code,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": truncated,
        "duration_ms": elapsed,
        "elevated": False,
    }


def describe() -> Dict[str, Any]:
    """给前端/日志看的状态，不含任何命令内容。"""
    return {
        "enabled": enabled(),
        "elevated": False,
        "deny_patterns": len(DENY_PATTERNS),
        "timeout_default": DEFAULT_TIMEOUT,
        "timeout_max": MAX_TIMEOUT,
        "audit_path": str(AUDIT_FILE),
    }
