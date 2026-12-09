# -*- coding: utf-8 -*-
"""Bridge 运行层：既有接口 + 4.6.0 新增接口。

实现分两部分：

1. 旧接口（配置、诊断、驱动、打印、工具箱等）共 187 个，已从编译产物
   ``web_api/_bridge_impl.pyc`` 逐方法迁回可读源码 ``web_api/_bridge_impl.py``
   （第 10 项，字节码逐指令回验一致）；
2. 经验库 / 自学习 / 文件服务器 / 共享修复 等接口由本文件在基类之上补齐。

约束：
- 新增接口只做参数归一与结果包装，不复制底层命令；
- 返回值必须可 JSON 序列化；
- ``_bridge_impl.py`` 经 import 链由 PyInstaller 静态分析自动打包。
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from web_api._bridge_impl import Bridge as _BaseBridge


class Bridge(_BaseBridge):
    """在可读基类之上补齐 4.6.0 新增接口。"""

    # ------------------------------------------------------------ 启动数据
    def get_bootstrap(self) -> Dict[str, Any]:
        """在 pyc 的导航上补齐 4.6.0 新增页面（扫描工作室 / 经验库）。"""
        data = super().get_bootstrap()
        if not isinstance(data, dict) or not data.get("ok"):
            return data
        extra = {
            "打印与驱动": {"key": "scan_studio", "label": "扫描工作室", "icon": "scan"},
            "工具与知识": {"key": "experience", "label": "经验库", "icon": "spark"},
            "共享与系统": {"key": "remote_hosts", "label": "远程运维", "icon": "server"},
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



    # ============================================================
    # 远程运维接口（4.7.0 新增）
    # ============================================================

    def remote_check_host(self, host: str, user: str = "", password: str = "",
                          port: int = 5985) -> Dict[str, Any]:
        """检查单台机器的可达性和 WinRM 状态。"""
        try:
            from core.remote_core import check_host
            return check_host(host, user, password, port)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remote_batch_diagnosis(self, hosts: Any = None, parallel: int = 5) -> Dict[str, Any]:
        """批量诊断多台机器。hosts 为列表，每项含 host/user/password/port。"""
        try:
            from core.remote_batch import batch_diagnosis
            if not isinstance(hosts, list):
                hosts = []
            return batch_diagnosis(hosts, parallel)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remote_batch_asset(self, hosts: Any = None, parallel: int = 5) -> Dict[str, Any]:
        """批量采集资产信息。"""
        try:
            from core.remote_batch import batch_asset
            if not isinstance(hosts, list):
                hosts = []
            return batch_asset(hosts, parallel)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ---------------------------------------------------------- 事件日志批量采集
    def remote_collect_events(self, hosts: Any = None, parallel: int = 4,
                              force_method: str = "auto") -> Dict[str, Any]:
        """批量事件日志采集：WEC 优先（探测 5987，失败回退 WinRM 逐台）。

        hosts: [{host, user, password, port?}, ...]
        force_method: auto / wec / winrm。
        结果里每台如实标注 method（wec / winrm / none）；
        超过 20 台时 wec_recommended=true 提示收益。
        """
        try:
            from core import remote_events
            if not isinstance(hosts, list):
                hosts = []
            result = remote_events.collect_events_batch(hosts, parallel,
                                                        force_method=force_method)
            if result.get("ok"):
                result["wec_recommended"] = remote_events.wec_recommended(
                    len(hosts))
            return result
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remote_probe_wec(self, host: Any = "") -> Dict[str, Any]:
        """探测单台 WEC 端点（5987）是否可用。只读。"""
        try:
            from core import remote_events
            return remote_events.probe_wec(str(host or ""))
        except Exception as exc:
            return {"ok": False, "host": str(host or ""), "error": str(exc)}

    def external_recommended(self) -> Dict[str, Any]:
        """推荐外部工具目录（只读）：Dism++ / DriverStore / wumgr / RustDesk。

        每项含本机是否已安装探测（installed / local_path），
        前端据此高亮可一键添加的条目。不自动登记，添加仍走 external_add。
        """
        try:
            from core import external
            return {"ok": True, "items": external.recommended_tools()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "items": []}
    def remote_list_services(self, host: str, user: str = "", password: str = "",
                             port: int = 5985) -> Dict[str, Any]:
        """获取远程机器服务列表。"""
        try:
            from core.remote_services import list_services
            return list_services(host, user, password, port)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remote_start_service(self, host: str, user: str, password: str,
                             service_name: str, port: int = 5985) -> Dict[str, Any]:
        """远程启动服务。"""
        try:
            from core.remote_services import start_service
            return start_service(host, user, password, service_name, port)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remote_stop_service(self, host: str, user: str, password: str,
                            service_name: str, port: int = 5985) -> Dict[str, Any]:
        """远程停止服务。"""
        try:
            from core.remote_services import stop_service
            return stop_service(host, user, password, service_name, port)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remote_restart_service(self, host: str, user: str, password: str,
                               service_name: str, port: int = 5985) -> Dict[str, Any]:
        """远程重启服务。"""
        try:
            from core.remote_services import restart_service
            return restart_service(host, user, password, service_name, port)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remote_list_processes(self, host: str, user: str = "", password: str = "",
                              port: int = 5985) -> Dict[str, Any]:
        """获取远程机器进程列表（TOP 50 CPU）。"""
        try:
            from core.remote_services import list_processes
            return list_processes(host, user, password, port)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remote_kill_process(self, host: str, user: str, password: str,
                            pid: int, port: int = 5985) -> Dict[str, Any]:
        """远程终止进程。"""
        try:
            from core.remote_services import kill_process
            return kill_process(host, user, password, pid, port)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remote_disk_health(self, host: str, user: str = "", password: str = "",
                           port: int = 5985) -> Dict[str, Any]:
        """获取远程机器磁盘健康状态。"""
        try:
            from core.remote_services import disk_health
            return disk_health(host, user, password, port)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remote_net_test(self, host: str, user: str, password: str,
                        targets: Any = None, port: int = 5985) -> Dict[str, Any]:
        """远程执行网络连通性测试。"""
        try:
            from core.remote_services import run_net_test
            if not isinstance(targets, list):
                targets = []
            return run_net_test(host, user, password, targets, port)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remote_export_assets_csv(self, hosts: Any = None) -> Dict[str, Any]:
        """批量资产采集并导出 CSV。"""
        try:
            from core.remote_batch import batch_asset, export_assets_csv
            if not isinstance(hosts, list):
                hosts = []
            result = batch_asset(hosts)
            if not result.get("ok"):
                return result
            csv = export_assets_csv(result.get("results") or [])
            return {"ok": True, "csv": csv}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def lan_hosts(self, prefix: str = "", timeout_ms: int = 600,
                  with_shares: bool = True) -> Dict[str, Any]:
        """局域网存活主机 + 主机名/MAC/共享名（只读，不写系统，不跨段）。"""
        try:
            from core.toolbox import default_prefix, lan_hosts as _lan_hosts
            try:
                timeout_ms = int(timeout_ms)
            except (TypeError, ValueError):
                timeout_ms = 600
            timeout_ms = max(200, min(2000, timeout_ms))
            prefix = (prefix or "").strip()
            if not prefix:
                prefix = default_prefix()
            rows = _lan_hosts(prefix or "", timeout_ms=timeout_ms,
                              with_shares=bool(with_shares))
            return {"ok": True, "prefix": prefix, "hosts": rows}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    # ------------------------------------------------------------ 系统洞察
    def system_inventory(self, force: bool = False) -> Dict[str, Any]:
        """硬件 + 网络 + 设备 + 错误摘要，供智能体一次拿到本机全貌。"""
        try:
            from core import system_insight
            return system_insight.inventory(force=bool(force))
        except Exception as exc:
            return {"ok": False, "error": "读取系统总览失败：{}".format(exc)}

    def devices_status(self, force: bool = False) -> Dict[str, Any]:
        """设备管理器里状态异常、缺驱动的设备。"""
        try:
            from core import system_insight
            return system_insight.devices(force=bool(force))
        except Exception as exc:
            return {"ok": False, "error": "读取设备状态失败：{}".format(exc), "items": [], "counts": {}}

    def network_detail(self, force: bool = False) -> Dict[str, Any]:
        """本机网卡、IP、网关、DNS、WiFi 和局域网邻居。"""
        try:
            from core import system_insight
            return system_insight.network_detail(force=bool(force))
        except Exception as exc:
            return {"ok": False, "error": "读取网络详情失败：{}".format(exc)}

    def error_reports(self, days: int = 7, force: bool = False) -> Dict[str, Any]:
        """系统/应用错误事件、WER 报告、minidump 与异常关机。"""
        try:
            from core import system_insight
            return system_insight.error_reports(force=bool(force), days=int(days or 7))
        except Exception as exc:
            return {"ok": False, "error": "读取错误报告失败：{}".format(exc)}

    def optimization_advice(self, force: bool = False) -> Dict[str, Any]:
        """电脑定位、优化建议与开荒清单（只给建议，不直接改系统）。"""
        try:
            from core import optimizer
            return optimizer.advice(force=bool(force))
        except Exception as exc:
            return {"ok": False, "error": "生成优化建议失败：{}".format(exc)}

    def open_system_tool(self, key: str = "") -> Dict[str, Any]:
        """打开白名单里的 Windows 维护工具界面（启动项、电源、磁盘清理等）。"""
        try:
            from core import system_tools
            return system_tools.open_tool(key)
        except Exception as exc:
            return {"ok": False, "error": "打开系统工具失败：{}".format(exc)}

    def list_system_tools(self) -> Dict[str, Any]:
        try:
            from core import system_tools
            return {"ok": True, "items": system_tools.list_tools()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ------------------------------------------------------------ 软件库
    def software_shelf_overview(self, force: bool = False) -> Dict[str, Any]:
        try:
            from core import software_shelf
            return software_shelf.overview(force=bool(force))
        except Exception as exc:
            return {"ok": False, "error": "读取软件库失败：{}".format(exc)}

    def software_shelf_search(self, query: str = "", category: str = "", kind: str = "",
                              limit: int = 120, force: bool = False) -> Dict[str, Any]:
        try:
            from core import software_shelf
            return software_shelf.search(query=query, category=category, kind=kind,
                                         limit=limit, force=bool(force))
        except Exception as exc:
            return {"ok": False, "error": "搜索软件库失败：{}".format(exc), "items": []}

    def software_shelf_root(self) -> Dict[str, Any]:
        try:
            from core import software_shelf
            root = software_shelf.get_root()
            import os
            return {"ok": True, "root": root, "exists": os.path.isdir(root)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def software_shelf_set_root(self, path: str = "") -> Dict[str, Any]:
        try:
            from core import software_shelf
            return software_shelf.set_root(path)
        except Exception as exc:
            return {"ok": False, "error": "设置软件库目录失败：{}".format(exc)}

    def software_shelf_launch(self, path: str = "") -> Dict[str, Any]:
        """启动软件库内的安装包/工具；只允许库内 exe/msi/bat/cmd/lnk。"""
        try:
            from core import software_shelf
            return software_shelf.launch(path)
        except Exception as exc:
            return {"ok": False, "error": "启动失败：{}".format(exc)}

    def choose_software_root(self) -> Dict[str, Any]:
        """让用户选择软件库根目录并保存。"""
        path = self._pick_folder()
        if not path:
            return {"ok": False, "error": "未选择目录"}
        return self.software_shelf_set_root(path)

    # ---------------------------------------------------------------- 更新 ___
    def check_update(self) -> Dict[str, Any]:
        """检查更新源是否有新版本（只读）。"""
        try:
            from core import updater
            return updater.check_update()
        except Exception as exc:
            return {"ok": False, "error": "检查更新失败：{}".format(exc)}

    def download_update(self, manifest: Any = None) -> Dict[str, Any]:
        """下载并校验新版本运行时 exe；manifest 由 check_update 返回。"""
        try:
            from core import updater
            if not isinstance(manifest, dict):
                return {"ok": False, "error": "manifest 无效，请先检查更新"}
            return updater.download_update(manifest)
        except Exception as exc:
            return {"ok": False, "error": "下载更新失败：{}".format(exc)}

    def get_update_config(self) -> Dict[str, Any]:
        """读取更新源配置。"""
        try:
            from core import updater
            return {"ok": True, "manifest_url": updater._manifest_url(),
                    "allow_insecure": updater._allow_insecure(),
                    "installed": updater.list_installed()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def set_update_config(self, manifest_url: str = "", allow_insecure: Any = False) -> Dict[str, Any]:
        """保存更新源配置。"""
        try:
            import config as app_config
            cfg = app_config.load_config()
            section = cfg.get("update")
            if not isinstance(section, dict):
                section = {}
                cfg["update"] = section
            section["manifest_url"] = str(manifest_url or "").strip()
            section["allow_insecure"] = bool(allow_insecure)
            app_config.save_config(cfg)
            return {"ok": True, "manifest_url": section["manifest_url"],
                    "allow_insecure": section["allow_insecure"]}
        except Exception as exc:
            return {"ok": False, "error": "保存更新配置失败：{}".format(exc)}


__all__ = ["Bridge"]
