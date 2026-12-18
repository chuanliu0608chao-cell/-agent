# -*- coding: utf-8 -*-
"""配置外置，不硬编码密钥"""
import os
import json
import tempfile
from pathlib import Path

from core.paths import data_root

CONFIG_DIR = data_root()
CONFIG_FILE = CONFIG_DIR / "config.json"

CONFIG_VERSION = 1

DEFAULT_CONFIG = {
    "config_version": CONFIG_VERSION,
    "ai": {
        "mode": "offline",
        "api_key": "",
        "base_url": "https://apihub.agnes-ai.com/v1",
        "model": "agnes-2.5-flash",
        "ollama_url": "http://localhost:11434",
        "ollama_model": "llama3.2",
        # 能力参数：由设置页「AI 引擎 → 运行参数」面板维护（web_api/bridge.py
        # 的 get_ai_tuning/save_ai_tuning）。缺省值与改造前的硬编码一致，
        # 不写这个字段时行为完全不变。
        "tuning": {
            "temperature": 0.3,        # 0.0~1.5，排障场景建议 0.2~0.4
            "context_messages": 24,    # 发给模型的历史消息上限（含工具结果）
            "request_timeout": 90,     # 单次请求超时（秒）
            "max_retries": 2,          # 网络类失败的重试次数（不含首次）
            "fallback": "stop",       # 云端不可用时：stop 停并提示 / ollama 转本机
        },
    },
    "ui": {"theme": "light", "auto_start_diagnosis": False},
    "driver_catalog": {"enabled": False},
    "file_server": {"root": "", "port": 17801, "token": "", "allow_upload": False},
    "scan": {
        "output_dir": "",
        "profiles": [],
        "last_device": "",
        "share_name": "PrinterScan",
    },
    "experience": {
        "auto_record": True,
        "auto_adopt": True,
        "auto_disable": True,
        "learning_min_support": 2,
        "learning_min_success": 0.6,
        "learning_auto_confidence": 0.7,
    },
    "role": "unknown",
    "software_repo": {
        # 留空：由 core.paths.software_repo_root() 自适应（U 盘便携版按 exe 同级找）
        "root": "",
    },
    "update": {
        # 更新源 manifest URL（需 HTTPS 匿名直链）；留空则更新功能给出提示
        "manifest_url": "",
        # 仅开发调试用：允许 http:// 的更新源
        "allow_insecure": False,
    },
    "shell_exec": {
        # 命令直执开关。默认关闭：打开后模型可以让任意 PowerShell 命令
        # 在本机以当前用户权限执行（不提权），每次都要用户输入 CONFIRM。
        "enabled": False,
    },
}


def ensure_config_dir():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def _deep_copy(obj):
    return json.loads(json.dumps(obj))


def _decode_ai_secrets(ai):
    """读盘后把 ai 段里的加密 key 解成明文，供调用方直接使用。

    兼容三种状态：明文（历史遗留）、加密且可解、加密但解不开（U 盘换机）。
    """
    from core import secret_store

    if not isinstance(ai, dict):
        return ai
    enc = str(ai.get("api_key_enc") or "")
    if not enc:
        return ai
    plain = secret_store.unprotect(enc)
    if plain is None:
        ai["api_key"] = ""
        ai["key_unavailable"] = True
    else:
        ai["api_key"] = plain
        ai.pop("key_unavailable", None)
    return ai


def _encode_ai_secrets(ai):
    """写盘前把明文 key 加密成 api_key_enc，并抹掉明文字段。

    DPAPI 不可用（非 Windows / 缺 pywin32）时保持明文，不让功能不可用。
    """
    from core import secret_store

    if not isinstance(ai, dict):
        return ai
    # 预置 key 不写进对方的 config.json：它属于安装包，不属于这台机器。
    # 但原有的 api_key_enc 要留着——那是本机 DPAPI 密文，抹掉就回不去了。
    if ai.pop("_provisioned_key", False):
        ai.pop("api_key", None)
        return ai
    # 换机后解不开的 key 必须原样保留：这里如果按"空 key"处理，
    # 任何一次保存都会把用户的密文抹掉，回到原电脑就再也解不开了。
    if ai.get("key_unavailable"):
        ai.pop("api_key", None)
        ai.pop("key_unavailable", None)
        return ai
    plain = str(ai.pop("api_key", "") or "")
    if not plain:
        ai.pop("api_key_enc", None)
        return ai
    if secret_store.is_encrypted(plain):
        # 上层直接传了密文进来，原样保留
        ai["api_key_enc"] = plain
        return ai
    token = secret_store.protect(plain)
    if token:
        ai["api_key_enc"] = token
    else:
        ai["api_key"] = plain
    return ai


def _for_disk(config):
    """返回适合落盘的配置副本：ai 段里的明文 key 换成密文。

    不改动传入对象——调用方后续仍要读明文。
    """
    if not isinstance(config, dict):
        return config
    ai = config.get("ai")
    if not isinstance(ai, dict):
        return config
    ai = dict(ai)
    # 管理员把 key 改成了别的值：预置标记作废，按普通 key 加密落盘，
    # 并记下 override，下次启动不再被预置顶掉。
    if ai.get("_provisioned_key"):
        from core import provision
        over = provision.ai_overrides()
        if str(ai.get("api_key") or "") != str(over.get("api_key") or ""):
            ai.pop("_provisioned_key", None)
            ai["override"] = True
            # 管理员明确给了新 key：原先"旧密文解不开"的保护不再适用，
            # 否则新 key 会被 key_unavailable 分支吞掉、存不进磁盘。
            ai.pop("key_unavailable", None)
    out = dict(config)
    out["ai"] = _encode_ai_secrets(ai)
    return out


def _decode_config(config):
    """对整份配置解密 ai 段，返回同一个对象。"""
    if isinstance(config, dict) and isinstance(config.get("ai"), dict):
        _decode_ai_secrets(config["ai"])
    return config


def _apply_provision(config):
    """把随包分发的预置 AI 配置补到内存配置上（不落盘）。

    预置是"出厂默认值"，不是强制值：
    - key：本机没有可用 key、且管理员没有显式覆盖（ai.override）时才用预置的；
    - base_url / model / mode：只在本机还是出厂默认（没被改过）时才用预置的。
      管理员改过其中任何一个，就以本机为准，否则管理员的修改会在下次启动时被顶掉。

    例外：``key_unavailable``（U 盘换机，旧密文解不开）时一律用预置 key。
    那不是管理员的决定，而是这台机器上根本没有可用 key；此时若被 override 挡住，
    对方就一个 key 都用不了。旧密文原样保留，回到原电脑还能解开。

    标记 ``_provisioned_key`` 只存在于内存，_for_disk 见到它就不写 api_key——
    预置 key 不复制进对方的 config.json，重新打包换 key 时对方机器上不会
    留着一份旧 key。
    """
    from core import provision

    try:
        if not isinstance(config, dict) or not isinstance(config.get("ai"), dict):
            return config
        over = provision.ai_overrides()
        if not over or not over.get("api_key"):
            return config
        ai = config["ai"]
        unavailable = bool(ai.get("key_unavailable"))
        if ai.get("override") and not unavailable:
            return config
        if not unavailable and str(ai.get("api_key") or "").strip():
            return config
        ai["api_key"] = over["api_key"]
        ai["_provisioned_key"] = True
        # 不动 key_unavailable / api_key_enc：那是这台机器上原有的密文，
        # 抹掉就回不去了。预置只是补一个能用的 key，不负责销毁旧密文。
        defaults = DEFAULT_CONFIG.get("ai") or {}
        for key in ("mode", "base_url", "model"):
            value = over.get(key)
            if value and str(ai.get(key) or "") == str(defaults.get(key) or ""):
                ai[key] = value
    except Exception:
        # 预置读取失败不应让程序起不来：退回本机配置即可
        pass
    return config


def load_config():
    ensure_config_dir()
    if not CONFIG_FILE.exists():
        cfg = _deep_copy(DEFAULT_CONFIG)
        save_config(cfg)
        return _apply_provision(_decode_config(cfg))
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        merged = _deep_copy(DEFAULT_CONFIG)
        for k, v in cfg.items():
            if isinstance(v, dict) and k in merged and isinstance(merged[k], dict):
                merged[k].update(v)
            else:
                merged[k] = v
        # 字节码 Bridge（web_api/_bridge_impl.pyc）直接调 load_config 读 ai.api_key，
        # 不经过 get_ai_config，所以解密必须发生在这里才对它透明生效。
        return _apply_provision(_decode_config(merged))
    except Exception:
        try:
            if CONFIG_FILE.exists():
                CONFIG_FILE.replace(CONFIG_FILE.with_suffix(".json.broken"))
        except Exception:
            pass
        return _deep_copy(DEFAULT_CONFIG)


def save_config(config):
    """原子写入：先落临时文件并刷盘，再用 os.replace 替换，避免断电写坏配置。

    落盘内容里的 api_key 会被加密成 api_key_enc，明文不写进文件。
    加密只作用于写盘的那份副本，不改动传入的 dict——调用方（字节码 Bridge）
    后续还要读 config["ai"]["api_key"]。

    每次保存都会对比磁盘上的旧配置并写一条变更审计（不含任何凭据值）；
    审计失败不影响保存本身。
    """
    ensure_config_dir()
    payload = json.dumps(_for_disk(config), ensure_ascii=False, indent=2)
    before = _read_on_disk()
    fd, tmp_path = tempfile.mkstemp(prefix="config-", suffix=".json", dir=str(CONFIG_DIR))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, CONFIG_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass
        raise
    try:
        from core import config_audit
        # 用落盘形态对比：预置 key、DPAPI 密文都不会被记进审计
        config_audit.record(before, json.loads(payload), source="save_config")
    except Exception:
        pass


def _read_on_disk():
    """读磁盘上当前的配置原文（不解密），供审计对比。读不到返回 {}。"""
    try:
        if not CONFIG_FILE.is_file():
            return {}
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_ai_config():
    """读取 AI 配置，api_key 为明文。

    load_config() 已经解过密，这里直接返回，避免二次处理。
    """
    return load_config()["ai"]


def set_ai_config(ai_config):
    cfg = load_config()
    ai = dict(ai_config or {})
    # 预置 key 只在内存里；管理员一旦保存自己的配置，就视为显式覆盖，
    # 之后不再被预置值顶掉。
    if str(ai.get("api_key") or "").strip():
        ai.pop("_provisioned_key", None)
        ai["override"] = True
    cfg["ai"] = ai
    save_config(cfg)


def get_config_path():
    return str(CONFIG_FILE)
