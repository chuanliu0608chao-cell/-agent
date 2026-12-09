# -*- coding: utf-8 -*-
"""智能体工具注册与安全边界测试（不访问网络、不改系统）。"""
from ai.agent import (
    ALL_TOOLS,
    TOOL_INDEX,
    Agent,
    _action_whitelist,
    tools_schema,
)
from ai.agent import _run_action_auto_confirm


def test_tool_names_unique():
    names = [tool.name for tool in ALL_TOOLS]
    assert len(names) == len(set(names))


def test_every_tool_has_handler_and_valid_risk():
    for tool in ALL_TOOLS:
        assert callable(tool.handler), tool.name
        assert tool.risk in ("low", "medium", "high"), tool.name


def test_whitelist_contains_expected_actions_and_real_commands():
    whitelist = _action_whitelist()
    assert "restart_spooler" in whitelist
    assert "fix_error_11b" in whitelist
    # 参数化动作与只读动作不应混进 run_action
    assert "apply_static_ip" not in whitelist
    assert "detect_windows_version" not in whitelist
    for action_id, info in whitelist.items():
        assert str(info.get("command") or "").strip(), action_id


def test_run_action_rejects_action_outside_whitelist():
    result = TOOL_INDEX["run_action"].handler({"action_id": "not_a_real_action"})
    assert result.get("ok") is False
    assert "白名单" in str(result.get("error") or "")


def test_readonly_schema_filter_excludes_mutating_tools():
    names = {row["function"]["name"] for row in tools_schema(filter_mutating=False)}
    assert "run_diagnosis" in names
    assert "spooler_status" in names
    assert "run_action" not in names
    assert "create_snapshot" not in names


def test_run_action_auto_confirm_only_for_low_risk_optim_actions():
    whitelist = _action_whitelist()
    optim_ids = [aid for aid in whitelist if aid.startswith("optim_")]
    assert optim_ids, "白名单应包含 optim_ 系统优化动作"
    other = next(aid for aid in whitelist if not aid.startswith("optim_"))
    assert _run_action_auto_confirm({"action_id": other}) is False, other
    for action_id in optim_ids:
        assert _run_action_auto_confirm({"action_id": action_id}) is True, action_id
    assert _run_action_auto_confirm({"action_id": ""}) is False
    assert _run_action_auto_confirm({}) is False


def test_parse_assistant_reply_normalizes_tool_calls():
    message = Agent._parse_assistant_reply({
        "content": "",
        "tool_calls": [{"name": "spooler_status", "arguments": {}}],
    })
    call = message["tool_calls"][0]
    assert call["type"] == "function"
    assert call["id"]
    assert call["function"]["name"] == "spooler_status"
    assert call["function"]["arguments"] == "{}"
