# -*- coding: utf-8 -*-
"""统一数据根目录：默认写本机 LOCALAPPDATA，便携模式写程序同级的 PortableData。

便携模式判定（按优先级）：
1. 环境变量 PRINTER_AGENT_HOME 指向一个可写目录（启动器会用它把 U 盘目录传给子进程）；
2. 程序所在目录存在 portable.flag 文件（U 盘版就放这一个空文件）；
3. 自动便携：程序不在系统盘（U 盘/移动盘/第二个盘）且同级可写——
   U 盘用户往往只拷一个 exe 过来，不能再要求他记着带 flag，否则配置与
   历史会留在上一台电脑的 LOCALAPPDATA 里，换机就"查不到"。

便携目录不可写时（U 盘写保护、只读盘）自动退回本机目录，并在 describe() 里把
fallback 标成 True，避免程序一启动就因为目录权限直接崩掉。

注意：本模块只依赖标准库，config / app_log / core.* 都可以安全引用，不会产生循环导入。
"""
from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict

FLAG_NAME = "portable.flag"
PORTABLE_DIR = "PortableData"
ENV_HOME = "PRINTER_AGENT_HOME"


def app_root() -> Path:
    """程序所在目录：打包后是 exe 同级目录，源码模式是项目根目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def _local_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "PrinterAgent"


def _system_drive() -> str:
    """Windows 所在盘符（形如 "C:"）。非 Windows 或读取失败时按 C: 处理。"""
    windir = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or "C:\\Windows"
    try:
        return os.path.splitdrive(str(windir))[0].upper()
    except Exception:
        return "C:"


def _auto_portable_dir(root: Path | None = None) -> Path | None:
    """自动便携目录：程序不在系统盘且同级可写时返回 PortableData。

    只认「盘符不同」，不猜目录层级：装在 C 盘（含桌面、Program Files）保持
    本机模式，装在 U 盘 / 移动硬盘 / 第二个数据盘则自动便携。
    """
    base = root if root is not None else app_root()
    try:
        drive = os.path.splitdrive(str(base))[0].upper()
    except Exception:
        return None
    if not drive or drive == _system_drive():
        return None
    return base / PORTABLE_DIR


def _writable(path: Path) -> bool:
    """真正落一次盘再删，避免 mkdir 成功但实际不可写（写保护的 U 盘）。"""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except Exception:
        return False


@lru_cache(maxsize=1)
def resolve() -> Dict[str, Any]:
    explicit = os.environ.get(ENV_HOME, "").strip()
    if explicit:
        target = Path(explicit).expanduser()
        if _writable(target):
            return {"mode": "portable", "root": str(target.resolve()),
                    "fallback": False, "reason": "环境变量 " + ENV_HOME}
        return {"mode": "local", "root": str(_local_root()), "fallback": True,
                "reason": "环境变量 " + ENV_HOME + " 指向的目录不可写"}

    flag = app_root() / FLAG_NAME
    if flag.is_file():
        target = app_root() / PORTABLE_DIR
        if _writable(target):
            return {"mode": "portable", "root": str(target.resolve()),
                    "fallback": False, "reason": "检测到 " + FLAG_NAME}
        return {"mode": "local", "root": str(_local_root()), "fallback": True,
                "reason": "便携目录不可写（U 盘写保护？）"}

    auto = _auto_portable_dir()
    if auto is not None and _writable(auto):
        return {"mode": "portable", "root": str(auto.resolve()),
                "fallback": False, "reason": "自动便携（程序不在系统盘）"}

    return {"mode": "local", "root": str(_local_root()), "fallback": False, "reason": ""}


def data_root() -> Path:
    return Path(resolve()["root"])


def runtime_root() -> Path:
    """运行时版本目录根：launcher 与更新器共用的唯一版本根。

    注意：运行时缓存始终写本机 LOCALAPPDATA（解压快、U 盘只读也能跑），
    与便携数据目录 PortableData 分开；更新器下载的 exe 也落这里。
    """
    return _local_root() / "runtime"


def is_portable() -> bool:
    return resolve()["mode"] == "portable"


def portable_home(root: Path | None = None) -> str:
    """启动器要注入给子进程的 PRINTER_AGENT_HOME（= 便携数据根）。

    仅当应启用便携模式（exe 同级有 flag，或程序在非系统盘）且目录可写时
    返回同级 PortableData；否则返回空串，由 core.paths 回落到本机目录。
    传入 root 让启动器用自己的 _exe_dir 判定（解压后的 Web exe 在
    LOCALAPPDATA，不能用它自己的路径去算）。
    """
    base = Path(root).resolve() if root is not None else app_root().resolve()
    has_flag = (base / FLAG_NAME).is_file()
    auto = _auto_portable_dir(base)
    if not has_flag and auto is None:
        return ""
    target = base / PORTABLE_DIR
    return str(target.resolve()) if _writable(target) else ""


def describe() -> Dict[str, Any]:
    info = dict(resolve())
    info[ENV_HOME.lower()] = os.environ.get(ENV_HOME, "")
    return info


def clear_cache() -> None:
    """测试或切换模式后强制重新判定。"""
    resolve.cache_clear()


def agent_home() -> Path:
    """程序根目录：便携模式为 U 盘上 exe 同级，开发模式为仓库根。

    与 app_root() 的区别：launcher 把运行时解压到 LOCALAPPDATA，此时
    app_root() 指向缓存目录；而 PRINTER_AGENT_HOME 由 launcher 在检测到
    portable.flag 时注入，指向 U 盘 exe 同级，才是用户真正的数据/资源根。
    """
    explicit = os.environ.get(ENV_HOME, "").strip()
    if explicit:
        return Path(explicit).expanduser()
    return app_root()


def software_repo_root() -> str:
    """软件库根目录，按优先级自适应盘符：

    1. 配置项 config.software_repo.root（目录存在时沿用，兼容已有 F: 用户）；
    2. agent_home()/收藏软件库（U 盘便携版场景，盘符无关）；
    3. 旧默认值 F:\\收藏软件库（历史兼容兜底）。
    """
    candidate = ""
    try:
        import config as app_config
        cfg = app_config.load_config() or {}
        section = cfg.get("software_repo")
        if isinstance(section, dict):
            candidate = str(section.get("root") or "").strip()
    except Exception:
        pass
    if candidate and os.path.isdir(candidate):
        return candidate

    portable = agent_home() / "收藏软件库"
    if portable.is_dir():
        return str(portable)

    return r"F:\收藏软件库"
