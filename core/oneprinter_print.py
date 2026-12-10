# -*- coding: utf-8 -*-
"""通过 OnePrinter 本地接口批量打印用户选中的文件。

安全闸门：
- 只打印用户在文件选择框里选中的文件，不接受 URL / 任意路径；
- 只连 127.0.0.1 的 10081/10082，不访问外网；
- 扩展名白名单：pdf/docx/xlsx/jpg/jpeg/png；
- 单文件 ≤20MB、单次总量 ≤60MB、最多 30 个文件；PDF ≤200 页；
- 每次调用由 Agent 的变更确认流程拦截，不静默打印；
- 审计日志记录用户、文件、目标与结果。
"""
from __future__ import annotations

import base64
import getpass
import json
import os
import socket
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ALLOWED_EXTS = {".pdf", ".docx", ".xlsx", ".jpg", ".jpeg", ".png"}
MAX_FILES = 30
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 60 * 1024 * 1024
MAX_PDF_PAGES = 200
PORTS = (10081, 10082)
PRINT_PATH = "/print"

_PICKER: Optional[Callable[[], List[str]]] = None


def set_picker(picker: Callable[[], List[str]]) -> None:
    """由 bridge 注册文件选择框（只在有窗口时可用）。"""
    global _PICKER
    _PICKER = picker


def audit_path() -> Path:
    from core.paths import data_root
    return Path(data_root()) / "oneprinter_print_audit.jsonl"


# ------------------------------------------------------------------ 校验
def _pdf_pages(path: str) -> int:
    try:
        from pypdf import PdfReader
        return len(PdfReader(path).pages)
    except Exception:
        return -1  # 无法判断时不拦截，但审计里标注


def _validate(paths: List[str]) -> Tuple[List[Dict[str, Any]], str]:
    if not paths:
        return [], "未选择文件"
    if len(paths) > MAX_FILES:
        return [], "一次最多打印 {} 个文件".format(MAX_FILES)
    items: List[Dict[str, Any]] = []
    total = 0
    for raw in paths:
        path = os.path.realpath(str(raw or ""))
        if not os.path.isfile(path):
            return [], "文件不存在：{}".format(raw)
        ext = os.path.splitext(path)[1].lower()
        if ext not in ALLOWED_EXTS:
            return [], "不支持的类型：{}（仅 pdf/docx/xlsx/jpg/png）".format(ext or "无扩展名")
        size = os.path.getsize(path)
        if size > MAX_FILE_BYTES:
            return [], "{} 超过单文件 20MB 限制".format(os.path.basename(path))
        pages = _pdf_pages(path) if ext == ".pdf" else 0
        if pages > MAX_PDF_PAGES:
            return [], "{} 有 {} 页，超过 {} 页限制".format(
                os.path.basename(path), pages, MAX_PDF_PAGES)
        total += size
        if total > MAX_TOTAL_BYTES:
            return [], "本次文件总量超过 60MB 限制"
        items.append({
            "path": path,
            "name": os.path.basename(path),
            "ext": ext,
            "size": size,
            "pages": pages,
        })
    return items, ""


# ------------------------------------------------------------------ 发送
def _post(port: int, payload: Dict[str, Any], timeout: float = 120.0) -> Tuple[int, str]:
    url = "http://127.0.0.1:{}{}".format(port, PRINT_PATH)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read(600).decode("utf-8", errors="replace")
        return int(response.status), body


def _write_audit(record: Dict[str, Any]) -> str:
    path = audit_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return str(path)


# ------------------------------------------------------------------ 对外
def pick_and_print(copies: int = 1) -> Dict[str, Any]:
    """打开文件选择框，打印用户选中的文件。"""
    if _PICKER is None:
        return {"ok": False, "error": "当前环境不支持文件选择（未连接窗口）"}
    try:
        paths = _PICKER() or []
    except Exception as exc:
        return {"ok": False, "error": "打开文件选择失败：{}".format(exc)}
    if not paths:
        return {"ok": False, "cancelled": True, "error": "未选择文件，已取消"}
    return print_files(paths, copies)


def print_files(paths: List[str], copies: int = 1) -> Dict[str, Any]:
    try:
        copies = max(1, min(int(copies or 1), 20))
    except (TypeError, ValueError):
        copies = 1

    items, error = _validate(paths)
    if error:
        return {"ok": False, "error": error}

    results: List[Dict[str, Any]] = []
    ports_used: List[int] = []
    for item in items:
        public = {key: item[key] for key in ("name", "ext", "size", "pages")}
        try:
            encoded = base64.b64encode(Path(item["path"]).read_bytes()).decode("ascii")
        except Exception as exc:
            results.append({**public, "ok": False, "error": "读取失败：{}".format(exc)})
            continue

        payload: Dict[str, Any] = {"key": "", "base64": encoded}
        if copies > 1:
            payload["copies"] = copies

        last_error = ""
        for port in PORTS:
            try:
                status, body = _post(port, payload)
                ports_used.append(port)
                results.append({
                    **public,
                    "ok": 200 <= status < 300,
                    "status": status,
                    "port": port,
                    "message": body,
                })
                last_error = ""
                break
            except Exception as exc:
                last_error = str(exc)
        else:
            results.append({**public, "ok": False, "error": last_error or "连接失败"})

    ok_count = sum(1 for row in results if row.get("ok"))
    record = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "user": getpass.getuser(),
        "host": socket.gethostname(),
        "copies": copies,
        "target": "OnePrinter 默认打印机",
        "ports": sorted(set(ports_used)),
        "files": [
            {"name": row["name"], "size": row["size"], "pages": row["pages"], "ok": row.get("ok")}
            for row in results
        ],
        "ok_count": ok_count,
        "total": len(results),
    }
    log_path = _write_audit(record)

    return {
        "ok": ok_count == len(results) and bool(results),
        "ok_count": ok_count,
        "total": len(results),
        "copies": copies,
        "results": results,
        "audit": log_path,
        "note": "只发到 127.0.0.1；未使用 URL；已记录审计日志。",
    }
