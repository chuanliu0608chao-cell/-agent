# -*- coding: utf-8 -*-
"""Bridge 运行层：既有接口 + 4.6.0 新增接口。

实现分两部分：

1. 旧接口（配置、诊断、驱动、打印、工具箱等）由编译产物 ``web_api/bridge.pyc``
   （Python 3.12）提供。源码在一次编码修复中损坏，残留副本
   ``bridge.py.corrupt.bak`` 存在中文字符串错位替换，不能作为骨架；
2. 经验库 / 自学习 / 文件服务器 / 共享修复 共 30 个接口在 pyc 里并不存在，
   由本文件按 ``core.*`` 的公开函数补齐。

约束：
- 新增接口只做参数归一与结果包装，不复制底层命令；
- 返回值必须可 JSON 序列化；
- 打包时需把 ``web_api/bridge.pyc`` 作为数据文件收集（见 app_web.spec）。
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from importlib.machinery import SourcelessFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from typing import Any, Dict, List

import config as app_config
import version

_HERE = Path(__file__).resolve().parent
_IMPL_PATH = _HERE / "_bridge_impl.pyc"
_IMPL_NAME = "web_api._bridge_impl"

if not _IMPL_PATH.is_file():
    raise ImportError("缺少 Bridge 实现文件：{}".format(_IMPL_PATH))

_loader = SourcelessFileLoader(_IMPL_NAME, str(_IMPL_PATH))
_spec = spec_from_loader(_IMPL_NAME, _loader)
_module = module_from_spec(_spec)
sys.modules[_IMPL_NAME] = _module
try:
    _loader.exec_module(_module)
except BaseException:
    sys.modules.pop(_IMPL_NAME, None)
    raise

_BaseBridge = _module.Bridge


class Bridge(_BaseBridge):
    """在编译产物之上补齐 4.6.0 新增接口。"""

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


__all__ = ["Bridge"]