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

def _ensure_user_env() -> None:
    """补全 USERPROFILE / HOMEPATH 等用户环境变量。

    pywebview 的 Windows 文件对话框直接用 os.environ['HOMEPATH'] 当初始目录
    （webview/platforms/winforms.py），而"以管理员运行"、计划任务、精简环境
    等启动方式下这个键可能不存在，会抛 KeyError: 'HOMEPATH'，用户看到的就是
    "打开文件选择框失败"。这里统一补齐，顺带修好 APPDATA / LOCALAPPDATA，
    保证便携判断与运行缓存都能落到正确位置。
    """
    import os

    try:
        profile = os.environ.get("USERPROFILE") or str(Path.home())
        os.environ["USERPROFILE"] = profile
        drive, rest = os.path.splitdrive(profile)
        if not os.environ.get("HOMEDRIVE"):
            os.environ["HOMEDRIVE"] = drive or "C:"
        if not os.environ.get("HOMEPATH"):
            os.environ["HOMEPATH"] = rest or "\\"
        if not os.environ.get("APPDATA"):
            os.environ["APPDATA"] = os.path.join(profile, "AppData", "Roaming")
        if not os.environ.get("LOCALAPPDATA"):
            os.environ["LOCALAPPDATA"] = os.path.join(profile, "AppData", "Local")
    except Exception:
        pass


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


def _sanitize_route(value: str) -> str:
    """把命令行里的路由值清洗成安全的前端 hash 片段。

    Git Bash（MSYS）会把以斜杠开头的参数当成 Unix 路径改写成
    ``C:/Program Files/Git/settings``，Windows 原生调用则不会有这个问题。
    这里统一切反斜杠、剥掉路径前缀，只保留 [A-Za-z0-9_-/] 字符，
    既修好 MSYS 下的改写，也避免把任意字符串塞进 evaluate_js。
    """
    import re

    text = str(value or "").strip().strip('"').strip("'")
    if not text:
        return ""
    text = text.replace("\\", "/")
    # 被 MSYS 改写成盘符路径时，剥掉安装前缀而不是只留最后一段
    # （/capabilities/knowledge → C:/Program Files/Git/capabilities/knowledge）
    if re.match(r"^[A-Za-z]:/", text):
        parts = [p for p in text.split("/") if p]
        if "Git" in parts:
            parts = parts[parts.index("Git") + 1:]
        elif "Program Files" in parts or "Program Files (x86)" in parts:
            parts = parts[-1:]
        else:
            parts = parts[1:]
        text = "/".join(parts)
    elif "Program Files" in text:
        text = text.rsplit("/", 1)[-1]
    text = text.strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_\-/]{1,96}", text):
        return ""
    return text


def _route_arg() -> str:
    """解析启动路由，兼容 --route settings / --route=settings 两种写法。"""
    argv = sys.argv[1:]
    raw = ""
    if "--route" in argv:
        index = argv.index("--route")
        if index + 1 < len(argv):
            raw = argv[index + 1]
    else:
        for arg in argv:
            if arg.startswith("--route="):
                raw = arg.split("=", 1)[1]
                break
    return _sanitize_route(raw)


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
    _ensure_user_env()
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
    # 无边框：去掉系统标题栏，由前端 TopBar 自带拖动区（.pywebview-drag-region）
    # 与最小化/最大化/关闭按钮；easy_drag 关掉，避免整窗可拖导致输入框、文本选择失效。
    window = webview.create_window(
        title="打印机排障 Agent",
        url=url,
        js_api=bridge,
        width=1440,
        height=900,
        min_size=(1100, 720),
        background_color="#18181B",
        text_select=True,
        frameless=True,
        easy_drag=False,
        shadow=True,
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
