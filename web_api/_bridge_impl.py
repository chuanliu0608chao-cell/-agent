# -*- coding: utf-8 -*-
"""新前端（pywebview）与 Python 内核之间的桥接层——**运行期实现就是这个文件**。

历史：本文件曾被打包成 `_bridge_impl.pyc`，运行期只加载字节码，源码被标记为
"编码损坏残留，不要导入"。那个标记是错的（本文件一直是干净的 UTF-8）：
引到导入它只会让一个 .pyc 的 magic number 绑死 Python 小版本，且核心逻辑
彻底不可读。现已改为源码优先（见 bridge.py 的 `_load_impl`）。

约束：
- 只调用 core.* 与 config，不复制任何 PowerShell 命令；
- 不导入 tkinter（旧 ui/adapters.py 依赖 Tk 线程调度，不能复用）；
- 所有返回值必须可 JSON 序列化。
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config
import version

def _root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


ROOT = _root()

NAV_GROUPS: List[Dict[str, Any]] = [
    {"group": "概览", "items": [
        {"key": "agent", "label": "智能体", "icon": "spark"},
        {"key": "dashboard", "label": "工作台", "icon": "grid"},
    ]},
    {"group": "打印与驱动", "items": [
        {"key": "print_studio", "label": "打印工作台", "icon": "printer"},
        {"key": "driver_library", "label": "驱动库", "icon": "disc"},
        {"key": "scan_studio", "label": "扫描工作室", "icon": "scan"},
    ]},
    {"group": "诊断与修复", "items": [
        {"key": "diagnosis", "label": "智能诊断", "icon": "pulse"},
        {"key": "repair", "label": "智能修复", "icon": "wrench"},
    ]},
    {"group": "工具与知识", "items": [
        {"key": "toolbox", "label": "实用工具箱", "icon": "tool"},
        {"key": "knowledge", "label": "知识库", "icon": "book"},
        {"key": "experience", "label": "经验库", "icon": "spark"},
    ]},
    {"group": "共享与系统", "items": [
        {"key": "remote_hosts", "label": "远程运维", "icon": "server"},
        {"key": "share_wizard", "label": "共享映射", "icon": "share"},
        {"key": "settings", "label": "系统设置", "icon": "gear"},
    ]},
]


THEMES = ("dopamine", "obsidian", "midnight", "graphite", "light", "pantum")

DEFAULT_THEME = "dopamine"

AGENT_SYSTEM_PROMPT = """你是「打印机排障 Agent」的桌面运维智能体，服务对象是打印机、电脑软硬件和桌面运维现场。

回答要求：
1. 用中文，先给结论，再给步骤；简洁直接，不堆术语。
2. 信息不足时，明确说明还需要检查哪一项，不要编造系统状态。
3. 涉及修改系统（重启服务、改注册表、清队列、卸载软件、改 IP 等）时：
   - 先说明风险和可逆性；
   - 提醒用户该动作需要管理员权限并由程序弹出确认；
   - 不要声称“已经修好”，只说明“建议执行/已提交执行”。
4. 遇到蓝屏、驱动、共享、打印队列、网络、杀软拦截等场景，按“先只读排查、再低风险修复、最后高风险动作”的顺序给方案。
5. 被问到身份时，只说自己是「打印机排障 Agent 的桌面运维智能体」，不要自称底层模型名称或厂商。
6. 不输出超出当前权限的操作承诺；不提供破坏性命令。
"""


def _names(items: Any) -> List[str]:
    result: List[str] = []
    for item in items or []:
        if isinstance(item, dict):
            name = str(item.get("Name") or "").strip()
            if name:
                result.append(name)
    return result


def _json_safe(value: Any, depth: int = 0) -> Any:
    """把工具事件收敛成可 JSON 序列化的结构，避免前端轮询时序列化失败。"""
    if depth > 4:
        return str(value)[:400]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value if len(value) <= 4000 else value[:4000] + "..."
    if isinstance(value, dict):
        return {str(k): _json_safe(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v, depth + 1) for v in value]
    return str(value)[:800]


def _js_literal(value: Any) -> str:
    """把对象转成可直接嵌进 evaluate_js 脚本的 JS 字面量。

    为什么不用简单的 json.dumps：U+2028 / U+2029 在 JSON 里合法，但在旧 JS
    引擎里会被当成换行，把字面量从中间截断。现代引擎已修，但 WebView2 版本
    随客户机系统走，保守转义一次成本极低。
    """
    text = json.dumps(value, ensure_ascii=False)
    return text.replace(" ", "\u2028").replace(" ", "\u2029")


class _AgentUIBridge:
    """把 Agent 的 UI 协议转发到 Bridge 的私有方法。

    私有方法不会被 pywebview 暴露给 JS，避免前端伪造事件或确认结果。
    """

    def __init__(self, bridge: "Bridge") -> None:
        self._bridge = bridge

    def emit_event(self, event: Dict[str, Any]) -> None:
        self._bridge._agent_emit(event)

    def confirm_tool_call(self, request: Any) -> bool:
        return self._bridge._agent_confirm_tool(request)


class Bridge:
    """暴露给 JS 的方法集合；pywebview 会把它挂到 window.pywebview.api。"""

    def __init__(self) -> None:
        self._legacy_process = None
        self._window = None
        self._driver_items: List[Dict[str, Any]] = []
        self._last_printers: List[Dict[str, Any]] = []
        self._last_drivers: List[Dict[str, Any]] = []
        self._last_data: Any = None
        self._manual_items: List[Dict[str, Any]] = []
        self._agent = None
        self._agent_signature = None
        self._agent_state: Optional[Dict[str, Any]] = None
        self._agent_lock = threading.Lock()
    def attach_window(self, window: Any) -> None:
        self._window = window
        try:
            from core import oneprinter_print
            oneprinter_print.set_picker(self._pick_oneprinter_files)
        except Exception:
            # 只影响一体机（oneprinter）的文件选择入口，主功能不受影响。
            import app_log
            app_log.get_logger("bridge").debug(
                "挂载一体机文件选择器失败（该功能不可用）", exc_info=True)

    def _pick_oneprinter_files(self) -> list:
        if self._window is None:
            return []
        try:
            import webview
            picked = self._window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=True,
                file_types=('可打印文件 (*.pdf;*.docx;*.xlsx;*.jpg;*.jpeg;*.png)',))
        except Exception:
            return []
        return list(picked or [])
    def get_bootstrap(self) -> Dict[str, Any]:
        cfg = app_config.load_config()
        ui = cfg.get("ui") or {}
        return {
            "ok": True,
            "app": {
                "name": version.APP_NAME,
                "version": version.APP_VERSION,
                "role": cfg.get("role", "unknown"),
            },
            "theme": ui.get("theme", DEFAULT_THEME),
            "nav": NAV_GROUPS,
        }
    def get_theme(self) -> Dict[str, Any]:
        cfg = app_config.load_config()
        ui = cfg.get("ui") or {}
        return {"ok": True, "theme": ui.get("theme", DEFAULT_THEME)}
    def set_theme(self, name: str = "") -> Dict[str, Any]:
        theme = str(name or "").strip()
        if theme not in THEMES:
            return {"ok": False, "error": "未知主题：{}".format(theme)}
        cfg = app_config.load_config()
        ui = cfg.get("ui") or {}
        ui["theme"] = theme
        cfg["ui"] = ui
        app_config.save_config(cfg)
        return {"ok": True, "theme": theme}
    def get_ai_config(self) -> Dict[str, Any]:
        cfg = app_config.load_config()
        ai = dict(cfg.get("ai") or {})
        key = str(ai.get("api_key") or "")
        ai["api_key"] = ("\u2022\u2022\u2022\u2022" + key[-4:]) if key else ""
        ai["has_key"] = bool(key)
        return {"ok": True, "config": ai}
    def reveal_ai_key(self) -> Dict[str, Any]:
        """仅在本机应用内、用户显式点击“显示”时返回明文 Key。"""
        cfg = app_config.load_config()
        ai = cfg.get("ai") or {}
        return {"ok": True, "api_key": str(ai.get("api_key") or "")}
    def save_ai_config(self, data: Any = None) -> Dict[str, Any]:
        payload = data if isinstance(data, dict) else {}
        cfg = app_config.load_config()
        ai = dict(cfg.get("ai") or {})
        for key in ("mode", "base_url", "model", "ollama_url", "ollama_model"):
            if key in payload:
                ai[key] = str(payload.get(key) or "").strip()
        if "mode" in payload and ai.get("mode") not in ("offline", "cloud", "desk"):
            return {"ok": False, "error": "分析模式不合法"}
        if "api_key" in payload:
            value = str(payload.get("api_key") or "")
            if not value.startswith("\u2022\u2022\u2022\u2022"):
                ai["api_key"] = value
        cfg["ai"] = ai
        app_config.save_config(cfg)
        return {"ok": True}
    def set_role(self, role: str = "unknown") -> Dict[str, Any]:
        value = str(role or "unknown").strip()
        if value not in ("printer_host", "client", "local", "unknown"):
            return {"ok": False, "error": "角色不合法"}
        cfg = app_config.load_config()
        cfg["role"] = value
        app_config.save_config(cfg)
        return {"ok": True, "role": value}
    def get_printer_overview(self) -> Dict[str, Any]:
        started = time.time()
        try:
            from core.print_ops import local_print_state
            state = local_print_state()
        except Exception as exc:
            return {
                "ok": False,
                "error": '调用内核失败：{}'.format(exc),
                "printers": 0, "ports": 0, "drivers": 0,
                "details": {"printers": [], "ports": [], "drivers": []},
                "elapsed_ms": int((time.time() - started) * 1000),
            }
        if not state.get("ok"):
            return {
                "ok": False,
                "error": state.get("error") or "采集失败",
                "printers": 0, "ports": 0, "drivers": 0,
                "details": {"printers": [], "ports": [], "drivers": []},
                "elapsed_ms": int((time.time() - started) * 1000),
            }
        printers = _names(state.get("printers"))
        ports = _names(state.get("ports"))
        drivers = _names(state.get("drivers"))
        return {
            "ok": True,
            "printers": len(printers),
            "ports": len(ports),
            "drivers": len(drivers),
            "details": {"printers": printers, "ports": ports, "drivers": drivers},
            "elapsed_ms": int((time.time() - started) * 1000),
        }
    def list_config_backups(self) -> Dict[str, Any]:
        try:
            from core.print_ops import list_config_backups as _list
            return {"ok": True, "items": _list()}
        except Exception as exc:
            return {"ok": False, "error": '读取备份列表失败：{}'.format(exc), "items": []}
    def export_config(self) -> Dict[str, Any]:
        try:
            from core.print_ops import export_printer_config as _export
            result = _export()
        except Exception as exc:
            return {"ok": False, "error": '导出失败：{}'.format(exc)}
        if not result.get("ok"):
            return result
        data = result.get("data") or {}
        return {
            "ok": True,
            "path": result.get("path"),
            "counts": {
                "printers": len(data.get("printers") or []),
                "ports": len(data.get("ports") or []),
                "drivers": len(data.get("drivers") or []),
                "shares": len(data.get("shares") or []),
            },
        }
    def plan_restore(self, path: str) -> Dict[str, Any]:
        try:
            from core.print_ops import plan_restore_file as _plan
            return _plan(path)
        except Exception as exc:
            return {"ok": False, "error": '预览失败：{}'.format(exc),
                    "items": [], "summary": {}}
    def apply_restore(self, path: str, selected: Any = None) -> Dict[str, Any]:
        try:
            from core.print_ops import apply_restore as _apply
            return _apply(path, selected)
        except Exception as exc:
            return {"ok": False, "error": '应用失败：{}'.format(exc),
                    "applied": [], "errors": [{"name": "apply", "output": str(exc)}]}
    def get_driver_library(self) -> Dict[str, Any]:
        root = ""
        try:
            from core.driver_library import scan, get_root, brand_links, portals
            root = get_root()
            result = scan(root)
        except Exception as exc:
            return {"ok": False, "error": "扫描驱动库失败：{}".format(exc),
                    "root": root, "items": [], "total": 0, "truncated": False,
                    "brands": [], "categories": [],
                    "links": {"brands": {}, "portals": {}}}
        items = result.get("items") or []
        self._driver_items = items
        return {
            "ok": not result.get("error"),
            "error": result.get("error") or "",
            "root": result.get("root", root),
            "items": items[:1200],
            "total": len(items),
            "truncated": bool(result.get("truncated")),
            "brands": sorted({i["brand"] for i in items if i.get("brand")}),
            "categories": sorted({i["category"] for i in items if i.get("category")}),
            "links": {"brands": brand_links(), "portals": portals()},
        }

    def new_printer_guide(self, model: str = "") -> Dict[str, Any]:
        """新机安装向导（只读）：识别设备、匹配本地驱动、给官方下载页。"""
        try:
            from core.new_printer import guide
            return guide(str(model or ""))
        except Exception as exc:
            return {"ok": False, "error": "生成新机安装指引失败：{}".format(exc)}

    def oneprinter_status(self) -> Dict[str, Any]:
        """OnePrinter 状态探测（只读）：是否收录/运行/端口/接口。"""
        try:
            from core.oneprinter import status
            return status()
        except Exception as exc:
            return {"ok": False, "error": "检查 OnePrinter 状态失败：{}".format(exc)}

    def oneprinter_print(self, copies: Any = 1) -> Dict[str, Any]:
        """打开文件选择框并调用 OnePrinter 打印（需用户确认后由 Agent 调用）。"""
        try:
            from core.oneprinter_print import pick_and_print
            return pick_and_print(int(copies or 1))
        except Exception as exc:
            return {"ok": False, "error": "OnePrinter 打印失败：{}".format(exc)}

    def set_driver_root(self, path: str) -> Dict[str, Any]:
        try:
            from core.driver_library import set_root
            set_root(path)
            return {"ok": True, "root": path}
        except Exception as exc:
            return {"ok": False, "error": "保存驱动库目录失败：{}".format(exc)}
    def choose_driver_root(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "窗口尚未就绪"}
        try:
            import webview
            picked = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        except Exception as exc:
            return {"ok": False, "error": '打开目录选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": "未选择目录"}
        path = picked[0] if isinstance(picked, (list, tuple)) else str(picked)
        return self.set_driver_root(path)
    def open_driver(self, path: str, select: bool = False) -> Dict[str, Any]:
        try:
            from core.driver_library import open_path
            return {"ok": bool(open_path(path, select))}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def install_driver(self, path: str) -> Dict[str, Any]:
        try:
            from core.driver_library import launch_installer
            return launch_installer(path)
        except Exception as exc:
            return {"ok": False, "error": '启动安装程序失败：{}'.format(exc)}
    def open_driver_url(self, url: str) -> Dict[str, Any]:
        try:
            from core.driver_library import open_url
            return {"ok": bool(open_url(url))}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def recommend_drivers(self) -> Dict[str, Any]:
        if not self._driver_items:
            return {"ok": True, "items": [], "reason": "驱动库尚未扫描"}
        if not self._last_printers and not self._last_drivers:
            return {"ok": True, "items": [], "reason": "需要先诊断"}
        try:
            from core.driver_match import recommend_detailed
            found = recommend_detailed(self._last_printers, self._last_drivers,
                                       self._driver_items)
        except Exception as exc:
            return {"ok": False, "error": '推荐失败：{}'.format(exc), "items": []}
        return {"ok": True, "items": [
            {"item": f["item"], "level": f["level"], "score": f["score"],
             "reason": f["reason"], "model": f["model"], "hwid": f["hwid"]}
            for f in found
        ]}
    def driver_export_plan(self) -> Dict[str, Any]:
        try:
            from core.driver_package import collect_related_drivers
            return collect_related_drivers()
        except Exception as exc:
            return {"ok": False, "error": '读取驱动信息失败：{}'.format(exc), "items": []}
    def driver_export(self, published: Any = None) -> Dict[str, Any]:
        try:
            from core.driver_package import (collect_related_drivers, build_manifest,
                                             write_package)
        except Exception as exc:
            return {"ok": False, "error": "加载驱动包模块失败：{}".format(exc)}
        state = collect_related_drivers()
        if not state.get("ok"):
            return state
        exportable = {i.get("published") for i in state.get("items") or []
                      if i.get("exportable")}
        chosen = [str(x) for x in (published or []) if str(x) in exportable]
        if not chosen:
            return {"ok": False,
                    "error": "没有可导出的 OEM 驱动（当前打印机可能使用系统内置驱动）"}
        stamp = time.strftime("%Y%m%d_%H%M%S")
        import tempfile
        work = Path(tempfile.gettempdir()) / "PrinterAgentDriverWork" / stamp
        work.mkdir(parents=True, exist_ok=True)
        try:
            from core.elevation import run_elevated_payload
            result = run_elevated_payload({
                "id": "export_driver_package",
                "params": {"published": chosen, "work_dir": str(work)},
            })
        except Exception as exc:
            return {"ok": False, "error": '导出失败：{}'.format(exc)}
        if not result.get("ok"):
            return result
        manifest = build_manifest(state.get("items") or [], state.get("printers") or [],
                                  time.strftime("%Y-%m-%d %H:%M:%S"))
        out_dir = app_config.CONFIG_DIR / "driver_packages"
        out_dir.mkdir(parents=True, exist_ok=True)
        zip_path = out_dir / "drivers_{}.zip".format(stamp)
        packed = write_package(zip_path, manifest, work)
        if not packed.get("ok"):
            return packed
        return {"ok": True, "path": str(zip_path), "size": packed.get("size", 0),
                "manifest": manifest, "output": result.get("result", "")}
    def choose_driver_package(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "窗口尚未就绪"}
        try:
            import webview
            picked = self._window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False,
                file_types=('驱动包 (*.zip)', '所有文件 (*.*)'))
        except Exception as exc:
            return {"ok": False, "error": '打开文件选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": "未选择文件"}
        path = picked[0] if isinstance(picked, (list, tuple)) else str(picked)
        return {"ok": True, "path": path}
    def driver_inspect(self, path: str) -> Dict[str, Any]:
        try:
            from core.driver_package import inspect_package, validate_import
            info = inspect_package(path)
            if not info.get("ok"):
                return info
            check = validate_import(info.get("entries") or [])
            info["valid"] = check["valid"]
            info["invalid"] = check["invalid"]
            return info
        except Exception as exc:
            return {"ok": False, "error": "读取驱动包失败：{}".format(exc)}
    def driver_import(self, path: str, selected: Any = None) -> Dict[str, Any]:
        try:
            from core.driver_package import (inspect_package, validate_import,
                                             extract_package, verify_signatures)
        except Exception as exc:
            return {"ok": False, "error": "加载驱动包模块失败：{}".format(exc)}
        info = inspect_package(path)
        if not info.get("ok"):
            return info
        check = validate_import(info.get("entries") or [])
        wanted = {str(x) for x in (selected or [])}
        entries = [e for e in check["valid"]
                   if not wanted or str(e.get("published")) in wanted]
        if not entries:
            return {"ok": False, "error": "没有通过校验的驱动可安装",
                    "invalid": check["invalid"]}

        stamp = time.strftime("%Y%m%d_%H%M%S")
        import tempfile
        target = Path(tempfile.gettempdir()) / "PrinterAgentDriverImport" / stamp
        extracted = extract_package(path, target)
        if not extracted.get("ok"):
            return extracted
        sig = verify_signatures(target)
        if not sig.get("ok"):
            return {"ok": False, "error": sig.get("error") or "签名校验失败",
                    "statuses": sig.get("statuses")}
        try:
            from core.elevation import run_elevated_payload
            result = run_elevated_payload({
                "id": "import_driver_package",
                "params": {"entries": entries, "extract_dir": str(target)},
            })
        except Exception as exc:
            return {"ok": False, "error": '安装失败：{}'.format(exc)}
        result["signatures"] = sig.get("statuses")
        return result
    def catalog_status(self) -> Dict[str, Any]:
        try:
            from core.catalog import is_enabled
            return {"ok": True, "enabled": is_enabled()}
        except Exception as exc:
            return {"ok": False, "error": "读取开关失败：{}".format(exc), "enabled": False}
    def catalog_set_enabled(self, enabled: Any = False) -> Dict[str, Any]:
        try:
            from core.catalog import set_enabled, is_enabled
            set_enabled(bool(enabled))
            return {"ok": True, "enabled": is_enabled()}
        except Exception as exc:
            return {"ok": False, "error": "保存开关失败：{}".format(exc)}
    def catalog_search(self, keyword: str = "") -> Dict[str, Any]:
        try:
            from core.catalog import search as _search
            return _search(keyword)
        except Exception as exc:
            return {"ok": False, "error": '查询失败：{}'.format(exc), "items": []}
    def catalog_download_url(self, guid: str = "") -> Dict[str, Any]:
        try:
            from core.catalog import download_url
            return download_url(guid)
        except Exception as exc:
            return {"ok": False, "error": '获取下载地址失败：{}'.format(exc)}
    def catalog_download(self, guid: str = "") -> Dict[str, Any]:
        try:
            from core.catalog import download as _download
            return _download(guid)
        except Exception as exc:
            return {"ok": False, "error": '下载失败：{}'.format(exc)}
    def discover_printers(self) -> Dict[str, Any]:
        try:
            from core.print_extra import discover_printers
            return discover_printers()
        except Exception as exc:
            return {"ok": False, "error": '扫描失败：{}'.format(exc), "devices": []}
    def local_printer_ips(self) -> Dict[str, Any]:
        try:
            from core.print_extra import local_printer_ips
            return {"ok": True, "ips": local_printer_ips()}
        except Exception as exc:
            return {"ok": False, "error": '读取失败：{}'.format(exc), "ips": []}
    # ---------------------------------------------------------------- _______?    
    def scan_devices(self) -> Dict[str, Any]:
        try:
            from core.scanner import detect_devices
            result = detect_devices()
            result["ok"] = bool(result.get("ok", True))
            return result
        except Exception as exc:
            return {"ok": False, "error": str(exc), "devices": [], "pnp_devices": [], "services": []}
    def scan_diagnostics(self) -> Dict[str, Any]:
        try:
            from core.scanner import scan_diagnostics
            result = scan_diagnostics()
            result["ok"] = bool(result.get("ok", True))
            return result
        except Exception as exc:
            return {"ok": False, "error": str(exc), "checks": [], "devices": []}
    def scan_config(self) -> Dict[str, Any]:
        try:
            from core.scanner import get_scan_config, folder_info
            config = get_scan_config()
            return {"ok": True, "config": config, "folder": folder_info()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def scan_save_profile(self, data: Any = None) -> Dict[str, Any]:
        try:
            from core.scanner import save_profile
            return save_profile(data if isinstance(data, dict) else {})
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def scan_delete_profile(self, profile_id: str = "") -> Dict[str, Any]:
        try:
            from core.scanner import delete_profile
            return delete_profile(str(profile_id or ""))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def scan_reset_profiles(self) -> Dict[str, Any]:
        try:
            from core.scanner import reset_profiles
            return reset_profiles()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def scan_set_folder(self, path: str = "") -> Dict[str, Any]:
        try:
            from core.scanner import set_output_dir
            return set_output_dir(str(path or ""))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def scan_choose_folder(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": '窗口尚未就绪'}
        try:
            import webview
            picked = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        except Exception as exc:
            return {"ok": False, "error": '打开目录选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": '未选择目录'}
        path = picked[0] if isinstance(picked, (list, tuple)) else str(picked)
        return self.scan_set_folder(path)
    def scan_run(self, data: Any = None) -> Dict[str, Any]:
        try:
            from core.scanner import scan
            return scan(data if isinstance(data, dict) else {})
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def scan_folder_info(self) -> Dict[str, Any]:
        try:
            from core.scanner import folder_info
            return folder_info()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def scan_prepare_folder(self, path: str = "") -> Dict[str, Any]:
        try:
            from core.scanner import prepare_folder
            return prepare_folder(str(path or ""))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def scan_share_folder(self, path: str = "", share: str = "") -> Dict[str, Any]:
        try:
            from core.scanner import share_folder
            return share_folder(str(path or ""), str(share or ""))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def scan_unshare_folder(self, share: str = "") -> Dict[str, Any]:
        try:
            from core.scanner import unshare_folder
            return unshare_folder(str(share or ""))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def scan_open_folder(self, path: str = "") -> Dict[str, Any]:
        try:
            from pathlib import Path
            target = str(path or "").strip()
            if not target:
                from core.scanner import get_scan_config
                target = str(get_scan_config().get("output_dir") or "")
            target = Path(target).expanduser()
            if not target.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            from core.driver_library import open_path
            return {"ok": bool(open_path(str(target))), "path": str(target)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ---------------------------------------------------------------- RAW _________
    def raw_status(self) -> Dict[str, Any]:
        try:
            from core import raw_print
            status = dict(raw_print.server_status())
            status["ok"] = True
            status["urls"] = raw_print.web_urls(int(status.get("port") or 9100))
            return status
        except Exception as exc:
            return {"ok": False, "error": str(exc), "running": False}
    def raw_start(self, port: Any = 9100, printer: str = "", mode: str = "auto") -> Dict[str, Any]:
        try:
            from core import raw_print
            result = raw_print.start_server(int(port or 9100), str(printer or ""), str(mode or "auto"))
            if result.get("ok"):
                result["urls"] = raw_print.web_urls(int(result.get("port") or port or 9100))
            return result
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def raw_stop(self) -> Dict[str, Any]:
        try:
            from core import raw_print
            return raw_print.stop_server()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def raw_jobs(self, limit: Any = 20) -> Dict[str, Any]:
        try:
            from core import raw_print
            return {"ok": True, "items": raw_print.list_jobs(int(limit or 20))}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "items": []}
    def raw_retry(self, job_id: Any = 0) -> Dict[str, Any]:
        try:
            from core import raw_print
            return raw_print.retry_job(int(job_id or 0))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def raw_clear(self) -> Dict[str, Any]:
        try:
            from core import raw_print
            return raw_print.clear_jobs()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    # ---------------------------------------------------------------- Windows _________RAW 9100_?    
    def print_client_drivers(self) -> Dict[str, Any]:
        try:
            from core.print_client import list_drivers
            return {"ok": True, "items": list_drivers()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "items": []}
    def print_client_printers(self) -> Dict[str, Any]:
        try:
            from core.print_client import list_printers
            return {"ok": True, "items": list_printers()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "items": []}
    def print_client_add(self, host: str = "", port: Any = 9100,
                         driver: str = "", name: str = "") -> Dict[str, Any]:
        try:
            from core.print_client import add_printer
            return add_printer(str(host or ""), port, str(driver or ""), str(name or ""))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def print_client_remove(self, name: str = "") -> Dict[str, Any]:
        try:
            from core.print_client import remove_printer
            return remove_printer(str(name or ""))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def print_client_test(self, host: str = "", port: Any = 9100) -> Dict[str, Any]:
        try:
            from core.print_client import test_connection
            return test_connection(str(host or ""), port)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def snmp_supplies(self, host: str = "", community: str = "public") -> Dict[str, Any]:
        try:
            from core.snmp import collect_supplies
            return collect_supplies(host, community)
        except Exception as exc:
            return {"ok": False, "error": '采集失败：{}'.format(exc)}
    def credential_guide(self, host: str = "", share: str = "") -> Dict[str, Any]:
        try:
            from core.print_extra import credential_guide
            return credential_guide(host, share)
        except Exception as exc:
            return {"ok": False, "error": '测试失败：{}'.format(exc)}
    def save_credential(self, host: str = "", username: str = "",
                        password: str = "") -> Dict[str, Any]:
        try:
            from core.print_extra import save_credential
            return save_credential(host, username, password)
        except Exception as exc:
            return {"ok": False, "error": '写入失败：{}'.format(exc)}
    def remove_credential(self, host: str = "") -> Dict[str, Any]:
        try:
            from core.print_extra import remove_credential
            return remove_credential(host)
        except Exception as exc:
            return {"ok": False, "error": '清除失败：{}'.format(exc)}
    def open_credential_manager(self) -> Dict[str, Any]:
        try:
            from core.print_extra import open_credential_manager
            return {"ok": bool(open_credential_manager())}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def list_driver_packages(self) -> Dict[str, Any]:
        try:
            from core.print_extra import list_driver_packages
            return list_driver_packages()
        except Exception as exc:
            return {"ok": False, "error": '列出失败：{}'.format(exc), "entries": []}
    def remove_driver_package(self, published: str = "") -> Dict[str, Any]:
        try:
            from core.elevation import run_elevated_payload
            return run_elevated_payload({
                "id": "remove_print_driver_package",
                "params": {"published": published},
            })
        except Exception as exc:
            return {"ok": False, "error": '卸载失败：{}'.format(exc)}
    def network_check(self, target: str = "") -> Dict[str, Any]:
        try:
            from core.print_extra import network_check
            return network_check(target)
        except Exception as exc:
            return {"ok": False, "error": '检测失败：{}'.format(exc)}
    def web_print_status(self) -> Dict[str, Any]:
        try:
            from core.silent_print import web_status
            return web_status()
        except Exception as exc:
            return {"ok": False, "error": str(exc), "running": False, "urls": []}
    def web_print_start(self, port: Any = 17800, token: str = "",
                        printer: str = "") -> Dict[str, Any]:
        try:
            from core.silent_print import start_web_server
            return start_web_server(int(port or 17800), token, printer)
        except Exception as exc:
            return {"ok": False, "error": '启动失败：{}'.format(exc)}
    def web_print_stop(self) -> Dict[str, Any]:
        try:
            from core.silent_print import stop_web_server
            return stop_web_server()
        except Exception as exc:
            return {"ok": False, "error": '停止失败：{}'.format(exc)}
    def qr_png(self, text: str = "") -> Dict[str, Any]:
        try:
            from core.qr_code import available, make_png
            if not available():
                return {"ok": False, "error": '未安装 qrcode/Pillow'}
            import base64
            import tempfile
            path = Path(tempfile.gettempdir()) / "printer_agent_phone_qr.png"
            if not make_png(text, str(path)):
                return {"ok": False, "error": '生成二维码失败'}
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            return {"ok": True, "data_url": "data:image/png;base64," + data}
        except Exception as exc:
            return {"ok": False, "error": '生成二维码失败：{}'.format(exc)}
    def knowledge_list(self) -> Dict[str, Any]:
        try:
            from core.knowledge import ALL_KB
            from core.actions import list_all_actions
        except Exception as exc:
            return {"ok": False, "error": '读取知识库失败：{}'.format(exc),
                    "items": [], "scenes": [], "stats": {}}
        items = [dict(entry) for entry in ALL_KB]
        whitelist = {a["id"] for a in list_all_actions()}
        scenes = sorted({str(e.get("scene") or "") for e in items if e.get("scene")})
        executable = sum(1 for e in items if e.get("action_id") in whitelist)
        return {"ok": True, "items": items, "scenes": scenes,
                "stats": {"total": len(items), "executable": executable,
                          "advisory": len(items) - executable}}
    def knowledge_search(self, query: str = "") -> Dict[str, Any]:
        try:
            from core.knowledge import match_error_code
            return {"ok": True, "items": match_error_code(query)}
        except Exception as exc:
            return {"ok": False, "error": '检索失败：{}'.format(exc), "items": []}
    def decision_node(self, node_id: str = "start") -> Dict[str, Any]:
        try:
            from core.decision_tree import DECISION_TREE
        except Exception as exc:
            return {"ok": False, "error": '读取决策树失败：{}'.format(exc)}
        key = node_id if node_id in DECISION_TREE else "start"
        return {"ok": True, "id": key, "node": DECISION_TREE.get(key) or {}}
    def share_assess(self, role: str = "printer_host") -> Dict[str, Any]:
        try:
            from core.share_wizard import assess
            result = assess(self._last_data, role)
        except Exception as exc:
            return {"ready": False, "error": '评估失败：{}'.format(exc),
                    "checks": [], "fails": 0, "warns": 0, "actions": []}
        printers = []
        for printer in getattr(self._last_data, "printers", []) or []:
            if isinstance(printer, dict) and printer.get("Name"):
                printers.append(str(printer["Name"]))
        result["printers"] = printers
        result["timestamp"] = getattr(self._last_data, "timestamp", "")
        return result
    def share_knowledge(self, query: str = "") -> Dict[str, Any]:
        try:
            from core.knowledge import ALL_KB, match_error_code
            text = str(query or "").strip()
            if text:
                items = match_error_code(text)
            else:
                items = [e for e in ALL_KB if '共享' in str(e.get("scene") or "")]
            return {"ok": True, "items": items[:6]}
        except Exception as exc:
            return {"ok": False, "error": '匹配失败：{}'.format(exc), "items": []}
    def print_test_page(self, printer: str = "") -> Dict[str, Any]:
        try:
            from core.print_studio import print_test_page
            return {"ok": bool(print_test_page(printer))}
        except Exception as exc:
            return {"ok": False, "error": '发送失败：{}'.format(exc)}
    def studio_printers(self) -> Dict[str, Any]:
        try:
            from core.print_studio import list_printers
            return {"ok": True, "items": list_printers()}
        except Exception as exc:
            return {"ok": False, "error": '读取打印机失败：{}'.format(exc), "items": []}
    def studio_enable_pdf(self) -> Dict[str, Any]:
        try:
            from core.print_studio import enable_pdf_printer
            return enable_pdf_printer()
        except Exception as exc:
            return {"ok": False, "error": '启用 PDF 虚拟打印机失败：{}'.format(exc)}
    def studio_share(self, printer: str = "", share: str = "") -> Dict[str, Any]:
        try:
            from core.print_studio import share_printer
            return share_printer(printer, share)
        except Exception as exc:
            return {"ok": False, "error": '共享失败：{}'.format(exc)}
    def studio_test_page(self, printer: str = "") -> Dict[str, Any]:
        try:
            from core.print_studio import print_test_page
            return {"ok": bool(print_test_page(printer))}
        except Exception as exc:
            return {"ok": False, "error": '发送测试页失败：{}'.format(exc)}
    def open_printer_settings(self) -> Dict[str, Any]:
        try:
            from core.print_studio import open_printer_settings
            return {"ok": bool(open_printer_settings())}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def choose_print_files(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": '窗口尚未就绪'}
        try:
            import webview
            picked = self._window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=True,
                file_types=('可打印文件 (*.pdf;*.doc;*.docx;*.xls;*.xlsx;*.ppt;*.pptx;*.png;*.jpg;*.jpeg)',
                            '所有文件 (*.*)'))
        except Exception as exc:
            return {"ok": False, "error": '打开文件选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": '未选择文件'}
        return {"ok": True, "paths": list(picked)}
    def studio_batch_print(self, paths: Any = None, printer: str = "",
                           copies: Any = 1) -> Dict[str, Any]:
        items = [str(p) for p in (paths or []) if str(p).strip()]
        if not items:
            return {"ok": False, "error": '未选择文件'}
        try:
            from core.print_studio import print_files
            results = print_files(items, printer, int(copies or 1))
        except Exception as exc:
            return {"ok": False, "error": '批量打印失败：{}'.format(exc)}
        ok_count = sum(1 for item in results if item.get("ok"))
        return {"ok": ok_count == len(results), "results": results,
                "ok_count": ok_count, "total": len(results)}
    def export_evidence(self) -> Dict[str, Any]:
        if self._last_data is None:
            return {"ok": False, "error": '需要先执行一次诊断，再导出证据包'}
        try:
            from types import SimpleNamespace
            from core.print_extra import export_evidence
            outcome = SimpleNamespace(
                data=self._last_data,
                layers=getattr(self._last_data, "layers", []) or [],
                timestamp=getattr(self._last_data, "timestamp", ""),
            )
            return export_evidence(outcome)
        except Exception as exc:
            return {"ok": False, "error": '导出失败：{}'.format(exc)}
    def test_ai_connection(self, data: Any = None) -> Dict[str, Any]:
        try:
            from ai.engine import AIEngine
            from config import get_ai_config
            saved = get_ai_config()
            merged = dict(saved)
            if isinstance(data, dict):
                for key in ("mode", "base_url", "api_key", "model",
                            'ollama_url', 'ollama_model'):
                    if key in data:
                        merged[key] = str(data.get(key) or "").strip()
                if str(merged.get("api_key") or "").startswith("\u2022\u2022\u2022\u2022"):
                    merged["api_key"] = saved.get("api_key", "")
            engine = AIEngine(merged)
            ok, message = engine.test_connection()
            return {"ok": ok, "message": message}
        except Exception as exc:
            return {"ok": False, "message": '测试失败：{}'.format(exc)}
    def manual_root(self) -> Dict[str, Any]:
        try:
            from core.manual_library import get_root
            return {"ok": True, "root": get_root()}
        except Exception as exc:
            return {"ok": False, "error": '读取手册目录失败：{}'.format(exc), "root": ""}
    def manual_choose_root(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": '窗口尚未就绪'}
        try:
            import webview
            picked = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        except Exception as exc:
            return {"ok": False, "error": '打开目录选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": '未选择目录'}
        path = picked[0] if isinstance(picked, (list, tuple)) else str(picked)
        try:
            from core.manual_library import set_root
            set_root(path)
            return {"ok": True, "root": path}
        except Exception as exc:
            return {"ok": False, "error": '保存目录失败：{}'.format(exc)}
    def manual_scan(self) -> Dict[str, Any]:
        try:
            from core.manual_library import scan, get_root
            result = scan(get_root())
        except Exception as exc:
            return {"ok": False, "error": '扫描失败：{}'.format(exc), "items": []}
        self._manual_items = result.get("items") or []
        return {"ok": not result.get("error"), **result}
    def manual_open(self, path: str = "") -> Dict[str, Any]:
        try:
            from core.manual_library import open_path
            return {"ok": bool(open_path(path))}
        except Exception as exc:
            return {"ok": False, "error": '打开失败：{}'.format(exc)}
    def manual_recommend(self) -> Dict[str, Any]:
        if not self._manual_items:
            return {"ok": True, "items": [], "reason": '手册库尚未扫描'}
        if self._last_data is None:
            return {"ok": True, "items": [], "reason": '需要先诊断'}
        try:
            from core.manual_library import recommend
            printers = getattr(self._last_data, "printers", []) or []
            drivers = getattr(self._last_data, "drivers", []) or []
            return {"ok": True,
                    "items": recommend(printers, drivers, self._manual_items)}
        except Exception as exc:
            return {"ok": False, "error": '推荐失败：{}'.format(exc), "items": []}
    def manual_dependencies(self) -> Dict[str, Any]:
        try:
            from core.manual_library import dependencies
            return {"ok": True, "deps": dependencies()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "deps": {}}
    def manual_extract(self, path: str = "") -> Dict[str, Any]:
        try:
            from core.manual_library import extract_pdf_text
            return extract_pdf_text(path)
        except Exception as exc:
            return {"ok": False, "error": '抽取失败：{}'.format(exc)}
    def manual_save_draft(self, filename: str = "", content: str = "") -> Dict[str, Any]:
        try:
            from core.manual_library import save_draft
            path = save_draft(filename, content)
            return {"ok": bool(path), "path": path or "",
                    "error": "" if path else '无法写入草稿目录'}
        except Exception as exc:
            return {"ok": False, "error": '保存失败：{}'.format(exc)}
    def connect_batch(self, devices: Any = None, selected: Any = None) -> Dict[str, Any]:
        try:
            from core.batch_connect import plan_targets, run_batch
            from core.print_ops import connect_printer, probe_remote_shares
        except Exception as exc:
            return {"ok": False, "error": '加载批量接入模块失败：{}'.format(exc)}
        targets = plan_targets(devices or [], selected)
        if not targets:
            return {"ok": False, "error": '没有可接入的设备（只允许已发现设备/已枚举共享）'}
        return run_batch(targets, connect_printer, probe_remote_shares)
    def print_jobs(self, printer: str = "") -> Dict[str, Any]:
        try:
            from core.print_ops import list_jobs
            return list_jobs(printer)
        except Exception as exc:
            return {"ok": False, "error": '读取队列失败：{}'.format(exc), "jobs": []}
    def print_job_action(self, printer: str = "", job_id: Any = 0,
                         action: str = "") -> Dict[str, Any]:
        try:
            from core.print_ops import control_job
            return control_job(printer, job_id, action)
        except Exception as exc:
            return {"ok": False, "error": '队列操作失败：{}'.format(exc)}
    def connect_shared(self, host: str = "", share: str = "") -> Dict[str, Any]:
        try:
            from core.print_ops import connect_printer
            return connect_printer(host, share)
        except Exception as exc:
            return {"ok": False, "error": '连接失败：{}'.format(exc)}
    def probe_shares(self, host: str = "") -> Dict[str, Any]:
        try:
            from core.print_ops import probe_remote_shares
            return probe_remote_shares(host)
        except Exception as exc:
            return {"ok": False, "error": '探测失败：{}'.format(exc), "shares": []}
    def asset_report(self) -> Dict[str, Any]:
        try:
            from core.print_ops import asset_report as _asset
            return _asset()
        except Exception as exc:
            return {"ok": False, "error": '生成资产报告失败：{}'.format(exc)}
    def batch_checkup(self) -> Dict[str, Any]:
        try:
            from core.print_ops import batch_checkup as _batch
            return _batch()
        except Exception as exc:
            return {"ok": False, "error": '批量体检失败：{}'.format(exc), "printers": []}
    def open_local_file(self, path: str = "") -> Dict[str, Any]:
        try:
            from core.driver_library import open_path
            return {"ok": bool(open_path(path))}
        except Exception as exc:
            return {"ok": False, "error": '打开文件失败：{}'.format(exc)}
    def evidence_data(self) -> Dict[str, Any]:
        if self._last_data is None:
            return {"ok": False, "error": '需要先执行一次诊断'}
        data = self._last_data
        layers = getattr(data, "layers", []) or []
        payload = data.to_dict() if hasattr(data, "to_dict") else {}
        try:
            from core.decision_tree import build_recommendations
            steps = build_recommendations(getattr(data, "role", "unknown"), layers)
        except Exception:
            steps = []
        advice = {}
        for step in steps:
            advice.setdefault(step.get("layer"), step)
        return {
            "ok": True,
            "timestamp": getattr(data, "timestamp", ""),
            "role": getattr(data, "role", "unknown"),
            "layers": [
                {"name": layer.name, "verdict": layer.verdict, "detail": layer.detail,
                 "evidence_ids": list(getattr(layer, "evidence_ids", []) or []),
                 "suggestion": advice.get(layer.name)}
                for layer in layers
            ],
            "steps": steps,
            "data": payload,
        }
    def ai_preview(self) -> Dict[str, Any]:
        if self._last_data is None:
            return {"ok": False, "error": '需要先执行一次诊断', "rows": []}
        payload = self._last_data.to_dict() if hasattr(self._last_data, "to_dict") else {}
        layers = payload.get("layers") or []
        rows = [
            {"label": '系统信息', "value": payload.get("system", {})},
            {"label": "Spooler 状态", "value": payload.get("spooler", {})},
            {"label": '打印机数量', "value": len(payload.get("printers", []) or [])},
            {"label": '网络配置', "value": payload.get("network", {})},
            {"label": '防火墙', "value": payload.get("firewall", {})},
            {"label": '注册表策略', "value": payload.get("registry", {})},
            {"label": 'SMB 配置', "value": payload.get("smb", {})},
            {"label": '八层结论',
             "value": ["{}={}".format(item.get("name"), item.get("verdict")) for item in layers]},
        ]
        return {"ok": True, "rows": rows}
    def ai_analyze(self, error_code: str = "") -> Dict[str, Any]:
        if self._last_data is None:
            return {"ok": False, "error": "AI 分析必须基于真实诊断证据，请先执行诊断"}
        try:
            from ai.engine import AIEngine
            from config import get_ai_config
            engine = AIEngine(get_ai_config())
            mode = (engine.config or {}).get("mode", "offline")
            if mode == "cloud" and not (engine.config or {}).get("api_key"):
                return {"ok": True, "mode": "desk",
                        "text": "这台电脑没有可用的 API Key。请到对话里说明现象，本机单机会直接查打印机和磁盘。"}
            text = engine.analyze(self._last_data, error_code=error_code or "")
            return {"ok": True, "text": text, "mode": mode}
        except Exception as exc:
            return {"ok": False, "error": 'AI 分析失败：{}'.format(exc)}
    def agent_status(self) -> Dict[str, Any]:
        """智能体页顶部状态：模式、模型、是否已配置 Key（不返回明文）。"""
        ai = app_config.load_config().get("ai") or {}
        mode = str(ai.get("mode") or "offline")
        has_key = bool(ai.get("api_key"))
        if mode == "desk" or (mode == "cloud" and not has_key):
            effective = "desk"
            model = "本机单机"
        elif mode == "cloud":
            effective = "cloud"
            model = str(ai.get("model") or "")
        else:
            effective = "offline"
            model = str(ai.get("ollama_model") or "")
        with self._agent_lock:
            running = bool(self._agent_state and not self._agent_state.get("done"))
        tools = 0
        try:
            from ai.agent import TOOL_INDEX
            tools = len(TOOL_INDEX)
        except Exception:
            tools = 0
        return {
            "ok": True,
            "mode": mode,
            "effective": effective,
            "model": model,
            "has_key": has_key,
            "running": running,
            "tools": tools,
        }

    def agent_chat(self, message: str = "", history: Any = None) -> Dict[str, Any]:
        """兼容旧调用的单轮对话；新前端使用 agent_start / agent_poll。"""
        text = str(message or "").strip()
        if not text:
            return {"ok": False, "error": "消息为空"}
        try:
            from ai.engine import AIEngine
            from config import get_ai_config
            engine = AIEngine(get_ai_config())
            cfg = engine.config or {}
            mode = str(cfg.get("mode") or "offline")
            if mode == "desk" or (mode == "cloud" and not cfg.get("api_key")):
                from ai.agent import Agent
                events = Agent(engine).chat(text, allow_mutating=False)
                spoken = [str(item.get("content") or "") for item in events
                          if item.get("type") == "message" and item.get("role") == "assistant"]
                return {"ok": True, "text": spoken[-1] if spoken else "",
                        "tool_calls": [], "mode": "desk", "model": "本机单机"}
            messages = [{"role": "system", "content": AGENT_SYSTEM_PROMPT}]
            rows = history if isinstance(history, (list, tuple)) else []
            for row in rows[-12:]:
                if not isinstance(row, dict):
                    continue
                role = str(row.get("role") or "")
                content = str(row.get("content") or "")
                if role in ("user", "assistant") and content:
                    messages.append({"role": role, "content": content})
            messages.append({"role": "user", "content": text})
            reply = engine.chat(messages)
            return {
                "ok": True,
                "text": (reply.get("content") or "").strip(),
                "tool_calls": reply.get("tool_calls") or [],
                "mode": mode,
                "model": cfg.get("model") or cfg.get("ollama_model") or "",
            }
        except Exception as exc:
            return {"ok": False, "error": "AI 对话失败：{}".format(exc)}

    # ------------------------------------------------------------ 智能体：后台运行 + 轮询
    @staticmethod
    def _agent_cfg_signature(cfg: Dict[str, Any]) -> tuple:
        return (
            str(cfg.get("mode") or "offline"),
            str(cfg.get("base_url") or ""),
            str(cfg.get("model") or ""),
            bool(cfg.get("api_key")),
            str(cfg.get("ollama_url") or ""),
            str(cfg.get("ollama_model") or ""),
        )

    def _agent_instance(self):
        from ai.agent import Agent
        from ai.engine import AIEngine
        from config import get_ai_config
        cfg = get_ai_config()
        signature = self._agent_cfg_signature(cfg)
        if self._agent is None or self._agent_signature != signature:
            self._agent = Agent(AIEngine(cfg), ui=_AgentUIBridge(self))
            self._agent_signature = signature
        return self._agent

    def _agent_emit(self, event: Dict[str, Any]) -> None:
        """记录一条智能体事件，并立即推给前端（推拉并行）。"""
        if not isinstance(event, dict):
            return
        with self._agent_lock:
            state = self._agent_state
            if not state:
                return
            safe = _json_safe(event)
            # seq = 该事件在 state["events"] 里的下标，前端靠它与 poll 的 cursor 对齐
            seq = len(state["events"])
            state["events"].append(safe)
            run_id = str(state.get("id") or "")
        # 推送必须放在锁外：evaluate_js 是跨线程调用，会同步到 UI 线程执行，
        # 而 UI 线程此时可能正在调 agent_poll 等这把锁 —— 锁内推送就是自锁。
        self._agent_push(run_id, seq, safe)

    def _agent_push(self, run_id: str, seq: int, event: Dict[str, Any]) -> None:
        """把事件推给前端 window.__paAgentOnEvent(run_id, seq, event)。

        推送是**尽力而为**：任何失败都只记 debug，因为前端还有低频轮询兜底。
        窗口没 attach（如无头运行、RPC 壳）时直接返回，行为与改造前一致。
        """
        if not run_id:
            return
        window = self._window
        if window is None:
            return
        evaluate = getattr(window, "evaluate_js", None)
        if not callable(evaluate):
            return
        try:
            payload = _js_literal({"run_id": run_id, "seq": seq, "event": event})
            evaluate(
                "window.__paAgentOnEvent && window.__paAgentOnEvent(%s)" % payload
            )
        except Exception:
            # 不能让推送把对话弄断。前端 5s 兜底轮询会把漏掉的事件补齐。
            import app_log
            app_log.get_logger("bridge").debug("智能体事件推送失败", exc_info=True)

    def _agent_confirm_tool(self, request: Any) -> bool:
        """Agent 线程调用：推送确认请求并等待前端决定。超时视为取消。"""
        request_id = uuid.uuid4().hex
        reversible = getattr(request, "reversible", None)
        event = {
            "type": "confirm_request",
            "id": request_id,
            "tool": str(getattr(request, "tool_name", "") or ""),
            "detail": str(getattr(request, "tool_desc", "") or ""),
            "args": _json_safe(getattr(request, "args", {}) or {}),
            "risk": str(getattr(request, "risk", "medium") or "medium"),
            "requires_typed_confirm": bool(getattr(request, "requires_typed_confirm", False)),
            # 实际将执行的动作与命令摘要：取自白名单注册表，不经过模型，
            # 让用户看得见"点下去到底跑什么"，而不是只信一句描述。
            "action_id": str(getattr(request, "action_id", "") or ""),
            "command_summary": str(getattr(request, "command_summary", "") or ""),
            "reversible": bool(reversible) if isinstance(reversible, bool) else None,
        }
        waiter = threading.Event()
        with self._agent_lock:
            state = self._agent_state
            if state is None:
                return False
            state["confirm_event"] = waiter
            state["confirm_id"] = request_id
            state["confirm_answer"] = False
            state["confirm_requires_typed"] = bool(event["requires_typed_confirm"])
            state["events"].append(event)
        answered = waiter.wait(timeout=300)
        with self._agent_lock:
            state = self._agent_state
            if state is not None and state.get("confirm_event") is waiter:
                state["confirm_event"] = None
                state["confirm_id"] = ""
            approved = bool(state.get("confirm_answer")) if state is not None else False
        if not answered:
            self._agent_emit({"type": "confirm_result", "approved": False,
                              "reason": "等待确认超时，已按取消处理"})
        return approved

    def _agent_run_worker(self, run_id: str, message: str,
                          allow_mutating: bool) -> None:
        try:
            agent = self._agent_instance()
            agent.chat(message, allow_mutating=allow_mutating)
        except Exception as exc:
            self._agent_emit({"type": "error",
                              "content": "智能体运行失败：{}".format(exc)})
            self._agent_emit({"type": "done", "steps": 0})
        finally:
            with self._agent_lock:
                state = self._agent_state
                if state is not None and state.get("id") == run_id:
                    state["done"] = True
                    state["finished_at"] = time.time()
                    waiter = state.get("confirm_event")
                    if waiter is not None:
                        state["confirm_answer"] = False
                        state["confirm_event"] = None
                        state["confirm_id"] = ""
                        waiter.set()

    def agent_start(self, message: str = "", history: Any = None,
                    allow_mutating: bool = True) -> Dict[str, Any]:
        """启动一次后台 Agent 运行，立即返回 run_id；前端用 agent_poll 取事件。"""
        text = str(message or "").strip()
        if not text:
            return {"ok": False, "error": "消息为空"}
        try:
            from config import get_ai_config
            cfg = get_ai_config()
        except Exception as exc:
            return {"ok": False, "error": "读取 AI 配置失败：{}".format(exc)}
        mode = str(cfg.get("mode") or "offline")
        if mode == "desk" or (mode == "cloud" and not cfg.get("api_key")):
            model = "本机单机"
        else:
            model = str(cfg.get("model") if mode == "cloud" else cfg.get("ollama_model") or "")

        with self._agent_lock:
            state = self._agent_state
            if state is not None and not state.get("done"):
                return {"ok": False, "error": "上一条消息还在处理中，请稍候或先取消"}
            run_id = uuid.uuid4().hex[:12]
            new_state: Dict[str, Any] = {
                "id": run_id,
                "events": [],
                "done": False,
                "aborted": False,
                "confirm_event": None,
                "confirm_id": "",
                "confirm_answer": False,
                "confirm_requires_typed": False,
                "started_at": time.time(),
            }
            self._agent_state = new_state
            thread = threading.Thread(
                target=self._agent_run_worker,
                args=(run_id, text, bool(allow_mutating)),
                name="agent-run-{}".format(run_id),
                daemon=True,
            )
            new_state["thread"] = thread
            thread.start()
        return {"ok": True, "run_id": run_id, "mode": mode, "model": model}

    def agent_poll(self, run_id: str = "", cursor: Any = 0) -> Dict[str, Any]:
        """按游标读取事件；cursor 传上次返回的 cursor。"""
        with self._agent_lock:
            state = self._agent_state
            if state is None or str(state.get("id") or "") != str(run_id or ""):
                return {"ok": False, "error": "会话不存在或已结束",
                        "events": [], "cursor": int(cursor or 0), "done": True}
            try:
                start = max(0, int(cursor or 0))
            except (TypeError, ValueError):
                start = 0
            events = list(state.get("events") or [])[start:]
            return {
                "ok": True,
                "events": events,
                "cursor": start + len(events),
                "done": bool(state.get("done")),
                "running": not bool(state.get("done")),
                "waiting_confirm": bool(state.get("confirm_event")),
            }

    def agent_confirm(self, run_id: str = "", request_id: str = "",
                      approved: bool = False, typed_confirm: str = "") -> Dict[str, Any]:
        """前端确认变更工具：approved=false 取消；高风险需 typed_confirm=CONFIRM。"""
        with self._agent_lock:
            state = self._agent_state
            if state is None or str(state.get("id") or "") != str(run_id or ""):
                return {"ok": False, "error": "会话不存在或已结束"}
            waiter = state.get("confirm_event")
            if waiter is None or str(state.get("confirm_id") or "") != str(request_id or ""):
                return {"ok": False, "error": "确认请求已失效"}
            if approved and state.get("confirm_requires_typed"):
                if str(typed_confirm or "").strip().upper() != "CONFIRM":
                    return {"ok": False, "error": "高风险操作需要输入 CONFIRM 才能执行"}
            state["confirm_answer"] = bool(approved)
            state["confirm_event"] = None
            state["confirm_id"] = ""
            waiter.set()
        self._agent_emit({"type": "confirm_result", "approved": bool(approved)})
        return {"ok": True, "approved": bool(approved)}

    def agent_cancel(self, run_id: str = "") -> Dict[str, Any]:
        """取消当前 Agent 运行；等待中的确认按取消处理。"""
        with self._agent_lock:
            state = self._agent_state
            if state is None or str(state.get("id") or "") != str(run_id or ""):
                return {"ok": False, "error": "会话不存在或已结束"}
            state["aborted"] = True
            waiter = state.get("confirm_event")
            if waiter is not None:
                state["confirm_answer"] = False
                state["confirm_event"] = None
                state["confirm_id"] = ""
                waiter.set()
        if self._agent is not None:
            try:
                self._agent.abort()
            except Exception:
                # 用户点了“停止”但没停下来，且界面会显示已停止 —— 必须留痕。
                import app_log
                app_log.get_logger("bridge").warning(
                    "中止智能体失败：点了停止但后台可能仍在跑", exc_info=True)
        return {"ok": True}

    def agent_reset(self) -> Dict[str, Any]:
        """开始新会话：清空对话上下文，保留 AI 配置。"""
        with self._agent_lock:
            state = self._agent_state
            if state is not None and not state.get("done"):
                return {"ok": False, "error": "当前还有任务在执行，请先取消"}
            self._agent = None
            self._agent_signature = None
            self._agent_state = None
        return {"ok": True}
    def snapshot_capabilities(self) -> Dict[str, Any]:
        try:
            from core.snapshot import REGISTRY_KEYS_TO_SNAPSHOT, SNAPSHOT_DIR
        except Exception as exc:
            return {"ok": False, "error": '读取快照能力失败：{}'.format(exc)}
        return {
            "ok": True,
            "included": [
                '5 个注册表分支（打印、PointAndPrint 策略、Spooler 服务、LanmanWorkstation、HKCU\\Printers）',
                '9 个服务的启动类型与运行状态',
                '网络连接配置文件的类别',
            ],
            "excluded": [
                '打印队列中的作业',
                '已安装的打印驱动',
                '打印机对象',
                '打印机端口',
                '防火墙规则的启用状态',
            ],
            "registry_keys": list(REGISTRY_KEYS_TO_SNAPSHOT),
            "dir": str(SNAPSHOT_DIR),
        }
    def list_snapshots(self) -> Dict[str, Any]:
        try:
            from core.snapshot import list_snapshots as _list
            return {"ok": True, "items": _list()}
        except Exception as exc:
            return {"ok": False, "error": '读取快照失败：{}'.format(exc), "items": []}
    def create_snapshot(self, reason: str = '手动创建') -> Dict[str, Any]:
        try:
            from core.snapshot import create_snapshot as _create
            snapshot_id, path = _create(reason or '手动创建')
            return {"ok": True, "snapshot_id": snapshot_id, "path": path}
        except Exception as exc:
            return {"ok": False, "error": '创建快照失败：{}'.format(exc)}
    def restore_snapshot(self, snapshot_id: str = "") -> Dict[str, Any]:
        try:
            from core.snapshot import restore_snapshot as _restore
            ok, message = _restore(snapshot_id)
            return {"ok": ok, "message": message}
        except Exception as exc:
            return {"ok": False, "error": '还原快照失败：{}'.format(exc)}
    def cloud_overview(self) -> Dict[str, Any]:
        try:
            from core.cloud_print import scan, get_root
            from core.silent_print import server_status, local_ips
        except Exception as exc:
            return {"ok": False, "error": '加载云打印模块失败：{}'.format(exc)}
        scanned = scan()
        return {
            "ok": not scanned.get("error"),
            "root": scanned.get("root", get_root()),
            "items": scanned.get("items") or [],
            "truncated": bool(scanned.get("truncated")),
            "error": scanned.get("error") or "",
            "server": server_status(),
            "ips": local_ips(),
        }
    def cloud_choose_root(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": '窗口尚未就绪'}
        try:
            import webview
            picked = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        except Exception as exc:
            return {"ok": False, "error": '打开目录选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": '未选择目录'}
        path = picked[0] if isinstance(picked, (list, tuple)) else str(picked)
        try:
            from core.cloud_print import set_root
            set_root(path)
            return {"ok": True, "root": path}
        except Exception as exc:
            return {"ok": False, "error": '保存目录失败：{}'.format(exc)}
    def cloud_open(self, path: str = "") -> Dict[str, Any]:
        try:
            from core.cloud_print import open_path
            return {"ok": bool(open_path(path))}
        except Exception as exc:
            return {"ok": False, "error": '打开失败：{}'.format(exc)}
    def cloud_launch(self, path: str = "") -> Dict[str, Any]:
        try:
            from core.cloud_print import launch
            return launch(path)
        except Exception as exc:
            return {"ok": False, "error": '启动失败：{}'.format(exc)}
    def silent_start(self, port: Any = 17798, token: str = "",
                     printer: str = "") -> Dict[str, Any]:
        try:
            from core.silent_print import start_server
            return start_server(int(port or 17798), token, printer)
        except Exception as exc:
            return {"ok": False, "error": '启动服务失败：{}'.format(exc)}
    def silent_stop(self) -> Dict[str, Any]:
        try:
            from core.silent_print import stop_server
            return stop_server()
        except Exception as exc:
            return {"ok": False, "error": '停止服务失败：{}'.format(exc)}
    def silent_test(self, host: str = "", port: Any = 17798) -> Dict[str, Any]:
        try:
            from core.silent_print import test_connection
            return test_connection(host, int(port or 17798))
        except Exception as exc:
            return {"ok": False, "error": '测试连接失败：{}'.format(exc)}
    def silent_send(self, host: str = "", port: Any = 17798, path: str = "",
                    token: str = "") -> Dict[str, Any]:
        try:
            from core.silent_print import send_pdf
            return send_pdf(host, int(port or 17798), path, token)
        except Exception as exc:
            return {"ok": False, "error": '发送失败：{}'.format(exc)}
    def choose_pdf(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": '窗口尚未就绪'}
        try:
            import webview
            picked = self._window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False,
                file_types=('PDF 文件 (*.pdf)', '所有文件 (*.*)'))
        except Exception as exc:
            return {"ok": False, "error": '打开文件选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": "未选择文件"}
        return {"ok": True, "path": picked[0] if isinstance(picked, (list, tuple)) else str(picked)}
    def external_tools(self) -> Dict[str, Any]:
        try:
            from core.external import list_tools
            return {"ok": True, "items": list_tools()}
        except Exception as exc:
            return {"ok": False, "error": '读取外部工具失败：{}'.format(exc), "items": []}
    def external_add(self, name: str = "", path: str = "", args: str = "",
                     note: str = "", elevate: Any = False) -> Dict[str, Any]:
        try:
            from core.external import add_tool
            tool, error = add_tool(name, path, args, note, bool(elevate))
            return {"ok": bool(tool), "tool": tool, "error": error}
        except Exception as exc:
            return {"ok": False, "error": '登记失败：{}'.format(exc)}
    def external_remove(self, tool_id: str = "") -> Dict[str, Any]:
        try:
            from core.external import remove_tool
            return {"ok": bool(remove_tool(tool_id))}
        except Exception as exc:
            return {"ok": False, "error": '移除失败：{}'.format(exc)}
    def external_launch(self, tool_id: str = "") -> Dict[str, Any]:
        try:
            from core.external import launch_tool
            return launch_tool(tool_id)
        except Exception as exc:
            return {"ok": False, "error": '启动失败：{}'.format(exc)}
    def choose_external_path(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": '窗口尚未就绪'}
        try:
            import webview
            picked = self._window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False,
                file_types=('可执行文件 (*.exe;*.bat;*.cmd;*.com)', '所有文件 (*.*)'))
        except Exception as exc:
            return {"ok": False, "error": '打开文件选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": '未选择文件'}
        return {"ok": True, "path": picked[0] if isinstance(picked, (list, tuple)) else str(picked)}
    def update_status(self) -> Dict[str, Any]:
        try:
            from core.collectors import run_ps
            raw = run_ps(
                "$p='HKLM:\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings'; "
                "$v=Get-ItemProperty -Path $p -ErrorAction SilentlyContinue; "
                "[ordered]@{expiry=[string]$v.PauseUpdatesExpiryTime; "
                "feature=[string]$v.PauseFeatureUpdatesEndTime; "
                "quality=[string]$v.PauseQualityUpdatesEndTime} | ConvertTo-Json -Compress",
                timeout=15)
            import json
            data = json.loads(raw) if raw and not raw.startswith("[采集失败]") else {}
        except Exception as exc:
            return {"ok": False, "error": '读取更新暂停状态失败：{}'.format(exc),
                    "paused": False, "expiry": ""}
        expiry = str((data or {}).get("expiry") or "").strip()
        return {"ok": True, "paused": bool(expiry), "expiry": expiry,
                "feature": str((data or {}).get("feature") or ""),
                "quality": str((data or {}).get("quality") or "")}
    def update_pause(self, days: Any = 30) -> Dict[str, Any]:
        try:
            from core.print_studio import pause_windows_update
            return pause_windows_update(int(days or 30))
        except Exception as exc:
            return {"ok": False, "error": '暂停更新失败：{}'.format(exc)}
    def update_resume(self) -> Dict[str, Any]:
        try:
            from core.print_studio import resume_windows_update
            return resume_windows_update()
        except Exception as exc:
            return {"ok": False, "error": '恢复更新失败：{}'.format(exc)}
    def xiucai_status(self) -> Dict[str, Any]:
        try:
            from core.print_studio import xiucai_status
            return {"ok": True, **xiucai_status()}
        except Exception as exc:
            return {"ok": False, "error": '读取秀才状态失败：{}'.format(exc)}
    def xiucai_launch(self) -> Dict[str, Any]:
        try:
            from core.print_studio import launch_xiucai
            return launch_xiucai()
        except Exception as exc:
            return {"ok": False, "error": '启动秀才失败：{}'.format(exc)}
    def xiucai_set_path(self, path: str = "") -> Dict[str, Any]:
        try:
            from core.print_studio import set_xiucai_path
            set_xiucai_path(path)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": '保存路径失败：{}'.format(exc)}
    def choose_xiucai(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": '窗口尚未就绪'}
        try:
            import webview
            picked = self._window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False,
                file_types=('秀才 USB (*.exe)', '所有文件 (*.*)'))
        except Exception as exc:
            return {"ok": False, "error": '打开文件选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": '未选择文件'}
        path = picked[0] if isinstance(picked, (list, tuple)) else str(picked)
        return self.xiucai_set_path(path)
    # ---------------------------------------------------------------- ____?    
    def toolbox_snapshot(self) -> Dict[str, Any]:
        try:
            from core.toolbox import gather
            data = gather(fast=False)
        except Exception as exc:
            return {"ok": False, "error": '采集工具箱数据失败：{}'.format(exc)}
        payload = dict(data or {})
        payload["ok"] = True
        return payload
    def toolbox_actions(self) -> Dict[str, Any]:
        try:
            from core.toolbox import TOOL_ACTIONS
        except Exception as exc:
            return {"ok": False, "error": '读取工具箱动作失败：{}'.format(exc), "items": []}
        items = [
            {
                "id": action["id"],
                "name": action["name"],
                "risk": action.get("risk", "low"),
                "description": action.get("description", ""),
                "reversible": bool(action.get("reversible", False)),
                "security_impact": action.get("security_impact", ""),
            }
            for action in TOOL_ACTIONS
        ]
        return {"ok": True, "items": items}
    def toolbox_run(self, action_id: str = "") -> Dict[str, Any]:
        action_id = str(action_id or "").strip()
        try:
            from core.toolbox import TOOL_ACTIONS
            from core.elevation import run_elevated_action
        except Exception as exc:
            return {"ok": False, "error": '工具箱动作不可用：{}'.format(exc)}
        if action_id not in {item["id"] for item in TOOL_ACTIONS}:
            return {"ok": False, "error": '未登记的工具箱动作：{}'.format(action_id)}
        started = time.time()
        try:
            result = run_elevated_action(action_id)
        except Exception as exc:
            return {"ok": False, "state": "fail", "title": '执行异常', "detail": str(exc)}
        from core.auto_fix import interpret_action_result
        info = interpret_action_result(result)
        payload = result if isinstance(result, dict) else {}
        failed = not bool(payload.get("ok"))
        return {
            "ok": bool(payload.get("ok")),
            "state": info["state"],
            "title": info["title"],
            "detail": info["detail"],
            "snapshot_id": payload.get("snapshot_id"),
            "elapsed_ms": int((time.time() - started) * 1000),
            "reason_code": payload.get("reason_code") if failed else "",
            "reason_label": payload.get("reason_label") if failed else "",
            "fallback": payload.get("fallback") if failed else [],
            "manual_command": payload.get("manual_command") if failed else "",
        }
    def toolbox_open_panel(self, key: str = "") -> Dict[str, Any]:
        try:
            from core.toolbox import open_panel
            if open_panel(str(key or "").strip()):
                return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": '打开系统面板失败：{}'.format(exc)}
        return {"ok": False, "error": '未知系统面板：{}'.format(key)}
    def toolbox_scan_lan(self, prefix: str = "") -> Dict[str, Any]:
        try:
            from core.toolbox import default_prefix, scan_lan
            target = str(prefix or "").strip() or default_prefix()
            hosts = scan_lan(target)
        except Exception as exc:
            return {"ok": False, "error": '网段扫描失败：{}'.format(exc), "hosts": []}
        return {"ok": True, "prefix": target, "hosts": hosts}
    def toolbox_ping(self, host: str = "", count: Any = 4) -> Dict[str, Any]:
        try:
            from core.toolbox import ping_host
            output = ping_host(host, int(count or 4))
        except Exception as exc:
            return {"ok": False, "error": 'Ping 失败：{}'.format(exc), "output": ""}
        return {"ok": True, "host": str(host or "").strip(), "output": output}
    def toolbox_ip_plan(self, adapter: str = "", ip: str = "",
                        mask: str = "255.255.255.0", gateway: str = "",
                        dns: str = "") -> Dict[str, Any]:
        try:
            from core.toolbox import build_ip_plan
            plan = build_ip_plan(adapter, ip, mask, gateway, dns)
        except Exception as exc:
            return {"ok": False, "error": '生成 IP 变更计划失败：{}'.format(exc)}
        return {"ok": True, "plan": plan}
    def toolbox_apply_ip(self, adapter: str = "", ip: str = "",
                         mask: str = "255.255.255.0", gateway: str = "",
                         dns: str = "") -> Dict[str, Any]:
        try:
            from core.toolbox import run_elevated_tool
            result = run_elevated_tool("apply_static_ip", {
                "adapter": adapter, "ip": ip, "mask": mask,
                "gateway": gateway, "dns": dns,
            })
        except Exception as exc:
            return {"ok": False, "error": '应用静态 IP 失败：{}'.format(exc)}
        return result if isinstance(result, dict) else {"ok": False, "error": '无返回'}
    def toolbox_restore_dhcp(self, adapter: str = "") -> Dict[str, Any]:
        try:
            from core.toolbox import run_elevated_tool
            result = run_elevated_tool("restore_dhcp", {"adapter": adapter})
        except Exception as exc:
            return {"ok": False, "error": '恢复 DHCP 失败：{}'.format(exc)}
        return result if isinstance(result, dict) else {"ok": False, "error": '无返回'}
    # ------------------------------------------------- _____________v4.7_?    
    def toolbox_capabilities(self) -> Dict[str, Any]:
        """内置能力的依赖可用性（前端据此灰显不可用卡片）。"""
        from core import qr_code
        return {
            "ok": True,
            "qr_generate": qr_code.available(),
            "qr_decode": qr_code.decoder_available(),
            "pdf_text": qr_code.pdf_text_available(),
        }
    def toolbox_qr_generate(self, text: str = "") -> Dict[str, Any]:
        text = str(text or "").strip()
        if not text:
            return {"ok": False, "error": '请输入要生成二维码的内容'}
        try:
            from core.qr_code import available, make_png
            import base64
            import tempfile
            if not available():
                return {"ok": False, "error": '未安装 qrcode/Pillow'}
            target = Path(tempfile.gettempdir()) / "printer_agent_qr_tool.png"
            if not make_png(text, str(target)):
                return {"ok": False, "error": '生成二维码失败'}
            data = base64.b64encode(target.read_bytes()).decode("ascii")
            return {"ok": True, "data_url": "data:image/png;base64," + data,
                    "path": str(target)}
        except Exception as exc:
            return {"ok": False, "error": '生成二维码失败：{}'.format(exc)}
    def toolbox_qr_save(self, data_url: str = "") -> Dict[str, Any]:
        """把生成的二维码保存为用户选择的 PNG 文件。"""
        import base64
        text = str(data_url or "")
        if not text.startswith("data:image/png;base64,"):
            return {"ok": False, "error": '缺少二维码数据'}
        try:
            payload = base64.b64decode(text.split(",", 1)[1])
        except Exception:
            return {"ok": False, "error": '二维码数据无效'}
        if self._window is None:
            return {"ok": False, "error": '窗口尚未就绪'}
        try:
            import webview
            picked = self._window.create_file_dialog(
                webview.SAVE_DIALOG, save_filename="qrcode.png",
                file_types=('PNG 图片 (*.png)',))
        except Exception as exc:
            return {"ok": False, "error": '打开保存对话框失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": '未选择保存位置'}
        try:
            Path(picked[0]).write_bytes(payload)
        except Exception as exc:
            return {"ok": False, "error": '保存失败：{}'.format(exc)}
        return {"ok": True, "path": str(picked[0])}
    def choose_image_path(self, save: bool = False) -> Dict[str, Any]:
        """选择图片（识别用）或保存位置（生成用）。"""
        if self._window is None:
            return {"ok": False, "error": '窗口尚未就绪'}
        try:
            import webview
            if save:
                picked = self._window.create_file_dialog(
                    webview.SAVE_DIALOG, save_filename="qrcode.png",
                    file_types=('PNG 图片 (*.png)',))
            else:
                picked = self._window.create_file_dialog(
                    webview.OPEN_DIALOG, allow_multiple=False,
                    file_types=('图片 (*.png;*.jpg;*.jpeg;*.bmp)', '所有文件 (*.*)'))
        except Exception as exc:
            return {"ok": False, "error": '打开文件选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": '未选择文件'}
        return {"ok": True, "path": picked[0] if isinstance(picked, (list, tuple)) else str(picked)}
    def toolbox_qr_decode(self, path: str = "") -> Dict[str, Any]:
        from core.qr_code import decoder_available, decode_image
        if not decoder_available():
            return {"ok": False, "error": '未安装 pyzbar（二维码识别）'}
        target = str(path or "").strip()
        if not target or not Path(target).is_file():
            return {"ok": False, "error": '请选择有效的图片文件'}
        results = decode_image(target)
        return {"ok": True, "path": target, "count": len(results), "items": results}
    def choose_pdf_path(self) -> Dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": '窗口尚未就绪'}
        try:
            import webview
            picked = self._window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False,
                file_types=('PDF 文档 (*.pdf)', '所有文件 (*.*)'))
        except Exception as exc:
            return {"ok": False, "error": '打开文件选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": '未选择文件'}
        return {"ok": True, "path": picked[0] if isinstance(picked, (list, tuple)) else str(picked)}
    def toolbox_pdf_text(self, path: str = "", max_pages: Any = 0) -> Dict[str, Any]:
        from core.qr_code import pdf_text_available, pdf_text
        if not pdf_text_available():
            return {"ok": False, "error": '未安装 pypdf（PDF 文本抽取）'}
        target = str(path or "").strip()
        if not target or not Path(target).is_file():
            return {"ok": False, "error": '请选择有效的 PDF 文件'}
        try:
            limit = int(max_pages or 0)
        except Exception:
            limit = 0
        return pdf_text(target, limit)
    def toolbox_wifi_profiles(self) -> Dict[str, Any]:
        try:
            from core.toolbox import wifi_profiles
            return {"ok": True, "items": wifi_profiles()}
        except Exception as exc:
            return {"ok": False, "error": '读取 WLAN 配置失败：{}'.format(exc), "items": []}
    def toolbox_wifi_key(self, profile: str = "") -> Dict[str, Any]:
        try:
            from core.toolbox import wifi_profile_key
            return wifi_profile_key(profile)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": '读取失败：{}'.format(exc)}
    def toolbox_activation(self) -> Dict[str, Any]:
        try:
            from core.toolbox import activation_status
            return activation_status()
        except Exception as exc:
            return {"ok": False, "error": '采集激活状态失败：{}'.format(exc)}
    def toolbox_classic_menu_state(self) -> Dict[str, Any]:
        try:
            from core.toolbox import classic_menu_state
            return classic_menu_state()
        except Exception as exc:
            return {"ok": False, "error": '读取失败：{}'.format(exc)}
    def toolbox_set_classic_menu(self, mode: str = "") -> Dict[str, Any]:
        try:
            from core import toolbox
            from core.elevation import run_elevated_payload
        except Exception as exc:
            return {"ok": False, "error": '执行引擎不可用：{}'.format(exc)}
        if str(mode or "").strip() not in ("classic", "modern"):
            return {"ok": False, "error": '模式不合法'}
        try:
            payload = toolbox.build_tool_payload("set_classic_context_menu", {"mode": mode})
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        if payload is None:
            return {"ok": False, "error": '未知动作'}
        payload["params"] = {"mode": str(mode or "").strip()}
        try:
            result = run_elevated_payload(payload)
        except Exception as exc:
            return {"ok": False, "state": "fail", "title": '执行异常', "detail": str(exc)}
        from core.auto_fix import interpret_action_result
        info = interpret_action_result(result)
        payload_result = result if isinstance(result, dict) else {}
        return {
            "ok": bool(payload_result.get("ok")),
            "state": info["state"],
            "title": info["title"],
            "detail": info["detail"],
        }
    def toolbox_schedule_shutdown(self, minutes: Any = 30) -> Dict[str, Any]:
        try:
            value = int(minutes)
        except Exception:
            return {"ok": False, "error": '分钟数不合法'}
        if not (1 <= value <= 1440):
            return {"ok": False, "error": '关机时间只允许 1-1440 分钟'}
        try:
            from core.toolbox import run_elevated_tool
            result = run_elevated_tool("schedule_shutdown", {"minutes": value})
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": '定时关机失败：{}'.format(exc)}
        return result if isinstance(result, dict) else {"ok": False, "error": '无返回'}
    def toolbox_cancel_shutdown(self) -> Dict[str, Any]:
        try:
            from core.toolbox import run_elevated_tool
            result = run_elevated_tool("cancel_shutdown", {})
        except Exception as exc:
            return {"ok": False, "error": '取消失败：{}'.format(exc)}
        return result if isinstance(result, dict) else {"ok": False, "error": '无返回'}

    # ------------------------------------------------ ________________v4.7 ______
    def bundled_tools_status(self) -> Dict[str, Any]:
        """tools/ 目录内置工具的解包状态（前端据此灰显未安装卡片）。"""
        try:
            from core import bundled_tools
            return {"ok": True, "tools": bundled_tools._tools_available()}
        except Exception as exc:
            return {"ok": False, "error": '读取内置工具状态失败：{}'.format(exc), "tools": {}}
    def bundled_umioocr_status(self) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            status = bundled_tools.umiocr_status()
            status["ok"] = True
            return status
        except Exception as exc:
            return {"ok": False, "running": False, "error": str(exc)}
    def bundled_umioocr_start(self) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.umiocr_start(timeout_s=90)
        except Exception as exc:
            return {"ok": False, "error": '启动失败：{}'.format(exc)}
    def bundled_umioocr_stop(self) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.umiocr_stop()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def bundled_ocr_recognize(self, image_path: str = "",
                              language: str = '简体中文') -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.umiocr_recognize(image_path, language=language, timeout_s=180)
        except Exception as exc:
            return {"ok": False, "error": '识别失败：{}'.format(exc)}
    def bundled_everything_status(self) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return {"ok": True, "running": bundled_tools.everything_running()}
        except Exception as exc:
            return {"ok": False, "running": False, "error": str(exc)}
    def bundled_everything_start(self) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.everything_start_service()
        except Exception as exc:
            return {"ok": False, "error": '启动失败：{}'.format(exc)}
    def bundled_everything_stop(self) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.everything_stop_service()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    def bundled_everything_query(self, query: str = "", limit: Any = 50) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.everything_query(query, int(limit or 50))
        except Exception as exc:
            return {"ok": False, "error": '查询失败：{}'.format(exc)}
    def bundled_hardware_summary(self) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.hardware_summary()
        except Exception as exc:
            return {"ok": False, "error": '采集失败：{}'.format(exc)}
    def bundled_hwcheck_launch(self, kind: str = "") -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.hwcheck_launch(kind)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def bundled_internettest_status(self) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.internettest_status()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def bundled_internettest_launch(self) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.internettest_launch()
        except Exception as exc:
            return {"ok": False, "error": '启动失败：{}'.format(exc)}

    def bundled_ext_tools_status(self) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return {"ok": True, "tools": bundled_tools.ext_tools_status()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def bundled_ext_tool_launch(self, key: str = "") -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.ext_tool_launch(str(key or ""))
        except Exception as exc:
            return {"ok": False, "error": '启动失败：{}'.format(exc)}

    def error_code_lookup(self, code: str = "") -> Dict[str, Any]:
        try:
            from core import error_codes
            return error_codes.lookup_error_code(str(code or ""))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def system_health_check(self) -> Dict[str, Any]:
        try:
            from core import bundled_tools
            return bundled_tools.system_health_check()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def file_search(self, query: str = "", root: str = "", limit: int = 50) -> Dict[str, Any]:
        try:
            from core import file_search
            return file_search.search_files(query, root=root, limit=limit)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def locate_app_data(self, app: str = "wechat") -> Dict[str, Any]:
        try:
            from core import file_search
            return file_search.locate_app_data(app)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ---------------------------------------------------------------- UNC ___
    def unc_options(self) -> Dict[str, Any]:
        try:
            from core.toolbox import drivers, printers
            printer_items = printers()
            driver_items = drivers()
        except Exception as exc:
            return {"ok": False, "error": '读取打印机/驱动失败：{}'.format(exc),
                    "printers": [], "drivers": []}
        return {
            "ok": True,
            "printers": [
                {"name": p.get("Name", ""), "driver": p.get("DriverName", ""),
                 "port": p.get("PortName", "")}
                for p in printer_items
            ],
            "drivers": [{"name": d.get("Name", "")} for d in driver_items],
        }
    def unc_map(self, host: str = "", share: str = "", driver: str = "",
                printer_name: str = "") -> Dict[str, Any]:
        try:
            from core.elevation import run_elevated_unc
            result = run_elevated_unc(host, share, driver, printer_name)
        except Exception as exc:
            return {"ok": False, "error": 'UNC 映射失败：{}'.format(exc)}
        return result if isinstance(result, dict) else {"ok": False, "error": '映射无返回'}
    def connect_discovered(self, host: str = "", share: str = "") -> Dict[str, Any]:
        try:
            from core.print_ops import connect_printer
            return connect_printer(host, share)
        except Exception as exc:
            return {"ok": False, "error": '连接共享打印机失败：{}'.format(exc)}

    # ---------------------------------------------------------------- ___/___
    def diagnosis_suggestions(self) -> Dict[str, Any]:
        if self._last_data is None:
            return {"ok": False, "error": '需要先执行一次诊断', "steps": []}
        try:
            from core.decision_tree import build_recommendations
            steps = build_recommendations(
                getattr(self._last_data, "role", "unknown"),
                list(getattr(self._last_data, "layers", []) or []),
            )
        except Exception as exc:
            return {"ok": False, "error": '生成建议失败：{}'.format(exc), "steps": []}
        return {"ok": True, "steps": steps}
    def export_report(self) -> Dict[str, Any]:
        if self._last_data is None:
            return {"ok": False, "error": '需要先执行一次诊断'}
        try:
            from datetime import datetime
            from core.print_extra import EVIDENCE_DIR
            from core.report import export_html_report
            EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = EVIDENCE_DIR / "report_{}.html".format(stamp)
            export_html_report(
                self._last_data,
                list(getattr(self._last_data, "layers", []) or []),
                str(path))
        except Exception as exc:
            return {"ok": False, "error": '导出报告失败：{}'.format(exc)}
        return {"ok": True, "path": str(path)}
    def machine_overview(self, force: bool = False, if_none_match: str = "") -> Dict[str, Any]:
        """首页硬件 + 网络概览；默认复用 30 秒缓存，force=True 强制重新采集。

        if_none_match 传入上次 etag：快照未变化时只返回 not_modified，减少前端渲染。
        """
        try:
            from core import machine
            data = machine.overview(force=bool(force))
        except Exception as exc:
            return {"ok": False, "error": '读取硬件/网络信息失败：{}'.format(exc)}
        payload = dict(data or {})
        payload["ok"] = bool(payload.get("ok"))
        etag = str(payload.get("etag") or "")
        if if_none_match and not force and etag and if_none_match == etag:
            return {
                "ok": True, "not_modified": True, "etag": etag,
                "collected_at": payload.get("collected_at"),
                "ttl": payload.get("ttl"),
                "source": payload.get("source"),
            }
        return payload
    def machine_metrics(self, if_none_match: str = "") -> Dict[str, Any]:
        """CPU / 内存 / 磁盘实时占用；走 Win32 API，不启动 PowerShell。"""
        try:
            from core import machine
            data = machine.metrics()
        except Exception as exc:
            return {"ok": False, "error": '读取实时占用失败：{}'.format(exc)}
        payload = dict(data or {})
        payload["ok"] = bool(payload.get("ok"))
        etag = str(payload.get("etag") or "")
        if if_none_match and etag and if_none_match == etag:
            return {
                "ok": True, "not_modified": True, "etag": etag,
                "collected_at": payload.get("collected_at"),
                "ttl": payload.get("ttl"),
                "source": payload.get("source"),
            }
        return payload
    def system_info(self) -> Dict[str, Any]:
        import platform
        import socket
        cfg = app_config.load_config()
        ai = cfg.get("ai") or {}
        try:
            from core.elevation import is_admin
            elevated = bool(is_admin())
        except Exception:
            elevated = False
        return {
            "ok": True,
            "config_path": str(app_config.CONFIG_FILE),
            "config_dir": str(app_config.CONFIG_DIR),
            "host_name": socket.gethostname(),
            "os": "{} {}".format(platform.system(), platform.release()),
            "python": platform.python_version(),
            "elevated": elevated,
            "ai_mode": str(ai.get("mode") or "offline"),
            "role": str(cfg.get("role") or "unknown"),
            "version": version.APP_VERSION,
        }
    def elevation_audit(self, limit: Any = 50) -> Dict[str, Any]:
        """最近的提权审计记录（新的在前）；不含密码或完整命令行。"""
        try:
            from core.elevation import list_audit
            return list_audit(int(limit or 50))
        except Exception as exc:
            return {"ok": False, "error": '读取提权审计失败：{}'.format(exc), "items": []}
    def ai_status(self) -> Dict[str, Any]:
        cfg = app_config.load_config()
        ai = cfg.get("ai") or {}
        mode = str(ai.get("mode") or "offline")
        has_key = bool(str(ai.get("api_key") or "").strip())
        if mode == "desk":
            ready = True
            label = "本机单机"
            target = ""
        elif mode == "cloud":
            ready = True
            label = "云端已配置" if has_key else "未填 API Key，对话走本机单机"
            target = str(ai.get("base_url") or "")
        else:
            ready = True
            label = "本地 Ollama" if str(ai.get("ollama_url") or "").strip() else "本机单机"
            target = str(ai.get("ollama_url") or "")
        return {"ok": True, "mode": mode, "ready": ready, "label": label,
                "target": target, "has_key": has_key,
                "has_diagnosis": self._last_data is not None}
    # ---------------------------------------------------------------- 窗口未就绪    
    def office_converters(self) -> Dict[str, Any]:
        try:
            from core.office_convert import converters
            data = converters()
        except Exception as exc:
            return {"ok": False, "error": '检测转换器失败：{}'.format(exc)}
        payload = dict(data or {})
        payload["ok"] = True
        return payload
    def office_choose_filee(self) -> Dict[str, Any]:
        try:
            import webview
            window = self._window
            if window is None:
                return {"ok": False, "error": '窗口未就绪'}
            picked = window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False,
                file_types=('Filee 可执行文件 (*.exe)', '所有文件 (*.*)'),
            )
        except Exception as exc:
            return {"ok": False, "error": '打开文件选择失败：{}'.format(exc)}
        if not picked:
            return {"ok": False, "error": '未选择文件'}
        path = picked[0] if isinstance(picked, (list, tuple)) else str(picked)
        return self.office_set_filee(path)
    def office_set_filee(self, path: str = "") -> Dict[str, Any]:
        try:
            from core.office_convert import find_filee, set_filee_path
            if str(path or "").strip():
                set_filee_path(str(path).strip())
            return {"ok": True, "filee": find_filee()}
        except Exception as exc:
            return {"ok": False, "error": '设置 Filee 路径失败：{}'.format(exc)}
    def set_default_printer(self, printer: str = "") -> Dict[str, Any]:
        try:
            from core.toolbox import run_elevated_tool
            result = run_elevated_tool("set_default_printer",
                                       {"printer": str(printer or "").strip()})
        except Exception as exc:
            return {"ok": False, "error": '设置默认打印机失败：{}'.format(exc)}
        payload = result if isinstance(result, dict) else {}
        return {
            "ok": bool(payload.get("ok")),
            "message": payload.get("verify") or payload.get("result") or "",
            "snapshot_id": payload.get("snapshot_id"),
            "error": payload.get("error"),
        }
    def set_print_config(self, printer: str = "", paper: str = "",
                         duplex: str = "", color: str = "") -> Dict[str, Any]:
        try:
            from core.toolbox import run_elevated_tool
            result = run_elevated_tool("set_print_config", {
                "printer": str(printer or "").strip(),
                "paper": str(paper or "").strip(),
                "duplex": str(duplex or "").strip(),
                "color": str(color or "").strip(),
            })
        except Exception as exc:
            return {"ok": False, "error": '修改打印默认设置失败：{}'.format(exc)}
        payload = result if isinstance(result, dict) else {}
        return {
            "ok": bool(payload.get("ok")),
            "message": payload.get("verify") or payload.get("result") or "",
            "snapshot_id": payload.get("snapshot_id"),
            "error": payload.get("error"),
        }
    def printer_acl_elevated(self) -> Dict[str, Any]:
        try:
            import json as _json
            from core.printer_config import acl_flags
            from core.toolbox import run_elevated_tool
            result = run_elevated_tool("read_printer_acl", {})
        except Exception as exc:
            return {"ok": False, "error": '以管理员权限读取 ACL 失败：{}'.format(exc)}
        if not result.get("ok"):
            return result
        text = str(result.get("result") or "").strip()
        try:
            data = _json.loads(text)
        except Exception:
            return {"ok": False, "error": "ACL 返回不是合法 JSON", "raw": text[:500]}
        rows = data if isinstance(data, list) else [data]
        acl = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            sddl = str(item.get("sddl") or "")
            acl.append({"name": item.get("name") or "", "sddl": sddl,
                        "flags": acl_flags(sddl)})
        return {"ok": True, "acl": acl, "snapshot_id": result.get("snapshot_id")}
    def bsod_scan(self, limit: Any = 4) -> Dict[str, Any]:
        try:
            from core.bsod import scan
            return scan(int(limit or 4))
        except Exception as exc:
            return {"ok": False, "error": '蓝屏解析失败：{}'.format(exc)}
    def printer_config(self) -> Dict[str, Any]:
        try:
            from core.printer_config import collect
            result = collect()
        except Exception as exc:
            return {"ok": False, "error": '打印机高级配置读取失败：{}'.format(exc)}
        return result
    def system_checkup(self, days: Any = 7) -> Dict[str, Any]:
        try:
            from core.system_checkup import run_checkup as _run
            result = _run(int(days or 7))
        except Exception as exc:
            return {"ok": False, "error": '系统体检失败：{}'.format(exc)}
        return result
    def run_checkup(self) -> Dict[str, Any]:
        if self._last_data is None:
            return {"ok": False, "error": "打印体检需要最近一次诊断证据，请先执行诊断"}
        try:
            from core.print_checkup import collect_extra, assess
            extra = collect_extra()
            result = assess(self._last_data, extra or {})
        except Exception as exc:
            return {"ok": False, "error": '体检失败：{}'.format(exc)}
        return {"ok": True, "result": result,
                "timestamp": getattr(self._last_data, "timestamp", "")}
    def run_diagnosis(self, role: str = "unknown", target: str = "") -> Dict[str, Any]:
        """只读采集 + 八层判定，返回可直接渲染的结构化结果。"""
        started = time.time()
        try:
            from core.collectors import collect_all
            from core.analyzers import analyze_layers, rank_root_causes
            data = collect_all(role=role or "unknown", target=target or "")
            layers = analyze_layers(data)
            data.layers = layers
            self._last_data = data
            self._last_printers = getattr(data, "printers", []) or []
            self._last_drivers = getattr(data, "drivers", []) or []
        except Exception as exc:
            return {"ok": False, "error": '诊断失败：{}'.format(exc),
                    "elapsed_ms": int((time.time() - started) * 1000)}

        try:
            from core.decision_tree import build_recommendations
            steps = build_recommendations(getattr(data, "role", "unknown"), layers)
        except Exception:
            steps = []
        advice = {}
        for step in steps:
            advice.setdefault(step.get("layer"), step)

        counts = {"PASS": 0, "WARN": 0, "FAIL": 0, "UNKNOWN": 0}
        for layer in layers:
            counts[layer.verdict] = counts.get(layer.verdict, 0) + 1
        if counts["FAIL"]:
            overall = "FAIL"
        elif counts["WARN"]:
            overall = "WARN"
        elif counts["UNKNOWN"]:
            overall = "UNKNOWN"
        else:
            overall = "PASS"
        record = {
            "timestamp": getattr(data, "timestamp", ""),
            "overall": overall,
            "counts": counts,
            "layers": [{"name": l.name, "verdict": l.verdict, "detail": l.detail} for l in layers],
        }
        try:
            from core import diagnosis_history as _dh
            changes = _dh.save_and_diff(record)
        except Exception:
            changes = []
        return {
            "ok": True,
            "timestamp": getattr(data, "timestamp", ""),
            "role": getattr(data, "role", "unknown"),
            "overall": overall,
            "counts": counts,
            "root_causes": rank_root_causes(layers),
            "changes": changes,
            "layers": [
                {"name": layer.name, "verdict": layer.verdict, "detail": layer.detail,
                 "evidence_ids": list(getattr(layer, "evidence_ids", []) or []),
                 "suggestion": advice.get(layer.name)}
                for layer in layers
            ],
            "steps": steps,
            "summary": {
                "printers": len(getattr(data, "printers", []) or []),
                "drivers": len(getattr(data, "drivers", []) or []),
                "ports": len(getattr(data, "ports", []) or []),
                "jobs": len(getattr(data, "jobs", []) or []),
            },
            "elapsed_ms": int((time.time() - started) * 1000),
        }
    def get_actions(self) -> Dict[str, Any]:
        try:
            from core.actions import SAFE_ACTIONS, MEDIUM_ACTIONS, HIGH_ACTIONS, list_rea_actions
        except Exception as exc:
            return {"ok": False, "error": '读取动作清单失败：{}'.format(exc), "groups": []}

        def describe(action):
            return {
                "id": action["id"],
                "name": action["name"],
                "risk": action.get("risk", "low"),
                "description": action.get("description", ""),
                "reversible": bool(action.get("reversible", False)),
                "requires_elevation": bool(action.get("requires_elevation", True)),
                "security_impact": action.get("security_impact", ""),
                "verify_hint": action.get("verify_expected")
                               or action.get("verify_expected_min") or "",
            }

        groups = [
            {"key": "low", "title": '低风险',
             "note": '多数可回滚，但 clear_queue 会永久删除队列作业，不可逆',
             "items": [describe(a) for a in SAFE_ACTIONS]},
            {"key": "medium", "title": '中风险',
             "note": '会删除用户级配置，不可逆',
             "items": [describe(a) for a in MEDIUM_ACTIONS]},
            {"key": "high", "title": '高风险',
             "note": '安全基线降级，仅用于确认故障后的临时排障',
             "items": [describe(a) for a in HIGH_ACTIONS]},
            {"key": "rea", "title": 'REA 逆向借鉴（打印机）',
             "note": '借鉴链科云盒打印机安装向导逆向成果：VBS 端口 / 默认打印机 / INF 驱动 / WMI 枚举 / 下载解压 / 管道 IPC',
             "items": [describe(a) for a in list_rea_actions()]},
        ]
        return {"ok": True, "groups": groups}
    def plan_auto_fix(self, layers: Any = None) -> Dict[str, Any]:
        try:
            from core.auto_fix import plan_auto_fix as _plan
            items = _plan(layers or [])
        except Exception as exc:
            return {"ok": False, "error": '生成修复计划失败：{}'.format(exc), "items": []}
        return {"ok": True, "items": [
            {"id": a["id"], "name": a["name"], "risk": a.get("risk", "low")}
            for a in items
        ]}
    def run_action(self, action_id: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        started = time.time()
        # REA ____________________________?        
        if action_id.startswith("rea_") or action_id in (
            "create_printer_port_vbs",
            "set_default_printer",
            "install_printer_driver_inf",
            "wmi_enumerate_printers",
            "download_driver_7z",
            "pipe_send",
        ):
            try:
                from core.actions import run_rea_action
                result = run_rea_action(action_id, params or {})
            except Exception as exc:
                result = {"ok": False, "error": str(exc)}
            payload = result if isinstance(result, dict) else {}
            return {
                "ok": bool(payload.get("ok")),
                "state": "ok" if payload.get("ok") else "fail",
                "title": payload.get("name", action_id),
                "detail": str(payload.get("result") or payload.get("message") or payload.get("error") or ""),
                "snapshot_id": None,
                "elapsed_ms": int((time.time() - started) * 1000),
                "reason_code": payload.get("reason_code", "") if not payload.get("ok") else "",
                "reason_label": payload.get("reason_label", "") if not payload.get("ok") else "",
                "fallback": [],
                "manual_command": "",
            }
        try:
            from core.elevation import run_elevated_action
            result = run_elevated_action(action_id)
        except Exception as exc:
            return {"ok": False, "state": "fail", "title": '执行异常',
                    "detail": str(exc),
                    "elapsed_ms": int((time.time() - started) * 1000)}
        from core.auto_fix import interpret_action_result
        info = interpret_action_result(result)
        payload = result if isinstance(result, dict) else {}
        failed = not bool(payload.get("ok"))
        return {
            "ok": bool(payload.get("ok")),
            "state": info["state"],
            "title": info["title"],
            "detail": info["detail"],
            "snapshot_id": payload.get("snapshot_id"),
            "elapsed_ms": int((time.time() - started) * 1000),
            "reason_code": payload.get("reason_code") if failed else "",
            "reason_label": payload.get("reason_label") if failed else "",
            "fallback": payload.get("fallback") if failed else [],
            "manual_command": payload.get("manual_command") if failed else "",
        }
    # ---------------------------------------------------------------- ___________