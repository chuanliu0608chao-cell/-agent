# -*- coding: utf-8 -*-
"""INF 型号解析与驱动确定性匹配。

纯函数：只读取 INF 文本，不安装、不复制、不执行任何命令。
匹配分级：
- exact：打印机名/驱动名与 INF 型号一致，或型号是名称的完整子串；
- fuzzy：至少两个有效关键词命中；
- low  ：仅品牌命中。
"""
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

MAX_INF_BYTES = 512 * 1024
MAX_MODELS = 500

SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
MODEL_RE = re.compile(
    r'^\s*(?:"([^"]+)"|(%[^%]+%|[^=,\s][^=,]*))\s*=\s*([^,]+?)\s*,\s*([^,\s]+)'
)
STRING_RE = re.compile(r'^\s*([^=\s]+)\s*=\s*"([^"]*)"\s*$')

GENERIC_TOKENS = {
    "driver", "printer", "series", "class", "print", "windows", "win10", "win11",
    "x64", "x86", "setup", "install", "soft", "软件", "驱动", "打印", "安装",
}

# 噪声词：匹配前剔除（吸收 prinstall normalize_model 的思路——
# "MFP"/"All-in-One" 这类词区分度为零，留着只会稀释 token 命中）。
NOISE_TOKENS = {
    "mfp", "all-in-one", "all in one", "multifunction", "multi-function",
    "colour", "color", "网络", "彩色",
}

# 已确认的「型号 → 驱动名」精确映射（对应 prinstall data/known_matches.toml）。
# 来源：项目实际接入验证 + prinstall 社区贡献（MIT，仅吸收数据不拷代码）。
# 打印机名或驱动名命中 key 时直接判定 exact，优先级仅次于字面完全一致。
KNOWN_MODEL_DRIVERS: Dict[str, Dict[str, str]] = {
    "HP LaserJet Pro MFP M428fdw": {
        "driver": "HP LaserJet Pro MFP M428f PCL-6 (V4)",
        "note": "fdw/fdn 与驱动名的 f 系列对应",
    },
    "HP LaserJet Pro MFP M428fdn": {
        "driver": "HP LaserJet Pro MFP M428f PCL-6 (V4)",
        "note": "fdw/fdn 与驱动名的 f 系列对应",
    },
    "HP Color LaserJet Pro MFP M479fdw": {
        "driver": "HP Color LaserJet Pro MFP M479 PCL-6 (V4)",
        "note": "fdw 与驱动名的 479 系列对应",
    },
}

# 匹配分级文案（与 exact/fuzzy/low 一一对应，供前端 tooltip）
LEVEL_HINTS = {
    "exact": "高置信：型号号或驱动名完全对应，可直接安装",
    "fuzzy": "中置信：多个关键词命中，安装前请核对 INF 型号列表",
    "low": "低置信：仅品牌匹配或型号号部分命中，优先从驱动存储选同类驱动",
}

# 只推荐可操作的文件；驱动包内部的 dll/sys/cat/gpd 不对用户展示为候选。
USABLE_KINDS = {"installer", "archive", "inf", "doc", "video"}


def read_inf_text(path: Any) -> Dict[str, str]:
    try:
        raw = Path(path).read_bytes()[:MAX_INF_BYTES]
    except OSError:
        return {"text": "", "encoding": "utf-8"}
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return {"text": raw.decode("utf-16", errors="replace"), "encoding": "utf-16"}
    if raw.startswith(b"\xef\xbb\xbf"):
        return {"text": raw.decode("utf-8-sig", errors="replace"), "encoding": "utf-8-sig"}
    sample = raw[:4096]
    if sample.count(b"\x00") > len(sample) // 4:
        return {"text": raw.decode("utf-16-le", errors="replace"), "encoding": "utf-16-le"}
    for encoding in ("utf-8", "gbk"):
        try:
            return {"text": raw.decode(encoding), "encoding": encoding}
        except Exception:
            continue
    return {"text": raw.decode("latin-1", errors="replace"), "encoding": "latin-1"}


def parse_inf_models(path: Any) -> Dict[str, Any]:
    info = read_inf_text(path)
    text = info["text"]
    strings: Dict[str, str] = {}
    models: List[Dict[str, str]] = []
    section = ""

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            continue
        match = SECTION_RE.match(stripped)
        if match:
            section = match.group(1).strip()
            continue
        if section.lower() == "strings":
            sm = STRING_RE.match(stripped)
            if sm:
                strings[sm.group(1).lower()] = sm.group(2)
            continue

        mm = MODEL_RE.match(stripped)
        if not mm:
            continue
        name = (mm.group(1) or mm.group(2) or "").strip()
        install = mm.group(3).strip()
        hwid = mm.group(4).strip()
        if "\\" not in hwid:
            continue
        if name.startswith("%") and name.endswith("%"):
            name = strings.get(name.strip("%").lower(), name.strip("%"))
        if not name or name.startswith("%"):
            continue
        models.append({"model": name, "install": install,
                       "hwid": hwid, "section": section})

    seen: Set[Tuple[str, str]] = set()
    unique: List[Dict[str, str]] = []
    for item in models:
        key = (item["model"].lower(), item["hwid"].lower())
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
        if len(unique) >= MAX_MODELS:
            break
    return {"ok": True, "path": str(path), "encoding": info["encoding"],
            "models": unique}


def _norm(value: Any) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", str(value or "").lower()).strip()


def _tokens(value: Any) -> Set[str]:
    return {t for t in _norm(value).split()
            if len(t) >= 2 and t not in GENERIC_TOKENS and t not in NOISE_TOKENS}


def _model_number_tokens(value: Any) -> Set[str]:
    """字母+数字混合的 token 视为型号号（如 m428fdw / l2750dw / cp5225）。

    吸收 prinstall is_model_number：型号号比品牌词可靠得多，单独加权。
    """
    return {t for t in _tokens(value)
            if any(c.isalpha() for c in t) and any(c.isdigit() for c in t)}


def _model_numbers_match(a: str, b: str) -> bool:
    """型号号前缀匹配：m428fdw 对 m428f（驱动名常省略后缀字母）。"""
    return bool(a) and bool(b) and (a == b or a.startswith(b) or b.startswith(a))


def _known_match(needle: str) -> Optional[Dict[str, str]]:
    """打印机名 / 驱动名与已知映射表的完整键做大小写不敏感精确匹配。

    保守策略：只认整名匹配，不做 token 级模糊——映射表条目是「确认装过」的
    事实，宁可漏报不误报。
    """
    text = str(needle or "").strip()
    if not text:
        return None
    for key, entry in KNOWN_MODEL_DRIVERS.items():
        if text.lower() == key.lower():
            return dict(entry, key=key)
    return None


def score_model(printer_name: str, driver_name: str, manufacturer: str,
                model: str) -> Tuple[int, str, str]:
    p, d, m = _norm(printer_name), _norm(driver_name), _norm(model)
    if not m:
        return 0, "", ""

    if d and (d == m or (len(d) >= 10 and d in m)):
        level, reason = 100, "驱动名与 INF 型号一致"
    elif p and (p == m or (len(p) >= 10 and p in m)):
        level, reason = 95, "打印机名与 INF 型号一致"
    elif len(m) >= 10 and m in p:
        level, reason = 90, "INF 型号是打印机名的完整子串"
    else:
        known = _known_match(printer_name) or _known_match(driver_name)
        if known:
            known_driver = _norm(known.get("driver", ""))
            if known_driver and (known_driver in m or m in known_driver):
                return 100, "exact", "已知型号映射命中：" + known.get("driver", "")
        model_tokens = _tokens(model)
        hits = {t for t in model_tokens if len(t) >= 3 and (t in p or t in d)}
        if len(hits) >= 2:
            level = 60 + min(len(hits), 5) * 5
            reason = "共享关键词：" + "、".join(sorted(hits))
        else:
            brand = _norm(manufacturer)
            if len(brand) >= 3 and brand in m:
                return 20, "low", "仅品牌匹配"
            return 0, "", ""

    # 型号号前缀匹配加权（吸收 prinstall score_driver 的 model_num_bonus）：
    # 型号号命中是最强信号，在已有分级上加分（上限 105，不超过 exact 基线）。
    if level < 90:
        pnums = _model_number_tokens(printer_name) | _model_number_tokens(driver_name)
        mnums = _model_number_tokens(model)
        if any(_model_numbers_match(a, b) for a in pnums for b in mnums):
            level = min(105, level + 50)
            reason = reason + "（型号号前缀对应）" if reason else "型号号前缀对应"
    return level, "exact" if level >= 90 else "fuzzy", reason


def recommend_detailed(printers: Optional[Sequence[Any]],
                       drivers: Optional[Sequence[Any]],
                       items: Optional[Sequence[Any]],
                       limit: int = 8,
                       max_inf: int = 20) -> List[Dict[str, Any]]:
    """先解析 INF 做确定性匹配，再用文件名关键词兜底，合并排序。"""
    targets: List[Tuple[str, str, str]] = []
    for printer in printers or []:
        if isinstance(printer, dict):
            targets.append((str(printer.get("Name") or ""),
                            str(printer.get("DriverName") or ""),
                            str(printer.get("Manufacturer") or "")))
    for driver in drivers or []:
        if isinstance(driver, dict):
            targets.append((str(driver.get("Name") or ""), "",
                            str(driver.get("Manufacturer") or "")))
    if not targets:
        return []

    usable = [item for item in (items or [])
              if isinstance(item, dict) and item.get("kind") in USABLE_KINDS]

    results: Dict[str, Dict[str, Any]] = {}
    parsed = 0
    for item in usable:
        if not isinstance(item, dict) or item.get("ext") != ".inf":
            continue
        if parsed >= max_inf:
            break
        parsed += 1
        try:
            info = parse_inf_models(item.get("path"))
        except Exception:
            continue
        best: Optional[Tuple[int, str, str, Dict[str, str]]] = None
        for model in info.get("models") or []:
            for printer_name, driver_name, manufacturer in targets:
                score, level, reason = score_model(
                    printer_name, driver_name, manufacturer, model["model"])
                if score and (best is None or score > best[0]):
                    best = (score, level, reason, model)
        if best:
            results[str(item.get("path"))] = {
                "item": item, "score": best[0], "level": best[1],
                "reason": best[2], "model": best[3]["model"],
                "hwid": best[3]["hwid"], "inf": info.get("path"),
            }

    all_tokens: Set[str] = set()
    for printer_name, driver_name, _m in targets:
        all_tokens.update(_tokens(printer_name))
        all_tokens.update(_tokens(driver_name))

    for item in usable:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path"))
        if path in results:
            continue
        hay = "{} {}".format(item.get("rel", ""), item.get("name", "")).lower()
        hits = {t for t in all_tokens if len(t) >= 2 and t in hay}
        if not hits:
            continue
        score = 50 + min(len(hits), 5) * 5
        results[path] = {
            "item": item, "score": score, "level": "fuzzy",
            "reason": "文件名命中：" + "、".join(sorted(hits)),
            "model": "", "hwid": "", "inf": "",
        }

    ordered = sorted(results.values(), key=lambda r: (-r["score"], r["item"].get("rel", "")))
    for row in ordered:
        row["hint"] = LEVEL_HINTS.get(row["level"], "")
    return ordered[:limit]
