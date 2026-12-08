# -*- coding: utf-8 -*-
"""配置外置，不硬编码密钥"""
import os
import json
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "PrinterAgent"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_CONFIG = {
    "ai": {
        "mode": "offline",
        "api_key": "",
        "base_url": "https://apihub.agnes-ai.com/v1",
        "model": "agnes-2.5-flash",
        "ollama_url": "http://localhost:11434",
        "ollama_model": "llama3.2",
    },
    "ui": {"theme": "dark", "auto_start_diagnosis": False},
    "role": "unknown",
    # U 盘软件仓库：只建索引、不复制文件
    "software_repo": {"root": r"F:\05-软件工具\收藏软件库"},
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
        # utf-8-sig：兼容被 PowerShell / 记事本写入 BOM 的 config.json
        with open(CONFIG_FILE, "r", encoding="utf-8-sig") as f:
            cfg = json.load(f)
        merged = _deep_copy(DEFAULT_CONFIG)
        for k, v in cfg.items():
            if isinstance(v, dict) and k in merged and isinstance(merged[k], dict):
                merged[k].update(v)
            else:
                merged[k] = v
        return merged
    except Exception:
        return _deep_copy(DEFAULT_CONFIG)


def save_config(config):
    ensure_config_dir()
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


def get_ai_config():
    return load_config()["ai"]


def set_ai_config(ai_config):
    cfg = load_config()
    cfg["ai"] = ai_config
    save_config(cfg)


def get_config_path():
    return str(CONFIG_FILE)
