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
    },
    "ui": {"theme": "midnight", "auto_start_diagnosis": False},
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
}


def ensure_config_dir():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def _deep_copy(obj):
    return json.loads(json.dumps(obj))


def load_config():
    ensure_config_dir()
    if not CONFIG_FILE.exists():
        cfg = _deep_copy(DEFAULT_CONFIG)
        save_config(cfg)
        return cfg
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        merged = _deep_copy(DEFAULT_CONFIG)
        for k, v in cfg.items():
            if isinstance(v, dict) and k in merged and isinstance(merged[k], dict):
                merged[k].update(v)
            else:
                merged[k] = v
        return merged
    except Exception:
        try:
            if CONFIG_FILE.exists():
                CONFIG_FILE.replace(CONFIG_FILE.with_suffix(".json.broken"))
        except Exception:
            pass
        return _deep_copy(DEFAULT_CONFIG)


def save_config(config):
    """原子写入：先落临时文件并刷盘，再用 os.replace 替换，避免断电写坏配置。"""
    ensure_config_dir()
    payload = json.dumps(config, ensure_ascii=False, indent=2)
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


def get_ai_config():
    return load_config()["ai"]


def set_ai_config(ai_config):
    cfg = load_config()
    cfg["ai"] = ai_config
    save_config(cfg)


def get_config_path():
    return str(CONFIG_FILE)
