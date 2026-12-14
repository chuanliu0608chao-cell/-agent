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
- 在客户电脑上打开时先问：安装到本机，或仅从 U 盘运行。安装只复制程序，
  不写注册表，不复制软件库。Win7/8 拒绝安装。
"""
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Callable, List, Optional

from core.paths import ENV_HOME, FLAG_NAME, PORTABLE_DIR, portable_home, runtime_root
from version import APP_VERSION

FILES = ("PrinterAgentWeb.exe", "PrinterAgentHelper.exe")
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
INSTALLED_FLAG = "installed.flag"
_WIN7_BLOCK = (
    "这台是 Windows 7 或 8。当前程序和 U 盘上的 WebView2 159 都不能用。"
    "Win7 最高只支持 WebView2 109，并且需要单独的旧版程序。"
)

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


def _field_home(exe_dir: Path) -> str:
    """程序放在 U 盘子目录时，数据仍用 U 盘根目录的 PortableData。

    这样 H:\\tools\\收藏软件库 还能被认到。U 盘多为 exFAT，不能做目录联接。
    """
    parent = exe_dir.parent
    shelf = parent / "tools" / "收藏软件库"
    try:
        if not shelf.is_dir():
            return ""
    except OSError:
        return ""
    target = parent / PORTABLE_DIR
    return str(target.resolve()) if _writable_dir(target) else ""


def _writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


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
        home = _field_home(exe_dir) or portable_home(exe_dir)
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


def install_dir() -> Path:
    """客户电脑上的安装位置。当前用户可写，不要求管理员。"""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "Programs" / "PrinterAgent"


def install_block_reason() -> str:
    """Win7/8 直接拒绝。WebView2 159 和这份 Python 3.12 程序都跑不起来。"""
    from webview2_check import _legacy_windows
    if _legacy_windows():
        return _WIN7_BLOCK
    return ""


def default_shortcut_paths() -> List[Path]:
    desktop = Path(os.environ.get("USERPROFILE") or str(Path.home())) / "Desktop"
    start = Path(os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming"))
    start = start / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    name = "打印机排障 Agent.lnk"
    return [desktop / name, start / name]


def _write_shortcut(lnk: Path, target: Path, workdir: Path) -> None:
    lnk.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        "$s = $ws.CreateShortcut($env:PA_LNK); "
        "$s.TargetPath = $env:PA_TARGET; "
        "$s.WorkingDirectory = $env:PA_WORK; "
        "$s.Save()"
    )
    env = os.environ.copy()
    env["PA_LNK"] = str(lnk)
    env["PA_TARGET"] = str(target)
    env["PA_WORK"] = str(workdir)
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        env=env,
        check=False,
        timeout=30,
    )


def install_program(
    dest: Path,
    payload: Path,
    shortcuts: Optional[List[Path]] = None,
    copy_runtime_from: Optional[Path] = None,
    shortcut_writer: Optional[Callable[[Path, Path, Path], None]] = None,
) -> Path:
    """把内嵌的 Web 和 Helper 装到客户电脑。不写 portable.flag，不复制软件库。"""
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(payload) as archive:
        for name in FILES:
            archive.extract(name, dest)
    if (dest / "portable.flag").is_file():
        (dest / "portable.flag").unlink()
    (dest / INSTALLED_FLAG).write_text(APP_VERSION, encoding="utf-8")
    if copy_runtime_from is not None and copy_runtime_from.is_dir():
        target = dest / copy_runtime_from.name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(copy_runtime_from, target)
    writer = shortcut_writer or _write_shortcut
    web = dest / "PrinterAgentWeb.exe"
    for lnk in shortcuts or []:
        writer(lnk, web, dest)
    return dest


def _launch_installed(dest: Path) -> int:
    web = dest / "PrinterAgentWeb.exe"
    env = os.environ.copy()
    env.pop(ENV_HOME, None)
    runtime = discover_webview2_runtime(dest)
    if runtime is not None and not env.get(_ENV_WV2):
        env[_ENV_WV2] = str(runtime)
    try:
        subprocess.Popen([str(web)], cwd=str(dest), env=env)
    except OSError:
        return 1
    return 0


def _ask_install_or_run() -> str:
    """返回 install、run 或 cancel。Win7/8 只允许关闭。"""
    import tkinter as tk
    from tkinter import messagebox

    blocked = install_block_reason()
    usb_runtime = discover_webview2_runtime(_exe_dir())
    try:
        from webview2_check import _system_runtime_present
        system_runtime = _system_runtime_present()
    except Exception:
        system_runtime = False

    root = tk.Tk()
    root.title("安装打印机排障 Agent")
    root.geometry("560x340")
    root.configure(bg="#18181B")
    root.resizable(False, False)
    choice = {"value": "cancel"}

    def pick(value: str) -> None:
        choice["value"] = value
        root.destroy()

    fg = "#E4E4E7"
    tk.Label(
        root, text="打印机排障 Agent {}".format(APP_VERSION),
        bg="#18181B", fg=fg, font=("Microsoft YaHei UI", 16, "bold"),
    ).pack(anchor="w", padx=28, pady=(22, 8))

    if blocked:
        tk.Label(
            root, text=blocked, bg="#18181B", fg="#FCA5A5",
            font=("Microsoft YaHei UI", 10), wraplength=500, justify="left",
        ).pack(anchor="w", padx=28)
        tk.Button(root, text="关闭", command=lambda: pick("cancel")).pack(anchor="w", padx=28, pady=24)
        root.mainloop()
        return "cancel"

    tk.Label(
        root,
        text=(
            "可以安装到这台电脑：桌面和开始菜单都能打开，拔掉 U 盘后仍可使用。\n"
            "不复制软件库。这台电脑上没有安装包时，从官网下载。\n"
            "U 盘上的 WebView2 159 只适用于 Windows 10 和 Windows 11。"
        ),
        bg="#18181B", fg="#D4D4D8", font=("Microsoft YaHei UI", 10),
        wraplength=500, justify="left",
    ).pack(anchor="w", padx=28)

    copy_var = tk.BooleanVar(value=False)
    if usb_runtime is not None and not system_runtime:
        tk.Checkbutton(
            root, text="这台电脑没有界面组件。从 U 盘复制 WebView2（大约 1 GB，离线才需要）",
            variable=copy_var, bg="#18181B", fg=fg, selectcolor="#27272A",
            activebackground="#18181B", activeforeground=fg,
            font=("Microsoft YaHei UI", 9), wraplength=500, justify="left",
        ).pack(anchor="w", padx=24, pady=(12, 0))
    elif system_runtime:
        tk.Label(
            root, text="这台电脑已经有 WebView2，安装时不用复制 U 盘上的那份。",
            bg="#18181B", fg="#A1A1AA", font=("Microsoft YaHei UI", 9),
            wraplength=500, justify="left",
        ).pack(anchor="w", padx=28, pady=(12, 0))

    status = tk.Label(root, text="", bg="#18181B", fg="#C4C4CC", font=("Microsoft YaHei UI", 9))
    status.pack(anchor="w", padx=28, pady=(16, 0))

    row = tk.Frame(root, bg="#18181B")
    row.pack(anchor="w", padx=28, pady=18)

    def do_install() -> None:
        status.configure(text="正在安装…")
        root.update_idletasks()
        try:
            runtime = usb_runtime if copy_var.get() else None
            install_program(
                install_dir(),
                _payload(),
                shortcuts=default_shortcut_paths(),
                copy_runtime_from=runtime,
            )
        except Exception as exc:
            messagebox.showerror("安装失败", str(exc))
            return
        choice["value"] = "install"
        root.destroy()

    tk.Button(row, text="安装到这台电脑", command=do_install).pack(side="left")
    tk.Button(row, text="仅从 U 盘运行", command=lambda: pick("run")).pack(side="left", padx=12)
    root.mainloop()
    return choice["value"]


def main() -> int:
    if install_block_reason():
        _ask_install_or_run()
        return 4
    choice = _ask_install_or_run()
    if choice == "run":
        return _launch()
    if choice == "install":
        return _launch_installed(install_dir())
    return 0


if __name__ == "__main__":
    sys.exit(main())
