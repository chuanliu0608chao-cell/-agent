# -*- coding: utf-8 -*-
r"""WebView2 运行时检测与引导（仅 Windows，入口前置调用）。

背景：Web 版界面依赖 Microsoft Edge WebView2 运行时。Win11 自带；
部分 Win7/Win10/精简系统没有——缺运行时时窗口能打开但整页全白，
客户侧无法自行定位。本模块在 import webview 之前做三件事：

1. 判定运行时是否可用（任一命中即视为可用）：
   - 环境变量 PRINTER_AGENT_WEBVIEW2_RUNTIME 指向固定版运行时目录；
   - 程序同级 WebView2Runtime 目录（固定版运行时，整目录随包分发）；
   - 系统注册表（Evergreen 运行时）或系统目录 msedgewebview2.exe；
2. 缺失且同级 WebView2\ 目录里放了对应的安装程序
   （MicrosoftEdgeWebView2RuntimeInstaller-x64.exe 引导器或
   MicrosoftEdgeWebView2Runtime*.exe 全量包）时，提供静默安装；
3. 仍缺失但客户机可联网时：自动按系统架构下载微软官方 Evergreen
   引导器（约 1.5MB，PE 头校验后才执行），静默安装后复检，实现"首次
   启动自愈"，客户无需手工装任何东西；
4. 离线且无本地包则弹对话框：官方下载链接 + 本地包放置指引。

模块只依赖标准库，可在 PyInstaller 冻结环境直接 import。
"""
from __future__ import annotations

import glob
import os
import re
import subprocess
import sys
import urllib.request

try:
    import winreg
except ImportError:  # 非 Windows 平台（开发环境）
    winreg = None
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _exe_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


DOWNLOAD_URL = "https://developer.microsoft.com/zh-cn/microsoft-edge/webview2/"
# 微软官方 Evergreen 引导器（fwlink 是微软文档里稳定的官方跳转，
# 即使 GUID 轮换也始终指向当前可用的下载文件）。
_BOOTSTRAP_URLS = {
    "x86": "https://go.microsoft.com/fwlink/p/?LinkId=1315566",
    "x64": "https://go.microsoft.com/fwlink/p/?LinkId=1315569",
    "arm64": "https://go.microsoft.com/fwlink/p/?LinkId=2049865",
}
_MIN_SIZE = 200 * 1024        # 引导器实测约 1.5MB，小于 200KB 必是错误页
_MAX_SIZE = 50 * 1024 * 1024  # 超过 50MB 视为异常下载


def _arch_token() -> str:
    """按 Windows 环境变量判断应下载的运行时架构。"""
    arch = os.environ.get("PROCESSOR_ARCHITECTURE", "").upper()
    w64 = os.environ.get("PROCESSOR_ARCHITEW6432", "").upper()
    if arch == "ARM64":
        return "arm64"
    if arch in ("AMD64", "ARM64") or w64 in ("AMD64", "ARM64"):
        return "x64"
    return "x86"


def download_online(timeout: int = 300) -> Optional[Path]:
    """下载微软官方 Evergreen 引导器到程序同级 WebView2\\ 目录。

    只有响应是合法 PE（MZ 头）且大小在合理区间时才落盘，避免把
    网络中间件返回的 HTML 错误页当安装程序执行；成功返回 exe 路径。
    """
    override = os.environ.get("PRINTER_AGENT_WV2_BOOTSTRAP_URL", "").strip()
    arch = _arch_token()
    url = override or _BOOTSTRAP_URLS[arch]
    folder = _exe_dir() / "WebView2"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except Exception:
        return None
    target = folder / "MicrosoftEdgeWebView2RuntimeInstaller-{}.exe".format(arch)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read()
        if len(data) < _MIN_SIZE or len(data) > _MAX_SIZE or data[:2] != b"MZ":
            print("[webview2] 下载内容校验失败（大小={}，PE={}），放弃在线安装".format(
                len(data), data[:2] == b"MZ"), file=sys.stderr)
            return None
        tmp = target.with_suffix(".exe.part")
        tmp.write_bytes(data)
        tmp.replace(target)
        return target
    except Exception as exc:
        print("[webview2] 在线下载失败：{}".format(exc), file=sys.stderr)
        return None


def install_online(timeout: int = 300) -> bool:
    """下载官方引导器并静默安装；安装后复检通过才返回 True。"""
    if os.environ.get("PRINTER_AGENT_NO_ONLINE_WV2", "").strip() == "1":
        return False
    installer = download_online(timeout=timeout)
    if not installer:
        return False
    print("[webview2] 已下载官方引导器，开始静默安装…", file=sys.stderr)
    try:
        completed = subprocess.run([str(installer), "/silent", "/install"],
                                   capture_output=True, timeout=600)
    except Exception as exc:
        print("[webview2] 静默安装异常：{}".format(exc), file=sys.stderr)
        return False
    if completed.returncode not in (0, 3014):  # 3014 = already installed
        print("[webview2] 静默安装返回码 {}".format(completed.returncode), file=sys.stderr)
        return False
    # 注册表/目录生效可能有短暂延迟
    import time
    time.sleep(3)
    return _system_runtime_present()
_REG_CLIENTS = (
    "SOFTWARE\\WOW6432Node\\Microsoft\\EdgeUpdate\\Clients\\{F8BFA98D-2015-4D62-A234-4E5969577C2B}",
    "SOFTWARE\\Microsoft\\EdgeUpdate\\Clients\\{F8BFA98D-2015-4D62-A234-4E5969577C2B}",
)


def _system_runtime_present() -> bool:
    """注册表 Evergreen 记录 + 常见安装目录（Win11 可能只有目录无注册表记录）。"""
    if winreg is None:
        return False
    for root in ("HKLM", "HKCU"):
        hive = winreg.HKEY_LOCAL_MACHINE if root == "HKLM" else winreg.HKEY_CURRENT_USER
        for subkey in _REG_CLIENTS:
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    winreg.QueryInfoKey(key)
                return True
            except OSError:
                pass
    for pattern in (
        r"C:\Program Files (x86)\Microsoft\EdgeWebView\Application\*\msedgewebview2.exe",
        r"C:\Program Files\Microsoft\EdgeWebView\Application\*\msedgewebview2.exe",
    ):
        if glob.glob(pattern):
            return True
    return False


# 微软固定版运行时目录的识别前缀（大小写不敏感）。
# 官方解压默认名形如 Microsoft.WebView2.FixedVersionRuntime.159.0.4402.55.x64，
# 项目约定名为 WebView2Runtime；二者都含 msedgewebview2.exe 才算有效。
_WV2_DIR_PREFIXES = (
    "microsoft.webview2.fixedversionruntime.",
    "webview2runtime",
)
_WV2_EXE = "msedgewebview2.exe"
_WIN7_MAX_RUNTIME_MAJOR = 109  # 微软：>109 的固定版运行时在 Win7/8.x 上无法启动


def runtime_major(path: Path) -> Optional[int]:
    """从运行时目录名里抽主版本号，如 ...Runtime.159.0.4402.55.x64 -> 159。

    只认 Runtime 后面紧跟的数字（避免把 WebView2 里的 2 误当版本号）；
    项目约定名 WebView2Runtime 无版本号，返回 None。
    """
    match = re.search(r"Runtime[._](\d+)", path.name, flags=re.IGNORECASE)
    return int(match.group(1)) if match else None


def _legacy_windows() -> bool:
    """是否为 Win7/8/8.1（WebView2 仅支持到 109）。非 Windows / 读取失败一律返回 False。"""
    if os.name != "nt" or winreg is None:
        return False
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
        ) as key:
            major = int(winreg.QueryValueEx(key, "CurrentMajorVersionNumber")[0])
        return major < 10
    except Exception:
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
            ) as key:
                version = str(winreg.QueryValueEx(key, "CurrentVersion")[0])
            return version.startswith("6.")
        except Exception:
            return False


def _usable_runtime(path: Path) -> bool:
    """运行时目录是否真实可用：含主程序，且在 Win7 上版本不高于 109。"""
    if not (path / _WV2_EXE).is_file():
        return False
    if _legacy_windows():
        major = runtime_major(path)
        if major is not None and major > _WIN7_MAX_RUNTIME_MAJOR:
            print(
                "[webview2] 运行时 v{} 不兼容 Win7/8.x（最高支持 109），忽略：{}".format(
                    major, path),
                file=sys.stderr,
            )
            return False
    return True


def fixed_runtime_dir() -> Optional[Path]:
    """本地固定版运行时目录：环境变量优先，其次扫描程序同级目录。

    识别两类目录名（微软默认名 + WebView2Runtime），必须含 msedgewebview2.exe；
    Win7/8.x 上会跳过版本高于 109 的运行时（否则启动必失败）。
    """
    env = os.environ.get("PRINTER_AGENT_WEBVIEW2_RUNTIME", "").strip()
    if env:
        path = Path(env).expanduser()
        if path.is_dir() and _usable_runtime(path):
            return path.resolve()
    try:
        children = list(_exe_dir().iterdir())
    except OSError:
        children = []
    candidates: List[Path] = []
    for child in children:
        if not child.is_dir():
            continue
        if child.name.lower().startswith(_WV2_DIR_PREFIXES) and _usable_runtime(child):
            candidates.append(child)
    if candidates:
        # 主版本号高者优先；无版本号（WebView2Runtime）排在最后。
        candidates.sort(key=lambda p: runtime_major(p) or 0, reverse=True)
        return candidates[0]
    return None


def local_installer() -> Optional[Path]:
    """程序同级 WebView2\\ 目录里的本地安装程序（引导器或全量运行时包）。"""
    folder = _exe_dir() / "WebView2"
    if not folder.is_dir():
        return None
    preferred = folder / "MicrosoftEdgeWebView2RuntimeInstaller-x64.exe"
    if preferred.is_file():
        return preferred
    for name in sorted(p.name for p in folder.iterdir()
                       if p.is_file() and p.name.lower().endswith(".exe")):
        if name.lower().startswith("microsoftedge"):
            return folder / name
    return None


def status() -> Dict[str, Any]:
    """运行时可用性快照：available / detail / 可选修复手段是否存在。"""
    local_runtime = fixed_runtime_dir()
    installer = local_installer()
    system = _system_runtime_present()
    if local_runtime:
        return {"available": True, "detail": "本地固定版运行时", "dir": str(local_runtime)}
    if system:
        return {"available": True, "detail": "系统已安装 WebView2 运行时"}
    if installer:
        return {"available": False, "detail": "缺少运行时，发现本地安装包：{}".format(installer)}
    return {"available": False, "detail": "缺少运行时，且未发现本地安装包"}


def install_local() -> bool:
    """静默安装同级 WebView2\\ 里的本地包；成功且复检通过才返回 True。"""
    installer = local_installer()
    if not installer:
        return False
    args = [str(installer)]
    if installer.name.endswith("Installer-x64.exe"):
        args += ["/silent", "/install"]
    else:
        args += ["/quiet", "/install"]
    try:
        completed = subprocess.run(args, capture_output=True, timeout=900)
    except Exception:
        return False
    if completed.returncode not in (0, 3014):  # 3014 = already installed
        return False
    return _system_runtime_present() or bool(fixed_runtime_dir())


def prompt_missing() -> str:
    """无运行时且无本地包（或安装失败）时的引导对话框。

    打开官方下载页（若用户同意）；无论哪种选择，调用方都会让程序退出
    由用户安装完成后手动重开，因为缺运行时时继续运行也只会白屏。
    """
    import webbrowser

    message = (
        "未检测到 Microsoft Edge WebView2 运行时，界面将无法正常显示（白屏）。\n\n"
        "任选其一：\n"
        "  1. 点击「去官网下载」，安装 Microsoft Edge WebView2 Runtime 后重开本程序；\n"
        "  2. 若有本地安装包，把它放进程序目录 WebView2\\ 子目录后重启（支持离线）；\n"
        "  3. 也可将固定版运行时整目录放到程序同级 WebView2Runtime\\ 下。\n\n"
        "（Win11 系统一般自带，无需处理；常见于 Win7/精简版 Win10。）"
    )
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo("缺少 WebView2 运行时", message)
        answer = messagebox.askyesno(
            "缺少 WebView2 运行时",
            "现在打开官方下载页吗？（本程序将退出，安装完成后请重新打开）",
            icon="info",
        )
        root.destroy()
        if answer:
            try:
                webbrowser.open(DOWNLOAD_URL)
            except Exception:
                pass
    except Exception:
        print(message, file=sys.stderr)
    return "exited"


def ensure_runtime() -> int:
    """入口调用：返回 0 表示可继续启动；1 表示应退出（用户取消）。

    非 Windows 平台无 WebView2 概念，直接放行。
    """
    if os.name != "nt":
        return 0
    info = status()
    if info["available"]:
        return 0
    if local_installer():
        print("[webview2] 发现本地安装包，开始静默安装…", file=sys.stderr)
        if install_local():
            print("[webview2] 本地安装成功", file=sys.stderr)
            return 0
        print("[webview2] 本地安装失败，转入引导对话框", file=sys.stderr)
    # 本地包缺失或安装失败：尝试在线下载官方引导器自愈（需联网）。
    if install_online():
        print("[webview2] 在线安装成功", file=sys.stderr)
        return 0
    # 全部手段失败：弹引导框后退出，由用户装好运行时再重开。
    prompt_missing()
    return 1


def configure_runtime(webview_settings: Any) -> None:
    """配置 WebView2 运行时路径，优先使用系统已安装的 Evergreen 运行时。

    背景：便携包旁边常放了一个固定版运行时（如 U 盘根目录的 159）。若系统
    本身已有 WebView2（Win10/11 自带、或已装 Evergreen），强行让 pywebview
    加载旁边那个固定版可能版本不兼容而初始化失败（E_ABORT）。因此：
      - 系统有 WebView2：清空固定版路径，走系统 Evergreen（稳定、已验证）；
      - 系统没有（典型 Win7/精简版 Win10）：才用本地固定版目录。
    """
    if _system_runtime_present():
        try:
            webview_settings["WEBVIEW2_RUNTIME_PATH"] = ""
        except Exception:
            pass
        return
    local = fixed_runtime_dir()
    if local:
        try:
            webview_settings["WEBVIEW2_RUNTIME_PATH"] = str(local)
        except Exception:
            pass
