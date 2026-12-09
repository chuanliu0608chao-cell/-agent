# -*- coding: utf-8 -*-
"""统一数据根目录：默认写本机 LOCALAPPDATA，便携模式写程序同级的 PortableData。

便携模式判定（按优先级）：
1. 环境变量 PRINTER_AGENT_HOME 指向一个可写目录（启动器会用它把 U 盘目录传给子进程）；
2. 程序所在目录存在 portable.flag 文件（U 盘版就放这一个空文件）。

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
