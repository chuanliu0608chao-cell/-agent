# -*- coding: utf-8 -*-
"""预置（provision）配置：随安装包一起分发的模型配置与超级管理员口令。

用途：把程序发给别人时，对方不需要、也不应该每次手动填 API Key。
构建前用 ``tools/make_provision.py`` 生成 ``provision.json``，打包进 exe；
运行期由本模块读取并覆盖本地 config.json 的 AI 段。

安全边界（务必按这个理解，别当万能锁）：
- 预置的 API Key 只是"混淆"后放进安装包，**不是加密**。任何拿到 exe 的人
  花足够时间都能把它还原出来——这是"免填 key"的固有代价，无法在客户端
  侧消除。要限制滥用，请用可随时吊销、额度受限的 key，不要用主账号 key。
- 超级管理员口令只存 PBKDF2-HMAC-SHA256 哈希，不存明文；解锁状态只存在于
  进程内存，重启即失效。
- 预置只覆盖 AI 段，不碰角色、经验库、文件服务等本机配置。

为什么不用 DPAPI：DPAPI 绑定"当前用户 + 当前机器"，在构建机上加密的 key
换台电脑就解不开，恰好不能用来预置。预置 key 走本模块的混淆；管理员在本机
改过的 key 仍然走 core.secret_store 的 DPAPI。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

PROVISION_NAME = "provision.json"
SCHEMA = 1

_OBF_PREFIX = "obf1:"
_OBF_SEED = b"PrinterAgent-Provision-v1"
_ADMIN_SCHEME = "pbkdf2_sha256"
_ADMIN_ITERATIONS = 200_000

_CACHE: Optional[Dict[str, Any]] = None
_LOADED = False

# 解锁状态只存在进程内存：重启即失效，config.json / provision.json 都不记。
_UNLOCKED = False


# ------------------------------------------------------------------ 混淆
def _keystream(length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out += hashlib.sha256(_OBF_SEED + counter.to_bytes(4, "big")).digest()
        counter += 1
    return bytes(out[:length])


def obfuscate(plaintext: str) -> str:
    """把明文混淆成 ``obf1:<base64>``。仅防"顺手 cat 出来"，不是加密。"""
    data = str(plaintext or "").encode("utf-8")
    if not data:
        return ""
    mixed = bytes(a ^ b for a, b in zip(data, _keystream(len(data))))
    return _OBF_PREFIX + base64.b64encode(mixed).decode("ascii")


def deobfuscate(token: str) -> Optional[str]:
    text = str(token or "")
    if not text.startswith(_OBF_PREFIX):
        return None
    try:
        raw = base64.b64decode(text[len(_OBF_PREFIX):], validate=True)
    except Exception:
        return None
    try:
        return bytes(a ^ b for a, b in zip(raw, _keystream(len(raw)))).decode("utf-8")
    except Exception:
        return None


# ------------------------------------------------------------------ 超级管理员口令
def hash_admin(passphrase: str, iterations: int = _ADMIN_ITERATIONS) -> str:
    """生成 ``pbkdf2_sha256$<iter>$<salt>$<hash>``，明文不落盘。"""
    text = str(passphrase or "")
    if not text:
        raise ValueError("口令不能为空")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", text.encode("utf-8"), salt, int(iterations))
    return "{}${}${}${}".format(
        _ADMIN_SCHEME, int(iterations),
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def _verify_admin(passphrase: str, stored: str) -> bool:
    parts = str(stored or "").split("$")
    if len(parts) != 4 or parts[0] != _ADMIN_SCHEME:
        return False
    try:
        iterations = int(parts[1])
        salt = base64.b64decode(parts[2], validate=True)
        expected = base64.b64decode(parts[3], validate=True)
    except Exception:
        return False
    if iterations <= 0 or iterations > 5_000_000:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", str(passphrase or "").encode("utf-8"),
                                 salt, iterations)
    return hmac.compare_digest(digest, expected)


# ------------------------------------------------------------------ 读取
def _candidates() -> List[Path]:
    """预置文件的位置。

    打包后只认 exe 内部（_MEIPASS）那一份：exe 同级目录故意不读，
    否则对方在 exe 旁边丢一个自己的 provision.json 就能顶掉你发的锁。
    源码模式读仓库根。
    """
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", "")
        return [Path(meipass) / PROVISION_NAME] if meipass else []
    return [Path(__file__).resolve().parents[1] / PROVISION_NAME]


def load() -> Optional[Dict[str, Any]]:
    """读取并缓存预置文件；不存在或损坏时返回 None（视为未预置）。"""
    global _CACHE, _LOADED
    if _LOADED:
        return _CACHE
    _LOADED = True
    _CACHE = None
    for path in _candidates():
        try:
            if not path.is_file():
                continue
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception:
            continue
        if isinstance(data, dict) and data.get("enabled") is True:
            _CACHE = data
            break
    return _CACHE


def reset_cache() -> None:
    """测试或重新生成预置文件后强制重读。"""
    global _CACHE, _LOADED
    _CACHE = None
    _LOADED = False


def enabled() -> bool:
    return load() is not None


def ai_overrides() -> Dict[str, str]:
    """预置要覆盖的 AI 字段（api_key 已还原成明文）。"""
    data = load() or {}
    ai = data.get("ai")
    if not isinstance(ai, dict):
        return {}
    out: Dict[str, str] = {}
    for key in ("mode", "base_url", "model"):
        value = str(ai.get(key) or "").strip()
        if value:
            out[key] = value
    plain = deobfuscate(str(ai.get("api_key") or ""))
    if plain:
        out["api_key"] = plain
    return out


def admin_configured() -> bool:
    data = load() or {}
    admin = data.get("admin")
    return isinstance(admin, dict) and bool(str(admin.get("pw_hash") or "").strip())


def verify_admin(passphrase: str) -> bool:
    data = load() or {}
    admin = data.get("admin")
    if not isinstance(admin, dict):
        return False
    return _verify_admin(str(passphrase or ""), str(admin.get("pw_hash") or ""))


# ------------------------------------------------------------------ 解锁状态
_MAX_ATTEMPTS = 5
_LOCKOUT_SECONDS = 60
_ATTEMPTS = 0
_LOCKED_UNTIL = 0.0


def _now() -> float:
    import time
    return time.monotonic()


def unlock(passphrase: str) -> Dict[str, Any]:
    """口令正确则本进程内解锁；重启后需要重新解锁。

    连续错 5 次后冷却 60 秒，挡掉脚本化的暴力尝试（PBKDF2 20 万轮本身也慢）。
    """
    global _UNLOCKED, _ATTEMPTS, _LOCKED_UNTIL
    if not admin_configured():
        return {"ok": False, "error": "未配置超级管理员口令"}
    if _LOCKED_UNTIL > _now():
        return {"ok": False, "error": "尝试次数过多，请稍后再试",
                "retry_after": int(_LOCKED_UNTIL - _now()) + 1}
    stored = str((load() or {}).get("admin", {}).get("pw_hash") or "")
    if _verify_admin(str(passphrase or ""), stored):
        _ATTEMPTS = 0
        _LOCKED_UNTIL = 0.0
        _UNLOCKED = True
        return {"ok": True}
    _ATTEMPTS += 1
    if _ATTEMPTS >= _MAX_ATTEMPTS:
        _ATTEMPTS = 0
        _LOCKED_UNTIL = _now() + _LOCKOUT_SECONDS
    return {"ok": False, "error": "口令不正确"}


def lock() -> None:
    global _UNLOCKED
    _UNLOCKED = False


def unlocked() -> bool:
    """是否需要解锁：没预置、没配口令、或已解锁时都返回 True（不拦）。"""
    if not admin_configured():
        return True
    return _UNLOCKED


def reset_unlock() -> None:
    """测试用：清掉解锁状态与冷却。"""
    global _ATTEMPTS, _LOCKED_UNTIL
    lock()
    _ATTEMPTS = 0
    _LOCKED_UNTIL = 0.0


def describe() -> Dict[str, Any]:
    """给前端/日志看的摘要，不含 key 本身。"""
    data = load()
    if not data:
        return {"enabled": False, "has_key": False, "admin": False}
    over = ai_overrides()
    return {
        "enabled": True,
        "has_key": bool(over.get("api_key")),
        "mode": over.get("mode", ""),
        "base_url": over.get("base_url", ""),
        "model": over.get("model", ""),
        "admin": admin_configured(),
    }
