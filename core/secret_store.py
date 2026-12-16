# -*- coding: utf-8 -*-
"""API Key 的静态加密存储（Windows DPAPI）。

为什么需要：config.json 里原来直接存明文 API Key。便携模式下这份配置就在 U 盘上，
U 盘丢了 key 也就丢了，任何拿到文件的人都能直接读到明文。

DPAPI 的保护边界（务必按这个理解，别当万能锁）：
- 密钥由 Windows 凭据管理器派生，绑定「当前用户 + 当前机器」；
- 同一台电脑上、同一用户登录时，应用可以透明解密，用户体验不变；
- 攻击者只有 config.json 文件、拿不到这台机器上该用户的登录凭据时，无法解密；
- 攻击者已经能在该用户会话里跑代码时，DPAPI 挡不住——那是终端安全的范畴。

便携模式（U 盘）的取舍：密文只能在写入它的那台电脑上解开。U 盘插到别的电脑，
key 解不开，界面会提示重新填写。这是有意为之——否则加密就没有意义了。

密文以独立字段 ``ai.api_key_enc`` 存放，格式为 ``dpapi:<base64>``，
与历史遗留的明文 ``ai.api_key`` 区分。读取时兼容明文并在写回时迁移。
"""
from __future__ import annotations

import base64
import platform
from typing import Optional

PREFIX = "dpapi:"
_ENTROPY = b"PrinterAgent-AIKey-v1"


def available() -> bool:
    """当前环境是否支持 DPAPI（非 Windows 或缺少 pywin32 时返回 False）。"""
    if platform.system() != "Windows":
        return False
    try:
        import win32crypt  # noqa: F401
        return True
    except Exception:
        return False


def protect(plaintext: str) -> Optional[str]:
    """把明文加密成 ``dpapi:<base64>``。不可用或失败时返回 None。"""
    text = str(plaintext or "")
    if not text:
        return None
    if not available():
        return None
    try:
        import win32crypt
        blob = win32crypt.CryptProtectData(
            text.encode("utf-8"), _ENTROPY.decode("ascii"), _ENTROPY,
            None, None, 0)
        return PREFIX + base64.b64encode(bytes(blob)).decode("ascii")
    except Exception:
        return None


def unprotect(token: str) -> Optional[str]:
    """解密 ``dpapi:<base64>``。格式不对、解密失败（比如换了电脑）时返回 None。"""
    text = str(token or "")
    if not text.startswith(PREFIX):
        return None
    if not available():
        return None
    try:
        import win32crypt
        blob = base64.b64decode(text[len(PREFIX):], validate=True)
        out = win32crypt.CryptUnprotectData(blob, _ENTROPY, None, None, 0)
        data = out[1] if isinstance(out, tuple) else out
        return bytes(data).decode("utf-8")
    except Exception:
        # 典型场景：U 盘换到另一台电脑，DPAPI 凭据不同，解不开
        return None


def is_encrypted(value: str) -> bool:
    return str(value or "").startswith(PREFIX)
