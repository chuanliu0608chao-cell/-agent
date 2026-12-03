# -*- coding: utf-8 -*-
"""Office → PDF 转换适配层。

优先级：
1. 本机 Microsoft Office COM（如果已安装）；
2. Filee CLI（外部程序，DOCX/XLSX/PPTX 原生支持）；
3. LibreOffice headless（旧格式 DOC/XLS/PPT 兼容）。

任何转换器都失败时返回明确错误，不伪造成功。
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

import config as app_config
from app_log import get_logger

logger = get_logger("office_convert")

WORD_EXT = {".doc", ".docx", ".docm", ".dotx", ".rtf"}
EXCEL_EXT = {".xls", ".xlsx", ".xlsm", ".xlt"}
PPT_EXT = {".ppt", ".pptx", ".pptm", ".ppsx"}
OFFICE_EXT = WORD_EXT | EXCEL_EXT | PPT_EXT


def _section() -> Dict[str, Any]:
    cfg = app_config.load_config()
    section = cfg.get("converters")
    return section if isinstance(section, dict) else {}


def set_filee_path(path: str) -> None:
    cfg = app_config.load_config()
    section = cfg.get("converters")
    if not isinstance(section, dict):
        section = {}
        cfg["converters"] = section
    section["filee_path"] = str(path or "").strip()
    app_config.save_config(cfg)


def _filee_candidates():
    configured = _section().get("filee_path")
    if configured:
        yield Path(str(configured))
    for name in ("filee-cli", "filee"):
        found = shutil.which(name)
        if found:
            yield Path(found)
    for base in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles"),
                 os.environ.get("ProgramFiles(x86)")):
        if not base:
            continue
        for folder in ("Filee", "Programs\\Filee"):
            root = Path(base) / folder
            yield root / "filee-cli.exe"
            yield root / "Filee.exe"
    yield Path(__file__).resolve().parent.parent / "tools" / "Filee" / "filee-cli.exe"


def find_filee() -> str:
    for path in _filee_candidates():
        if path.is_file():
            return str(path)
    return ""


def find_soffice() -> str:
    configured = _section().get("soffice_path")
    if configured and Path(str(configured)).is_file():
        return str(configured)
    found = shutil.which("soffice")
    if found:
        return found
    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LibreOffice" / "program" / "soffice.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "LibreOffice" / "program" / "soffice.exe",
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return ""


def office_com_available() -> bool:
    try:
        import win32com.client  # noqa: F401
        return True
    except Exception:
        return False


def converters() -> Dict[str, Any]:
    return {
        "office_com": office_com_available(),
        "filee": find_filee(),
        "libreoffice": find_soffice(),
        "formats": sorted(OFFICE_EXT),
    }


def _office_com(src: Path, pdf: Path) -> bool:
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    ext = src.suffix.lower()
    app = None
    try:
        if ext in WORD_EXT:
            app = win32com.client.DispatchEx("Word.Application")
            app.Visible = False
            app.DisplayAlerts = 0
            doc = app.Documents.Open(str(src), ReadOnly=True)
            try:
                doc.ExportAsFixedFormat(str(pdf), 17)
            finally:
                doc.Close(False)
        elif ext in EXCEL_EXT:
            app = win32com.client.DispatchEx("Excel.Application")
            app.Visible = False
            app.DisplayAlerts = False
            book = app.Workbooks.Open(str(src), ReadOnly=True)
            try:
                book.ExportAsFixedFormat(0, str(pdf))
            finally:
                book.Close(False)
        elif ext in PPT_EXT:
            app = win32com.client.DispatchEx("PowerPoint.Application")
            pres = app.Presentations.Open(str(src), WithWindow=False, ReadOnly=True)
            try:
                pres.SaveAs(str(pdf), 32)
            finally:
                pres.Close()
        else:
            return False
        return pdf.is_file()
    except Exception:
        logger.exception("Office COM 转 PDF 失败: %s", src)
        return False
    finally:
        if app is not None:
            try:
                app.Quit()
            except Exception:
                pass
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def _filee_convert(exe: str, src: Path, outdir: Path) -> Optional[Path]:
    try:
        result = subprocess.run(
            [exe, "convert", str(src), "--to", "pdf", "-o", str(outdir)],
            capture_output=True, text=True, timeout=180,
            creationflags=0x08000000,
        )
        logger.info("Filee 退出码 %s: %s", result.returncode, (result.stderr or "")[:200])
    except Exception:
        logger.exception("Filee 转 PDF 失败")
        return None
    pdf = outdir / (src.stem + ".pdf")
    return pdf if pdf.is_file() else None


def _libreoffice_convert(exe: str, src: Path, outdir: Path) -> Optional[Path]:
    try:
        subprocess.run(
            [exe, "--headless", "--convert-to", "pdf", "--outdir", str(outdir), str(src)],
            capture_output=True, text=True, timeout=180,
            creationflags=0x08000000,
        )
    except Exception:
        logger.exception("LibreOffice 转 PDF 失败")
        return None
    pdf = outdir / (src.stem + ".pdf")
    return pdf if pdf.is_file() else None


def convert_to_pdf(path: str, outdir: str = "") -> Dict[str, Any]:
    src = Path(path)
    if not src.is_file():
        return {"ok": False, "error": "文件不存在：{}".format(path)}
    if src.suffix.lower() not in OFFICE_EXT:
        return {"ok": False, "error": "不支持的 Office 格式：{}".format(src.suffix)}

    target_dir = Path(outdir) if outdir else Path(tempfile.mkdtemp(prefix="pa_office_"))
    target_dir.mkdir(parents=True, exist_ok=True)
    pdf = target_dir / (src.stem + ".pdf")

    errors = []
    if office_com_available():
        if _office_com(src, pdf):
            return {"ok": True, "path": str(pdf), "converter": "Office COM"}
        errors.append("Office COM 失败")

    filee = find_filee()
    if filee:
        result = _filee_convert(filee, src, target_dir)
        if result:
            return {"ok": True, "path": str(result), "converter": "Filee"}
        errors.append("Filee 转换失败")

    soffice = find_soffice()
    if soffice:
        result = _libreoffice_convert(soffice, src, target_dir)
        if result:
            return {"ok": True, "path": str(result), "converter": "LibreOffice"}
        errors.append("LibreOffice 转换失败")

    if not errors:
        return {"ok": False, "error": "未检测到 Office COM / Filee / LibreOffice，无法转换"}
    return {"ok": False, "error": "；".join(errors)}