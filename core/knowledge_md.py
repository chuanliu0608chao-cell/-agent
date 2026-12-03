# -*- coding: utf-8 -*-
"""解析外部 Markdown 错误码手册，转换为知识库条目。

支持《打印机错误代码与修复方案手册》这类表格：
- 普通表：错误代码 | 故障类别 | 原因 | 修复方案 | 风险/备注
- 短代码表：短代码 | 完整错误码 | 场景 | 含义 | 解决方法 | 备注
"""
import re
from pathlib import Path
from typing import Any, Dict, List

RISK_MAP = {"低": "low", "中": "medium", "高": "high"}
SCENE_KEYS = (
    ("惠普", "惠普"), ("HP", "惠普"),
    ("佳能", "佳能"), ("Canon", "佳能"),
    ("爱普生", "爱普生"), ("Epson", "爱普生"),
    ("兄弟", "兄弟"), ("Brother", "兄弟"),
    ("Windows", "Windows"),
    ("短代码", "短代码"),
)


def _clean(cell: str) -> str:
    text = str(cell or "").replace("**", "")
    return re.sub(r"\s+", " ", text).strip()


def _table_rows(lines: List[str]) -> List[List[str]]:
    rows: List[List[str]] = []
    for line in lines:
        raw = line.strip()
        if not raw.startswith("|"):
            continue
        cells = [_clean(c) for c in raw.strip("|").split("|")]
        if not cells:
            continue
        if all(re.fullmatch(r":?-{2,}:?", cell or "-") for cell in cells):
            continue
        rows.append(cells)
    return rows


def _scene(title: str) -> str:
    text = re.sub(r"^[一二三四五六七八九十]+、", "", title).strip()
    for key, value in SCENE_KEYS:
        if key in text:
            return value
    return text.split()[0][:12] if text else "手册"


def _risk(text: str) -> str:
    for char in str(text or ""):
        if char in RISK_MAP:
            return RISK_MAP[char]
    return "medium"


def _primary_code(raw: str) -> str:
    text = _clean(raw)
    match = re.match(r"^(Er/\d+)", text, re.I)
    if match:
        return match.group(1)
    match = re.match(r"^(0x[0-9A-Fa-f]+)", text)
    if match:
        return match.group(1)
    return re.split(r"\s*/\s*|、|，|,", text)[0].strip() or text


def _aliases(raw: str) -> List[str]:
    text = _clean(raw)
    found = set()
    for item in re.findall(r"0x[0-9A-Fa-f]+", text):
        found.add(item)
        stripped = item.lower().replace("0x", "").lstrip("0")
        if stripped:
            found.add("0x" + stripped)
    for item in re.findall(r"\b\d{2,}\b", text):
        found.add(item)
    return sorted(found)


def parse_markdown(path: str) -> List[Dict[str, Any]]:
    text = Path(path).read_text(encoding="utf-8")
    sections = re.split(r"^##\s+", text, flags=re.M)
    entries: List[Dict[str, Any]] = []

    for section in sections[1:]:
        lines = section.splitlines()
        if not lines:
            continue
        scene = _scene(lines[0])
        rows = _table_rows(lines[1:])
        if len(rows) < 2:
            continue
        header, data = rows[0], rows[1:]
        short_table = "短代码" in scene or (
            len(header) >= 6 and "短代码" in "".join(header))

        if short_table:
            for cells in data:
                if len(cells) < 6:
                    continue
                short, full, _where, meaning, steps, note = cells[:6]
                code = _primary_code(full) or short
                if not code:
                    continue
                entries.append({
                    "code": code,
                    "aliases": sorted({short, *_aliases(full)}),
                    "scene": "短代码",
                    "root_cause": meaning,
                    "checks": [],
                    "action": steps,
                    "risk": _risk(note),
                    "note": note,
                    "source": Path(path).name,
                    "action_id": None,
                })
            continue

        for cells in data:
            if len(cells) < 5:
                continue
            code_raw, _category, cause, steps, risk_note = cells[:5]
            code = _primary_code(code_raw)
            if not code:
                continue
            entries.append({
                "code": code,
                "aliases": _aliases(code_raw),
                "scene": scene,
                "root_cause": cause,
                "checks": [],
                "action": steps,
                "risk": _risk(risk_note),
                "note": risk_note,
                "source": Path(path).name,
                "action_id": None,
            })

    return entries


def load_knowledge_dir(folder: str) -> List[Dict[str, Any]]:
    base = Path(folder)
    if not base.is_dir():
        return []
    entries: List[Dict[str, Any]] = []
    for path in sorted(base.glob("*.md")):
        try:
            entries.extend(parse_markdown(str(path)))
        except Exception:
            continue

    seen = set()
    result = []
    for entry in entries:
        key = (str(entry.get("code", "")).lower(), str(entry.get("scene", "")).lower())
        if key in seen:
            continue
        seen.add(key)
        result.append(entry)
    return result