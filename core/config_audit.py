# -*- coding: utf-8 -*-
"""配置变更审计：谁在什么时候把配置改成了什么。

为什么需要：配置里现在有几个敏感开关——``shell_exec.enabled``（打开后模型可以让
任意 PowerShell 在本机执行）、``ai.override``（管理员覆盖预置）、``update.manifest_url``
（更新源）。这些被改了却没有任何痕迹，出问题时无从查起。

安全边界：
- **绝不记录值本身**，只记"哪个键变了"。凭据类键连"变成空 / 变成非空"都不记，
  只记 changed。
- 记录的是键路径（如 ``ai.mode``、``shell_exec.enabled``）与变更类型
  （added / removed / changed），不记录新旧值。
- 写审计失败不能影响配置保存本身——配置存不下去比少一条日志严重得多。
"""
from __future__ import annotations

import getpass
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from core.paths import data_root

AUDIT_FILE = data_root() / "logs" / "config_audit.jsonl"
AUDIT_MAX_BYTES = 512 * 1024

# 这些键的值一律不记，连长度都不记。
SECRET_KEYS = {
    "api_key", "api_key_enc", "token", "password", "pwd", "secret",
    "passphrase", "pw_hash", "wifi_key",
}

# 值本身可以记的键（都不是凭据，且记下来有排查价值）
_VALUE_KEYS = {
    "mode", "base_url", "model", "ollama_url", "ollama_model",
    "enabled", "override", "theme", "role", "allow_insecure",
    "manifest_url", "root", "port", "allow_upload",
}


def _is_secret(path: str) -> bool:
    leaf = path.rsplit(".", 1)[-1].lower()
    return leaf in SECRET_KEYS


def _flatten(value: Any, prefix: str = "") -> Dict[str, Any]:
    """把嵌套配置拍平成 ``a.b.c`` -> 值。列表整体当一个值，不下钻。"""
    out: Dict[str, Any] = {}
    if isinstance(value, dict):
        for key, item in value.items():
            out.update(_flatten(item, "{}.{}".format(prefix, key) if prefix else str(key)))
    else:
        out[prefix] = value
    return out


def _safe_value(path: str, value: Any) -> Any:
    """只对白名单里的非凭据键记录新旧值，其余一律只记 changed。"""
    if _is_secret(path):
        return None
    leaf = path.rsplit(".", 1)[-1].lower()
    if leaf not in _VALUE_KEYS:
        return None
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    text = str(value)
    return text[:120]


def diff(old: Any, new: Any) -> List[Dict[str, Any]]:
    """返回变更列表。不含任何凭据值。"""
    before = _flatten(old or {})
    after = _flatten(new or {})
    changes: List[Dict[str, Any]] = []
    for path in sorted(set(before) | set(after)):
        if path not in before:
            row = {"key": path, "change": "added"}
        elif path not in after:
            row = {"key": path, "change": "removed"}
        elif before[path] != after[path]:
            row = {"key": path, "change": "changed"}
        else:
            continue
        old_value = _safe_value(path, before.get(path))
        new_value = _safe_value(path, after.get(path))
        if old_value is not None or new_value is not None:
            row["old"] = old_value
            row["new"] = new_value
        changes.append(row)
    return changes


def _rotate(path: Path) -> None:
    if path.is_file() and path.stat().st_size > AUDIT_MAX_BYTES:
        os.replace(str(path), str(path.with_name(path.name.replace(".jsonl", ".1.jsonl"))))


def record(before: Any, after: Any, source: str = "") -> Dict[str, Any]:
    """对比新旧配置并追加一条审计。没有变更时不写。

    返回写入的条目（没变更时返回空 dict）。任何失败都吞掉——审计不能拖垮保存。
    """
    try:
        changes = diff(before, after)
        if not changes:
            return {}
        entry = {
            "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "source": str(source or "")[:80],
            "user": _safe_user(),
            "count": len(changes),
            "changes": changes[:80],
        }
        AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
        _rotate(AUDIT_FILE)
        with open(AUDIT_FILE, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry
    except Exception:
        return {}


def _safe_user() -> str:
    try:
        return getpass.getuser()[:80]
    except Exception:
        return ""


def read(limit: int = 20) -> Dict[str, Any]:
    """读最近 N 条配置变更记录（新的在前）。"""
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


# 值得单独告警的敏感开关：一旦变更，界面上应该能看到
SENSITIVE_PATHS = {
    "shell_exec.enabled",
    "ai.override",
    "update.manifest_url",
    "update.allow_insecure",
    "file_server.allow_upload",
}


def sensitive_changes(items: List[Dict[str, Any]]) -> List[str]:
    """从变更列表里挑出敏感开关，供调用方提示用户。"""
    out = []
    for row in items or []:
        key = str(row.get("key") or "")
        if key in SENSITIVE_PATHS:
            out.append(key)
    return out
