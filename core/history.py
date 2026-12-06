# -*- coding: utf-8 -*-
"""诊断历史落盘：每次诊断结果存 JSON 到配置目录，支持修复前后对比。

- 目录：%LOCALAPPDATA%\\PrinterAgent\\history\\（与 config.json 同根，用户可见可删）
- 文件：diagnosis_<时间戳>.json，内容为 DiagnosisOutcome 的可序列化 dict
- 保留最近 MAX_KEEP 条，超出自动清理，避免无限增长
"""
import json
import re
from pathlib import Path
from typing import Any, Dict, List

import config as app_config

MAX_KEEP = 20


def _history_dir() -> Path:
    d = Path(app_config.CONFIG_DIR) / "history"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_outcome(outcome) -> str:
    """把一次诊断结果写入历史文件，返回文件路径。"""
    data = outcome.to_dict()
    ts = str(getattr(outcome, "timestamp", "")).replace(":", "").replace("-", "").replace(" ", "_")
    path = _history_dir() / f"diagnosis_{ts or 'unknown'}.json"
    payload = {
        "timestamp": getattr(outcome, "timestamp", ""),
        "role": getattr(outcome, "role", "unknown"),
        "overall": outcome.overall(),
        "counts": outcome.counts(),
        "layers": data.get("layers", []),
        "data": data,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, default=str)
    _prune()
    return str(path)


def _prune() -> None:
    files = sorted(_history_dir().glob("diagnosis_*.json"))
    for f in files[:-MAX_KEEP]:
        try:
            f.unlink()
        except Exception:
            pass


def _load_files() -> List[Path]:
    return sorted(_history_dir().glob("diagnosis_*.json"), reverse=True)


def load_recent(limit: int = 5) -> List[Dict[str, Any]]:
    """按时间倒序返回最近 limit 条历史的摘要（不含完整 data，控制体积）。"""
    out: List[Dict[str, Any]] = []
    for f in _load_files()[:limit]:
        try:
            with open(f, "r", encoding="utf-8") as fh:
                p = json.load(fh)
            out.append({
                "timestamp": p.get("timestamp", ""),
                "overall": p.get("overall", "UNKNOWN"),
                "counts": p.get("counts", {}),
                "layers": p.get("layers", []),
                "file": str(f),
            })
        except Exception:
            continue
    return out


def load_entry_by_ts(ts: str) -> Dict[str, Any]:
    """按 timestamp 取一条完整历史（含 data），取不到返回 {}。"""
    ts = re.sub(r"[\s:]", "_", ts or "")
    for f in _load_files():
        try:
            with open(f, "r", encoding="utf-8") as fh:
                p = json.load(fh)
            if p.get("timestamp") == ts:
                p["file"] = str(f)
                return p
        except Exception:
            continue
    return {}


def diff_layers(prev_layers: List[Any], cur_layers: List[Any]) -> List[Dict[str, str]]:
    """对比两次诊断的分层结论，返回 [{name, prev, cur, changed}]。

    layers 元素可以是 dict（历史文件）或 LayerResult（内存中）。
    """
    def get(l, k, default=""):
        if isinstance(l, dict):
            return l.get(k, default)
        return getattr(l, k, default)

    by_name = {}
    for l in prev_layers:
        by_name[get(l, "name")] = l
    rows: List[Dict[str, str]] = []
    seen = set()
    for l in cur_layers:
        name = get(l, "name")
        prev = by_name.get(name)
        pv = get(prev, "verdict", "（无）") if prev else "（无）"
        cv = get(l, "verdict", "")
        rows.append({"name": name, "prev": pv, "cur": cv,
                     "changed": pv != cv})
        seen.add(name)
    for l in prev_layers:
        name = get(l, "name")
        if name not in seen:
            rows.append({"name": name, "prev": get(l, "verdict", ""),
                         "cur": "（无）", "changed": True})
    return rows
