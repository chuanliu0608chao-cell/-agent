# -*- coding: utf-8 -*-
"""打印工作台内核：打印机枚举、虚拟打印机、共享、更新暂停、秀才服务、批量打印。

第三方依赖（Pillow / pywin32 / openpyxl）全部延迟导入；
未安装时只影响对应能力，不影响排障主功能。
"""
import configparser
import json
import os
import socket
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config
from app_log import get_logger
from core.collectors import run_ps
from core.elevation import run_elevated_action

logger = get_logger("print_studio")

DEFAULT_XIUCAI = r"F:\U盘\打印相关\打印软件\秀才USB打印服务器\秀才USB打印服务器.exe"
XIUCAI_PRINT_PORT = 9100
XIUCAI_FILE_PORT = 1314

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}
WORD_EXT = {".doc", ".docx", ".rtf"}
EXCEL_EXT = {".xls", ".xlsx", ".xlsm"}
PPT_EXT = {".ppt", ".pptx"}


# ------------------------------------------------------------------ 配置
def _section() -> Dict[str, Any]:
    cfg = app_config.load_config()
    section = cfg.get("print_studio")
    return section if isinstance(section, dict) else {}


def xiucai_path() -> str:
    return str(_section().get("xiucai_path") or DEFAULT_XIUCAI)


def set_xiucai_path(path: str) -> None:
    cfg = app_config.load_config()
    section = cfg.get("print_studio")
    if not isinstance(section, dict):
        section = {}
        cfg["print_studio"] = section
    section["xiucai_path"] = str(path or "").strip()
    app_config.save_config(cfg)


# ------------------------------------------------------------------ 打印机
def list_printers() -> List[Dict[str, Any]]:
    raw = run_ps(
        "Get-Printer -ErrorAction SilentlyContinue | "
        "Select-Object Name,DriverName,PortName,Shared,ShareName | "
        "ConvertTo-Json -Depth 3 -Compress"
    )
    if not raw:
        return []
    raw = raw.lstrip("\ufeff").strip()
    try:
        data = json.loads(raw)
    except Exception:
        logger.warning("解析打印机列表失败: %s", raw[:200])
        return []
    if isinstance(data, dict):
        data = [data]
    out = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        out.append({
            "name": str(item.get("Name") or ""),
            "driver": str(item.get("DriverName") or ""),
            "port": str(item.get("PortName") or ""),
            "shared": bool(item.get("Shared")),
            "share_name": str(item.get("ShareName") or ""),
        })
    return [p for p in out if p["name"]]


def enable_pdf_printer() -> Dict[str, Any]:
    return run_elevated_action("enable_pdf_printer")


def share_printer(printer: str, share: str) -> Dict[str, Any]:
    from core.toolbox import run_elevated_tool
    return run_elevated_tool("share_printer", {"printer": printer, "share": share})


def pause_windows_update(days: int = 30) -> Dict[str, Any]:
    from core.toolbox import run_elevated_tool
    return run_elevated_tool("pause_windows_update", {"days": days})


def resume_windows_update() -> Dict[str, Any]:
    from core.toolbox import run_elevated_tool
    return run_elevated_tool("resume_windows_update", {})


def open_printer_settings() -> bool:
    try:
        subprocess.Popen(["control.exe", "printers"], close_fds=True)
        return True
    except Exception:
        logger.exception("打开打印机设置失败")
        return False


def print_test_page(printer: str) -> bool:
    try:
        subprocess.Popen(["rundll32.exe", "printui.dll,PrintUIEntry", "/k", "/n", printer],
                         close_fds=True)
        return True
    except Exception:
        logger.exception("打印测试页失败")
        return False


# ------------------------------------------------------------------ 秀才服务
def _port_open(port: int, timeout: float = 0.15) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except Exception:
        return False


def _xiucai_ini() -> Dict[str, Any]:
    """解析 DConfig.ini（GBK）里的端口与服务开关，失败时回退默认值。

    该文件由秀才服务自身维护，两个 section 各有独立的「启动服务」：
    [打印服务器设置] 端口 / 启动服务，[文件服务器设置] 网站端口 / 启动服务。
    """
    ini_path = Path(xiucai_path()).with_name("DConfig.ini")
    default: Dict[str, Any] = {
        "print_port": XIUCAI_PRINT_PORT,
        "file_port": XIUCAI_FILE_PORT,
        "print_enabled": True,
        "file_enabled": False,
        "config_path": str(ini_path),
        "config_ok": False,
    }
    if not ini_path.is_file():
        return default

    parser = configparser.ConfigParser(interpolation=None)
    for encoding in ("gbk", "utf-8-sig"):
        candidate = configparser.ConfigParser(interpolation=None)
        try:
            with open(ini_path, "r", encoding=encoding) as handle:
                candidate.read_file(handle)
        except Exception:
            continue
        if candidate.sections():
            parser = candidate
            break
    if not parser.sections():
        return default

    def _get(section: str, key: str) -> str:
        try:
            return str(parser.get(section, key, fallback="")).strip()
        except Exception:
            return ""

    def _port(section: str, key: str, fallback: int) -> int:
        try:
            value = int(_get(section, key))
        except Exception:
            return fallback
        return value if 1 <= value <= 65535 else fallback

    def _switch(section: str, key: str, fallback: bool) -> bool:
        raw = _get(section, key)
        if raw == "1":
            return True
        if raw == "0":
            return False
        return fallback

    default.update({
        "print_port": _port("打印服务器设置", "端口", XIUCAI_PRINT_PORT),
        "file_port": _port("文件服务器设置", "网站端口", XIUCAI_FILE_PORT),
        "print_enabled": _switch("打印服务器设置", "启动服务", True),
        "file_enabled": _switch("文件服务器设置", "启动服务", False),
        "config_ok": True,
    })
    return default


def xiucai_status() -> Dict[str, Any]:
    path = xiucai_path()
    ini = _xiucai_ini()
    return {
        "path": path,
        "exists": os.path.isfile(path),
        "print_port": _port_open(ini["print_port"]),
        "file_port": _port_open(ini["file_port"]),
        "print_port_number": ini["print_port"],
        "file_port_number": ini["file_port"],
        "print_service_enabled": ini["print_enabled"],
        "file_service_enabled": ini["file_enabled"],
        "config_path": ini["config_path"],
        "config_ok": ini["config_ok"],
    }


def launch_xiucai() -> Dict[str, Any]:
    path = xiucai_path()
    if not os.path.isfile(path):
        return {"ok": False, "error": "秀才 USB 打印服务器不存在：{}".format(path)}
    try:
        subprocess.Popen([path], cwd=str(Path(path).parent), close_fds=True)
        logger.info("启动秀才 USB 打印服务器: %s", path)
        return {"ok": True, "message": "已启动秀才服务，打印端口 9100 / 文件端口 1314"}
    except Exception as exc:
        logger.exception("启动秀才失败")
        return {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------ 依赖
def dependencies() -> Dict[str, bool]:
    result = {}
    for label, module in (("Pillow", "PIL"), ("pywin32", "win32print"),
                          ("openpyxl", "openpyxl")):
        try:
            __import__(module)
            result[label] = True
        except Exception:
            result[label] = False
    return result


# ------------------------------------------------------------------ 批量打印
def _print_image(path: str, printer: str, copies: int) -> Dict[str, Any]:
    from PIL import Image, ImageWin
    import win32print
    import win32ui

    name = printer or win32print.GetDefaultPrinter()
    img = Image.open(path)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")

    for _ in range(max(1, copies)):
        hdc = win32ui.CreateDC()
        hdc.CreatePrinterDC(name)
        width = hdc.GetDeviceCaps(110)
        height = hdc.GetDeviceCaps(111)
        left = hdc.GetDeviceCaps(112)
        top = hdc.GetDeviceCaps(113)
        printable_w = max(1, width - left * 2)
        printable_h = max(1, height - top * 2)
        scale = min(printable_w / img.width, printable_h / img.height)
        draw_w = max(1, int(img.width * scale))
        draw_h = max(1, int(img.height * scale))
        x = left + max(0, (printable_w - draw_w) // 2)
        y = top + max(0, (printable_h - draw_h) // 2)
        dib = ImageWin.Dib(img)
        dib.draw(hdc.GetHandleOutput(), (x, y, x + draw_w, y + draw_h))
        hdc.EndDoc()
        hdc.DeleteDC()
    return {"path": path, "ok": True,
            "message": "已发送 {} 份到 {}".format(max(1, copies), name)}


def _print_office(path: str, printer: str, copies: int) -> Dict[str, Any]:
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    try:
        return _print_office_inner(path, printer, copies)
    finally:
        pythoncom.CoUninitialize()


def _print_office_inner(path: str, printer: str, copies: int) -> Dict[str, Any]:
    import win32com.client

    ext = Path(path).suffix.lower()
    count = max(1, copies)
    if ext in WORD_EXT:
        app = win32com.client.DispatchEx("Word.Application")
        try:
            app.Visible = False
            if printer:
                app.ActivePrinter = printer
            doc = app.Documents.Open(path, ReadOnly=True)
            try:
                doc.PrintOut(Copies=count)
            finally:
                doc.Close(False)
        finally:
            app.Quit()
    elif ext in EXCEL_EXT:
        app = win32com.client.DispatchEx("Excel.Application")
        try:
            app.Visible = False
            if printer:
                app.ActivePrinter = printer
            book = app.Workbooks.Open(path, ReadOnly=True)
            try:
                book.PrintOut(Copies=count)
            finally:
                book.Close(False)
        finally:
            app.Quit()
    elif ext in PPT_EXT:
        app = win32com.client.DispatchEx("PowerPoint.Application")
        try:
            if printer:
                app.ActivePrinter = printer
            pres = app.Presentations.Open(path, WithWindow=False, ReadOnly=True)
            try:
                pres.PrintOut(From=1, To=pres.Slides.Count, Copies=count)
            finally:
                pres.Close()
        finally:
            app.Quit()
    else:
        raise ValueError("不支持的 Office 格式：{}".format(ext))
    return {"path": path, "ok": True,
            "message": "已通过 Office 发送 {} 份到 {}".format(count, printer or "默认打印机")}


def _print_shell(path: str) -> Dict[str, Any]:
    os.startfile(path, "print")
    return {"path": path, "ok": True,
            "message": "已交给系统默认程序打印（使用默认打印机，份数由程序决定）"}


def _print_one(path: str, printer: str, copies: int) -> Dict[str, Any]:
    ext = Path(path).suffix.lower()
    if ext in IMAGE_EXT:
        return _print_image(path, printer, copies)
    if ext in WORD_EXT or ext in EXCEL_EXT or ext in PPT_EXT:
        return _print_office(path, printer, copies)
    return _print_shell(path)


def print_files(paths: List[str], printer: str = "", copies: int = 1) -> List[Dict[str, Any]]:
    results = []
    for path in paths:
        if not os.path.isfile(path):
            results.append({"path": path, "ok": False, "error": "文件不存在"})
            continue
        try:
            results.append(_print_one(path, printer, max(1, int(copies or 1))))
        except Exception as exc:
            logger.exception("批量打印失败: %s", path)
            results.append({"path": path, "ok": False, "error": str(exc)})
    return results