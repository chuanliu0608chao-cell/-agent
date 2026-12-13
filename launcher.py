# -*- coding: utf-8 -*-
"""绿色单文件启动器：解压内置运行时并启动 Web 版。

设计：
- payload.zip 内嵌 Web / Helper 两个 exe；
- 首次运行显示启动画面（背景图 + 图标 + 解压进度），解压到
  %LOCALAPPDATA%\\PrinterAgent\\runtime\\<版本>；
- payload 里任一 exe 缺失、或与 payload 记录大小不一致（重打包过），
  都视为缓存失效，整目录重解压，保证拿到的永远是当前启动器对应的运行时；
- 便携模式：exe 同级存在 portable.flag 时，把 PRINTER_AGENT_HOME 指向
  同级 PortableData，数据全部落 U 盘（用户已显式设置该变量时不覆盖）；
- 不做安装、不写注册表、不建快捷方式。
"""
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Optional

from core.paths import ENV_HOME, FLAG_NAME, PORTABLE_DIR, portable_home, runtime_root
from version import APP_VERSION

FILES = ("PrinterAgentWeb.exe", "PrinterAgentHelper.exe")
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")

# WebView2 固定版运行时目录的识别：微软官方解压默认名 + 项目约定名。
# 目录名前缀（大小写不敏感），必须含 msedgewebview2.exe 才算数。
_ENV_WV2 = "PRINTER_AGENT_WEBVIEW2_RUNTIME"
_WV2_DIR_PREFIXES = (
    "microsoft.webview2.fixedversionruntime.",
    "webview2runtime",
)
_WV2_EXE = "msedgewebview2.exe"


def _exe_dir() -> Path:
    """启动器自身所在目录（便携 flag 与 assets 都在这里）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _meipass() -> Path:
    """打包内嵌资源目录（payload.zip 在这里）。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def discover_webview2_runtime(base: Path) -> Optional[Path]:
    """在 base 目录下发现固定版 WebView2 运行时目录。

    同时识别两种命名（大小写不敏感）：
      - Microsoft.WebView2.FixedVersionRuntime.<版本>.<架构>（微软官方解压默认名）
      - WebView2Runtime（项目约定名）
    只有真正含 msedgewebview2.exe 的目录才算有效，避免同名空目录被误认。
    多个候选时取版本号最高者。找不到返回 None。
    """
    try:
        children = list(base.iterdir())
    except OSError:
        return None

    candidates: List[Tuple[Tuple[int, ...], Path]] = []
    for child in children:
        if not child.is_dir():
            continue
        name = child.name.lower()
        matched = False
        version_key: Tuple[int, ...] = (-1,)
        for prefix in _WV2_DIR_PREFIXES:
            if name.startswith(prefix):
                matched = True
                # 从目录名里抽数字段作为版本键（如 159.0.4402.55.x64 -> (159,0,4402,55)）
                suffix = child.name[len(prefix):]
                numbers = re.findall(r"\d+", suffix)
                if numbers:
                    version_key = tuple(int(n) for n in numbers[:4])
                break
        if matched and (child / _WV2_EXE).is_file():
            candidates.append((version_key, child))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def child_env() -> dict:
    """传给 Web / Helper 子进程的环境变量。

    便携模式（启动器同级有 portable.flag，或程序在非系统盘自动便携）时注入
    PRINTER_AGENT_HOME，让所有数据目录跟随 U 盘；用户已显式指定该变量时不覆盖。
    同时把启动器同级的固定版 WebView2 运行时路径注入给子进程：真正的
    Web exe 被解压到 %LOCALAPPDATA% 后看不到 U 盘运行时，若不经由此处
    传递，webview2_check 会误判为"缺少运行时"而弹框退出（Win10 白屏/
    拒绝启动的根因）。用户已显式指定时同样不覆盖。
    """
    env = os.environ.copy()
    exe_dir = _exe_dir()
    if not env.get(ENV_HOME):
        home = portable_home(exe_dir)
        if home:
            env[ENV_HOME] = home
    if not env.get(_ENV_WV2):
        runtime = discover_webview2_runtime(exe_dir)
        if runtime is not None:
            env[_ENV_WV2] = str(runtime)
    return env


def _payload_dir() -> Path:
    """payload 内嵌版本对应的运行时目录（重打包/首次解压固定落这里）。"""
    return runtime_root() / APP_VERSION


def _version_key(value: str) -> tuple:
    match = _VERSION_RE.match(str(value))
    return tuple(int(x) for x in match.groups()) if match else (-1, -1, -1)


def _runtime_dir() -> Path:
    """返回应启动的运行时目录。

    只认版本 >= payload 内嵌版本的更新目录（带 .ready 且两 exe 齐全），
    取其中最高的；都不满足时回落到 payload 内嵌版本目录。这样：
    - 更新器下载的高版本能"重启生效"，无需替换 launcher 自身；
    - 历史遗留的低版本目录（如旧 4.6.0）不会被误选。
    """
    root = runtime_root()
    payload_key = _version_key(APP_VERSION)
    best_key = None
    best_dir: Optional[Path] = None
    try:
        for child in root.iterdir():
            key = _version_key(child.name)
            if not child.is_dir() or key < payload_key:
                continue
            if not (child / ".ready").is_file():
                continue
            if not all((child / name).is_file() and (child / name).stat().st_size > 0
                       for name in FILES):
                continue
            if best_key is None or key > best_key:
                best_key, best_dir = key, child
    except OSError:
        pass
    return best_dir if best_dir is not None else _payload_dir()


def _payload() -> Path:
    return _meipass() / "payload.zip"


def _payload_ready() -> bool:
    """payload 内嵌版本缓存可用：exe 都在，且大小与 payload 记录一致。

    版本号不变但 exe 重打包（内容/大小变化）时，旧缓存一律视为失效，
    避免用户拿到上一轮的旧程序。缺 .ready 标记但文件齐全时顺手补写。
    """
    target = _payload_dir()
    try:
        payload = _payload()
        if not payload.is_file():
            return False
        with zipfile.ZipFile(payload) as archive:
            for name in FILES:
                info = archive.getinfo(name)
                on_disk = target / name
                if not on_disk.is_file():
                    return False
                if on_disk.stat().st_size != info.file_size:
                    return False
    except Exception:
        return False
    marker = target / ".ready"
    if not marker.is_file():
        try:
            marker.write_text("ok", encoding="utf-8")
        except Exception:
            return False
    return True


def _runtime_ready() -> bool:
    """是否有可直接启动的运行时。

    若选中了更新的版本目录（_runtime_dir 已保证有效）直接用；
    否则回落到 payload 版本，需按 payload 校验（重打包/缺 .ready 会判失效）。
    """
    if _runtime_dir() != _payload_dir():
        return True
    return _payload_ready()


def _ensure_runtime(progress=None) -> Path:
    """把 payload 解压到内嵌版本目录，返回应启动的运行时目录。"""
    if not _payload_ready():
        target = _payload_dir()
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(_payload()) as archive:
            infos = archive.infolist()
            total = len(infos)
            for index, info in enumerate(infos, 1):
                archive.extract(info, target)
                if progress:
                    progress(index, total)
        (target / ".ready").write_text("ok", encoding="utf-8")
    return _runtime_dir()


def _show_splash_and_extract() -> Path:
    """首次运行时显示启动画面；Tk 不可用时由调用方回退无界面解压。"""
    import threading
    import time
    import tkinter as tk

    base = _meipass()
    hold = float(os.environ.get("PRINTER_AGENT_SPLASH_HOLD", "2.5"))
    started = time.time()
    root = tk.Tk()
    root.overrideredirect(True)
    root.configure(bg="#18181B")

    width, height = 720, 480
    x = max(0, (root.winfo_screenwidth() - width) // 2)
    y = max(0, (root.winfo_screenheight() - height) // 2)
    root.geometry("{}x{}+{}+{}".format(width, height, x, y))
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass

    canvas = tk.Canvas(root, width=width, height=height, highlightthickness=0,
                       bg="#18181B")
    canvas.pack()

    try:
        bg = tk.PhotoImage(file=str(base / "assets" / "splash_bg.png"))
        canvas.create_image(width // 2, height // 2, image=bg, anchor="center")
        root.image_bg = bg
    except Exception:
        pass

    try:
        icon = tk.PhotoImage(file=str(base / "assets" / "splash_icon.png"))
        icon = icon.subsample(2)
        canvas.create_image(96, 80, image=icon, anchor="center")
        root.image_icon = icon
    except Exception:
        pass

    canvas.create_text(152, 64, text="打印机排障 Agent", anchor="w",
                       fill="#E4E4E7", font=("Microsoft YaHei UI", 20, "bold"))
    canvas.create_text(152, 92, anchor="w",
                       text="v{} · 正在准备运行环境".format(APP_VERSION),
                       fill="#C4C4CC", font=("Microsoft YaHei UI", 9))

    bar_x, bar_y, bar_w, bar_h = 56, 410, 200, 8
    canvas.create_rectangle(bar_x, bar_y, bar_x + bar_w, bar_h,
                            fill="#3A3A46", outline="")
    fill = canvas.create_rectangle(bar_x, bar_y, bar_x, bar_y + bar_h,
                                   fill="#7C5CFF", outline="")
    status = canvas.create_text(56, 436, anchor="w",
                                text="正在解压运行环境…",
                                fill="#D4D4D8",
                                font=("Microsoft YaHei UI", 9))

    result = {}

    def report(done, total):
        ratio = (done / total) if total else 1
        canvas.coords(fill, bar_x, bar_y,
                      bar_x + int(bar_w * ratio), bar_y + bar_h)
        canvas.itemconfigure(status, text="正在解压 {}/{}".format(done, total))
        root.update_idletasks()

    def work():
        try:
            result["path"] = _ensure_runtime(report)
        except Exception as exc:
            result["error"] = exc
        finally:
            remain = hold - (time.time() - started)
            if remain > 0:
                time.sleep(remain)
            try:
                root.after(0, root.destroy)
            except Exception:
                pass

    threading.Thread(target=work, daemon=True).start()
    root.mainloop()

    if "error" in result:
        raise result["error"]
    return result["path"]


def _launch() -> int:
    if _runtime_ready():
        target = _runtime_dir()
    else:
        try:
            target = _show_splash_and_extract()
        except Exception:
            try:
                target = _ensure_runtime()
            except Exception:
                return 2

    web = target / "PrinterAgentWeb.exe"
    if not web.is_file():
        return 3

    try:
        process = subprocess.Popen([str(web)] + sys.argv[1:], cwd=str(target),
                                   env=child_env())
        try:
            code = process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            return 0
        return code
    except Exception:
        return 1


if __name__ == "__main__":
    sys.exit(_launch())
