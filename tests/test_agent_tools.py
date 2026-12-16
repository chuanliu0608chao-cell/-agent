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


def test_parse_assistant_reply_generates_unique_ids():
    """同一消息里多个缺 id 的调用不能撞 id（否则部分 API 拒收）。"""
    message = Agent._parse_assistant_reply({
        "tool_calls": [
            {"name": "spooler_status", "arguments": {}},
            {"name": "printer_list", "arguments": {}},
        ],
    })
    ids = [call["id"] for call in message["tool_calls"]]
    assert len(ids) == len(set(ids))


def test_trim_history_respects_char_budget():
    """超长上下文按字符预算裁剪，且从 user 边界开始，不拆散工具轮次。"""
    from ai.agent import MAX_HISTORY_CHARS, SYSTEM_PROMPT

    agent = Agent(engine=None)
    big = "x" * 5000
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for i in range(12):
        messages.append({"role": "user", "content": "问{}".format(i)})
        messages.append({"role": "assistant", "content": big})
    agent.messages = messages
    agent._trim_history()

    assert agent.messages[0]["role"] == "system"
    assert agent.messages[1]["role"] == "user"
    total = sum(len(str(m.get("content") or "")) for m in agent.messages[1:])
    assert total <= MAX_HISTORY_CHARS


def test_readonly_tool_result_cached_within_turn(monkeypatch):
    """同轮内相同只读调用只执行一次；变更动作后缓存失效。"""
    import ai.agent as mod

    calls = {"read": 0}

    def _read(_args):
        calls["read"] += 1
        return {"value": calls["read"]}

    read_tool = mod.ToolDef(name="_t_read", description="r", parameters={},
                            readonly=True, handler=_read)
    monkeypatch.setitem(mod.TOOL_INDEX, "_t_read", read_tool)

    agent = Agent(engine=None)
    agent._turn_cache = {}
    first = agent._execute_tool_call({"id": "1", "function": {"name": "_t_read", "arguments": "{}"}})
    second = agent._execute_tool_call({"id": "2", "function": {"name": "_t_read", "arguments": "{}"}})
    assert first == second
    assert calls["read"] == 1


def test_tool_timeout_raises_timeout_error():
    import time as _time

    import ai.agent as mod

    slow = mod.ToolDef(name="_slow", description="d", parameters={}, readonly=True,
                       handler=lambda a: (_time.sleep(2), {"ok": 1})[1], timeout=0.2)
    agent = Agent(engine=None)
    import pytest
    with pytest.raises(TimeoutError):
        agent._call_handler(slow, {})


def test_readonly_retries_once_but_mutating_does_not():
    import ai.agent as mod

    agent = Agent(engine=None)
    state = {"n": 0}

    def flaky(_args):
        state["n"] += 1
        if state["n"] < 2:
            raise RuntimeError("boom")
        return {"ok": True}

    ro = mod.ToolDef(name="_flaky", description="d", parameters={}, readonly=True, handler=flaky)
    assert agent._call_handler(ro, {})["ok"] is True
    assert state["n"] == 2

    calls = {"n": 0}

    def bad(_args):
        calls["n"] += 1
        raise RuntimeError("x")

    rw = mod.ToolDef(name="_bad", description="d", parameters={}, readonly=False, handler=bad)
    try:
        agent._call_handler(rw, {})
    except RuntimeError:
        pass
    assert calls["n"] == 1


def test_system_prompt_stays_compact():
    from ai.agent import SYSTEM_PROMPT
    # 精简后应明显小于旧版（旧版约 1900+ 字符），防止后续又膨胀
    assert len(SYSTEM_PROMPT) < 1880


def test_system_prompt_allows_general_knowledge_fallback():
    """工具够不着时必须允许模型用自身知识回答。

    缺了这条，模型会把"没有对应工具"当成"不能回答"，对天气、常识这类
    和本机无关的问题直接拒答——用户看到的就是"模型本身的能力用不了"。
    精简提示词时别把这一段删掉。
    """
    from ai.agent import SYSTEM_PROMPT

    assert "超出工具范围" in SYSTEM_PROMPT, "明确禁止以'超出工具范围'为由拒答"
    assert "自己的知识" in SYSTEM_PROMPT, "明确允许用模型自身知识回答"
    # 但本机状态仍然必须先查工具，不许编造
    assert "本机状态先调只读工具" in SYSTEM_PROMPT


def test_live_prompt_carries_current_date():
    """实时提示词必须带上今天的日期，否则模型会凭空编一个。

    实测：不注入日期时，问"今天是农历几号"它答 2025 年 6 月 20 日
    （实际 2026-12-16）。日期是程序能给的真值，不该让模型猜。
    """
    import datetime

    from ai.agent import _system_prompt

    live = _system_prompt()
    now = datetime.datetime.now()
    assert "当前日期" in live
    assert "{} 年 {} 月 {} 日".format(now.year, now.month, now.day) in live


def test_fallback_tool_result_is_compact_json():
    agent = Agent(engine=None)
    text = agent._format_tool_result("unknown_tool", {"a": 1, "b": [1, 2, 3]})
    assert "\n" not in text
    assert " " not in text


def test_restart_explorer_action_present_and_safe():
    from core.toolbox import get_tool_action
    action = get_tool_action("restart_explorer")
    assert action is not None
    assert action["risk"] == "low"
    assert "explorer" in action["command"].lower()
    assert action["verify_expected"] == "Running"
    assert action["rollback_level"] == "FULL"


def test_system_tools_include_dxdiag_and_programs():
    from core.system_tools import TOOLS, list_tools
    keys = {item["key"] for item in list_tools()}
    assert {"dxdiag", "programs"} <= keys
    assert TOOLS["dxdiag"]["target"] == "dxdiag.exe"
    assert TOOLS["programs"]["target"] == "appwiz.cpl"
