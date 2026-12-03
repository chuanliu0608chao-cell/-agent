# -*- coding: utf-8 -*-
"""自学习规则引擎：把反复验证过的经验案例升级为知识库规则，并保留版本与回滚。

流程：
    experience 案例 → propose_rules() 聚类候选 → adopt_rule()/evolve() 采纳
    → learned_entries() 合入知识库 → feedback 改变置信度 → 自动降级/升级

安全边界：
- 规则只能关联 core/actions.py 里已存在的白名单动作，未登记动作一律只做文字建议；
- 所有规则存本地，不执行 PowerShell，也不改变任何系统配置；
- 每次变更写入 learning/versions，可回滚到任意历史版本。
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from core import experience

LEARNING_DIR = experience.LEARNING_DIR
RULES_FILE = experience.RULES_FILE
VERSIONS_DIR = LEARNING_DIR / "versions"
_LOCK = threading.RLock()
_FORMAT = "printer-agent-learning-rules"
_MAX_VERSIONS = 40

_DEFAULT_MIN_SUPPORT = 2
_DEFAULT_MIN_SUCCESS = 0.6
_DEFAULT_AUTO_CONFIDENCE = 0.7


# ------------------------------------------------------------------ 基础
def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _text(value: Any, limit: int = 500) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _ensure_dirs() -> None:
    LEARNING_DIR.mkdir(parents=True, exist_ok=True)
    VERSIONS_DIR.mkdir(parents=True, exist_ok=True)


def _empty_state() -> Dict[str, Any]:
    return {"format": _FORMAT, "version": 0, "updated_at": "", "rules": []}


def _num(value: Any, low: float, high: float, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _int(value: Any, low: int = 0, high: int = 10 ** 9, default: int = 0) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _list(value: Any, limit: int, item_limit: int) -> List[str]:
    """把列表 / 逗号分隔字符串统一成去空的字符串数组，避免字符串被逐字拆开。"""
    if isinstance(value, str):
        parts: List[Any] = re.split(r"[,，;；\s]+", value)
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        parts = []
    return [_text(x, item_limit) for x in parts if _text(x, item_limit)][:limit]


def _normalize_rule(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": _text(raw.get("id"), 80),
        "code": _text(raw.get("code"), 160),
        "aliases": _list(raw.get("aliases"), 12, 120),
        "scene": _text(raw.get("scene") or "自学习", 120),
        "root_cause": _text(raw.get("root_cause"), 1200),
        "checks": _list(raw.get("checks"), 16, 200),
        "action": _text(raw.get("action"), 1200),
        "risk": _text(raw.get("risk") or "low", 20),
        "action_id": _text(raw.get("action_id"), 80),
        "confidence": round(_num(raw.get("confidence"), 0.0, 1.0), 3),
        "support": _int(raw.get("support")),
        "success": _int(raw.get("success")),
        "success_rate": round(_num(raw.get("success_rate"), 0.0, 1.0), 3),
        "source": "experience",
        "source_cases": _list(raw.get("source_cases"), 60, 80),
        "enabled": bool(raw.get("enabled", True)),
        "created_at": _text(raw.get("created_at"), 30) or _now(),
        "updated_at": _text(raw.get("updated_at"), 30) or _now(),
        "adopted_at": _text(raw.get("adopted_at"), 30),
        "last_decay_at": _text(raw.get("last_decay_at"), 30),
    }


def load_state() -> Dict[str, Any]:
    _ensure_dirs()
    if not RULES_FILE.is_file():
        return _empty_state()
    try:
        data = json.loads(RULES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return _empty_state()
    if not isinstance(data, dict) or data.get("format") != _FORMAT:
        return _empty_state()
    state = _empty_state()
    state["version"] = int(data.get("version") or 0)
    state["updated_at"] = _text(data.get("updated_at"), 30)
    state["rules"] = [_normalize_rule(x) for x in (data.get("rules") or [])
                      if isinstance(x, dict) and x.get("id")]
    return state


def _archive() -> None:
    """把磁盘上「当前生效」的版本原样归档。

    必须读盘而不是用内存里的 state：调用方在 _save_state 之前往往已经改过
    rules，直接归档内存对象会把新内容错标成旧版本，导致回滚回不来。
    """
    _ensure_dirs()
    if not RULES_FILE.is_file():
        return
    try:
        current = json.loads(RULES_FILE.read_text(encoding="utf-8"))
        version = int((current or {}).get("version") or 0)
    except Exception:
        return
    if not version:
        return
    target = VERSIONS_DIR / "rules_v{}.json".format(version)
    if target.is_file():
        return
    target.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    files = sorted(VERSIONS_DIR.glob("rules_v*.json"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[_MAX_VERSIONS:]:
        try:
            old.unlink()
        except Exception:
            pass


def _save_state(state: Dict[str, Any], reason: str = "") -> Dict[str, Any]:
    _ensure_dirs()
    _archive()
    state = dict(state)
    state["format"] = _FORMAT
    state["version"] = int(state.get("version") or 0) + 1
    state["updated_at"] = _now()
    if reason:
        state["reason"] = _text(reason, 200)
    tmp = RULES_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, RULES_FILE)
    return state


def _whitelist() -> Dict[str, Dict[str, Any]]:
    try:
        from core.actions import list_all_actions
        return {str(a.get("id")): a for a in list_all_actions() if a.get("id")}
    except Exception:
        return {}


def _config() -> Dict[str, Any]:
    try:
        import config as app_config
        cfg = app_config.load_config()
        exp = cfg.get("experience") if isinstance(cfg.get("experience"), dict) else {}
    except Exception:
        exp = {}
    return {
        "min_support": max(1, int(exp.get("learning_min_support") or _DEFAULT_MIN_SUPPORT)),
        "min_success": max(0.0, min(1.0, float(
            exp.get("learning_min_success") or _DEFAULT_MIN_SUCCESS))),
        "auto_adopt": bool(exp.get("auto_adopt", True)),
        "auto_confidence": max(0.0, min(1.0, float(
            exp.get("learning_auto_confidence") or _DEFAULT_AUTO_CONFIDENCE))),
        "auto_disable": bool(exp.get("auto_disable", True)),
    }


# ------------------------------------------------------------------ 聚类与候选
def _primary_layer(case: Dict[str, Any]) -> str:
    fails = [x for x in experience.normalize_layers(case.get("layers"))
             if x["verdict"] == "FAIL"]
    warns = [x for x in experience.normalize_layers(case.get("layers"))
             if x["verdict"] == "WARN"]
    if fails:
        return fails[0]["name"]
    if warns:
        return warns[0]["name"]
    return "复合故障"


def _group_key(case: Dict[str, Any]) -> str:
    signature = _text(case.get("signature"), 32)
    if signature:
        return "sig:" + signature
    return "gen:" + experience.signature_for(
        case.get("layers"), str(case.get("error_code") or ""), case.get("printer") or "")


def _case_rate(cases: List[Dict[str, Any]]) -> float:
    if not cases:
        return 0.0
    resolved = sum(1 for c in cases if c.get("status") == "resolved")
    partial = sum(1 for c in cases if c.get("status") == "partial")
    closed = sum(1 for c in cases if c.get("status") in ("resolved", "partial", "unresolved"))
    return round((resolved + 0.5 * partial) / closed, 3) if closed else 0.0


def _action_summary(cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    bucket: Dict[str, Dict[str, Any]] = {}
    for case in cases:
        for action in case.get("actions") or []:
            action_id = _text(action.get("id"), 80)
            if not action_id:
                continue
            row = bucket.setdefault(action_id, {
                "id": action_id, "name": _text(action.get("name"), 160) or action_id,
                "risk": _text(action.get("risk"), 20) or "low",
                "used": 0, "success": 0,
            })
            row["used"] += 1
            if action.get("ok") is True or str(action.get("state") or "") == "pass":
                row["success"] += 1
    rows = sorted(bucket.values(), key=lambda x: (x["success"], x["used"]), reverse=True)
    return rows[0] if rows else {}


def _most_common(values: Iterable[str]) -> str:
    counts: Dict[str, int] = {}
    for value in values:
        value = _text(value, 500)
        if value:
            counts[value] = counts.get(value, 0) + 1
    return max(counts.items(), key=lambda x: (x[1], len(x[0])), default=("", 0))[0]


def _candidate_from_cases(key: str, cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    cases = sorted(cases, key=lambda x: str(x.get("updated_at") or ""), reverse=True)
    support = len(cases)
    rate = _case_rate(cases)
    action = _action_summary(cases)
    whitelist = _whitelist()
    action_id = action.get("id") if action.get("id") in whitelist else ""
    action_meta = whitelist.get(action_id, {}) if action_id else {}
    layer = _primary_layer(cases[0]) if cases else "复合故障"
    code_values = [str(c.get("error_code") or "") for c in cases if c.get("error_code")]
    code = _most_common(code_values)
    root_cause = _most_common(str(c.get("root_cause") or "") for c in cases) \
        or _most_common(str((x.get("detail") or "")) for c in cases
                        for x in experience.normalize_layers(c.get("layers"))
                        if x["verdict"] == "FAIL")
    if not root_cause:
        root_cause = "历史案例中该故障签名反复出现，建议按关联动作与证据层逐项核对。"
    checks: List[str] = []
    for case in cases[:8]:
        for layer_row in experience.normalize_layers(case.get("layers")):
            if layer_row["verdict"] in ("FAIL", "WARN"):
                text = "{}：{}".format(layer_row["name"], layer_row["detail"] or "需复核")
                if text not in checks:
                    checks.append(text)
    for value in code_values[:4]:
        text = "错误码：{}".format(value)
        if text not in checks:
            checks.append(text)
    checks = checks[:10]
    if action_id:
        action_text = "白名单动作「{}」：{}".format(
            action_meta.get("name") or action.get("name") or action_id,
            action_meta.get("description") or "按修复中心的风险提示逐项确认执行。")
    else:
        action_text = "历史案例未关联白名单动作，仅作人工处置参考：" + (
            "、".join(_text(a.get("name"), 80) for a in
                     [x for c in cases for x in (c.get("actions") or [])][:5] if a.get("name"))
            or "先补齐根因与处理结论，再沉淀为可执行规则。")
    success = sum(1 for c in cases if c.get("status") == "resolved")
    confidence = round(min(0.95, rate * min(1.0, support / 4.0) * 0.9
                           + min(0.15, int(cases[0].get("helpful") or 0) * 0.02)), 3)
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    aliases = [layer] + ([code] if code else [])
    for tag in cases[0].get("tags") or []:
        if tag not in aliases:
            aliases.append(str(tag))
    return {
        "id": "learn_" + digest,
        "code": "经验-{}-{}".format(layer, digest[:4]),
        "aliases": aliases[:10],
        "scene": "自学习-" + layer,
        "root_cause": root_cause,
        "checks": checks,
        "action": action_text,
        "risk": action_meta.get("risk") or action.get("risk") or "low",
        "action_id": action_id,
        "confidence": confidence,
        "support": support,
        "success": success,
        "success_rate": rate,
        "source": "experience",
        "source_cases": [str(c.get("id")) for c in cases[:60] if c.get("id")],
        "enabled": True,
        "created_at": _now(),
        "updated_at": _now(),
        "adopted_at": "",
    }


def propose_rules(min_support: int = 0, min_success_rate: float = 0.0) -> List[Dict[str, Any]]:
    cfg = _config()
    min_support = max(1, int(min_support or cfg["min_support"]))
    min_success_rate = float(min_success_rate or cfg["min_success"])
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for case in experience._read_raw():
        if case.get("status") not in ("resolved", "partial"):
            continue
        # 没有失败层也没有错误码的案例（如纯人工备注）不参与学习，
        # 否则所有「no-layer」案例会被聚成一条毫无意义的规则。
        layers = experience.normalize_layers(case.get("layers"))
        has_fail = any(x["verdict"] in experience.FAIL_VERDICTS for x in layers)
        if not has_fail and not experience._error_key(case.get("error_code")):
            continue
        groups.setdefault(_group_key(case), []).append(case)
    state = load_state()
    existing = {str(r.get("id")): r for r in state.get("rules") or []}
    candidates: List[Dict[str, Any]] = []
    for key, cases in groups.items():
        if len(cases) < min_support:
            continue
        candidate = _candidate_from_cases(key, cases)
        if candidate["success_rate"] < min_success_rate:
            continue
        current = existing.get(candidate["id"])
        if current:
            candidate["status"] = "adopted"
            candidate["created_at"] = current.get("created_at") or candidate["created_at"]
            candidate["adopted_at"] = current.get("adopted_at") or ""
            candidate["enabled"] = bool(current.get("enabled", True))
            if (int(candidate["support"]) != int(current.get("support") or 0) or
                    abs(float(candidate["confidence"]) - float(current.get("confidence") or 0)) > 0.01):
                candidate["status"] = "update"
        else:
            candidate["status"] = "new"
        candidates.append(candidate)
    candidates.sort(key=lambda x: (x["confidence"], x["support"]), reverse=True)
    return candidates


# ------------------------------------------------------------------ 采纳 / 演化
def adopt_rule(candidate: Dict[str, Any]) -> Dict[str, Any]:
    candidate = candidate if isinstance(candidate, dict) else {}
    candidate_id = _text(candidate.get("id"), 80)
    if not candidate_id:
        return {"ok": False, "error": "候选规则缺少 id"}
    # 重新计算，避免界面直接提交伪造动作
    proposals = {c["id"]: c for c in propose_rules(min_support=1, min_success_rate=0.0)}
    rule = proposals.get(candidate_id)
    if not rule:
        rule = _normalize_rule(candidate)
        if rule["action_id"] and rule["action_id"] not in _whitelist():
            rule["action_id"] = ""
            rule["action"] = "该动作不在白名单，已降级为文字建议。"
    rule["enabled"] = True
    rule["adopted_at"] = _now()
    rule["updated_at"] = _now()
    with _LOCK:
        state = load_state()
        rules = [r for r in state.get("rules") or [] if r.get("id") != rule["id"]]
        old = next((r for r in state.get("rules") or [] if r.get("id") == rule["id"]), None)
        if old:
            rule["created_at"] = old.get("created_at") or rule["created_at"]
        rules.append(rule)
        state["rules"] = rules
        state = _save_state(state, "采纳经验规则：{}".format(rule["code"]))
    return {"ok": True, "rule": rule, "version": state["version"]}


def evolve(trigger: str = "manual") -> Dict[str, Any]:
    """自我迭代：自动采纳高置信候选、刷新既有规则、降级持续失败的规则。"""
    cfg = _config()
    proposals = propose_rules(min_support=cfg["min_support"],
                              min_success_rate=cfg["min_success"])
    state = load_state()
    existing = {str(r.get("id")): r for r in state.get("rules") or []}
    adopted = updated = disabled = 0
    for proposal in proposals:
        current = existing.get(proposal["id"])
        if current is None:
            if (cfg["auto_adopt"] and proposal["confidence"] >= cfg["auto_confidence"] and
                    proposal["success_rate"] >= cfg["min_success"]):
                proposal["enabled"] = True
                proposal["adopted_at"] = _now()
                existing[proposal["id"]] = _normalize_rule(proposal)
                adopted += 1
        else:
            merged = dict(current)
            for key in ("root_cause", "checks", "action", "risk", "action_id",
                        "confidence", "support", "success", "success_rate", "source_cases",
                        "updated_at"):
                merged[key] = proposal.get(key)
            merged["id"] = current["id"]
            merged["code"] = current.get("code") or proposal.get("code")
            merged["created_at"] = current.get("created_at") or proposal.get("created_at")
            merged["adopted_at"] = current.get("adopted_at") or _now()
            merged["enabled"] = bool(current.get("enabled", True))
            if (int(merged.get("support") or 0) >= 3 and
                    float(merged.get("success_rate") or 0) < 0.35 and cfg["auto_disable"]):
                merged["enabled"] = False
                disabled += 1
            if merged != current:
                existing[merged["id"]] = _normalize_rule(merged)
                updated += 1
    # 已采纳但本次无候选的规则按天衰减，避免转瞬即逝的样本把规则反复打折
    today = _now()[:10]
    for rule_id, rule in list(existing.items()):
        if any(p["id"] == rule_id for p in proposals):
            continue
        if str(rule.get("last_decay_at") or "")[:10] == today:
            continue
        merged = dict(rule)
        merged["support"] = max(0, int(rule.get("support") or 0) - 1)
        if merged["support"] == 0:
            merged["confidence"] = round(max(0.0, float(rule.get("confidence") or 0) * 0.8), 3)
        merged["last_decay_at"] = _now()
        if (merged["support"] >= 3 and float(merged.get("success_rate") or 0) < 0.35
                and cfg["auto_disable"] and merged.get("enabled", True)):
            merged["enabled"] = False
            disabled += 1
        existing[rule_id] = _normalize_rule(merged)
        updated += 1
    if not (adopted or updated or disabled):
        return {"ok": True, "changed": False, "adopted": 0, "updated": 0,
                "disabled": 0, "version": state.get("version") or 0,
                "candidates": len(proposals), "trigger": trigger}
    state["rules"] = sorted(existing.values(), key=lambda x: x["id"])
    state = _save_state(state, "自动迭代[{}]：新增 {} / 更新 {} / 降级 {}".format(
        trigger, adopted, updated, disabled))
    return {"ok": True, "changed": True, "adopted": adopted, "updated": updated,
            "disabled": disabled, "version": state["version"],
            "candidates": len(proposals), "trigger": trigger}


def set_rule_enabled(rule_id: str, enabled: bool) -> Dict[str, Any]:
    with _LOCK:
        state = load_state()
        for rule in state.get("rules") or []:
            if rule.get("id") == _text(rule_id, 80):
                rule["enabled"] = bool(enabled)
                rule["updated_at"] = _now()
                state = _save_state(state, "{}规则：{}".format(
                    "启用" if enabled else "停用", rule.get("code") or rule_id))
                return {"ok": True, "rule": rule, "version": state["version"]}
    return {"ok": False, "error": "规则不存在"}


def delete_rule(rule_id: str) -> Dict[str, Any]:
    with _LOCK:
        state = load_state()
        rules = [r for r in state.get("rules") or [] if r.get("id") != _text(rule_id, 80)]
        if len(rules) == len(state.get("rules") or []):
            return {"ok": False, "error": "规则不存在"}
        state["rules"] = rules
        state = _save_state(state, "删除规则：{}".format(rule_id))
        return {"ok": True, "version": state["version"]}


def list_rules() -> Dict[str, Any]:
    state = load_state()
    return {"ok": True, "version": state.get("version") or 0,
            "updated_at": state.get("updated_at") or "",
            "rules": state.get("rules") or []}


def stats() -> Dict[str, Any]:
    state = load_state()
    rules = state.get("rules") or []
    return {
        "version": state.get("version") or 0,
        "total": len(rules),
        "enabled": sum(1 for r in rules if r.get("enabled")),
        "executable": sum(1 for r in rules if r.get("action_id")),
        "avg_confidence": round(
            sum(float(r.get("confidence") or 0) for r in rules) / len(rules), 3) if rules else 0.0,
        "updated_at": state.get("updated_at") or "",
    }


def learned_entries() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for rule in load_state().get("rules") or []:
        if not rule.get("enabled"):
            continue
        rows.append({
            "code": rule.get("code") or rule.get("id"),
            "aliases": list(rule.get("aliases") or []),
            "scene": rule.get("scene") or "自学习",
            "root_cause": rule.get("root_cause") or "",
            "checks": list(rule.get("checks") or []),
            "action": rule.get("action") or "",
            "risk": rule.get("risk") or "low",
            "action_id": rule.get("action_id") or "",
            "_learned": True,
            "_confidence": rule.get("confidence") or 0,
            "_support": rule.get("support") or 0,
            "_success_rate": rule.get("success_rate") or 0,
            "_rule_id": rule.get("id"),
            "_updated_at": rule.get("updated_at") or "",
        })
    return rows


def versions() -> List[Dict[str, Any]]:
    _ensure_dirs()
    rows: List[Dict[str, Any]] = []
    for path in VERSIONS_DIR.glob("rules_v*.json"):
        match = re.search(r"rules_v(\d+)\.json$", path.name)
        version = int(match.group(1)) if match else 0
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            rules = data.get("rules") or []
            updated = str(data.get("updated_at") or "")
        except Exception:
            rules, updated = [], ""
        rows.append({"version": version, "rules": len(rules), "updated_at": updated,
                     "path": str(path)})
    state = load_state()
    rows.append({"version": state.get("version") or 0,
                 "rules": len(state.get("rules") or []),
                 "updated_at": state.get("updated_at") or "",
                 "path": str(RULES_FILE), "current": True})
    rows.sort(key=lambda x: x["version"], reverse=True)
    return rows


def rollback(version: Any) -> Dict[str, Any]:
    try:
        target_version = int(version)
    except (TypeError, ValueError):
        return {"ok": False, "error": "版本号不正确"}
    _ensure_dirs()
    path = VERSIONS_DIR / "rules_v{}.json".format(target_version)
    if not path.is_file():
        return {"ok": False, "error": "找不到版本 {}".format(target_version)}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "error": "读取版本失败：{}".format(exc)}
    rules = [_normalize_rule(x) for x in (data.get("rules") or [])
             if isinstance(x, dict) and x.get("id")]
    with _LOCK:
        state = load_state()
        state["rules"] = rules
        state = _save_state(state, "回滚到版本 {}".format(target_version))
    return {"ok": True, "version": state["version"], "rolled_back_to": target_version,
            "rules": len(rules)}


def import_rules(raw_rules: Any) -> Dict[str, Any]:
    if not isinstance(raw_rules, list):
        return {"ok": True, "imported": 0}
    whitelist = _whitelist()
    with _LOCK:
        state = load_state()
        existing = {str(r.get("id")): r for r in state.get("rules") or []}
        imported = 0
        for raw in raw_rules:
            if not isinstance(raw, dict) or not raw.get("id"):
                continue
            rule = _normalize_rule(raw)
            if rule["action_id"] and rule["action_id"] not in whitelist:
                rule["action_id"] = ""
            current = existing.get(rule["id"])
            if current is None:
                existing[rule["id"]] = rule
                imported += 1
            elif str(rule.get("updated_at") or "") > str(current.get("updated_at") or ""):
                existing[rule["id"]] = rule
                imported += 1
        if imported:
            state["rules"] = sorted(existing.values(), key=lambda x: x["id"])
            state = _save_state(state, "导入经验规则 {} 条".format(imported))
    return {"ok": True, "imported": imported}
