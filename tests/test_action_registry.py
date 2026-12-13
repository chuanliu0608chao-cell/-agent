# -*- coding: utf-8 -*-
"""统一动作注册中心测试：静态 / 工具箱 / REA 三类动作的查询、来源标识、
执行前校验路由与 ID 冲突检测（对应第一阶段 P0-3 REA 注册一致性修复）。

约定：
- 查询层统一（get_action_by_id / list_all_actions）覆盖三类；
- 执行层分离（普通动作 Helper 命令 vs REA 专用执行器），resolve_action 只做路由识别，不执行；
- 重复 ID 必须显式失败，不得静默覆盖；
- 既有白名单契约（静态动作 command/verify 非空等）不受影响。
"""
import json

from core import actions
from core.actions import (
    HIGH_ACTIONS,
    MEDIUM_ACTIONS,
    SAFE_ACTIONS,
    get_action_by_id,
    list_all_actions,
    list_rea_actions,
    resolve_action,
    run_rea_action,
    validate_registry,
    _tool_actions,
)

REA_IDS = [
    "create_printer_port_vbs",
    "set_default_printer",
    "install_printer_driver_inf",
    "wmi_enumerate_printers",
    "download_driver_7z",
    "pipe_send",
]


def _static_ids():
    return [a["id"] for g in (SAFE_ACTIONS, MEDIUM_ACTIONS, HIGH_ACTIONS) for a in g]


# ---------------------------------------------------------------- 查询层

def test_query_static_actions_unchanged():
    """验收：静态 21 个动作查询正常（新增 repair_print_files）：原行为不破坏。"""
    ids = _static_ids()
    assert len(ids) == 21
    for aid in ids:
        a = get_action_by_id(aid)
        assert a is not None and a["id"] == aid


def test_query_toolbox_actions():
    """验收：工具箱 42 个动作查询正常。"""
    ids = [a["id"] for a in _tool_actions()]
    assert len(ids) == 42
    for aid in ids:
        assert get_action_by_id(aid) is not None


def test_query_all_rea_actions():
    """验收：REA 6 个动作全部可登记与检索（修复前 get_action_by_id 查不到）。"""
    for aid in REA_IDS:
        a = get_action_by_id(aid)
        assert a is not None, f"REA 动作 {aid} 未被统一注册中心收录"
        assert a["id"] == aid


def test_registry_has_no_duplicate_ids():
    """验收：三类动作 ID 无冲突（validate_registry 通过）。"""
    result = validate_registry()
    assert result["ok"] is True
    assert result["total"] == 69
    assert result["conflicts"] == {}


# ---------------------------------------------------------------- 来源标识

def test_list_all_actions_covers_three_sources():
    """验收：list_all_actions 统一展示三类，且保留 action_source 标识。"""
    all_actions = list_all_actions()
    by_source = {}
    for a in all_actions:
        assert a.get("action_source") in ("static", "toolbox", "rea"), a["id"]
        by_source.setdefault(a["action_source"], []).append(a["id"])
    assert len(by_source["static"]) == 21
    assert len(by_source["toolbox"]) == 42
    assert len(by_source["rea"]) == 6


def test_list_all_actions_does_not_mutate_source_dicts():
    """来源标识必须打在浅拷贝上，不得污染底层注册表。"""
    rea_before = {a["id"]: a for a in list_rea_actions()}
    list_all_actions()
    for a in list_rea_actions():
        assert "action_source" not in a, f"REA 底层 dict 被 list_all_actions 污染: {a['id']}"
        assert rea_before[a["id"]] is a or a == rea_before[a["id"]]


# ---------------------------------------------------------------- 执行前校验路由

def test_resolve_unregistered_action_rejected():
    """验收：未登记动作拒绝（执行前即失败，不进入任何执行器）。"""
    r = resolve_action("totally_unknown_action")
    assert r["ok"] is False
    assert "未登记" in r["error"]


def test_resolve_rea_routes_to_dedicated_executor():
    """验收：REA 动作保留专用执行器路由（executable_by=rea_executor）。"""
    for aid in REA_IDS:
        r = resolve_action(aid)
        assert r["ok"] is True
        assert r["action_source"] == "rea", aid
        assert r["executable_by"] == "rea_executor", aid


def test_resolve_toolbox_and_static_route_to_helper():
    """普通 / 工具箱动作走 Helper 命令路径。"""
    r_static = resolve_action("restart_spooler")
    assert r_static["action_source"] == "static"
    assert r_static["executable_by"] == "helper_command"
    r_tool = resolve_action("clear_all_printers")
    assert r_tool["action_source"] == "toolbox"
    assert r_tool["executable_by"] == "helper_command"


def test_resolve_keeps_elevation_and_risk_constraints():
    """验收：高风险/需提权动作经过 resolve_action 后约束不被削弱。"""
    r = resolve_action("install_printer_driver_inf")  # REA, medium, 需提权
    assert r["risk"] == "medium"
    assert r["requires_elevation"] is True
    r2 = resolve_action("clear_all_printers")  # toolbox, high, 需提权
    assert r2["risk"] == "high"
    assert r2["requires_elevation"] is True


def test_rea_executor_still_independent(monkeypatch):
    """验收：REA 执行仍走 run_rea_action 专用执行器（不经过 Helper 命令拼装）。"""
    import core.rea_print_actions as rea

    # 打桩 run_ps，保持纯逻辑测试、不真实执行 PowerShell
    seen = []

    def fake_run_ps(cmd, timeout=30):
        seen.append(cmd)
        return "[stub] ok"

    monkeypatch.setattr(rea, "run_ps", fake_run_ps)

    r = run_rea_action("wmi_enumerate_printers", {})
    assert "ok" in r
    assert seen, "REA 动作应通过 rea 模块的 run_ps 执行（证明走的是 REA 执行器）"

    unknown = run_rea_action("not_a_rea_action")
    assert unknown["ok"] is False
    assert "未知动作" in unknown["error"]


def test_rea_cannot_bypass_elevation_check():
    """REA 动作的 requires_elevation 必须原样可读，resolve 不降权。"""
    need_elev = [
        "create_printer_port_vbs",
        "set_default_printer",
        "install_printer_driver_inf",
    ]
    for aid in need_elev:
        assert get_action_by_id(aid)["requires_elevation"] is True
        assert resolve_action(aid)["requires_elevation"] is True


# ---------------------------------------------------------------- 冲突显式失败

def test_duplicate_id_across_sources_fails_explicitly(monkeypatch):
    """验收：重复 ID 必须明确失败，不得静默覆盖。"""
    orig = actions.list_rea_actions
    try:
        actions.list_rea_actions = lambda: orig() + [{
            "id": "restart_spooler",  # 与静态动作撞车
            "name": "dup", "risk": "low", "command": None,
            "handler": "rea_pipe_send", "requires_elevation": False, "reversible": True,
        }]
        result = validate_registry()
        assert result["ok"] is False
        assert "restart_spooler" in result["conflicts"]
        assert result["conflicts"]["restart_spooler"] == ["static", "rea"]
        assert "冲突" in result["error"]
    finally:
        actions.list_rea_actions = orig


def test_duplicate_within_same_source_fails_explicitly(monkeypatch):
    """同来源内部重复同样必须失败。"""
    orig_tool = actions._tool_actions
    dup_tool = lambda: orig_tool() + [
        {"id": "spooler_stop", "name": "dup", "risk": "low", "command": "x",
         "verify": "x", "reversible": True, "requires_elevation": True}
    ]
    monkeypatch.setattr(actions, "_tool_actions", dup_tool)
    result = validate_registry()
    assert result["ok"] is False
    assert "spooler_stop" in result["conflicts"]


# ---------------------------------------------------------------- 执行层防绕过

def test_rea_action_rejected_by_helper_command_path():
    """要求4/6：统一注册入口不得让 REA 动作绕过执行层约束。

    REA 动作带 handler，必须被 Helper 命令路径显式拒绝并指回专用执行器。"""
    import elevated_helper

    for aid in REA_IDS:
        r = elevated_helper.execute_action(aid)
        assert r["ok"] is False, f"{aid} 不应被 Helper 命令路径执行"
        assert "REA" in r["error"] or "run_rea_action" in r["error"]


# ---------------------------------------------------------------- REA 提权通道

def test_elevated_rea_unknown_action_rejected():
    """REA 提权通道对未登记动作 fail-closed。"""
    from core.elevation import run_elevated_rea
    r = run_elevated_rea("not_a_rea_action", {})
    assert r["ok"] is False
    assert "未知动作" in r["error"]


def test_elevated_rea_non_rea_action_rejected():
    """普通/工具箱动作不得经 REA 通道执行（必须走 Helper 命令路径）。"""
    from core.elevation import run_elevated_rea
    for aid in ("restart_spooler", "clear_all_printers"):
        r = run_elevated_rea(aid, {})
        assert r["ok"] is False, aid
        assert "不是 REA 专用动作" in r["error"], aid


def test_elevated_rea_bad_params_rejected():
    """REA 参数必须为标量字典，嵌套对象 / NUL 直接拒绝。"""
    from core.elevation import run_elevated_rea
    r = run_elevated_rea("wmi_enumerate_printers", {"nested": {"a": 1}})
    assert r["ok"] is False
    assert "标量" in r["error"]
    r2 = run_elevated_rea("pipe_send", {"message": "a\x00b"})
    assert r2["ok"] is False
    assert "非法字符" in r2["error"]


def test_elevated_rea_uac_path_launches_helper(monkeypatch):
    """需提权且非管理员时，走 --mode rea 参数文件 + nonce 的 UAC 通道。"""
    import core.elevation as elevation

    launched = {}
    monkeypatch.setattr(elevation, "is_admin", lambda: False)
    monkeypatch.setattr(
        elevation, "_launch_helper",
        lambda arg_list, timeout=180: launched.update({"args": arg_list}) or {"ok": True})
    monkeypatch.setattr(
        elevation, "_read_out",
        lambda out_file: {"ok": True, "action_id": "create_printer_port_vbs",
                          "message": "stub"})

    r = elevation.run_elevated_rea(
        "create_printer_port_vbs", {"host": "192.168.1.10", "port_name": "p9100"})
    assert r["ok"] is True
    assert "--mode rea" in launched["args"]
    assert "--rea-file" in launched["args"]
    assert "--nonce" in launched["args"]


def test_elevated_rea_uac_audit_written(monkeypatch, tmp_path):
    """UAC 路径的提权审计落盘（mode=uac-rea，且不记录参数值）。"""
    import core.elevation as elevation

    audit_file = tmp_path / "elevation_audit.jsonl"
    monkeypatch.setattr(elevation, "AUDIT_FILE", audit_file)
    monkeypatch.setattr(elevation, "is_admin", lambda: False)
    monkeypatch.setattr(elevation, "_launch_helper", lambda arg_list, timeout=180: {"ok": True})
    monkeypatch.setattr(
        elevation, "_read_out",
        lambda out_file: {"ok": False, "error": "UAC 被取消"})

    r = elevation.run_elevated_rea(
        "create_printer_port_vbs", {"host": "192.168.1.10", "port_name": "p9100"})
    assert r["ok"] is False
    assert audit_file.is_file()
    line = json.loads(audit_file.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert line["mode"] == "uac-rea"
    assert line["action"] == "create_printer_port_vbs"
    assert "192.168.1.10" not in audit_file.read_text(encoding="utf-8"), "审计不得含参数值"


def test_helper_rea_mode_validates_nonce_and_delegates(monkeypatch):
    """Helper --mode rea 必须校验 nonce 并委托 REA 专用执行器。"""
    import elevated_helper
    import core.rea_print_actions as rea

    called = {}
    monkeypatch.setattr(
        rea, "run_rea_action",
        lambda aid, params: called.update({"aid": aid, "params": params}) or {"ok": True})

    result = elevated_helper.execute_rea(
        {"action_id": "wmi_enumerate_printers", "params": {"x": 1}, "nonce": "abc"}, "abc")
    assert result["ok"] is True
    assert called["aid"] == "wmi_enumerate_printers"
    assert called["params"] == {"x": 1}

    bad = elevated_helper.execute_rea(
        {"action_id": "wmi_enumerate_printers", "params": {}, "nonce": "abc"}, "zzz")
    assert bad["ok"] is False
    assert "nonce" in bad["error"]


def test_static_action_still_reachable_by_helper(monkeypatch):
    """普通静态动作仍可被 Helper 路径解析（REA 守卫不误伤）。"""
    import elevated_helper
    monkeypatch.setattr(elevated_helper, "run_ps", lambda c, timeout=30: "[stub] Running")
    monkeypatch.setattr(elevated_helper, "create_snapshot", lambda reason: ("snap_test", "ok"))
    r = elevated_helper.execute_action("sync_time")  # low risk，跳过快照
    assert r["ok"] is True
    assert r["action_id"] == "sync_time"
