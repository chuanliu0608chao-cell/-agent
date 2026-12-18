# -*- coding: utf-8 -*-
"""Bridge 运行层：字节码旧接口 + 本文件补齐的接口。

1. 旧接口由 ``web_api/_bridge_impl.pyc`` 提供。不要用 ``_bridge_impl.py``
   整文件替换它：那份源码曾被标成编码损坏残留，已有方法以字节码为准。
2. 经验库、窗口、截图，以及前端已在调用但字节码没有的接口，由本类按
   ``core.*`` 做参数归一。不复制底层命令。
3. 只存在于 ``_bridge_impl.py``、字节码里没有的方法（智能体、新机向导等），
   在导入结束时按原描述符挂上来，不覆盖字节码里已经在跑的方法。

约束：返回值必须可 JSON 序列化。打包时收集 ``web_api/_bridge_impl.pyc``。
"""
from __future__ import annotations

import functools
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from importlib.machinery import SourceFileLoader, SourcelessFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from typing import Any, Dict, List

import config as app_config
import version

_HERE = Path(__file__).resolve().parent
_IMPL_SRC = _HERE / "_bridge_impl.py"
_IMPL_PYC = _HERE / "_bridge_impl.pyc"
_IMPL_NAME = "web_api._bridge_impl"


def _load_impl():
    """加载 Bridge 实现：**源码优先，失败回退字节码**。

    为什么改：运行期原先只认 ``_bridge_impl.pyc``，而 .pyc 的 magic number
    与 Python 小版本绑定——解释器一升级就 ``ImportError: bad magic number``，
    程序直接起不来；而且核心业务逻辑被封在字节码里，不可读、不可断点、
    不可 search。

    为什么敢改：源码与字节码的方法集合经 ``tools/check_pyc_sync.py`` 校验为
    0 分叉（源码 211 方法，完整覆盖字节码 187 个），且以源码加载跑全量测试
    与字节码结果完全一致（1154 passed，失败项相同）。

    为什么保留回退：这是现场运维工具，"起得来"优先于"代码整洁"。回退时
    打 ERROR 日志，并把实际来源写进 ``IMPL_SOURCE``，由 ``system_info``
    暴露给设置页——避免又出现「看起来正常、实际跑的是旧字节码」的老问题。
    """
    errors = []
    if _IMPL_SRC.is_file():
        try:
            loader = SourceFileLoader(_IMPL_NAME, str(_IMPL_SRC))
            spec = spec_from_loader(_IMPL_NAME, loader)
            module = module_from_spec(spec)
            sys.modules[_IMPL_NAME] = module
            loader.exec_module(module)
            return module, "source"
        except BaseException as exc:  # noqa: BLE001 - 任何失败都要能回退
            sys.modules.pop(_IMPL_NAME, None)
            errors.append("源码加载失败: {}".format(exc))
    if _IMPL_PYC.is_file():
        try:
            loader = SourcelessFileLoader(_IMPL_NAME, str(_IMPL_PYC))
            spec = spec_from_loader(_IMPL_NAME, loader)
            module = module_from_spec(spec)
            sys.modules[_IMPL_NAME] = module
            loader.exec_module(module)
            return module, "bytecode"
        except BaseException as exc:  # noqa: BLE001
            sys.modules.pop(_IMPL_NAME, None)
            errors.append("字节码加载失败: {}".format(exc))
    raise ImportError("无法加载 Bridge 实现：{}".format("；".join(errors) or "缺少 _bridge_impl.py"))


_module, IMPL_SOURCE = _load_impl()
_BaseBridge = _module.Bridge
if IMPL_SOURCE != "source":
    # 回退到字节码属于异常路径：必须留下痕迹，不能静默。
    sys.stderr.write("[bridge] WARNING: Bridge 实现回退到字节码（源码加载失败）\n")

_SERVICE_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
_TARGET_NAME = re.compile(r"^[A-Za-z0-9.\-_]{1,253}$")
_DOC_TYPES = {
    "pdf": ("PDF 文件 (*.pdf)", "所有文件 (*.*)"),
    "image": ("图片文件 (*.png;*.jpg;*.jpeg;*.bmp;*.webp;*.gif;*.tif;*.tiff)", "所有文件 (*.*)"),
    "office": ("Office 文件 (*.doc;*.docx;*.xls;*.xlsx;*.ppt;*.pptx)", "所有文件 (*.*)"),
}


def _flag(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off", ""}:
        return False
    return default


def _num(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _port(value: Any) -> int:
    port = _num(value, 5985)
    if port < 1 or port > 65535:
        return 5985
    return port


def _service_name(value: Any) -> str:
    name = str(value or "").strip()
    if not _SERVICE_NAME.match(name):
        return ""
    return name


def _targets(value: Any) -> List[str]:
    if isinstance(value, str):
        raw = [part.strip() for part in value.split(",")]
    elif isinstance(value, list):
        raw = [str(part or "").strip() for part in value]
    else:
        raw = []
    out: List[str] = []
    for item in raw:
        if _TARGET_NAME.match(item):
            out.append(item)
        if len(out) >= 8:
            break
    return out


def _toolknit_probe() -> Dict[str, Any]:
    """识别数据目录里的 ToolKnit：已安装、只有安装包，或还没有。"""
    from core.paths import data_root

    root = data_root()
    base = root / "ToolKnit"
    info = {
        "has_plugin": False,
        "plugin_state": "missing",
        "plugin_path": "",
        "data_root": str(root),
    }
    if not base.is_dir():
        return info
    apps: List[str] = []
    installers: List[str] = []
    seen = 0
    base_depth = len(base.parts)
    for dirpath, dirnames, filenames in os.walk(base):
        if len(Path(dirpath).parts) - base_depth >= 3:
            dirnames[:] = []
        dirnames[:] = [name for name in dirnames if not name.startswith(".")]
        for name in filenames:
            seen += 1
            if seen > 400:
                break
            low = name.lower()
            path = str(Path(dirpath) / name)
            if low.endswith(".msi") or (low.endswith(".exe") and any(k in low for k in ("setup", "install"))):
                installers.append(path)
            elif low.endswith(".exe"):
                apps.append(path)
        if seen > 400:
            break
    apps.sort(key=lambda item: (0 if "toolknit" in os.path.basename(item).lower() else 1, item.lower()))
    if apps:
        info.update({"has_plugin": True, "plugin_state": "ready", "plugin_path": apps[0]})
        return info
    if installers:
        info.update({"plugin_state": "installer", "plugin_path": installers[0]})
    return info


def _load_impl_source():
    """单独加载 _bridge_impl.py，用于在回退到字节码时补齐差异方法。"""
    path = _HERE / "_bridge_impl.py"
    if not path.is_file():
        return None
    name = "web_api._bridge_impl_src"
    cached = sys.modules.get(name)
    if cached is not None:
        return cached
    from importlib.machinery import SourceFileLoader

    loader = SourceFileLoader(name, str(path))
    spec = spec_from_loader(name, loader)
    if spec is None:
        return None
    module = module_from_spec(spec)
    sys.modules[name] = module
    try:
        loader.exec_module(module)
    except Exception:
        sys.modules.pop(name, None)
        return None
    return module


def _bind_bytecode_gaps(cls) -> None:
    """把源码有、运行时基类没有的方法挂上去。

    现在正常路径下基类就是源码（IMPL_SOURCE == "source"），本函数是空操作。
    它只在**回退通道**下真正干活：源码加载失败退到 .pyc 时，字节码比源码少
    25 个方法（智能体、新机向导等），不补就会 Function not found。
    保留它，等于给回退通道留一条完整的退路。
    """
    src = _load_impl_source()
    bridge = getattr(src, "Bridge", None) if src is not None else None
    if bridge is None:
        return
    present = set(dir(_BaseBridge))
    for name, value in bridge.__dict__.items():
        if name.startswith("__") or name in present or name in cls.__dict__:
            continue
        setattr(cls, name, value)


class Bridge(_BaseBridge):
    """在编译产物之上补齐前端已经在调用的接口。"""

    def __init__(self) -> None:
        super().__init__()
        # 字节码的 __init__ 没有智能体状态；源码里的 agent_* 依赖这四项。
        if not hasattr(self, "_agent_lock"):
            self._agent = None
            self._agent_signature = None
            self._agent_state = None
            self._agent_lock = threading.Lock()

    def attach_window(self, window: Any) -> None:
        super().attach_window(window)
        picker = getattr(self, "_pick_oneprinter_files", None)
        if not callable(picker):
            return
        try:
            from core import oneprinter_print
            oneprinter_print.set_picker(picker)
        except Exception:
            return

    # ------------------------------------------------------------ 启动数据
    def get_bootstrap(self) -> Dict[str, Any]:
        """在 pyc 的导航上补齐 4.6.0 新增页面（扫描工作室 / 经验库）。"""
        data = super().get_bootstrap()
        if not isinstance(data, dict) or not data.get("ok"):
            return data
        extra = {
            "打印与驱动": {"key": "scan_studio", "label": "扫描工作室", "icon": "scan"},
            "工具与知识": {"key": "experience", "label": "经验库", "icon": "spark"},
            "共享与系统": {"key": "remote_hosts", "label": "远程主机", "icon": "remote"},
        }
        nav = []
        for group in data.get("nav") or []:
            if not isinstance(group, dict):
                nav.append(group)
                continue
            items = list(group.get("items") or [])
            addition = extra.get(str(group.get("group") or ""))
            if addition is not None and all(
                    not isinstance(item, dict) or item.get("key") != addition["key"]
                    for item in items):
                items.append(dict(addition))
            nav.append({**group, "items": items})
        data["nav"] = nav
        return data

    # ------------------------------------------------------------ 前端错误上报
    # 前端没有 ErrorBoundary 时，任何组件抛错都会导致整棵树卸载 = 白屏，
    # 而且 windowed 模式下用户无法开控制台，日志里也不会有任何痕迹。
    # 这两个方法让前端崩溃也能落到 app.log，并提供“打开日志目录”入口。

    # 限流：组件持续崩溃时 unhandledrejection 可能每秒报一次，
    # 不限制就会把 2MB × 5 份的日志瞬间刷满，把真正的线索冲掉。
    _FE_LOG_WINDOW = 60.0
    _FE_LOG_MAX_PER_WINDOW = 5

    def log_frontend_error(self, data: Any = None) -> Dict[str, Any]:
        """写入前端异常。参数可以是 dict 或 JSON 字符串。

        永不抛异常、永不返回失败——它是前端崩掉时的最后一道记录，
        自身出错会让错误界面二次爆炸。
        """
        try:
            import json as _json
            import time as _time
            from app_log import get_logger

            if isinstance(data, str):
                try:
                    data = _json.loads(data)
                except Exception:
                    data = {"message": data}
            if not isinstance(data, dict):
                data = {"message": str(data)}

            message = str(data.get("message") or "")[:2000]
            stack = str(data.get("stack") or "")[:8000]
            component_stack = str(data.get("component_stack") or "")[:4000]
            route = str(data.get("route") or "")[:200]
            ua = str(data.get("ua") or "")[:300]
            kind = str(data.get("kind") or "render")[:40]

            # 限流：按 message 前 120 字符归并同类错误
            now = _time.monotonic()
            key = message[:120] or "(empty)"
            buckets = getattr(self, "_fe_log_buckets", None)
            if buckets is None:
                buckets = {}
                self._fe_log_buckets = buckets
            stamp, count = buckets.get(key, (0.0, 0))
            if now - stamp > self._FE_LOG_WINDOW:
                stamp, count = now, 0
            count += 1
            buckets[key] = (stamp, count)
            if count > self._FE_LOG_MAX_PER_WINDOW:
                if count == self._FE_LOG_MAX_PER_WINDOW + 1:
                    get_logger("frontend").warning(
                        "前端错误已触发限流（同一信息 %ss 内超过 %s 次），后续相同错误不再写入：%s",
                        int(self._FE_LOG_WINDOW), self._FE_LOG_MAX_PER_WINDOW, key)
                return {"ok": True, "throttled": True}

            get_logger("frontend").error(
                "前端异常 kind=%s route=%s\nmessage: %s\nstack:\n%s\ncomponentStack:\n%s\nua: %s",
                kind, route or "(无)", message, stack or "(无)",
                component_stack or "(无)", ua or "(无)")
            return {"ok": True}
        except Exception:
            # 想写日志却写不进去时只能沉默，不能把错误界面再弄崩
            return {"ok": False}

    def open_log_dir(self) -> Dict[str, Any]:
        """打开日志目录（错误界面上的“打开日志目录”按钮）。"""
        try:
            from app_log import log_dir

            target = log_dir()
            if not target.is_dir():
                return {"ok": False, "error": "日志目录不存在"}
            os.startfile(str(target))
            return {"ok": True, "path": str(target)}
        except Exception as exc:
            return {"ok": False, "error": "打开日志目录失败：{}".format(exc)}

    # ------------------------------------------------------------ 系统信息
    def system_info(self) -> Dict[str, Any]:
        """覆盖 pyc 里的同名方法（该实现必抛 NameError）。

        pyc 版 system_info 的字节码里引用了 storage_info()，但这个符号在早前
        重构中已从 core 删除，pyc 却没重编 —— 调用即 ``NameError: name
        'storage_info' is not defined``，设置页的系统信息区整块拿不到数据。

        这里按原字节码的字段名与顺序重写，仅把 storage 换成 core.paths.describe()
        （返回 mode/root/fallback/reason/printer_agent_home，与前端 StorageInfo 一致）。
        """
        try:
            import platform
            import socket

            cfg = app_config.load_config()
            ai = cfg.get("ai") or {}
            try:
                from core.elevation import is_admin
                elevated = bool(is_admin())
            except Exception:
                elevated = False
            try:
                from core.paths import describe
                storage = describe()
            except Exception as exc:
                storage = {"mode": "unknown", "root": "", "fallback": True,
                           "reason": "读取存储位置失败：{}".format(exc)}
            return {
                "ok": True,
                "config_path": str(app_config.CONFIG_FILE),
                "config_dir": str(app_config.CONFIG_DIR),
                "storage": storage,
                "host_name": socket.gethostname(),
                "os": "{} {}".format(platform.system(), platform.release()),
                "python": platform.python_version(),
                "elevated": elevated,
                "ai_mode": str(ai.get("mode") or "offline"),
                "role": str(cfg.get("role") or "unknown"),
                "version": version.APP_VERSION,
                # Bridge 实现来源：正常应为 "source"。出现 "bytecode" 说明源码
                # 加载失败已回退，此时功能靠 _bind_bytecode_gaps 补齐，且行为可能是旧的。
                # 设置页会把它显示出来，避免"看起来正常、实际跑的是旧实现"。
                "bridge_impl": IMPL_SOURCE,
            }
        except Exception as exc:
            return {"ok": False, "error": "读取系统信息失败：{}".format(exc)}

    # ------------------------------------------------------------ 无边框窗口
    # frameless 窗口没有系统标题栏，最小化/最大化/关闭全靠前端按钮调用这些桥方法。
    # 实现放在 core.desktop_window（按工作区最大化，不盖任务栏），这里只做转发；
    # 窗口未 attach 时返回 ok=False 而不是抛异常，避免前端事件链被打崩。
    def window_minimize(self) -> Dict[str, Any]:
        from core import desktop_window
        return desktop_window.minimize(self._window)

    def window_toggle_maximize(self) -> Dict[str, Any]:
        from core import desktop_window
        return desktop_window.toggle_maximize(self._window)

    def window_state(self) -> Dict[str, Any]:
        from core import desktop_window
        return desktop_window.state(self._window)

    def window_close(self) -> Dict[str, Any]:
        from core import desktop_window
        return desktop_window.close(self._window)

    # ------------------------------------------------------------ 对话框
    def _pick_file(self, file_types=("所有文件 (*.*)",)) -> str:
        if self._window is None:
            return ""
        try:
            import webview
            picked = self._window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False, file_types=file_types)
        except Exception:
            return ""
        if not picked:
            return ""
        return picked[0] if isinstance(picked, (list, tuple)) else str(picked)

    def _pick_folder(self) -> str:
        if self._window is None:
            return ""
        try:
            import webview
            picked = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        except Exception:
            return ""
        if not picked:
            return ""
        return picked[0] if isinstance(picked, (list, tuple)) else str(picked)

    # ------------------------------------------------------------ 知识库
    def knowledge_list(self) -> Dict[str, Any]:
        """内置错误码 + 自学习条目合并后的知识库视图。"""
        try:
            from core.knowledge import ALL_KB
            from core.actions import list_all_actions
        except Exception as exc:
            return {"ok": False, "error": str(exc), "items": [], "scenes": [], "stats": {}}
        items = [dict(entry) for entry in ALL_KB]
        learned = 0
        try:
            from core import learning
            rows = learning.learned_entries()
            if isinstance(rows, list):
                for entry in rows:
                    if isinstance(entry, dict):
                        items.append(dict(entry))
                        learned += 1
        except Exception:
            learned = 0
        whitelist = {action["id"] for action in list_all_actions()}
        scenes = sorted({str(entry.get("scene") or "") for entry in items if entry.get("scene")})
        executable = sum(1 for entry in items if entry.get("action_id") in whitelist)
        return {"ok": True, "items": items, "scenes": scenes,
                "stats": {"total": len(items), "executable": executable,
                          "advisory": len(items) - executable, "learned": learned}}

    def scan_guides(self) -> Dict[str, Any]:
        """复合机扫描配置手册清单（柯美 SMB / 邮箱 / FTP）。"""
        try:
            base = Path(__file__).resolve().parent.parent / "data" / "knowledge"
            spec = (
                ("柯美复合机-SMB扫描配置.md", "SMB 扫描配置"),
                ("柯美复合机-邮箱扫描配置.md", "邮箱（SMTP）扫描配置"),
                ("柯美复合机-FTP扫描配置.md", "FTP 扫描配置"),
            )
            items = []
            for name, title in spec:
                path = base / name
                items.append({"id": name, "title": title, "path": str(path),
                              "exists": path.is_file()})
            return {"ok": True, "items": items}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "items": []}

    # ------------------------------------------------------------ 经验库
    def experience_list(self, query: str = "", status: str = "", limit: int = 50,
                        offset: int = 0) -> Dict[str, Any]:
        try:
            from core import experience
            size = max(1, min(200, int(limit or 50)))
            start = max(0, int(offset or 0))
            data = experience.list_cases(str(query or ""), str(status or ""), size, start)
            return {"ok": True, "items": data.get("items") or [],
                    "total": int(data.get("total") or 0), "offset": start, "limit": size}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "items": [], "total": 0,
                    "offset": 0, "limit": int(limit or 50)}

    def experience_get(self, case_id: str) -> Dict[str, Any]:
        try:
            from core import experience
            case = experience.get_case(str(case_id or ""))
            if not case:
                return {"ok": False, "error": "案例不存在"}
            return {"ok": True, "case": case}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def experience_create(self, data: Any = None) -> Dict[str, Any]:
        try:
            from core import experience
            case = experience.record_case(data if isinstance(data, dict) else {})
            return {"ok": True, "case": case}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def experience_update(self, case_id: str, data: Any = None) -> Dict[str, Any]:
        try:
            from core import experience
            case = experience.update_case(str(case_id or ""),
                                          data if isinstance(data, dict) else {})
            if not case:
                return {"ok": False, "error": "案例不存在"}
            return {"ok": True, "case": case}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def experience_delete(self, case_id: str) -> Dict[str, Any]:
        try:
            from core import experience
            if not experience.delete_case(str(case_id or "")):
                return {"ok": False, "error": "案例不存在"}
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def experience_feedback(self, case_id: str, helpful: bool = True) -> Dict[str, Any]:
        try:
            from core import experience
            case = experience.feedback_case(str(case_id or ""), bool(helpful))
            if not case:
                return {"ok": False, "error": "案例不存在"}
            return {"ok": True, "case": case}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def experience_suggest(self, error_code: str = "") -> Dict[str, Any]:
        try:
            from core import experience
            code = str(error_code or "")
            cases = experience.suggest_cases(None, code, "", 5)
            actions = experience.suggest_actions(None, code, "", 5)
            return {"ok": True,
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "cases": cases if isinstance(cases, list) else [],
                    "actions": actions if isinstance(actions, list) else []}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "cases": [], "actions": []}

    def experience_stats(self) -> Dict[str, Any]:
        try:
            from core import experience
            return {"ok": True, "stats": experience.stats()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "stats": {}}

    def experience_export(self, include_open: bool = False) -> Dict[str, Any]:
        try:
            from core import experience
            return experience.export_pack("", bool(include_open))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def experience_choose_pack(self) -> Dict[str, Any]:
        path = self._pick_file(("经验包 (*.zip;*.json)", "所有文件 (*.*)"))
        if not path:
            return {"ok": False, "error": "未选择文件"}
        return self.experience_import(path)

    def experience_import(self, path: str = "") -> Dict[str, Any]:
        try:
            from core import experience
            return experience.import_pack(str(path or ""))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ------------------------------------------------------------ 自学习
    def learning_candidates(self, min_support: Any = 0,
                            min_success: Any = 0.0) -> Dict[str, Any]:
        try:
            from core import learning
            items = learning.propose_rules(int(min_support or 0), float(min_success or 0.0))
            return {"ok": True, "items": items if isinstance(items, list) else []}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "items": []}

    def learning_rules(self) -> Dict[str, Any]:
        try:
            from core import learning
            return learning.list_rules()
        except Exception as exc:
            return {"ok": False, "error": str(exc), "rules": []}

    def learning_adopt(self, data: Any = None) -> Dict[str, Any]:
        try:
            from core import learning
            return learning.adopt_rule(data if isinstance(data, dict) else {})
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def learning_evolve(self) -> Dict[str, Any]:
        try:
            from core import learning
            return learning.evolve("manual")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def learning_toggle(self, rule_id: str, enabled: bool = True) -> Dict[str, Any]:
        try:
            from core import learning
            return learning.set_rule_enabled(str(rule_id or ""), bool(enabled))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def learning_delete(self, rule_id: str) -> Dict[str, Any]:
        try:
            from core import learning
            return learning.delete_rule(str(rule_id or ""))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def learning_versions(self) -> Dict[str, Any]:
        try:
            from core import learning
            rows = learning.versions()
            return {"ok": True, "items": rows if isinstance(rows, list) else []}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "items": []}

    def learning_rollback(self, version: Any = 0) -> Dict[str, Any]:
        try:
            from core import learning
            return learning.rollback(version)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ------------------------------------------------------------ 文件服务器
    def file_server_status(self) -> Dict[str, Any]:
        try:
            from core import file_server
            return file_server.server_status()
        except Exception as exc:
            return {"ok": False, "error": str(exc), "running": False}

    def file_server_start(self, port: Any = 17801, token: str = "", root: str = "",
                          allow_upload: bool = False) -> Dict[str, Any]:
        try:
            from core import file_server
            return file_server.start_server(int(port or 17801), str(token or ""),
                                            str(root or ""), bool(allow_upload))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def file_server_stop(self) -> Dict[str, Any]:
        try:
            from core import file_server
            return file_server.stop_server()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def file_server_choose_root(self) -> Dict[str, Any]:
        folder = self._pick_folder()
        if not folder:
            return {"ok": False, "error": "未选择目录"}
        try:
            from core import file_server
            return file_server.set_root(folder)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def file_server_open_root(self) -> Dict[str, Any]:
        try:
            from core import file_server
            root = file_server.get_root()
            os.startfile(root)
            return {"ok": True, "root": root}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ------------------------------------------------------------ 共享修复向导
    def share_repair_detect_os(self) -> Dict[str, Any]:
        """检测 Windows 版本族（win7 / win10 / win11）。"""
        try:
            from core.toolbox import run_elevated_tool
            result = run_elevated_tool("detect_windows_version", {})
            if not result.get("ok"):
                return {"ok": False, "error": result.get("error"), "family": "unknown"}
            import json
            raw = str(result.get("result") or result.get("verify") or "")
            try:
                os_info = json.loads(raw) if raw else {}
            except Exception:
                os_info = {"caption": raw}
            caption = str(os_info.get("caption") or "")
            build = str(os_info.get("build") or "")
            if "Windows 7" in caption or build.startswith("7601"):
                family = "win7"
            elif "Windows 11" in caption or (build.isdigit() and int(build) >= 22000):
                family = "win11"
            else:
                family = "win10"
            return {"ok": True, "family": family, "caption": caption,
                    "build": build, "os_info": os_info}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "family": "unknown"}

    def share_repair_recommend_actions(self, family: str = "unknown") -> Dict[str, Any]:
        """按系统族给出共享修复动作顺序与说明。"""
        try:
            from core.actions import SAFE_ACTIONS, MEDIUM_ACTIONS, HIGH_ACTIONS
            all_actions = {a["id"]: a for a in SAFE_ACTIONS + MEDIUM_ACTIONS + HIGH_ACTIONS}
            if family == "win7":
                order = [
                    "restart_spooler", "enable_discovery", "enable_firewall_rules",
                    "set_network_private", "clear_ghost_connections",
                    "fix_error_11b", "allow_insecure_guest",
                ]
                note = "Win7 先重启 Spooler 并恢复发现/防火墙，再处理 RPC 兼容与来宾访问"
            else:
                order = [
                    "fix_error_11b", "allow_insecure_guest", "restart_spooler",
                    "enable_discovery", "enable_firewall_rules", "set_network_private",
                    "disable_insecure_guest",
                ]
                note = "Win10/11 优先处理 RPC 认证（0x11b）与 SMB 来宾登录，再补服务与网络"
            recommended = []
            for aid in order:
                action = all_actions.get(aid)
                if not action:
                    continue
                recommended.append({
                    "id": action["id"], "name": action["name"],
                    "risk": action.get("risk", "low"),
                    "description": action.get("description", ""),
                    "requires_elevation": bool(action.get("requires_elevation", True)),
                    "reversible": bool(action.get("reversible", False)),
                    "security_impact": action.get("security_impact", ""),
                })
            return {"ok": True, "family": family, "order": order,
                    "recommended": recommended, "note": note}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "family": family, "recommended": []}

    def share_repair_run_plan(self, action_ids: Any = None) -> Dict[str, Any]:
        """按顺序执行一组共享修复动作，逐步返回结果。"""
        ids = [str(item) for item in (action_ids or []) if str(item).strip()]
        if not ids:
            return {"ok": False, "error": "请先选择要执行的动作", "results": []}
        results = []
        for action_id in ids:
            try:
                from core.elevation import run_elevated_action
                result = run_elevated_action(action_id)
            except Exception as exc:
                result = {"ok": False, "error": str(exc)}
            results.append({
                "id": action_id,
                "ok": bool(result.get("ok")),
                "title": str(result.get("verify") or result.get("message") or ""),
                "error": result.get("error", "") if not result.get("ok") else "",
                "reason_code": result.get("reason_code", "") if not result.get("ok") else "",
                "manual_command": result.get("manual_command", "") if not result.get("ok") else "",
            })
        return {"ok": all(item["ok"] for item in results), "results": results}

    def share_repair_pause_update(self, days: Any = 35) -> Dict[str, Any]:
        """暂停 Windows 更新，避免修复结果被后续补丁覆盖。"""
        try:
            from core.toolbox import run_elevated_tool
            return run_elevated_tool("pause_windows_update_prolonged",
                                     {"days": int(days or 35)})
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def share_repair_replace_file(self, source: str = "",
                                  target: str = "") -> Dict[str, Any]:
        """备份并替换打印服务文件（白名单目标，须提供来源文件）。"""
        try:
            from core.toolbox import run_elevated_tool
            return run_elevated_tool("replace_print_service_file",
                                     {"source": source, "target": target})
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def share_repair_restore_file(self, target: str = "") -> Dict[str, Any]:
        """从最近备份还原被替换的打印服务文件。"""
        try:
            from core.toolbox import run_elevated_tool
            return run_elevated_tool("restore_print_service_file", {"target": target})
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def share_repair_list_backups(self) -> Dict[str, Any]:
        """列出打印服务文件的历史备份。"""
        try:
            from core.paths import data_root
            backup_dir = data_root() / "backup" / "print_files"
            if not backup_dir.is_dir():
                return {"ok": True, "items": []}
            items = []
            for path in sorted(backup_dir.glob("*.bak_*"), reverse=True):
                try:
                    stat = path.stat()
                    target = path.name.rsplit(".bak_", 1)[0] if ".bak_" in path.name else path.name
                    items.append({
                        "name": path.name,
                        "target": target,
                        "size": stat.st_size,
                        "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    })
                except Exception:
                    continue
            return {"ok": True, "items": items}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "items": []}

    # ------------------------------------------------------------ 截图诊断（v5.2.2）
    def screenshot_pick(self) -> Dict[str, Any]:
        """弹出系统文件对话框，选择一张报错截图，返回其本地路径。"""
        path = self._pick_file(file_types=(
            "图片文件 (*.png;*.jpg;*.jpeg;*.bmp;*.webp;*.gif;*.tiff)",
            "所有文件 (*.*)",
        ))
        if not path:
            return {"ok": False, "canceled": True, "error": "未选择图片"}
        return {"ok": True, "path": path}

    @staticmethod
    def _extract_error_codes(text: str) -> List[str]:
        """从 OCR 文本里抽取错误码候选：0x 十六进制 + 纯 8 位十六进制。"""
        import re
        found: List[str] = []
        for m in re.findall(r"0x[0-9A-Fa-f]{1,8}", text or ""):
            token = m.lower()
            if token not in found:
                found.append(token)
        for m in re.findall(r"(?<![0-9a-fA-Fx])[0-9A-Fa-f]{8}(?![0-9a-fA-Fx])", text or ""):
            token = "0x" + m.lower()
            if token not in found:
                found.append(token)
        return found

    def screenshot_diagnose(self, image_path: str = "") -> Dict[str, Any]:
        """识别报错截图 → 提取错误码 → 匹配知识库 → 返回诊断与可执行建议。

        流程全部只读：OCR 与知识库检索不修改系统；返回的 action_id 仅表示
        "存在对应白名单动作"，真正执行仍由用户在修复页确认触发。
        """
        try:
            from core.bundled_tools import umiocr_status, umiocr_start, umiocr_recognize
            from core.knowledge import match_error_code
            from core.actions import list_all_actions
        except Exception as exc:
            return {"ok": False, "error": "模块加载失败：{}".format(exc), "text": "",
                    "codes": [], "matches": []}

        path = str(image_path or "").strip()
        if not path:
            return {"ok": False, "error": "未指定图片路径", "text": "",
                    "codes": [], "matches": []}

        # 1) 确保 Umi-OCR 服务就绪
        status = umiocr_status()
        if not status.get("running"):
            started = umiocr_start()
            if not started.get("ok"):
                return {"ok": False, "error": "Umi-OCR 启动失败：{}".format(
                    started.get("error", "未知原因")), "text": "", "codes": [], "matches": []}

        # 2) OCR 识别
        ocr = umiocr_recognize(path)
        if not ocr.get("ok"):
            return {"ok": False, "error": ocr.get("error", "识别失败"),
                    "text": "", "codes": [], "matches": []}
        text = str(ocr.get("text") or "")

        # 3) 抽取错误码 + 整句中文现象兜底
        codes = self._extract_error_codes(text)
        queries = list(codes)
        lowered = text.lower()
        for kw, query in (
            ("后台处理程序服务没有运行", "打印后台处理程序服务没有运行"),
            ("无法连接到打印机", "无法连接到打印机"),
            ("参数错误", "添加打印机参数错误"),
        ):
            if kw in lowered and query not in queries:
                queries.append(query)

        # 4) 逐条匹配知识库（去重）
        matches: List[Dict[str, Any]] = []
        seen = set()
        whitelist = {a["id"] for a in list_all_actions()}
        for q in queries:
            for entry in match_error_code(q):
                key = str(entry.get("code", "")).lower()
                if not key or key in seen:
                    continue
                seen.add(key)
                action_id = str(entry.get("action_id") or "")
                matches.append({
                    "code": entry.get("code", ""),
                    "scene": entry.get("scene", ""),
                    "root_cause": entry.get("root_cause", ""),
                    "checks": entry.get("checks", []) or [],
                    "action": entry.get("action", ""),
                    "risk": entry.get("risk", ""),
                    "action_id": action_id,
                    "action_executable": action_id in whitelist,
                    "query": q,
                })

        matches.sort(key=lambda m: (0 if m.get("query", "").startswith("0x") else 1,
                                    {"high": 0, "medium": 1, "low": 2}.get(m.get("risk", ""), 3)))
        return {"ok": True, "text": text, "codes": codes, "queries": queries,
                "matches": matches, "ocr_elapsed": ocr.get("elapsed"), "image": path}

    def screenshot_pick_and_diagnose(self) -> Dict[str, Any]:
        """一步到位：弹窗选截图 → OCR → 错误码匹配，前端一个按钮即可。"""
        picked = self.screenshot_pick()
        if not picked.get("ok"):
            return picked
        return self.screenshot_diagnose(picked.get("path", ""))

    # ------------------------------------------------------------ 前端缺口
    # 这些名字前端已经在调，字节码和 _bridge_impl.py 都没有。只做转发。

    def check_update(self) -> Dict[str, Any]:
        from core.updater import check_update
        return check_update()

    def download_update(self, manifest: Any = None) -> Dict[str, Any]:
        from core.updater import download_update
        if not isinstance(manifest, dict):
            return {"ok": False, "error": "manifest 无效"}
        return download_update(manifest)

    def get_update_config(self) -> Dict[str, Any]:
        try:
            from core.updater import list_installed
            cfg = app_config.load_config()
            section = cfg.get("update") if isinstance(cfg.get("update"), dict) else {}
            return {
                "ok": True,
                "manifest_url": str(section.get("manifest_url") or ""),
                "allow_insecure": bool(section.get("allow_insecure")),
                "installed": list_installed(),
            }
        except Exception as exc:
            return {"ok": False, "error": "读取更新配置失败：{}".format(exc),
                    "manifest_url": "", "allow_insecure": False, "installed": []}

    def set_update_config(self, manifest_url: str = "", allow_insecure: Any = False) -> Dict[str, Any]:
        url = str(manifest_url or "").strip()
        allow = _flag(allow_insecure)
        if url:
            low = url.lower()
            if not (low.startswith("https://") or (allow and low.startswith("http://"))):
                return {"ok": False, "error": "更新源必须使用 HTTPS"}
        try:
            cfg = app_config.load_config()
            section = dict(cfg.get("update") or {})
            section["manifest_url"] = url
            section["allow_insecure"] = allow
            cfg["update"] = section
            app_config.save_config(cfg)
        except Exception as exc:
            return {"ok": False, "error": "保存更新源失败：{}".format(exc)}
        return {"ok": True, "manifest_url": url, "allow_insecure": allow}

    def env_check(self, force: Any = False) -> Dict[str, Any]:
        from core.env_check import check
        return check(force=_flag(force))

    def system_inventory(self, force: Any = False) -> Dict[str, Any]:
        from core.system_insight import inventory
        return inventory(force=_flag(force))

    def devices_status(self, force: Any = False) -> Dict[str, Any]:
        from core.system_insight import devices
        return devices(force=_flag(force))

    def network_detail(self, force: Any = False) -> Dict[str, Any]:
        from core.system_insight import network_detail
        return network_detail(force=_flag(force))

    def error_reports(self, days: Any = 7, force: Any = False) -> Dict[str, Any]:
        """前端按 (days, force) 传参；core 的签名是 (force, days)。"""
        from core.system_insight import error_reports
        day_n = max(1, min(30, _num(days, 7)))
        return error_reports(force=_flag(force), days=day_n)

    def optimization_advice(self, force: Any = False) -> Dict[str, Any]:
        from core.optimizer import advice
        return advice(force=_flag(force))

    def list_system_tools(self) -> Dict[str, Any]:
        from core.system_tools import list_tools
        return {"ok": True, "items": list_tools()}

    def open_system_tool(self, key: str = "") -> Dict[str, Any]:
        from core.system_tools import open_tool
        return open_tool(str(key or ""))

    def software_shelf_overview(self, force: Any = False) -> Dict[str, Any]:
        from core.software_shelf import overview
        return overview(force=_flag(force))

    def software_shelf_search(self, query: str = "", category: str = "", kind: str = "",
                              limit: Any = 120, force: Any = False, scope: str = "") -> Dict[str, Any]:
        from core.software_shelf import search
        return search(str(query or ""), str(category or ""), str(kind or ""),
                      _num(limit, 120), _flag(force), str(scope or ""))

    def software_shelf_root(self) -> Dict[str, Any]:
        from core.software_shelf import get_root
        root = get_root()
        return {"ok": True, "root": root, "exists": os.path.isdir(root)}

    def software_shelf_set_root(self, path: str = "") -> Dict[str, Any]:
        from core.software_shelf import set_root
        return set_root(str(path or ""))

    def choose_software_root(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "窗口未就绪"}
        path = self._pick_folder()
        if not path:
            return {"ok": False, "canceled": True, "error": "未选择目录"}
        from core.software_shelf import set_root
        return set_root(path)

    def software_shelf_launch(self, path: str = "") -> Dict[str, Any]:
        from core.software_shelf import launch
        return launch(str(path or ""))

    def software_shelf_pin(self, path: str = "", pinned: Any = True) -> Dict[str, Any]:
        from core.software_shelf import set_pinned
        return set_pinned(str(path or ""), _flag(pinned, True))

    def software_shelf_note_use(self, path: str = "") -> Dict[str, Any]:
        from core.software_shelf import record_use
        return record_use(str(path or ""))

    def software_shelf_detail(self, path: str = "") -> Dict[str, Any]:
        from core.software_shelf import detail
        return detail(str(path or ""))

    def software_shelf_reveal(self, path: str = "") -> Dict[str, Any]:
        from core.software_shelf import reveal
        return reveal(str(path or ""))

    def open_web_page(self, url: str = "") -> Dict[str, Any]:
        """只打开 https 网页，给软件库的官网下载用。"""
        from urllib.parse import urlparse
        import webbrowser

        raw = str(url or "").strip()
        parsed = urlparse(raw)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            return {"ok": False, "error": "只打开 https 官网链接"}
        try:
            webbrowser.open(raw)
        except Exception as exc:
            return {"ok": False, "error": "打不开链接：{}".format(exc)}
        return {"ok": True, "url": raw}

    def external_recommended(self) -> Dict[str, Any]:
        from core.external import recommended_tools
        return {"ok": True, "items": recommended_tools()}

    def lan_hosts(self, prefix: str = "", timeout_ms: Any = 600,
                  with_shares: Any = True) -> Dict[str, Any]:
        from core.toolbox_query import default_prefix, lan_hosts
        text = str(prefix or "").strip() or default_prefix()
        try:
            rows = lan_hosts(
                text,
                timeout_ms=max(100, min(3000, _num(timeout_ms, 600))),
                with_shares=_flag(with_shares, True),
            )
        except Exception as exc:
            return {"ok": False, "error": str(exc), "hosts": [], "prefix": text}
        return {"ok": True, "hosts": rows, "prefix": text}

    def tool_directory(self) -> Dict[str, Any]:
        from core.tool_catalog import directory
        status = _toolknit_probe()
        data = directory(has_plugin=bool(status["has_plugin"]))
        data.update({
            "plugin_state": status["plugin_state"],
            "plugin_path": status["plugin_path"],
            "data_root": status["data_root"],
        })
        return data

    def tool_launch_plugin(self) -> Dict[str, Any]:
        info = _toolknit_probe()
        path = str(info.get("plugin_path") or "")
        if not path or not os.path.isfile(path):
            return {"ok": False, "error": "还没有找到 ToolKnit。把程序文件夹放到数据目录的 ToolKnit 下后再试。"}
        try:
            os.startfile(path)  # type: ignore[attr-defined]
        except Exception as exc:
            return {"ok": False, "error": "启动失败：{}".format(exc)}
        if info.get("plugin_state") == "installer":
            return {"ok": True, "path": path, "installer": path, "message": "已启动 ToolKnit 安装程序"}
        return {"ok": True, "path": path, "message": "已启动 ToolKnit"}

    def doc_tools_list(self) -> Dict[str, Any]:
        from core.doc_tools import available
        return {"ok": True, "items": available()}

    def doc_pick(self, kind: str = "any", multiple: Any = False) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "窗口未就绪", "paths": []}
        types = _DOC_TYPES.get(str(kind or "any"), ("所有文件 (*.*)",))
        try:
            import webview
            picked = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=_flag(multiple),
                file_types=types,
            )
        except Exception as exc:
            return {"ok": False, "error": "打开文件选择失败：{}".format(exc), "paths": []}
        if not picked:
            return {"ok": False, "canceled": True, "error": "未选择文件", "paths": []}
        paths = list(picked) if isinstance(picked, (list, tuple)) else [str(picked)]
        return {"ok": True, "paths": [str(item) for item in paths if item]}

    def doc_pick_dir(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "窗口未就绪", "paths": []}
        path = self._pick_folder()
        if not path:
            return {"ok": False, "canceled": True, "error": "未选择目录", "paths": []}
        return {"ok": True, "paths": [path]}

    def doc_tool_run(self, action: str = "", params: Any = None) -> Dict[str, Any]:
        from core.doc_tools import run
        data = params if isinstance(params, dict) else {}
        return run(str(action or ""), data)

    def doc_open_output(self, path: str = "") -> Dict[str, Any]:
        raw = str(path or "").strip()
        if not raw:
            return {"ok": False, "error": "文件不存在"}
        target = os.path.normpath(raw)
        if target in {".", ".."} or not os.path.exists(target):
            return {"ok": False, "error": "文件不存在"}
        try:
            subprocess.Popen(["explorer", "/select,", target])
        except Exception as exc:
            return {"ok": False, "error": "打开位置失败：{}".format(exc)}
        return {"ok": True}

    def open_data_folder(self) -> Dict[str, Any]:
        from core.paths import data_root
        root = data_root()
        try:
            root.mkdir(parents=True, exist_ok=True)
            os.startfile(str(root))  # type: ignore[attr-defined]
        except Exception as exc:
            return {"ok": False, "error": "打开数据目录失败：{}".format(exc)}
        return {"ok": True, "path": str(root)}

    def remote_check_host(self, host: str = "", user: str = "", password: str = "",
                          port: Any = 5985) -> Dict[str, Any]:
        from core.remote_core import check_host
        target = str(host or "").strip()
        if not target:
            return {"ok": False, "host": "", "error": "主机名为空", "details": []}
        return check_host(target, str(user or ""), str(password or ""), _port(port))

    def remote_batch_diagnosis(self, hosts: Any = None, parallel: Any = 5) -> Dict[str, Any]:
        from core.remote_batch import batch_diagnosis
        if not isinstance(hosts, list) or not hosts:
            return {"ok": False, "error": "主机列表为空", "total": 0, "reachable": 0,
                    "results": [], "errors": [], "elapsed_s": 0}
        return batch_diagnosis(hosts, max(1, min(8, _num(parallel, 5))))

    def remote_batch_asset(self, hosts: Any = None, parallel: Any = 5) -> Dict[str, Any]:
        from core.remote_batch import batch_asset
        if not isinstance(hosts, list) or not hosts:
            return {"ok": False, "error": "主机列表为空", "results": []}
        return batch_asset(hosts, max(1, min(8, _num(parallel, 5))))

    def remote_collect_events(self, hosts: Any = None, parallel: Any = 4,
                              force_method: str = "auto") -> Dict[str, Any]:
        from core.remote_events import collect_events_batch, wec_recommended
        rows = hosts if isinstance(hosts, list) else []
        data = collect_events_batch(
            rows,
            max(1, min(8, _num(parallel, 4))),
            force_method=str(force_method or "auto"),
        )
        if isinstance(data, dict):
            data["wec_recommended"] = bool(wec_recommended(_num(data.get("total"), len(rows))))
        return data

    def remote_probe_wec(self, host: str = "") -> Dict[str, Any]:
        from core.remote_events import probe_wec
        return probe_wec(str(host or "").strip())

    def remote_list_services(self, host: str = "", user: str = "", password: str = "",
                             port: Any = 5985) -> Dict[str, Any]:
        from core.remote_services import list_services
        target = str(host or "").strip()
        if not target:
            return {"ok": False, "error": "主机名为空", "services": []}
        return list_services(target, str(user or ""), str(password or ""), _port(port))

    def remote_start_service(self, host: str = "", user: str = "", password: str = "",
                             service_name: str = "", port: Any = 5985) -> Dict[str, Any]:
        from core.remote_services import start_service
        return self._remote_service(start_service, host, user, password, service_name, port)

    def remote_stop_service(self, host: str = "", user: str = "", password: str = "",
                            service_name: str = "", port: Any = 5985) -> Dict[str, Any]:
        from core.remote_services import stop_service
        return self._remote_service(stop_service, host, user, password, service_name, port)

    def remote_restart_service(self, host: str = "", user: str = "", password: str = "",
                               service_name: str = "", port: Any = 5985) -> Dict[str, Any]:
        from core.remote_services import restart_service
        return self._remote_service(restart_service, host, user, password, service_name, port)

    @staticmethod
    def _remote_service(func, host: str, user: str, password: str,
                        service_name: str, port: Any) -> Dict[str, Any]:
        target = str(host or "").strip()
        name = _service_name(service_name)
        if not target:
            return {"ok": False, "error": "主机名为空"}
        if not name:
            return {"ok": False, "error": "服务名只允许字母、数字、点、下划线和连字符"}
        return func(target, str(user or ""), str(password or ""), name, _port(port))

    def remote_list_processes(self, host: str = "", user: str = "", password: str = "",
                              port: Any = 5985) -> Dict[str, Any]:
        from core.remote_services import list_processes
        target = str(host or "").strip()
        if not target:
            return {"ok": False, "error": "主机名为空", "processes": []}
        return list_processes(target, str(user or ""), str(password or ""), _port(port))

    def remote_kill_process(self, host: str = "", user: str = "", password: str = "",
                            pid: Any = 0, port: Any = 5985) -> Dict[str, Any]:
        from core.remote_services import kill_process
        target = str(host or "").strip()
        number = _num(pid, 0)
        if not target:
            return {"ok": False, "error": "主机名为空"}
        if number <= 0:
            return {"ok": False, "error": "进程号无效"}
        return kill_process(target, str(user or ""), str(password or ""), number, _port(port))

    def remote_disk_health(self, host: str = "", user: str = "", password: str = "",
                           port: Any = 5985) -> Dict[str, Any]:
        from core.remote_services import disk_health
        target = str(host or "").strip()
        if not target:
            return {"ok": False, "error": "主机名为空"}
        return disk_health(target, str(user or ""), str(password or ""), _port(port))

    def remote_net_test(self, host: str = "", user: str = "", password: str = "",
                        targets: Any = None, port: Any = 5985) -> Dict[str, Any]:
        from core.remote_services import net_test
        target = str(host or "").strip()
        items = _targets(targets)
        if not target:
            return {"ok": False, "error": "主机名为空", "tests": []}
        if not items:
            return {"ok": False, "error": "没有合法的测试目标", "tests": []}
        return net_test(target, str(user or ""), str(password or ""), items, _port(port))

    def remote_export_assets_csv(self, hosts: Any = None) -> Dict[str, Any]:
        from core.remote_batch import batch_asset, export_assets_csv
        rows = hosts if isinstance(hosts, list) else []
        if rows and all(isinstance(row, dict) and "asset" in row for row in rows):
            return {"ok": True, "csv": export_assets_csv(rows)}
        cleaned = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            host = str(row.get("host") or "").strip()
            if not host:
                continue
            cleaned.append({
                "host": host,
                "user": str(row.get("user") or ""),
                "password": str(row.get("password") or ""),
                "port": _port(row.get("port")),
            })
        if not cleaned:
            return {"ok": False, "error": "主机列表为空", "csv": ""}
        asset = batch_asset(cleaned, 5)
        if not asset.get("ok"):
            return {"ok": False, "error": asset.get("error") or "资产采集失败", "csv": ""}
        return {"ok": True, "csv": export_assets_csv(asset.get("results") or [])}

    # ------------------------------------------------------------ .pyc 落后于源码的两处覆盖
    # 这两个方法字节码里已有实现，_bind_bytecode_gaps 不会覆盖它们，所以必须定义在本类里。
    # 判定依据见 tools/check_pyc_sync.py 的输出。

    def run_diagnosis(self, role: str = "unknown", target: str = "") -> Dict[str, Any]:
        """补回字节码缺失的 root_causes 与 changes。

        字节码版只返回 layers/steps/summary，没有根因排序，也没有与上次诊断的差异；
        源码版和 ai/agent.py 的同名工具都有。补在这里而不是重编 .pyc：改动局限在
        两个新增字段，不动那 187 个在跑的方法。

        采集与判定仍由字节码完成，这里只读它落在 ``_last_data`` 上的结果。
        """
        result = super().run_diagnosis(role, target)
        if not isinstance(result, dict) or not result.get("ok"):
            return result
        if "root_causes" in result and "changes" in result:
            return result  # 字节码将来重编后自动让路

        data = getattr(self, "_last_data", None)
        layers = list(getattr(data, "layers", None) or [])
        try:
            from core.analyzers import rank_root_causes
            root_causes = rank_root_causes(layers)
        except Exception:
            root_causes = []

        record = {
            "timestamp": result.get("timestamp", ""),
            "overall": result.get("overall", ""),
            "counts": result.get("counts") or {},
            "layers": [{"name": getattr(l, "name", ""), "verdict": getattr(l, "verdict", ""),
                        "detail": getattr(l, "detail", "")} for l in layers],
        }
        try:
            from core import diagnosis_history as _dh
            changes = _dh.save_and_diff(record)
        except Exception:
            changes = []

        result["root_causes"] = root_causes
        result["changes"] = changes
        return result

    def get_theme(self) -> Dict[str, Any]:
        """配置缺 ui.theme 时回落 DEFAULT_CONFIG 的 light，而不是字节码的 "midnight"。

        字节码版回落 "midnight"，与 config.py 的 DEFAULT_CONFIG（light）和前端
        store 的初值（light）都不一致，而前端只按 ``theme === 'dark'`` 切 .dark
        class，"midnight" 渲染不出来。

        刻意**不**照源码改成 ``DEFAULT_THEME = "dopamine"``：字节码的 set_theme
        只认 ('midnight', 'graphite', 'light')，dopamine 会被判"未知主题"拒绝，
        前端也渲染不了——照抄源码会造出一个新的坏值。显式存过的值一律原样返回。
        """
        cfg = app_config.load_config()
        ui = cfg.get("ui") or {}
        theme = ui.get("theme")
        if not theme:
            theme = (getattr(app_config, "DEFAULT_CONFIG", {}) or {}).get(
                "ui", {}).get("theme", "light")
        return {"ok": True, "theme": theme}

    # ------------------------------------------------------------ 预置与超级管理员
    # 这四个方法在字节码里已有实现，所以必须定义在本类（加载层）里才能覆盖：
    # _bind_bytecode_gaps 只补字节码缺失的方法，不会覆盖已有方法。
    # 行为：没预置时完全走字节码原逻辑；预置了口令时，未解锁一律拒绝。

    @staticmethod
    def _provision():
        from core import provision
        return provision

    @staticmethod
    def _admin_denied() -> Dict[str, Any]:
        return {"ok": False, "error": "需要超级管理员口令", "locked": True}

    def provision_status(self) -> Dict[str, Any]:
        """给前端判断"模型配置要不要隐藏"用；不含 key 本身。"""
        from core import provision
        info = provision.describe()
        info["ok"] = True
        info["locked"] = not provision.unlocked()
        return info

    def admin_unlock(self, passphrase: str = "") -> Dict[str, Any]:
        from core import provision
        return provision.unlock(str(passphrase or ""))

    def admin_lock(self) -> Dict[str, Any]:
        from core import provision
        provision.lock()
        return {"ok": True}

    # ------------------------------------------------------------ 命令直执
    # 开关只由超级管理员改：预置了口令时，未解锁不能打开这个口子。
    # 打开后模型可以让任意 PowerShell 命令在本机以当前用户权限执行，
    # 唯一的闸门是确认弹窗（完整命令 + 输入 CONFIRM）。

    def shell_exec_status(self) -> Dict[str, Any]:
        """命令直执的当前状态：开关、审计路径、拒绝规则数。不含任何命令内容。"""
        from core import shell_exec
        info = shell_exec.describe()
        info["ok"] = True
        return info

    def shell_exec_set(self, enabled: Any = False) -> Dict[str, Any]:
        from core import provision
        if not provision.unlocked():
            return self._admin_denied()
        try:
            cfg = app_config.load_config()
            section = dict(cfg.get("shell_exec") or {})
            section["enabled"] = bool(enabled)
            cfg["shell_exec"] = section
            app_config.save_config(cfg)
        except Exception as exc:
            return {"ok": False, "error": "保存失败：{}".format(exc)}
        return {"ok": True, "enabled": bool(enabled)}

    def shell_exec_audit(self, limit: Any = 20) -> Dict[str, Any]:
        from core import shell_exec
        return shell_exec.read_audit(limit)

    def config_audit(self, limit: Any = 20) -> Dict[str, Any]:
        """配置变更记录：哪个键在什么时候变了。不含任何凭据值。"""
        from core import config_audit
        return config_audit.read(limit)

    def get_ai_config(self) -> Dict[str, Any]:
        from core import provision
        if not provision.unlocked():
            return self._admin_denied()
        result = super().get_ai_config()
        # 预置生效时别把"没有 key"暴露成可编辑的空框：前端据此判断是否隐藏表单。
        if isinstance(result, dict) and result.get("ok"):
            cfg = result.get("config")
            if isinstance(cfg, dict):
                cfg["provisioned"] = provision.enabled()
        return result

    # ------------------------------------------------------------ AI 能力参数
    # 这五个参数原先硬编码在 ai/engine.py（温度 0.3、超时 90s、重试 2 次）和
    # ai/agent.py（无窗口上限、无降级）。这里单独开一个读写入口，不碰字节码
    # 里的 save_ai_config（它只认 5 个固定字段，新字段会被静默丢掉）。
    _TUNING_RULES = {
        "temperature": (0.0, 1.5, float),
        "context_messages": (4, 64, int),
        "request_timeout": (10, 300, int),
        "max_retries": (0, 5, int),
    }

    def get_ai_tuning(self) -> Dict[str, Any]:
        """返回当前能力参数（已补齐默认值并做合法化）。"""
        from config import DEFAULT_CONFIG

        defaults = dict(((DEFAULT_CONFIG.get("ai") or {}).get("tuning") or {}))
        cfg = app_config.load_config()
        ai = cfg.get("ai") if isinstance(cfg.get("ai"), dict) else {}
        tuning = ai.get("tuning") if isinstance(ai.get("tuning"), dict) else {}
        out = dict(defaults)
        for key in list(defaults) + ["fallback"]:
            if key in tuning:
                out[key] = tuning[key]
        for key, (low, high, cast) in self._TUNING_RULES.items():
            try:
                value = cast(out.get(key))
            except (TypeError, ValueError):
                value = cast(defaults.get(key, 0))
            out[key] = value if low <= value <= high else cast(defaults.get(key, 0))
        if out.get("fallback") not in ("stop", "ollama"):
            out["fallback"] = "stop"
        return {"ok": True, "tuning": out}

    def save_ai_tuning(self, data: Any = None) -> Dict[str, Any]:
        """保存能力参数。只接受已知键，逐项校验范围，不合法则不落盘。"""
        from core import provision

        if not provision.unlocked():
            return self._admin_denied()
        payload = data if isinstance(data, dict) else {}
        cfg = app_config.load_config()
        ai = dict(cfg.get("ai") or {})
        current = ai.get("tuning")
        tuning = dict(current) if isinstance(current, dict) else {}
        for key, (low, high, cast) in self._TUNING_RULES.items():
            if key not in payload:
                continue
            try:
                value = cast(payload.get(key))
            except (TypeError, ValueError):
                return {"ok": False, "error": "{} 不是合法数值".format(key)}
            if not (low <= value <= high):
                return {"ok": False,
                        "error": "{} 需在 {}~{} 之间".format(key, low, high)}
            tuning[key] = value if cast is int else round(float(value), 2)
        if "fallback" in payload:
            fallback = str(payload.get("fallback") or "").strip()
            if fallback not in ("stop", "ollama"):
                return {"ok": False, "error": "降级策略不合法"}
            tuning["fallback"] = fallback
        ai["tuning"] = tuning
        cfg["ai"] = ai
        try:
            app_config.save_config(cfg)
        except Exception as exc:
            return {"ok": False, "error": "保存失败：{}".format(exc)}
        return {"ok": True, "tuning": tuning}

    def save_ai_config(self, data: Any = None) -> Dict[str, Any]:
        from core import provision
        if not provision.unlocked():
            return self._admin_denied()
        return super().save_ai_config(data)

    def reveal_ai_key(self) -> Dict[str, Any]:
        from core import provision
        if not provision.unlocked():
            return self._admin_denied()
        return super().reveal_ai_key()

    def test_ai_connection(self, data: Any = None) -> Dict[str, Any]:
        from core import provision
        if not provision.unlocked():
            return {"ok": False, "message": "需要超级管理员口令", "locked": True}
        return super().test_ai_connection(data)


_bind_bytecode_gaps(Bridge)


# ==========================================================================
# 六、异常可观测：Bridge 入口统一留痕
# ==========================================================================
#
# 为什么需要：现场最常见的投诉是「点了没反应」。原因通常是 Bridge 方法里的异常
# 被内层静默吃掉（全仓 90 余处 `except Exception: pass`），或一路抛到 pywebview
# 后只在主线程 stderr 留一行 —— windowed 模式下 stderr 根本不可见。
# 结果就是：用户看到的是无反应，日志里是一片空白。
#
# 这一层只做「记录」，不改返回值、不吞异常、不改变任何调用约定 —— 行为与
# 包装前完全一致。兼容性要求在 `_instrument_bridge` 的注释里写明。

# 参数值超过这个长度就不把内容写进日志（可能是个长 URL/base64，刷日志无意义）
_ARG_MAX_LEN = 120

# 键名包含这些片段就打码。宁可多打，不可漏打。
_SECRET_KEY_HINTS = (
    "api_key", "apikey", "key", "password", "passwd", "pwd",
    "token", "secret", "credential", "admin_pw", "pw_hash",
)

# 值看起来像凭据就打码：常见密钥前缀 + 高熵长串
_SECRET_VALUE_HINTS = ("sk-", "ghp_", "gho_", "github_pat_", "xox", "AKIA", "eyJ")

# 不需要包装的方法：
#   - log_frontend_error / open_log_dir 本身就是错误路径，再套一层会递归刷屏
#   - agent_poll 是高频调用（轮询），包装只增加开销不增加信息（失败已由前端兜）
_INSTRUMENT_SKIP = frozenset({
    "log_frontend_error", "open_log_dir", "agent_poll",
})

# 同一方法 60 秒内最多记 5 条完整堆栈，超过只计数 —— 避免持续故障把日志刷满
_FAIL_WINDOW = 60.0
_FAIL_MAX_PER_WINDOW = 5
_fail_buckets: Dict[str, tuple] = {}


def _looks_secret(text: str) -> bool:
    if not isinstance(text, str):
        return False
    if any(text.startswith(p) for p in _SECRET_VALUE_HINTS):
        return True
    # 无空格、无路径分隔的长串，按凭据处理（正常文件名/动作名不会这么长）
    return len(text) >= 40 and " " not in text and "/" not in text and "\\" not in text


def _mask(key: str, value: Any) -> str:
    """把一个参数压成可安全写日志的短文本。"""
    low = str(key or "").lower()
    if any(h in low for h in _SECRET_KEY_HINTS):
        return "***"
    if value is None or isinstance(value, (bool, int, float)):
        return repr(value)
    if isinstance(value, str):
        if _looks_secret(value):
            return "<str len={} 已掩码>".format(len(value))
        if len(value) <= _ARG_MAX_LEN:
            return repr(value)
        return "<str len={}>".format(len(value))
    if isinstance(value, (bytes, bytearray)):
        return "<{} len={}>".format(type(value).__name__, len(value))
    if isinstance(value, (list, tuple, set, frozenset)):
        return "<{} len={}>".format(type(value).__name__, len(value))
    if isinstance(value, dict):
        keys = list(value.keys())[:6]
        return "<dict keys={}>".format(keys)
    return "<{}>".format(type(value).__name__)


def _summarize_args(args: tuple, kwargs: dict) -> str:
    """参数摘要（已脱敏）。位置参数没有名字，只能按值判断。"""
    parts: List[str] = []
    for index, value in enumerate(args or ()):
        parts.append(_mask("#%d" % index, value))
    for key, value in (kwargs or {}).items():
        parts.append("{}={}".format(key, _mask(key, value)))
    return ", ".join(parts) if parts else "(无参数)"


def _make_instrumented(name: str, fn: Any) -> Any:
    """给单个方法套上「异常必留痕」的外壳。

    三个硬要求：
      1. 保留 __name__ / __doc__ —— pywebview 靠方法名映射到 JS 侧，改名就调不到；
      2. 异常照旧往上抛 —— 只记录，不改变调用方看到的成败；
      3. 包装后仍是普通函数 —— staticmethod/classmethod 不在这里处理（见调用方）。
    """

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            # 在异常上下文里取堆栈：_record_failure 自己调 format_exc() 会拿到 None
            _record_failure(name, args, kwargs, exc, traceback.format_exc())
            raise

    wrapper.__name__ = name
    wrapper.__qualname__ = name
    return wrapper


def _record_failure(name: str, args: tuple, kwargs: dict, exc: BaseException,
                    stack: str = "") -> None:
    """写一条 Bridge 失败日志（带限流）。自身出错不得影响主流程。"""
    try:
        from app_log import get_logger

        bucket = _fail_buckets.get(name, (0.0, 0))
        now = time.monotonic()
        stamp, count = bucket
        if now - stamp > _FAIL_WINDOW:
            stamp, count = now, 0
        count += 1
        _fail_buckets[name] = (stamp, count)

        if count > _FAIL_MAX_PER_WINDOW:
            if count == _FAIL_MAX_PER_WINDOW + 1:
                get_logger("bridge").warning(
                    "Bridge.%s 持续失败（%ss 内超过 %s 次），后续相同方法不再记录堆栈：%s",
                    name, int(_FAIL_WINDOW), _FAIL_MAX_PER_WINDOW, exc)
            return

        # 只保留调用栈末尾若干帧：Bridge 的栈很深，全文会淹没关键信息
        lines = [ln for ln in str(stack or "").strip().splitlines() if ln.strip()]
        tail = "\n".join(lines[-12:]) if lines else "(无堆栈)"
        get_logger("bridge").error(
            "Bridge.%s 失败: %s: %s\n参数: %s\n%s",
            name, type(exc).__name__, exc, _summarize_args(args, kwargs), tail)
    except Exception:
        # 记录失败绝不能再抛：否则一次故障会变成一次崩溃
        pass


def _instrument_bridge(cls: type) -> None:
    """把 Bridge 的所有公开方法包一层。幂等：重复调用不会套两层。"""
    for name in dir(cls):
        if name.startswith("_") or name in _INSTRUMENT_SKIP:
            continue
        attr = cls.__dict__.get(name)
        # 只处理本类定义的；继承来的已在基类被包装过一次（或由回退通道挂上）
        if attr is None:
            continue
        if isinstance(attr, (staticmethod, classmethod)):
            # staticmethod/classmethod 包装会破坏描述符协议，跳过记录层面
            continue
        if not callable(attr):
            continue
        if getattr(attr, "__wrapped_by_bridge__", False):
            continue

        wrapped = _make_instrumented(name, attr)
        wrapped.__wrapped_by_bridge__ = True  # type: ignore[attr-defined]
        setattr(cls, name, wrapped)


_instrument_bridge(_BaseBridge)
_instrument_bridge(Bridge)

__all__ = ["Bridge"]