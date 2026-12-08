# -*- coding: utf-8 -*-
"""UI 适配层 —— 新界面唯一允许调用内核的入口。

约束（与任务书一致）：
- 本模块只做调用编排、线程调度、返回值归一化，不复制、不改写任何 PowerShell 命令；
- 8 层判定条件、8 个白名单动作、19 组知识库、15 节点决策树、快照结构均保持原样；
- 所有业务判断都委托给 core.* / ai.* 的现有函数。
"""
import queue
import threading
import tkinter as tk
from typing import Any, Callable, Dict, List, Optional

from core.collectors import collect_all, collect_drivers
from core.analyzers import analyze_layers
from core.actions import SAFE_ACTIONS, MEDIUM_ACTIONS, HIGH_ACTIONS, get_action_by_id, list_all_actions
from core.elevation import run_elevated_action, run_elevated_unc, is_admin
from core.snapshot import create_snapshot, list_snapshots, restore_snapshot, SNAPSHOT_DIR
from core.knowledge import ERROR_CODE_KB, match_error_code, get_known_codes
from core.decision_tree import DECISION_TREE, build_recommendations, get_tree_start
from ai.engine import AIEngine
import config as app_config


POLL_MS = 60  # 后台任务结果轮询间隔(ms)


# ------------------------------------------------------------------ 线程调度
def run_async(widget, fn: Callable[[], Any], on_done: Callable[[Any], None],
              on_error: Optional[Callable[[Exception], None]] = None):
    """在后台线程执行 fn，结果回到 Tk 主线程。

    实现要点（关键坑）：**绝不能在子线程里调用 widget.after()**。
    没有 mainloop 运行、或 Tk 构建较严格时，子线程调 after 会抛
    RuntimeError("main thread is not in main loop")，回调被静默丢弃，
    界面就会永远停在"诊断中…"。因此改为：
    子线程只往 queue.Queue 放结果，主线程用 after 轮询取走。
    """
    q: "queue.Queue" = queue.Queue()

    def worker():
        try:
            q.put(("ok", fn()))
        except Exception as exc:      # 内核异常原样上报，不吞掉
            q.put(("err", exc))

    def poll():
        try:
            kind, payload = q.get_nowait()
        except queue.Empty:
            try:
                widget.after(POLL_MS, poll)
            except (RuntimeError, tk.TclError):
                pass                  # 窗口已销毁，停止轮询
            return
        try:
            if kind == "ok":
                on_done(payload)
            elif on_error is not None:
                on_error(payload)
        except (RuntimeError, tk.TclError):
            pass

    threading.Thread(target=worker, daemon=True).start()
    widget.after(POLL_MS, poll)       # 在主线程注册，安全

# ------------------------------------------------------------------ 诊断
class DiagnosisOutcome:
    """一次诊断的完整产物：原始数据 + 分层结果，二者都由内核产生。"""

    def __init__(self, data, layers):
        self.data = data
        self.layers = layers
        self.timestamp = getattr(data, "timestamp", "")
        self.role = getattr(data, "role", "unknown")

    def counts(self) -> Dict[str, int]:
        c = {"PASS": 0, "WARN": 0, "FAIL": 0, "UNKNOWN": 0}
        for layer in self.layers:
            c[layer.verdict] = c.get(layer.verdict, 0) + 1
        return c

    def overall(self) -> str:
        """整体结论只看分层结果：有 FAIL 即 FAIL，其次 WARN，全 PASS 才 PASS。"""
        c = self.counts()
        if c.get("FAIL"):
            return "FAIL"
        if c.get("WARN"):
            return "WARN"
        if c.get("UNKNOWN"):
            return "UNKNOWN"
        return "PASS"

    def to_dict(self) -> Dict:
        return self.data.to_dict() if hasattr(self.data, "to_dict") else dict(self.data)

    def raw_json(self) -> str:
        import json
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, default=str)


def diagnose(role: str, target: str, on_stage: Callable[[str], None],
             on_done: Callable[[DiagnosisOutcome], None],
             on_error: Callable[[Exception], None], widget):
    """调用原有 collect_all() + analyze_layers()。

    进度是真实的阶段信号，不是百分比动画：采集完成、判定完成各上报一次。
    采集阶段本身是一次内核调用，无法从中途取进度，因此界面用不确定进度条。
    """
    def job():
        on_stage("collect")
        data = collect_all(role=role, target=target)
        on_stage("analyze")
        layers = analyze_layers(data)
        data.layers = layers
        on_stage("finish")
        return DiagnosisOutcome(data, layers)

    run_async(widget, job, on_done, on_error)


# ------------------------------------------------------------------ 修复动作
def action_groups() -> List[Dict]:
    """按风险分组返回 8 个白名单动作（顺序与内核一致）。

    注意：风险等级严格照抄 core/actions.py，界面不重新定级。
    clear_queue 在内核中为 low，但清空作业不可逆，故在分组说明里单独点出。
    """
    return [
        {"key": "low", "title": "低风险", "items": SAFE_ACTIONS,
         "note": "多数可回滚，但 clear_queue 会永久删除队列作业，不可逆"},
        {"key": "medium", "title": "中风险", "items": MEDIUM_ACTIONS,
         "note": "会删除用户级配置，不可逆"},
        {"key": "high", "title": "高风险", "items": HIGH_ACTIONS,
         "note": "安全基线降级，仅用于确认故障后的临时排障"},
    ]


def all_actions() -> List[Dict]:
    return list_all_actions()


def whitelist_ids() -> set:
    return {a["id"] for a in all_actions()}


def describe_action(action: Dict) -> Dict[str, Any]:
    """把内核动作字典翻译成界面需要的展示字段，不改动原字典。"""
    return {
        "id": action["id"],
        "name": action["name"],
        "risk": action.get("risk", "low"),
        "description": action.get("description", ""),
        "reversible": bool(action.get("reversible", False)),
        "requires_elevation": bool(action.get("requires_elevation", True)),
        "security_impact": action.get("security_impact", ""),
        "verify_hint": action.get("verify_expected") or action.get("verify_expected_min") or "",
    }


def execute_action(action_id: str, on_done: Callable[[Dict], None],
                   on_error: Callable[[Exception], None], widget):
    """执行白名单动作。真正修改系统的只有 Helper，UI 不拼任何命令。"""
    run_async(widget, lambda: run_elevated_action(action_id), on_done, on_error)


def interpret_action_result(result: Dict) -> Dict[str, Any]:
    """把 Helper 返回归一化为 (状态, 标题, 详情)。

    内核 execute_action 在命令失败时也可能返回 ok=True，因此以 verify 文本为准，
    如实呈现，不把「未达预期」显示成成功。
    """
    if not isinstance(result, dict):
        return {"state": "fail", "title": "执行结果异常", "detail": str(result)}

    if not result.get("ok"):
        return {"state": "fail", "title": "执行失败",
                "detail": result.get("error") or "提权进程未返回结果（可能取消了 UAC）"}

    verify = str(result.get("verify") or "")
    if "验证通过" in verify:
        state, title = "pass", "执行成功，验证通过"
    elif "未达预期" in verify or "⚠" in verify:
        state, title = "warn", "已执行，但验证未达预期"
    elif verify and verify != "未验证":
        state, title = "warn", "已执行，验证结果需人工确认"
    else:
        state, title = "warn", "已执行，内核未提供验证项"
    return {"state": state, "title": title, "detail": verify or result.get("result", "")}


def plan_auto_fix(layers: List[Any]) -> List[Dict]:
    """一键修复的候选动作。

    规则与旧版 ui/main_window.auto_fix 完全一致（仅低风险白名单内挑选）：
    Spooler 停止 → restart_spooler；网络公用 → set_network_private；
    防火墙 → enable_firewall_rules；发现服务 → enable_discovery。
    只是把「边选边执行」改成「先出计划、用户确认后执行」。
    """
    plan: List[Dict] = []
    for layer in layers:
        if layer.verdict == "PASS":
            continue
        name, detail = layer.name, layer.detail
        if "Spooler" in name and ("停止" in detail or "Stopped" in detail):
            plan.append(SAFE_ACTIONS[0])
        if "网络" in name and ("公用" in detail or "Public" in detail):
            plan.append(_by_id("set_network_private"))
        if "防火墙" in name:
            plan.append(_by_id("enable_firewall_rules"))
        if "发现" in name:
            plan.append(_by_id("enable_discovery"))
    seen, uniq = set(), []
    for a in plan:
        if a and a["id"] not in seen:
            seen.add(a["id"])
            uniq.append(a)
    return uniq


def _by_id(action_id: str) -> Optional[Dict]:
    return get_action_by_id(action_id)


def layer_suggestion(layer) -> Optional[Dict]:
    """单层对应的建议动作，直接复用内核 build_recommendations 的匹配规则。"""
    try:
        steps = build_recommendations("unknown", [layer])
    except Exception:
        return None
    for s in steps:
        if s.get("action_id"):
            return s
    return None


# ------------------------------------------------------------------ 快照
def snapshot_capabilities() -> Dict[str, Any]:
    """快照的真实覆盖范围（来自 core/snapshot.py 的实现，不是文案推测）。"""
    from core.snapshot import REGISTRY_KEYS_TO_SNAPSHOT
    return {
        "included": [
            "5 个注册表分支（打印、PointAndPrint 策略、Spooler 服务、LanmanWorkstation、HKCU\\Printers）",
            "9 个服务的启动类型与运行状态",
            "网络连接配置文件的类别",
        ],
        "excluded": [
            "打印队列中的作业",
            "已安装的打印驱动",
            "打印机对象",
            "打印机端口",
            "防火墙规则的启用状态",
        ],
        "registry_keys": list(REGISTRY_KEYS_TO_SNAPSHOT),
        "dir": str(SNAPSHOT_DIR),
    }


def snapshots() -> List[Dict]:
    return list_snapshots()


def make_snapshot(reason: str, on_done, on_error, widget):
    run_async(widget, lambda: create_snapshot(reason), on_done, on_error)


def restore(snapshot_id: str, on_done, on_error, widget):
    run_async(widget, lambda: restore_snapshot(snapshot_id), on_done, on_error)


# ------------------------------------------------------------------ UNC 映射
_safe_arg = None


def validate_unc(host: str, share: str, driver: str, name: str) -> Optional[str]:
    """用内核 core.unc._safe_arg 做前置校验，保证与真正执行时同一套消毒规则。"""
    global _safe_arg
    if _safe_arg is None:
        from core.unc import _safe_arg as f
        _safe_arg = f
    try:
        _safe_arg(host, "主机名")
        _safe_arg(share, "共享名")
        _safe_arg(driver, "驱动")
        _safe_arg(name, "打印机名")
    except ValueError as exc:
        return str(exc)
    return None


def unc_path(host: str, share: str) -> str:
    return "\\\\{}\\{}".format((host or "").strip(), (share or "").strip())


def local_drivers(on_done, on_error, widget):
    """枚举本机驱动：复用内核 collect_drivers()，不新增 PowerShell 命令。"""
    def job():
        rows = collect_drivers()
        names = []
        for r in rows:
            if isinstance(r, dict) and r.get("Name"):
                names.append(str(r["Name"]))
            elif isinstance(r, str):
                names.append(r)
        return sorted(set(names), key=str.lower)
    run_async(widget, job, on_done, on_error)


def execute_unc(host, share, driver, name, on_done, on_error, widget):
    run_async(widget, lambda: run_elevated_unc(host, share, driver, name), on_done, on_error)


# ------------------------------------------------------------------ AI
def ai_engine(config: Optional[Dict] = None) -> AIEngine:
    return AIEngine(config or app_config.get_ai_config())


def ai_mode_label(mode: str) -> str:
    return {"cloud": "云端 API", "offline": "本地 Ollama"}.get(mode, "本地 Ollama")


def ai_analyze(engine: AIEngine, outcome: DiagnosisOutcome, error_code: str,
               on_done, on_error, widget):
    """调用现有 AIEngine.analyze；AI 只产出文本建议，不具备执行能力。"""
    def job():
        data = outcome.data if outcome else None
        return engine.analyze(data, error_code=error_code)
    run_async(widget, job, on_done, on_error)


def ai_test(engine: AIEngine, on_done, on_error, widget):
    run_async(widget, engine.test_connection, on_done, on_error)


def ai_evidence_preview(outcome: Optional[DiagnosisOutcome]) -> List[tuple]:
    """云端模式的发送范围说明，字段与 AIEngine._build_prompt 一致。"""
    if not outcome:
        return []
    d = outcome.to_dict()
    rows = [
        ("系统信息", d.get("system", {})),
        ("Spooler 状态", d.get("spooler", {})),
        ("打印机数量", len(d.get("printers", []) or [])),
        ("网络配置", d.get("network", {})),
        ("防火墙", d.get("firewall", {})),
        ("注册表策略", d.get("registry", {})),
        ("SMB 配置", d.get("smb", {})),
        ("八层结论", [f"{l.get('name')}={l.get('verdict')}" for l in d.get("layers", [])]),
    ]
    return rows


# ------------------------------------------------------------------ 配置
def load_config() -> Dict:
    return app_config.load_config()


def save_config(cfg: Dict) -> None:
    app_config.save_config(cfg)


def config_path() -> str:
    return app_config.get_config_path()


def get_ai_config() -> Dict:
    return app_config.get_ai_config()


def set_ai_config(cfg: Dict) -> None:
    app_config.set_ai_config(cfg)


# ------------------------------------------------------------------ 环境
def host_name() -> str:
    try:
        import socket
        return socket.gethostname()
    except Exception:
        return "未知"


def is_elevated() -> bool:
    return bool(is_admin())


def role_label(role: str) -> str:
    return {"printer_host": "打印主机", "client": "客户机",
            "local": "本地打印", "unknown": "未指定"}.get(role, "未指定")


def knowledge_entries() -> List[Dict]:
    return ERROR_CODE_KB


def search_knowledge(text: str) -> List[Dict]:
    return match_error_code(text)


def known_codes() -> List[str]:
    return get_known_codes()


def knowledge_executable(entry: Dict) -> bool:
    """只有 action_id 命中当前白名单，才允许出现可执行入口。"""
    return entry.get("action_id") in whitelist_ids()


def tree() -> Dict:
    return DECISION_TREE


def tree_start() -> str:
    return get_tree_start()


def tree_max_depth() -> int:
    """从真实树结构算出最长提问链，用于进度显示（不是写死的数字）。"""
    nodes = DECISION_TREE
    best = 0
    stack = [(get_tree_start(), 0)]
    seen = set()
    while stack:
        nid, depth = stack.pop()
        if nid in seen:
            continue
        seen.add(nid)
        node = nodes.get(nid)
        if not node:
            continue
        if node.get("is_conclusion"):
            best = max(best, depth)
        else:
            best = max(best, depth)
            for nxt in (node.get("yes"), node.get("no")):
                if nxt:
                    stack.append((nxt, depth + 1))
    return max(1, best)


def recommendations(role: str, layers: List[Any]) -> List[Dict]:
    return build_recommendations(role, layers)


def export_report(outcome: DiagnosisOutcome, path: str) -> None:
    from ui.report import export_html_report
    export_html_report(outcome.data, outcome.layers, path)


def action_by_id(action_id: str) -> Optional[Dict]:
    return get_action_by_id(action_id)


# ------------------------------------------------------------------ 工具箱(v3.1)
# 说明：这一层只是把 core.toolbox 的采集与动作转成界面调用，命令一律在内核里拼。
def _tb():
    import core.toolbox as toolbox
    return toolbox


def tool_action_groups() -> List[Dict]:
    return _tb().tool_groups()


def tool_action_by_id(action_id: str) -> Optional[Dict]:
    return _tb().get_tool_action(action_id)


def is_tool_action(action_id: str) -> bool:
    return _tb().get_tool_action(action_id) is not None


def spooler_status() -> Dict:
    return _tb().spooler()


def printer_list() -> List[Dict]:
    return _tb().printers()


def port_list() -> List[Dict]:
    return _tb().ports()


def driver_list() -> List[Dict]:
    return _tb().drivers()


def job_list() -> List[Dict]:
    return _tb().jobs()


def adapter_list() -> List[Dict]:
    return _tb().adapters()


def ip_config_list() -> List[Dict]:
    return _tb().ip_config()


def share_list() -> List[Dict]:
    return _tb().shares()


def neighbor_list() -> List[Dict]:
    return _tb().neighbors()


def lan_prefix() -> str:
    return _tb().default_prefix()


def system_panels() -> Dict:
    return _tb().PANELS


def open_system_panel(key: str) -> bool:
    return _tb().open_panel(key)


def load_toolbox(on_done, on_error, widget, fast: bool = False):
    """收齐工具箱所需的只读数据；fast=True 只取 Spooler + 打印机 + 队列，先让页面出内容。"""
    def job():
        return _tb().gather(fast=fast)
    run_async(widget, job, on_done, on_error)


def scan_lan(prefix: str, on_done, on_error, widget):
    run_async(widget, lambda: _tb().scan_lan(prefix), on_done, on_error)


def ping_host(host: str, count: int, on_done, on_error, widget):
    run_async(widget, lambda: _tb().ping_host(host, count), on_done, on_error)


def build_ip_plan(adapter: str, ip: str, mask: str, gateway: str, dns: str) -> Dict:
    return _tb().build_ip_plan(adapter, ip, mask, gateway, dns)


def execute_tool(action_id: str, on_done, on_error, widget):
    """白名单工具箱动作：与 8 个内置动作走同一条 Helper 通道。"""
    run_async(widget, lambda: run_elevated_action(action_id), on_done, on_error)


def execute_payload_tool(tool_id: str, params: Dict, on_done, on_error, widget):
    """参数化动作（IP 配置）：命令在内核消毒后生成，经 Helper 提权执行。"""
    run_async(widget, lambda: _tb().run_elevated_tool(tool_id, params), on_done, on_error)


# ------------------------------------------------------------------ 工具架(v3.3)
# 图吧工具箱式分类目录：内置能力 + 用户放置的工具 + 外部工具源索引。
def _ts():
    import core.toolshelf as toolshelf
    return toolshelf


def toolshelf_categories() -> List[Dict]:
    return _ts().categories()


def toolshelf_root() -> str:
    return _ts().ensure_shelf()


def toolshelf_launch(path: str) -> bool:
    return _ts().launch(path)


def toolshelf_open(path: str) -> bool:
    return _ts().open_path(path)


def toolshelf_import(paths: List[str], category: str) -> List[str]:
    return _ts().import_files(paths, category)


def toolshelf_readonly(key: str):
    return _ts().run_readonly(key)


def toolshelf_plan() -> List[str]:
    return list(_ts().OPTIM_PLAN)


# ------------------------------------------------------------------ 软件仓库(v3.4)
def _sr():
    import core.software_repo as software_repo
    return software_repo


def software_repo_root() -> str:
    return _sr().repo_root()


def software_repo_scan(force: bool = False) -> Dict:
    return _sr().scan(force=force)


def software_repo_search(query: str, limit: int = 40) -> List[Dict]:
    return _sr().search(query, limit=limit)


def software_repo_resolve(query: str):
    return _sr().resolve(query)


def software_repo_launch(path: str, silent: bool = False) -> Dict:
    return _sr().launch(path, silent=silent)


def software_repo_set_root(path: str) -> None:
    _sr().set_repo_root(path)


# ------------------------------------------------------------------ 厂商清理(v3.4)
def _cl():
    import core.cleanup as cleanup
    return cleanup


def cleanup_profiles() -> List[Dict]:
    return _cl().list_profiles()


def cleanup_scan(vendor: str) -> Dict:
    return _cl().scan(vendor)


def cleanup_scan_text(vendor: str) -> str:
    return _cl().scan_text(vendor)


def cleanup_official_tool(vendor: str) -> str:
    return _cl().official_tool_for(vendor)


def cleanup_run(vendor: str) -> Dict:
    return _cl().clean(vendor)
