# -*- coding: utf-8 -*-
"""二维码生成（可选依赖 qrcode + Pillow）。未安装时返回 None，由 UI 显示 URL。"""
from pathlib import Path
from typing import Optional
from typing import Any, Dict, List


def available() -> bool:
    try:
        import qrcode  # noqa: F401
        return True
    except Exception:
        return False


def make_png(text: str, path: str) -> Optional[str]:
    try:
        import qrcode
        image = qrcode.make(text)
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(str(target))
        return str(target)
    except Exception:
        return None


def decoder_available() -> bool:
    """pyzbar 是否可用（识别能力依赖系统 zbar 动态库）。"""
    try:
        import pyzbar  # noqa: F401
        return True
    except Exception:
        return False


def decode_image(path: str) -> List[Dict[str, str]]:
    """识别图片中的所有二维码，返回 [{text, kind}]；依赖不可用或无结果时返回空列表。"""
    try:
        from pyzbar.pyzbar import decode as _decode
        from PIL import Image
    except Exception:
        return []
    try:
        with Image.open(path) as img:
            results = _decode(img)
    except Exception:
        return []
    out: List[Dict[str, str]] = []
    for item in results:
        try:
            data = item.data.decode("utf-8", errors="replace").strip()
        except Exception:
            data = ""
        if data:
            out.append({"text": data, "kind": str(item.type or "")})
    return out


def pdf_text_available() -> bool:
    try:
        from pypdf import PdfReader  # noqa: F401
        return True
    except Exception:
        return False


def pdf_text(path: str, max_pages: int = 0) -> Dict[str, Any]:
    """抽取 PDF 文本（逐页）。max_pages=0 表示全部；仅文本层，不做 OCR。"""
    try:
        from pypdf import PdfReader
    except Exception as exc:
        return {"ok": False, "error": "未安装 pypdf：{}".format(exc)}
    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        return {"ok": False, "error": "打开 PDF 失败：{}".format(exc)}
    encrypted = bool(reader.is_encrypted)
    pages = len(reader.pages)
    limit = int(max_pages or 0) or pages
    limit = min(limit, pages)
    parts: List[str] = []
    for index in range(limit):
        try:
            page_text = reader.pages[index].extract_text() or ""
        except Exception:
            page_text = ""
        parts.append("----- 第 {} 页 -----\n{}".format(index + 1, page_text.strip()))
    return {
        "ok": True,
        "pages": pages,
        "extracted": limit,
        "encrypted": encrypted,
        "text": "\n\n".join(parts),
    }
