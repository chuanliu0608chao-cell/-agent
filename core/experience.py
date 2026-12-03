# -*- coding: utf-8 -*-
"""经验库：把每次诊断、修复与人工结论沉淀为可检索的本地案例。

设计约束：
- 只写本地数据目录（默认 %LOCALAPPDATA%\\PrinterAgent\\experience，便携模式在 U 盘），不联网、不上传；
- 案例结构固定，所有字段都做长度与类型归一化，避免界面输入污染索引；
- 相同故障签名（失败层 + 错误码）在短时间内自动合并，防止重复诊断刷屏；
- 学习规则由 core/learning.py 独立维护，本模块只负责案例事实与相似度排序。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from core.paths import data_root

BASE_DIR = data_root()
EXPERIENCE_DIR = BASE_DIR / "experience"
CASES_FILE = EXPERIENCE_DIR / "cases.jsonl"
LEARNING_DIR = BASE_DIR / "learning"
RULES_FILE = LEARNING_DIR / "rules.json"

STATUSES = ("open", "resolved", "partial", "unresolved")
FAIL_VERDICTS = ("FAIL", "WARN")
_LOCK = threading.RLock()
_MAX_CASES = 5000

_FIELD_LIMITS = {
    "symptom": 1200,
    "error_code": 120,
    "root_cause": 1200,
    "resolution_note": 2000,
    "notes": 2000,
    "ai_text": 4000,
}


# ------------------------------------------------------------------ 基础工具
def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _ensure_dirs() -> None:
    EXPERIENCE_DIR.mkdir(parents=True, exist_ok=True)
    LEARNING_DIR.mkdir(parents=True, exist_ok=True)


def _text(value: Any, limit: int = 500) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "on", "是")


def _clamp(value: Any, low: float, high: float, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _case_id() -> str:
    return "case_{}_{}".format(
        datetime.now().strftime("%Y%m%d_%H%M%S"),
        hashlib.sha1(os.urandom(8)).hexdigest()[:6],
    )


def _error_key(value: Any) -> str:
    text = _text(value, 80).lower()
    text = text.replace("0x", "")
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text)


def normalize_layers(layers: Any) -> List[Dict[str, str]]:
    result: List[Dict[str, str]] = []
    if not isinstance(layers, (list, tuple)):
        return result
    for item in layers:
        if isinstance(item, dict):
            name = _text(item.get("name"), 120)
            verdict = _text(item.get("verdict"), 20).upper() or "UNKNOWN"
            detail = _text(item.get("detail"), 800)
        else:
            name, verdict, detail = _text(item, 120), "UNKNOWN", ""
        if name:
            result.append({"name": name, "verdict": verdict, "detail": detail})
    return result[:32]


def normalize_actions(actions: Any) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    if not isinstance(actions, (list, tuple)):
        return result
    for item in actions:
        if not isinstance(item, dict):
            continue
        action_id = _text(item.get("id") or item.get("action_id"), 80)
        if not action_id:
            continue
        result.append({
            "id": action_id,
            "name": _text(item.get("name"), 160),
            "risk": _text(item.get("risk") or "low", 20),
            "state": _text(item.get("state"), 20),
            "ok": _as_bool(item.get("ok")) if "ok" in item else None,
            "detail": _text(item.get("detail"), 600),
            "at": _text(item.get("at") or _now(), 30),
            "snapshot_id": _text(item.get("snapshot_id"), 80),
        })
    return result[-30:]


def _printer_text(printer: Any) -> str:
    if isinstance(printer, dict):
        for key in ("model", "driver", "name", "DriverName", "Name"):
            value = _text(printer.get(key), 160)
            if value:
                return value
        return ""
    return _text(printer, 160)


def signature_for(layers: Any, error_code: str = "", printer: Any = "") -> str:
    """故障签名 = 失败层 + 错误码。

    刻意不含机器名/型号：自动诊断记录本来就不带型号，人工案例却常填型号，
    若把型号算进签名，同一故障会因为「有没有填型号」而被拆成两条经验，
    既无法去重也无法聚类学习。型号只参与 suggest_cases 的相似度加分，
    用来在同签名案例里优先推荐同机型经验。参数 printer 保留仅为兼容旧调用。
    """
    parts: List[str] = []
    for layer in normalize_layers(layers):
        if layer["verdict"] in FAIL_VERDICTS:
            parts.append("{}:{}".format(layer["name"], layer["verdict"]))
    code = _error_key(error_code)
    if code:
        parts.append("code:" + code)
    if not parts:
        parts.append("no-layer")
    return hashlib.sha1("|".join(sorted(parts)).encode("utf-8")).hexdigest()[:16]


def _symptom_from_layers(layers: List[Dict[str, str]], error_code: str = "") -> str:
    fails = [x["name"] for x in layers if x["verdict"] == "FAIL"]
    warns = [x["name"] for x in layers if x["verdict"] == "WARN"]
    bits: List[str] = []
    if error_code:
        bits.append("错误码 {}".format(_text(error_code, 80)))
    if fails:
        bits.append("失败层：" + "、".join(fails))
    if warns:
        bits.append("警告层：" + "、".join(warns))
    return "；".join(bits) or "未提供现象描述"


def _confidence_for(status: str, helpful: int, not_helpful: int) -> float:
    base = {"resolved": 0.72, "partial": 0.48, "unresolved": 0.18, "open": 0.08}.get(status, 0.1)
    trust = (helpful + 1.0) / (helpful + not_helpful + 2.0)
    return round(_clamp(base + 0.25 * (trust - 0.5), 0.0, 1.0), 3)


def _normalize_case(payload: Dict[str, Any], case_id: str = "") -> Dict[str, Any]:
    layers = normalize_layers(payload.get("layers"))
    status = _text(payload.get("status") or payload.get("resolution"), 20).lower()
    if status not in STATUSES:
        status = "open"
    error_code = _text(payload.get("error_code"), 120)
    printer = payload.get("printer")
    printer_text = _printer_text(printer)
    actions = normalize_actions(payload.get("actions"))
    symptom = _text(payload.get("symptom"), _FIELD_LIMITS["symptom"]) \
        or _symptom_from_layers(layers, error_code)
    tags = payload.get("tags")
    if isinstance(tags, str):
        tags = re.split(r"[,，;；\s]+", tags)
    tags = [ _text(t, 40) for t in (tags or []) if _text(t, 40)][:12]
    helpful = int(_clamp(payload.get("helpful"), 0, 9999, 0))
    not_helpful = int(_clamp(payload.get("not_helpful"), 0, 9999, 0))
    case = {
        "id": case_id or _text(payload.get("id"), 80) or _case_id(),
        "created_at": _text(payload.get("created_at"), 30) or _now(),
        "updated_at": _now(),
        "source": _text(payload.get("source") or "manual", 30),
        "status": status,
        "symptom": symptom,
        "error_code": error_code,
        "printer": {
            "name": _text((printer or {}).get("name") if isinstance(printer, dict) else printer_text, 160),
            "model": _text((printer or {}).get("model") if isinstance(printer, dict) else "", 160),
            "driver": _text((printer or {}).get("driver") if isinstance(printer, dict) else "", 160),
        },
        "layers": layers,
        "actions": actions,
        "root_cause": _text(payload.get("root_cause"), _FIELD_LIMITS["root_cause"]),
        "resolution_note": _text(payload.get("resolution_note"), _FIELD_LIMITS["resolution_note"]),
        "notes": _text(payload.get("notes"), _FIELD_LIMITS["notes"]),
        "ai_text": _text(payload.get("ai_text"), _FIELD_LIMITS["ai_text"]),
        "tags": tags,
        "signature": _text(payload.get("signature"), 32) or signature_for(layers, error_code, printer),
        "verified": _as_bool(payload.get("verified")),
        "helpful": helpful,
        "not_helpful": not_helpful,
        "hits": int(_clamp(payload.get("hits"), 0, 999999, 0)),
        "confidence": _confidence_for(status, helpful, not_helpful),
    }
    if status in ("resolved", "partial") and (case["resolution_note"] or case["actions"]):
        case["verified"] = case["verified"] or status == "resolved"
    return case


# ------------------------------------------------------------------ 读写
def _read_raw() -> List[Dict[str, Any]]:
    _ensure_dirs()
    if not CASES_FILE.is_file():
        return []
    cases: List[Dict[str, Any]] = []
    try:
        with open(CASES_FILE, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except Exception:
                    continue
                if isinstance(item, dict) and item.get("id"):
                    cases.append(item)
    except Exception:
        return []
    return cases


def _write_all(cases: List[Dict[str, Any]]) -> None:
    _ensure_dirs()
    cases = sorted(cases, key=lambda x: str(x.get("updated_at") or ""), reverse=True)[:_MAX_CASES]
    tmp = CASES_FILE.with_suffix(".jsonl.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        for case in cases:
            handle.write(json.dumps(case, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, CASES_FILE)


def _maybe_auto_evolve() -> None:
    try:
        from core.learning import evolve

        evolve(trigger="experience")
    except Exception:
        pass


def _dedupe_target(cases: Iterable[Dict[str, Any]], signature: str,
                    minutes: int = 30) -> Optional[Dict[str, Any]]:
    threshold = datetime.now() - timedelta(minutes=minutes)
    newest: Optional[Dict[str, Any]] = None
    for case in cases:
        if case.get("signature") != signature or case.get("status") != "open":
            continue
        try:
            updated = datetime.strptime(str(case.get("updated_at")), "%Y-%m-%d %H:%M:%S")
        except Exception:
            continue
        if updated >= threshold and (newest is None or
                                     str(case.get("updated_at")) > str(newest.get("updated_at"))):
            newest = case
    return newest


# ------------------------------------------------------------------ 案例 API
def record_case(payload: Dict[str, Any]) -> Dict[str, Any]:
    """新增或合并一条案例。返回最新案例；合并时带 _deduped=True。"""
    payload = payload if isinstance(payload, dict) else {}
    with _LOCK:
        cases = _read_raw()
        case = _normalize_case(payload)
        # 自动记录的同签名未结案例在 30 分钟内合并，避免重复诊断刷屏
        if _as_bool(payload.get("dedupe", True)):
            target = _dedupe_target(cases, case["signature"])
            if target:
                target["updated_at"] = case["updated_at"]
                target["symptom"] = case["symptom"] or target.get("symptom", "")
                target["layers"] = case["layers"] or target.get("layers", [])
                target["error_code"] = case["error_code"] or target.get("error_code", "")
                if case["printer"].get("name"):
                    target["printer"] = case["printer"]
                target["source"] = case["source"] or target.get("source", "")
                target["hits"] = int(target.get("hits") or 0) + 1
                if case["actions"]:
                    existing = {a.get("id") for a in target.get("actions") or []}
                    target["actions"] = ((target.get("actions") or []) + [
                        a for a in case["actions"] if a.get("id") not in existing
                    ])[-30:]
                target["confidence"] = _confidence_for(
                    str(target.get("status") or "open"),
                    int(target.get("helpful") or 0), int(target.get("not_helpful") or 0))
                _write_all(cases)
                return dict(target, _deduped=True)
        cases.append(case)
        _write_all(cases)
        return case


def get_case(case_id: str) -> Optional[Dict[str, Any]]:
    cid = _text(case_id, 80)
    if not cid:
        return None
    for case in _read_raw():
        if case.get("id") == cid:
            return case
    return None


def update_case(case_id: str, patch: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    patch = patch if isinstance(patch, dict) else {}
    allowed = {
        "symptom", "error_code", "printer", "layers", "actions", "root_cause",
        "resolution_note", "notes", "ai_text", "tags", "status", "verified",
    }
    with _LOCK:
        cases = _read_raw()
        for index, case in enumerate(cases):
            if case.get("id") != _text(case_id, 80):
                continue
            merged = dict(case)
            for key in allowed & set(patch.keys()):
                merged[key] = patch[key]
            merged["id"] = case["id"]
            merged["created_at"] = case.get("created_at") or _now()
            normalized = _normalize_case(merged, case_id=merged["id"])
            normalized["created_at"] = merged["created_at"]
            # 人工结论默认视为已验证；open 状态保留原验证标记
            if normalized["status"] in ("resolved", "partial") and patch.get("verified") is None:
                normalized["verified"] = bool(normalized.get("resolution_note")
                                              or normalized.get("root_cause"))
            cases[index] = normalized
            _write_all(cases)
            _maybe_auto_evolve()
            return normalized
    return None


def delete_case(case_id: str) -> bool:
    with _LOCK:
        cases = _read_raw()
        kept = [c for c in cases if c.get("id") != _text(case_id, 80)]
        if len(kept) == len(cases):
            return False
        _write_all(kept)
    return True


def feedback_case(case_id: str, helpful: bool) -> Optional[Dict[str, Any]]:
    with _LOCK:
        cases = _read_raw()
        for index, case in enumerate(cases):
            if case.get("id") != _text(case_id, 80):
                continue
            if helpful:
                case["helpful"] = int(case.get("helpful") or 0) + 1
            else:
                case["not_helpful"] = int(case.get("not_helpful") or 0) + 1
            case["updated_at"] = _now()
            case["confidence"] = _confidence_for(
                str(case.get("status") or "open"),
                int(case.get("helpful") or 0), int(case.get("not_helpful") or 0))
            cases[index] = case
            _write_all(cases)
            _maybe_auto_evolve()
            return case
    return None


def touch_cases(case_ids: Iterable[str]) -> None:
    wanted = {_text(x, 80) for x in case_ids if _text(x, 80)}
    if not wanted:
        return
    with _LOCK:
        cases = _read_raw()
        changed = False
        for case in cases:
            if case.get("id") in wanted:
                case["hits"] = int(case.get("hits") or 0) + 1
                changed = True
        if changed:
            _write_all(cases)


def list_cases(query: str = "", status: str = "", limit: int = 50,
               offset: int = 0) -> Dict[str, Any]:
    limit = max(1, min(200, int(limit or 50)))
    offset = max(0, int(offset or 0))
    status = _text(status, 20).lower()
    tokens = [t for t in re.split(r"\s+", _text(query, 200).lower()) if t]
    rows: List[Dict[str, Any]] = []
    for case in _read_raw():
        if status and status not in ("all", "全部") and case.get("status") != status:
            continue
        if tokens:
            haystack = json.dumps(case, ensure_ascii=False).lower()
            if not all(token in haystack for token in tokens):
                continue
        rows.append(case)
    rows.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
    total = len(rows)
    return {"items": rows[offset:offset + limit], "total": total,
            "offset": offset, "limit": limit}


def _match_reasons(case: Dict[str, Any], signature: str, error_key: str,
                   fail_names: set, model_key: str) -> tuple:
    score = 0
    reasons: List[str] = []
    if signature and case.get("signature") == signature:
        score += 100
        reasons.append("故障签名完全一致")
    if error_key and _error_key(case.get("error_code")) == error_key:
        score += 40
        reasons.append("错误码一致")
    case_fails = {x["name"] for x in normalize_layers(case.get("layers"))
                  if x["verdict"] in FAIL_VERDICTS}
    shared = fail_names & case_fails
    if shared:
        score += 15 * len(shared)
        reasons.append("共同异常层：" + "、".join(sorted(shared)))
    status = str(case.get("status") or "")
    if status == "resolved":
        score += 12
    elif status == "partial":
        score += 6
    if model_key:
        case_model = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "",
                            _printer_text(case.get("printer")).lower())[:24]
        if case_model and (model_key in case_model or case_model in model_key):
            score += 10
            reasons.append("同型号/同驱动")
    score += float(case.get("confidence") or 0) * 8
    score += min(6.0, int(case.get("helpful") or 0) * 1.5)
    return score, reasons


def suggest_cases(layers: Any = None, error_code: str = "", printer: Any = "",
                  limit: int = 5, include_open: bool = False) -> List[Dict[str, Any]]:
    """按签名 / 错误码 / 异常层 / 型号排序历史案例，供诊断页和 AI 提示使用。"""
    normalized = normalize_layers(layers)
    signature = signature_for(normalized, error_code, printer)
    error_key = _error_key(error_code)
    fail_names = {x["name"] for x in normalized if x["verdict"] in FAIL_VERDICTS}
    model_key = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "",
                       _printer_text(printer).lower())[:24]
    ranked: List[Dict[str, Any]] = []
    for case in _read_raw():
        if not include_open and case.get("status") == "open":
            continue
        score, reasons = _match_reasons(case, signature, error_key, fail_names, model_key)
        if score <= 0:
            continue
        row = dict(case)
        row["_score"] = round(score, 1)
        row["_reasons"] = reasons
        row["_success_rate"] = 1.0 if case.get("status") == "resolved" else (
            0.5 if case.get("status") == "partial" else 0.0)
        ranked.append(row)
    ranked.sort(key=lambda x: (x["_score"], str(x.get("updated_at") or "")), reverse=True)
    return ranked[:max(1, min(20, int(limit or 5)))]


def suggest_actions(layers: Any = None, error_code: str = "", printer: Any = "",
                    limit: int = 5) -> List[Dict[str, Any]]:
    """汇总相似案例里真正执行过的动作，给出使用次数与成功率。"""
    cases = suggest_cases(layers, error_code, printer, limit=40, include_open=False)
    bucket: Dict[str, Dict[str, Any]] = {}
    for case in cases:
        weight = max(0.25, float(case.get("_score") or 0) / 100.0)
        for action in case.get("actions") or []:
            action_id = str(action.get("id") or "")
            if not action_id:
                continue
            row = bucket.setdefault(action_id, {
                "id": action_id, "name": action.get("name") or action_id,
                "risk": action.get("risk") or "low", "used": 0, "success": 0,
                "score": 0.0, "cases": [],
            })
            row["used"] += 1
            row["score"] += weight
            if action.get("ok") is True or str(action.get("state") or "") == "pass":
                row["success"] += 1
            if case.get("id") not in row["cases"]:
                row["cases"].append(case.get("id"))
    rows = list(bucket.values())
    for row in rows:
        row["rate"] = round(row["success"] / row["used"], 2) if row["used"] else 0.0
        row["score"] = round(row["score"], 2)
    rows.sort(key=lambda x: (x["score"], x["rate"]), reverse=True)
    return rows[:max(1, min(20, int(limit or 5)))]


def stats() -> Dict[str, Any]:
    cases = _read_raw()
    counts = {key: 0 for key in STATUSES}
    action_counts: Dict[str, Dict[str, Any]] = {}
    codes: Dict[str, int] = {}
    tag_counts: Dict[str, int] = {}
    for case in cases:
        status = str(case.get("status") or "open")
        counts[status] = counts.get(status, 0) + 1
        code = _text(case.get("error_code"), 40)
        if code:
            codes[code] = codes.get(code, 0) + 1
        for tag in case.get("tags") or []:
            tag_counts[str(tag)] = tag_counts.get(str(tag), 0) + 1
        for action in case.get("actions") or []:
            action_id = str(action.get("id") or "")
            if not action_id:
                continue
            row = action_counts.setdefault(action_id, {
                "id": action_id, "name": action.get("name") or action_id,
                "used": 0, "success": 0,
            })
            row["used"] += 1
            if action.get("ok") is True or str(action.get("state") or "") == "pass":
                row["success"] += 1
    closed = counts["resolved"] + counts["partial"] + counts["unresolved"]
    success_rate = round((counts["resolved"] + 0.5 * counts["partial"]) / closed, 3) \
        if closed else 0.0
    top_actions = sorted(action_counts.values(), key=lambda x: x["used"], reverse=True)[:8]
    for row in top_actions:
        row["rate"] = round(row["success"] / row["used"], 2) if row["used"] else 0.0
    top_codes = [{"code": k, "count": v}
                 for k, v in sorted(codes.items(), key=lambda x: x[1], reverse=True)[:8]]
    top_tags = [{"tag": k, "count": v}
                for k, v in sorted(tag_counts.items(), key=lambda x: x[1], reverse=True)[:10]]
    try:
        from core.learning import stats as learning_stats
        learned = learning_stats()
    except Exception:
        learned = {}
    return {
        "total": len(cases),
        "counts": counts,
        "open": counts["open"],
        "closed": closed,
        "success_rate": success_rate,
        "top_actions": top_actions,
        "top_codes": top_codes,
        "top_tags": top_tags,
        "last_updated": max((str(c.get("updated_at") or "") for c in cases), default=""),
        "learned": learned,
    }


def draft_from_diagnosis(result: Dict[str, Any]) -> Dict[str, Any]:
    """把 bridge 的 run_diagnosis 结果转成经验案例草稿（不落库）。"""
    result = result if isinstance(result, dict) else {}
    layers = normalize_layers(result.get("layers"))
    error_code = _text(result.get("error_code"), 120)
    printer = result.get("printer") or {}
    summary = result.get("summary") or {}
    tags = ["诊断"]
    if result.get("overall"):
        tags.append(str(result["overall"]).upper())
    return {
        "source": "diagnosis",
        "symptom": _symptom_from_layers(layers, error_code),
        "error_code": error_code,
        "printer": printer,
        "layers": layers,
        "actions": [],
        "root_cause": "",
        "resolution_note": "",
        "notes": "诊断时间 {}；打印机 {} 台 / 驱动 {} 个 / 端口 {} 个 / 作业 {} 个".format(
            result.get("timestamp") or "",
            summary.get("printers", 0), summary.get("drivers", 0),
            summary.get("ports", 0), summary.get("jobs", 0)),
        "tags": tags,
        "status": "open",
        "signature": signature_for(layers, error_code, printer),
    }


def record_diagnosis(result: Dict[str, Any]) -> Dict[str, Any]:
    draft = draft_from_diagnosis(result)
    draft["dedupe"] = True
    return record_case(draft)


def attach_action(case_id: str, action: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    case = get_case(case_id)
    if not case:
        return None
    actions = list(case.get("actions") or [])
    action_id = _text(action.get("id") or action.get("action_id"), 80)
    if not action_id:
        return case
    # 同一动作在 3 分钟内不重复追加（用户可能连点）
    duplicate = any(
        a.get("id") == action_id and
        str(a.get("at") or "")[:16] == str(action.get("at") or _now())[:16]
        for a in actions
    )
    if not duplicate:
        actions.append({**action, "id": action_id, "at": _text(action.get("at") or _now(), 30)})
    return update_case(case_id, {"actions": actions})


def export_pack(path: str = "", include_open: bool = False) -> Dict[str, Any]:
    cases = _read_raw()
    if not include_open:
        cases = [c for c in cases if c.get("status") != "open"]
    try:
        from core.learning import load_state
        rules = load_state().get("rules") or []
        version = load_state().get("version") or 0
    except Exception:
        rules, version = [], 0
    payload = {
        "format": "printer-agent-experience",
        "version": 1,
        "exported_at": _now(),
        "rule_version": version,
        "cases": cases,
        "rules": rules,
    }
    target = Path(path) if path else (EXPERIENCE_DIR / "exports" /
                                       "experience_{}.json".format(datetime.now().strftime("%Y%m%d_%H%M%S")))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "path": str(target), "cases": len(cases), "rules": len(rules)}


def import_pack(path: str) -> Dict[str, Any]:
    source = Path(str(path or "")).expanduser()
    if not source.is_file():
        return {"ok": False, "error": "经验包不存在：{}".format(source)}
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "error": "读取经验包失败：{}".format(exc)}
    if not isinstance(payload, dict) or payload.get("format") != "printer-agent-experience":
        return {"ok": False, "error": "不是本程序导出的经验包"}
    incoming = payload.get("cases")
    if not isinstance(incoming, list):
        return {"ok": False, "error": "经验包缺少 cases 列表"}
    with _LOCK:
        existing = {c.get("id"): c for c in _read_raw()}
        added = updated = skipped = 0
        for raw in incoming:
            if not isinstance(raw, dict) or not raw.get("id"):
                skipped += 1
                continue
            case = _normalize_case(raw, case_id=_text(raw.get("id"), 80))
            case["created_at"] = _text(raw.get("created_at"), 30) or case["created_at"]
            current = existing.get(case["id"])
            if current is None:
                existing[case["id"]] = case
                added += 1
            elif str(case.get("updated_at") or "") > str(current.get("updated_at") or ""):
                existing[case["id"]] = case
                updated += 1
            else:
                skipped += 1
        _write_all(list(existing.values()))
    rules_imported = 0
    try:
        from core.learning import import_rules
        result = import_rules(payload.get("rules") or [])
        rules_imported = int(result.get("imported") or 0)
    except Exception:
        pass
    return {"ok": True, "added": added, "updated": updated,
            "skipped": skipped, "rules": rules_imported, "path": str(source)}
