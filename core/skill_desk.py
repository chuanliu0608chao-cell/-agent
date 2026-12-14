# -*- coding: utf-8 -*-
"""现场技能：按场景加载的作业说明。

只读 skills/<id>/SKILL.md。不执行技能目录里的脚本，不调用外部进程。
模型先看到目录，对得上再 load_skill，然后仍走已有白名单工具。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

from core.paths import app_root

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
_MAX_BODY = 6000


def _roots() -> List[Path]:
    found: List[Path] = []
    meipass = getattr(__import__("sys"), "_MEIPASS", "")
    if meipass:
        found.append(Path(meipass) / "skills")
    found.append(app_root() / "skills")
    uniq: List[Path] = []
    seen = set()
    for path in found:
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        if path.is_dir():
            uniq.append(path)
    return uniq


def _parse(text: str) -> Dict[str, Any]:
    raw = text.lstrip("\ufeff")
    meta: Dict[str, str] = {}
    body = raw
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        if end != -1:
            block = raw[3:end]
            body = raw[end + 4 :].lstrip("\n")
            for line in block.splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                meta[key.strip().lower()] = value.strip()
    triggers = [
        part.strip()
        for part in re.split(r"[,，]", meta.get("triggers") or "")
        if part.strip()
    ]
    return {
        "description": meta.get("description") or "",
        "triggers": triggers,
        "body": body.strip()[:_MAX_BODY],
    }


def _load_all() -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    seen = set()
    for root in _roots():
        for path in sorted(root.iterdir()):
            if not path.is_dir() or not _ID.match(path.name) or path.name in seen:
                continue
            skill = path / "SKILL.md"
            if not skill.is_file():
                continue
            try:
                parsed = _parse(skill.read_text(encoding="utf-8"))
            except OSError:
                continue
            seen.add(path.name)
            items.append({
                "id": path.name,
                "description": parsed["description"] or path.name,
                "triggers": parsed["triggers"],
                "body": parsed["body"],
            })
    items.sort(key=lambda row: row["id"])
    return items


def list_skills() -> Dict[str, Any]:
    items = [
        {
            "id": row["id"],
            "description": row["description"],
            "triggers": row["triggers"],
        }
        for row in _load_all()
    ]
    return {"ok": True, "count": len(items), "items": items}


def index_text() -> str:
    rows = _load_all()
    if not rows:
        return ""
    lines = [
        "- {id}：{desc}".format(id=row["id"], desc=row["description"])
        for row in rows
    ]
    return "\n".join(lines)


def load_skill(name: str = "", query: str = "") -> Dict[str, Any]:
    items = _load_all()
    wanted = str(name or "").strip().lower()
    text = str(query or "").strip().lower()
    chosen = None
    if wanted:
        chosen = next((row for row in items if row["id"] == wanted), None)
        if chosen is None:
            return {
                "ok": False,
                "error": "没有这个技能",
                "ids": [row["id"] for row in items],
            }
    elif text:
        best = None
        best_score = 0
        for row in items:
            score = 0
            for trigger in row["triggers"]:
                token = trigger.lower()
                if token and token in text:
                    score += max(1, len(token))
            if row["id"] in text:
                score += 2
            if score > best_score:
                best = row
                best_score = score
        chosen = best
    if chosen is None:
        return {
            "ok": False,
            "error": "没有对得上的技能",
            "ids": [row["id"] for row in items],
        }
    return {
        "ok": True,
        "id": chosen["id"],
        "description": chosen["description"],
        "body": chosen["body"],
        "note": "按正文调用已有工具。不要执行技能目录以外的命令。",
    }
