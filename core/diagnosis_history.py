# -*- coding: utf-8 -*-
"""诊断历史：保存每次诊断摘要，支持与上一次对比（快照 diff）。"""
import json
from pathlib import Path
from typing import Any, Dict, List

_HIST = Path(__file__).resolve().parent.parent / "data" / "diagnosis_history.json"
_MAX = 20


def _load() -> List[Dict[str, Any]]:
    try:
        if _HIST.is_file():
            data = json.loads(_HIST.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
    except Exception:
        pass
    return []


def _layer_map(record: Dict[str, Any]) -> Dict[str, str]:
    return {str(l.get("name", "")): str(l.get("verdict", ""))
            for l in (record.get("layers") or [])}


def diff(prev: Dict[str, Any], cur: Dict[str, Any]) -> List[Dict[str, Any]]:
    """返回两次诊断之间的层变化：新增层 / 消失层 / verdict 变化层。"""
    pm, cm = _layer_map(prev), _layer_map(cur)
    changes: List[Dict[str, Any]] = []
    for name, verdict in cm.items():
        if name not in pm:
            changes.append({"layer": name, "type": "新增", "from": None, "to": verdict})
        elif pm[name] != verdict:
            changes.append({"layer": name, "type": "变化", "from": pm[name], "to": verdict})
    for name, verdict in pm.items():
        if name not in cm:
            changes.append({"layer": name, "type": "消失", "from": verdict, "to": None})
    return changes


def save_and_diff(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """保存本次诊断摘要（保留最近 N 条），返回与上一条的层变化。"""
    history = _load()
    prev = history[-1] if history else None
    changes = diff(prev, record) if prev else []
    history.append(record)
    history = history[-_MAX:]
    try:
        _HIST.parent.mkdir(parents=True, exist_ok=True)
        _HIST.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    return changes


def load_history() -> List[Dict[str, Any]]:
    return _load()
