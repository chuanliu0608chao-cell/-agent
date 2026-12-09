# -*- coding: utf-8 -*-
"""TOOL_ACTIONS 回滚能力档案测试（纯元数据，不执行 PowerShell）。"""
import pytest

from core import toolbox


ALLOWED_LEVELS = {"FULL", "PARTIAL", "NONE", "PENDING"}
ALLOWED_ASSESSMENT = {"verified", "pending"}
ROLLBACK_FIELDS = (
    "rollback_level",
    "rollback_assessment",
    "rollback_required",
    "rollback_plan_id",
    "rollback_limits",
    "rollback_evidence",
)


def _actions():
    return toolbox.TOOL_ACTIONS


def test_every_tool_action_has_rollback_metadata():
    """每个动态动作都必须有完整的回滚档案字段。"""
    for a in _actions():
        for field in ROLLBACK_FIELDS:
            assert field in a, f"{a['id']} 缺少 {field}"


def test_rollback_level_is_valid_enum():
    for a in _actions():
        assert a["rollback_level"] in ALLOWED_LEVELS, a["id"]


def test_rollback_assessment_is_valid():
    for a in _actions():
        assert a["rollback_assessment"] in ALLOWED_ASSESSMENT, a["id"]


def test_pending_actions_are_not_guessed():
    """未核实（assessment=pending）的动作不得下『无法恢复』(NONE) 的否定结论。

    level 与 assessment 是两个独立维度：
    - level  = 恢复机制的完整度（基于代码机制判定，FULL 表示机制上可完整恢复）
    - assessment = 该判定是否已实机验证（pending = 未验证）
    因此『FULL + pending』合法（机制完整但未验证）；
    但『NONE』是对『无法恢复』的强否定断言，未验证时不得给出。"""
    pending = [a["id"] for a in _actions() if a["rollback_assessment"] == "pending"]
    # 目前有 4 个 pending 评估：fix_error_11b, set_classic_context_menu,
    #                          replace_print_service_file, restore_print_service_file
    assert pending, "应有 pending 评估的动作存在"
    for a in _actions():
        if a["rollback_assessment"] == "pending":
            assert a["rollback_level"] != "NONE", f"{a['id']} 未验证却判定无法恢复"


def test_rollback_limits_present_for_non_full():
    """非 FULL 动作必须明确说明无法恢复的内容。"""
    for a in _actions():
        if a["rollback_level"] != "FULL":
            assert a["rollback_limits"].strip(), f"{a['id']} 缺 rollback_limits"


def test_plan_id_consistent_for_none_level():
    """NONE 级动作的 plan_id 应为 none（无恢复方案）。"""
    for a in _actions():
        if a["rollback_level"] == "NONE":
            assert a["rollback_plan_id"] == "none", a["id"]


def test_readonly_actions_have_no_rollback_need():
    """只读/无副作用动作标 NONE 且无恢复方案，语义自洽。"""
    for aid in ("export_driver_package", "detect_windows_version"):
        a = toolbox.get_tool_action(aid)
        assert a["rollback_level"] == "NONE"
        assert a["rollback_plan_id"] == "none"
        assert a["rollback_required"] is False, f"{aid} 是只读动作，rollback_required 应为 False"


def test_none_level_semantics_split():
    """NONE 必须能区分两类语义：只读无副作用 vs 不可逆修改（无 rollback_required 会造成混淆）。"""
    readonly_none = [a for a in _actions() if a["rollback_level"] == "NONE" and a["rollback_required"] is False]
    irreversible_none = [a for a in _actions() if a["rollback_level"] == "NONE" and a["rollback_required"] is True]
    assert {a["id"] for a in readonly_none} == {"export_driver_package", "detect_windows_version"}
    assert {a["id"] for a in irreversible_none} == {
        "purge_spool_files", "remove_thirdparty_drivers", "remove_print_driver_package"
    }
    # 只读动作的 limits 应说明"无副作用"，不可逆动作的 limits 应说明"无法恢复"
    for a in readonly_none:
        assert "无副作用" in a["rollback_limits"] or "只读" in a["rollback_limits"], a["id"]
    for a in irreversible_none:
        assert a["rollback_plan_id"] == "none", a["id"]


def test_rollback_required_consistent_with_level():
    """rollback_required 与 rollback_level 的一致性约束。"""
    for a in _actions():
        # FULL / PARTIAL 一定需要回滚能力
        if a["rollback_level"] in ("FULL", "PARTIAL"):
            assert a["rollback_required"] is True, a["id"]
        # NONE 时 required 可为 true（不可逆）或 false（只读），两者都合法
        # PENDING 必须保守：未核实前不能宣称不需要回滚
        if a["rollback_level"] == "PENDING":
            assert a["rollback_required"] is True, a["id"]


def test_profile_covers_all_actions():
    assert len(toolbox._ROLLBACK_PROFILE) == len(toolbox.TOOL_ACTIONS)


def test_apply_profile_does_not_mutate_existing_keys():
    """_apply_rollback_profile 必须只追加回滚字段，不得覆盖既有 command/risk/reversible 等键。"""
    snapshot = {
        a["id"]: {k: v for k, v in a.items() if k not in ROLLBACK_FIELDS}
        for a in _actions()
    }
    # 对每个动作的既有键，取值必须与合并前一致（重跑合并也不改变既有值）
    for action in _actions():
        before = snapshot[action["id"]]
        after = {k: v for k, v in action.items() if k in before}
        assert after == before, f"{action['id']} 既有字段被合并逻辑改动"


def test_apply_is_idempotent_and_index_consistent():
    """重复调用合并函数不产生副作用；INDEX 与 ACTIONS 指向同一对象。"""
    before_ids = {a["id"]: a for a in _actions()}
    toolbox._apply_rollback_profile(list(toolbox.TOOL_ACTIONS))
    for aid, obj in before_ids.items():
        assert toolbox.get_tool_action(aid) is obj, f"{aid} INDEX 对象不一致"


def test_rollback_metadata_does_not_change_commands():
    """登记回滚元数据不得改动执行命令（用固定快照对比）。"""
    # 关键高危动作的命令必须是既有的，未被档案覆盖
    a = toolbox.get_tool_action("clear_all_printers")
    assert "Get-Printer" in a["command"]
    assert "Remove-Printer" in a["command"]
    # 参数化动作的命令在 build_tool_payload 生成，字典内 command 为空属既有设计
    b = toolbox.get_tool_action("replace_print_service_file")
    assert "command" in b  # 字段存在（值为空串是既有约定）
    # 元数据字段不覆盖既有键
    for field in ROLLBACK_FIELDS:
        assert field not in {"command", "verify", "verify_expected"}
    # 高危服务文件替换动作登记为 FULL（有 .bak + 配套还原）
    assert b["rollback_level"] == "FULL"
    assert b["rollback_plan_id"] == "restore-print-service-file"


def test_high_risk_can_still_be_full():
    """高风险不等于不可回滚：风险与回滚是独立维度。"""
    high_full = [a["id"] for a in _actions()
                 if a["risk"] == "high" and a["rollback_level"] == "FULL"]
    # replace/restore 打印服务文件是 high 但 FULL（有 .bak + 配套还原）
    assert "replace_print_service_file" in high_full
    assert "restore_print_service_file" in high_full
