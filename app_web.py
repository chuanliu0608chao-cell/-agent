# -*- coding: utf-8 -*-
"""新前端入口：pywebview + Vue3。旧入口 main.py 保持不变。"""
import os
import sys
import traceback
from pathlib import Path

import webview

from app_log import get_logger
from web_api.bridge import Bridge
from webview2_check import ensure_runtime, configure_runtime

def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


ROOT = _base_dir()
DIST = ROOT / "frontend" / "dist" / "index.html"
logger = get_logger("app_web")


def _fail(message: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("打印机排障 Agent", message)
        root.destroy()
    except Exception:
        print(message, file=sys.stderr)


def _smoke_after_start(window) -> None:
    """仅当设置 PRINTER_AGENT_SMOKE_OUT 时启用：把页面标题与首屏文本写到文件。"""
    out = os.environ.get("PRINTER_AGENT_SMOKE_OUT", "")
    if not out:
        return
    try:
        import time
        time.sleep(5)
        title = window.evaluate_js("document.title")
        text = window.evaluate_js("document.body.innerText.slice(0, 300)")
        Path(out).write_text("{}\n{}".format(title, text), encoding="utf-8")
    except Exception as exc:
        try:
            Path(out).write_text("ERROR: {}".format(exc), encoding="utf-8")
        except Exception:
            pass
    finally:
        window.destroy()


def _route_arg() -> str:
    argv = sys.argv[1:]
    if "--route" in argv:
        index = argv.index("--route")
        if index + 1 < len(argv):
            return argv[index + 1].strip().lstrip("/")
    return ""


def _after_start(window) -> None:
    route = _route_arg()
    if route:
        import time
        time.sleep(2)
        try:
            window.evaluate_js("window.location.hash = '#/{}'".format(route))
        except Exception:
            logger.warning("无法应用启动路由：%s", route)
    if os.environ.get("PRINTER_AGENT_SMOKE_OUT"):
        _smoke_after_start(window)


def main() -> int:
    dev_url = os.environ.get("PRINTER_AGENT_WEB_DEV", "").strip()
    if not dev_url and not DIST.is_file():
        _fail("未找到前端构建产物：\n{}\n\n请先在 frontend 目录执行：\n"
              "  npm install\n  npm run build".format(DIST))
        return 2

    url = dev_url or str(DIST)

    # WebView2 运行时预检：缺失时给出明确引导（下载链接 / 本地包静默安装），
    # 避免"窗口开了但全白"且客户无从排查；存在同级固定版运行时目录时
    # 将其写进 pywebview 的 WEBVIEW2_RUNTIME_PATH 优先使用。
    code = ensure_runtime()
    if code != 0:
        return code
    configure_runtime(webview.settings)

    logger.info("启动新前端：%s", url)
    bridge = Bridge()
    window = webview.create_window(
        title="打印机排障 Agent",
        url=url,
        js_api=bridge,
        width=1280,
        height=820,
        min_size=(1080, 700),
        background_color="#18181B",
        text_select=True,
    )
    bridge.attach_window(window)
    webview.start(_after_start, (window,), debug=bool(dev_url),
                  http_server=not bool(dev_url))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        _fail("启动失败：\n" + traceback.format_exc(limit=3))
        sys.exit(1)
