# -*- coding: utf-8 -*-
"""维修手册库：扫描外部手册目录、按诊断结果推荐、抽取 PDF 文本草稿。

安全边界：
- 只打开用户点选的 PDF/HTML/TXT，不执行脚本；
- PDF 文本抽取只读取文本，不修改原文件；
- 抽取结果保存为草稿，必须人工校对后才进入知识库。
"""
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config
from app_log import get_logger
from core.paths import data_root

logger = get_logger("manual_library")

DEFAULT_ROOT = r"F:\U盘\打印相关\维修手册"
DRAFT_DIR = data_root() / "manual_drafts"

KIND_EXT = {
    ".pdf": "pdf",
    ".html": "html", ".htm": "html",
    ".txt": "text", ".md": "text",
    ".zip": "archive", ".rar": "archive", ".7z": "archive",
    ".exe": "binary", ".msi": "binary",
    ".doc": "doc", ".docx": "doc",
    ".jpg": "image", ".png": "image",
}
GENERIC = {"手册", "维修", "说明", "资料", "教程", "打印", "打印机", "故障", "排除",
           "manual", "service", "repair", "guide", "printer"}


def get_root() -> str:
    cfg = app_config.load_config()
    section = cfg.get("manual_library")
    if isinstance(section, dict) and section.get("root"):
        return str(section["root"])
    return DEFAULT_ROOT


def set_root(path: str) -> None:
    cfg = app_config.load_config()
    section = cfg.get("manual_library")
    if not isinstance(section, dict):
        section = {}
        cfg["manual_library"] = section
    section["root"] = str(path or "").strip()
    app_config.save_config(cfg)


def scan(root: Optional[str] = None, max_files: int = 2000, max_depth: int = 3) -> Dict[str, Any]:
    base = Path(root or get_root())
    if not base.is_dir():
        return {"root": str(base), "items": [], "error": "维修手册目录不存在：{}".format(base)}

    items: List[Dict[str, Any]] = []
    truncated = False
    for current, dirs, files in os.walk(base):
        rel = Path(current).relative_to(base)
        if len(rel.parts) >= max_depth:
            dirs[:] = []
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))

        for name in sorted(files):
            if name.lower() in ("thumbs.db", "desktop.ini") or name.startswith("~$"):
                continue
            full = Path(current) / name
            ext = full.suffix.lower()
            try:
                size = full.stat().st_size
            except Exception:
                size = 0
            parts = rel.parts
            items.append({
                "name": name,
                "path": str(full),
                "rel": str(rel / name) if rel.parts else name,
                "brand": parts[0] if len(parts) >= 1 else "",
                "kind": KIND_EXT.get(ext, "other"),
                "ext": ext,
                "size": size,
            })
            if len(items) >= max_files:
                truncated = True
                break
        if truncated:
            break
    return {"root": str(base), "items": items, "truncated": truncated}


def open_path(path: str) -> bool:
    target = Path(path)
    if not target.exists():
        return False
    try:
        os.startfile(str(target))
        return True
    except Exception:
        logger.exception("打开手册失败: %s", path)
        return False


def _tokens(text: str) -> List[str]:
    value = str(text or "").lower()
    parts = re.split(r"[^0-9a-z\u4e00-\u9fff]+", value)
    return [p for p in parts if len(p) >= 2 and p not in GENERIC]


def recommend(printers: List[Dict], drivers: List[Dict], items: List[Dict],
              limit: int = 8) -> List[Dict[str, Any]]:
    tokens = set()
    for printer in printers or []:
        if isinstance(printer, dict):
            for key in ("Name", "DriverName", "name", "driver"):
                if printer.get(key):
                    tokens.update(_tokens(printer[key]))
    for driver in drivers or []:
        if isinstance(driver, dict):
            for key in ("Name", "Manufacturer", "name"):
                if driver.get(key):
                    tokens.update(_tokens(driver[key]))
    if not tokens:
        return []

    scored = []
    for item in items:
        hay = "{} {}".format(item.get("rel", ""), item.get("name", "")).lower()
        score = sum(1 for token in tokens if token in hay)
        if score:
            scored.append((score, item))
    scored.sort(key=lambda pair: (-pair[0], pair[1].get("rel", "")))
    strong = [item for score, item in scored if score >= 2]
    weak = [item for score, item in scored]
    return (strong or weak)[:limit]


def dependencies() -> Dict[str, bool]:
    result = {}
    for label, module in (("pypdf", "pypdf"), ("pdfplumber", "pdfplumber")):
        try:
            __import__(module)
            result[label] = True
        except Exception:
            result[label] = False
    return result


def extract_pdf_text(path: str, max_pages: int = 30) -> Dict[str, Any]:
    """抽取 PDF 文本，返回 {ok, text, pages, error}。"""
    target = Path(path)
    if not target.is_file() or target.suffix.lower() != ".pdf":
        return {"ok": False, "error": "只支持 PDF 文件"}
    text = ""
    pages = 0
    errors = []
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(target))
        total = min(len(reader.pages), max(1, max_pages))
        chunks = []
        for index in range(total):
            try:
                chunks.append(reader.pages[index].extract_text() or "")
            except Exception as exc:
                errors.append("第 {} 页：{}".format(index + 1, exc))
            pages = index + 1
        text = "\n\n".join(chunks).strip()
    except Exception as exc:
        try:
            import pdfplumber
            with pdfplumber.open(str(target)) as pdf:
                chunks = []
                for index, page in enumerate(pdf.pages[:max_pages]):
                    chunks.append(page.extract_text() or "")
                    pages = index + 1
                text = "\n\n".join(chunks).strip()
        except Exception as exc2:
            return {"ok": False, "error": "PDF 解析失败：{} / {}".format(exc, exc2)}

    if not text:
        return {"ok": False, "error": "未抽取到文本，可能是扫描版 PDF，需要 OCR",
                "pages": pages, "errors": errors}
    return {"ok": True, "text": text, "pages": pages, "errors": errors,
            "truncated": pages >= max_pages}


def save_draft(filename: str, content: str) -> Optional[str]:
    try:
        DRAFT_DIR.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", Path(filename).stem)[:60]
        path = DRAFT_DIR / "{}.md".format(safe or "manual_draft")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        return str(path)
    except Exception:
        logger.exception("保存手册草稿失败")
        return None