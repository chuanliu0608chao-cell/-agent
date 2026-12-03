# -*- coding: utf-8 -*-
r"""应用日志与全局异常兜底。

日志写入数据目录下的 logs\app.log（默认 %LOCALAPPDATA%\PrinterAgent\logs，
便携模式为 exe 同级 PortableData\logs），轮转保留 5 份。
windowed 打包模式下 stderr 不可见，所有异常都应经此处落盘。
"""
from __future__ import annotations

import logging
import sys
import threading
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from core.paths import data_root

LOG_DIR = data_root() / "logs"
LOGGER_NAME = "PrinterAgent"
_LOG_FILE = "app.log"

_configured = False
_lock = threading.Lock()


def log_dir() -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    return LOG_DIR


def log_file() -> Path:
    return log_dir() / _LOG_FILE


def setup_logging(level: int = logging.INFO) -> Path:
    global _configured
    with _lock:
        folder = log_dir()
        if _configured:
            return folder
        logger = logging.getLogger(LOGGER_NAME)
        logger.setLevel(level)
        logger.propagate = False
        if not logger.handlers:
            handler = RotatingFileHandler(
                folder / _LOG_FILE,
                maxBytes=2 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter(
                "%(asctime)s [%(levelname)s] %(threadName)s %(name)s: %(message)s"))
            logger.addHandler(handler)
            if sys.stderr is not None:
                stream = logging.StreamHandler(sys.stderr)
                stream.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
                logger.addHandler(stream)
        _configured = True
        return folder


def get_logger(name: str = "") -> logging.Logger:
    setup_logging()
    return logging.getLogger("{}.{}".format(LOGGER_NAME, name) if name else LOGGER_NAME)


def log_exception(message: str, exc: Optional[BaseException] = None) -> None:
    logger = get_logger()
    if exc is None:
        logger.exception(message)
    else:
        logger.error("%s: %s", message, exc, exc_info=exc)


def _show_error_dialog(exc_value: BaseException) -> None:
    try:
        from tkinter import messagebox
        messagebox.showerror(
            "程序异常",
            "发生未处理的异常，详情已写入日志：\n{}\n\n{}".format(log_file(), exc_value),
        )
    except Exception:
        pass


def install_exception_hook(root=None) -> None:
    """接管未捕获异常，避免 windowed 模式下现场无任何痕迹。

    root 参数仅用于兼容旧调用：传入 Tk 根窗口时同时接管其回调异常。
    """
    setup_logging()

    def _hook(exc_type, exc_value, exc_tb):
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        get_logger().error("未捕获异常\n%s", text)
        _show_error_dialog(exc_value)

    sys.excepthook = _hook
    if root is not None:
        try:
            root.report_callback_exception = lambda exc, val, tb: _hook(exc, val, tb)
        except Exception:
            pass
