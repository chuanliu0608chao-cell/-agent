# -*- coding: utf-8 -*-
"""optim_* 免确认范围锁定 + 确认弹窗披露实际执行的动作与命令。

背景：智能体可以让 optim_*（低风险且可回滚）跳过确认自主执行。这个口子
是有意保留的，所以它的边界必须用测试钉死：一旦有人放宽条件，
（例如去掉 reversible 判断、或把范围扩大到非 optim_ 动作）这里立刻变红。

同时确认弹窗必须显示实际将执行的动作 ID 与命令摘要——描述来自模型给的
参数，模型被诱导时描述和实际命令可能对不上，用户需要看得见。
"""
import pytest

from ai.agent import (
    Agent,
    ConfirmRequest,
    TOOL_INDEX,
    _action_info,
    _action_whitelist,
    _run_action_auto_confirm,
)


# ── 免确认范围锁定 ────────────────────────────────────────

def test_auto_confirm_only_for_optim_prefix():
    """非 optim_ 动作一律不豁免，哪怕它也是低风险可回滚。"""
    rows = _action_whitelist()
    others = [aid for aid, info in rows.items()
              if not aid.startswith("optim_") and info.get("risk") == "low"]
    assert others, "白名单里应当存在低风险的非 optim_ 动作"
    for action_id in others:
        assert _run_action_auto_confirm({"action_id": action_id}) is False, action_id


def test_auto_confirm_requires_low_risk_and_reversible():
    """豁免的三个条件缺一不可：optim_ 前缀 + low + reversible。"""
    rows = _action_whitelist()
    optim = {aid: info for aid, info in rows.items() if aid.startswith("optim_")}
    assert optim, "白名单里应当存在 optim_ 动作"

    for action_id, info in optim.items():
        expected = info.get("risk") == "low" and bool(info.get("reversible"))
        assert _run_action_auto_confirm({"action_id": action_id}) is expected, action_id


def test_auto_confirm_rejects_unknown_action():
    assert _run_action_auto_confirm({"action_id": "optim_not_registered"}) is False
    assert _run_action_auto_confirm({"action_id": ""}) is False
    assert _run_action_auto_confirm({}) is False


def test_auto_confirm_scope_is_exactly_twelve():
    """当前共 12 个 optim_* 动作；数量变化时必须有人重新审视这个口子。"""
    rows = _action_whitelist()
    optim = [aid for aid in rows if aid.startswith("optim_")]
    assert len(optim) == 12, "optim_* 数量变了：{}".format(sorted(optim))


def test_all_optim_actions_are_low_and_reversible():
    """免确认的前提：全部低风险且可回滚。"""
    rows = _action_whitelist()
    for action_id, info in rows.items():
        if not action_id.startswith("optim_"):
            continue
        assert info.get("risk") == "low", action_id
        assert info.get("reversible") is True, action_id


def test_optim_elevation_split_is_locked():
    """免确认不等于免 UAC。

    12 个 optim_* 里有 8 个 requires_elevation=True：智能体侧跳过确认弹窗，
    但 core.elevation.run_elevated_action 仍会走 Start-Process -Verb RunAs，
    系统级 UAC 照常弹出。真正静默的只有 4 个。

    这个比例是口子实际大小的真实度量：数量变化时必须有人重新审视。
    """
    rows = _action_whitelist()
    optim = {aid: info for aid, info in rows.items() if aid.startswith("optim_")}
    elevated = {aid for aid, info in optim.items() if info.get("requires_elevation")}
    silent = set(optim) - elevated

    assert len(elevated) == 8, "需提权的 optim_* 变了：{}".format(sorted(elevated))
    assert len(silent) == 4, "静默执行的 optim_* 变了：{}".format(sorted(silent))


def test_elevated_optim_still_goes_through_uac():
    """需要提权的 optim_* 必须真的经过 UAC，而不是就地静默执行。

    守住 core.elevation 的分叉：非管理员且 requires_elevation 时只能走
    _launch_helper（-Verb RunAs）。这条一改，免确认就变成了免 UAC。
    """
    from unittest import mock

    from core import elevation

    rows = _action_whitelist()
    elevated_id = next(aid for aid, info in rows.items()
                       if aid.startswith("optim_") and info.get("requires_elevation"))

    with mock.patch.object(elevation, "is_admin", return_value=False), \
         mock.patch.object(elevation, "_launch_helper",
                           return_value={"ok": True, "exit_code": 0}) as launch, \
         mock.patch.object(elevation, "_read_out",
                           return_value={"ok": True}) as read_out, \
         mock.patch.object(elevation, "_audit") as audit:
        result = elevation.run_elevated_action(elevated_id)

    assert launch.called, "提权动作没有走 _launch_helper（-Verb RunAs）"
    assert read_out.called
    assert result.get("ok") is True
    # 传给 helper 的命令行里必须带 -Verb RunAs 所需的 --action，且不含外部注入
    assert "--action {}".format(elevated_id) in launch.call_args[0][0]
    # 免确认的动作同样要留审计
    assert audit.called and audit.call_args[0][0] == elevated_id


# ── 确认弹窗披露 ──────────────────────────────────────────

class _Engine:
    config = {"mode": "offline"}

    def chat(self, messages, tools=None, temperature=0.3):
        return {"content": "好的。", "tool_calls": []}


class _UI:
    def __init__(self, approve=True):
        self.requests = []
        self.approve = approve

    def confirm_tool_call(self, req):
        self.requests.append(req)
        return self.approve

    def emit_event(self, ev):
        pass


def test_confirm_request_carries_real_action_and_command():
    """弹窗拿到的动作 ID 与命令必须来自白名单注册表，不是模型的描述。"""
    agent = Agent(_Engine(), ui=_UI())
    tool = TOOL_INDEX["run_action"]
    args = {"action_id": "restart_spooler"}

    agent._request_user_confirm(tool, args, "medium", "重启打印后台处理程序")

    assert isinstance(agent.ui.requests[-1], ConfirmRequest)
    request = agent.ui.requests[-1]
    assert request.action_id == "restart_spooler"
    info = _action_info("restart_spooler")
    assert request.command_summary == str(info.get("command") or "")[:400]
    assert request.reversible == info.get("reversible")


def test_confirm_request_command_not_empty_for_whitelisted_action():
    agent = Agent(_Engine(), ui=_UI())
    for action_id in ("restart_spooler", "optim_disable_search_index"):
        info = _action_info(action_id)
        if not info:
            continue
        agent._request_user_confirm(TOOL_INDEX["run_action"],
                                    {"action_id": action_id}, "low", "测试")
        request = agent.ui.requests[-1]
        assert request.command_summary, "动作 {} 应当带命令摘要".format(action_id)


def test_confirm_request_for_non_run_action_has_no_action_id():
    """普通变更工具没有 action_id 概念，不应硬塞。"""
    agent = Agent(_Engine(), ui=_UI())
    agent._request_user_confirm(TOOL_INDEX["create_snapshot"],
                                {"reason": "x"}, "low", "创建快照")
    request = agent.ui.requests[-1]
    assert request.action_id == ""
    assert request.command_summary == ""


def test_unknown_action_id_discloses_nothing_but_keeps_id():
    agent = Agent(_Engine(), ui=_UI())
    agent._request_user_confirm(TOOL_INDEX["run_action"],
                                {"action_id": "not_in_whitelist"}, "medium", "未知")
    request = agent.ui.requests[-1]
    assert request.action_id == "not_in_whitelist"
    assert request.command_summary == ""


def test_bridge_forwards_disclosure_fields():
    """Bridge 必须把披露字段转给前端，否则弹窗拿不到。

    走真实运行时路径：`web_api._bridge_impl` 导入的是 .pyc，里面没有
    `_agent_confirm_tool`；真正生效的是 `web_api.bridge.Bridge`，
    它通过 `_bind_bytecode_gaps` 把源码里的方法挂上。所以这里断言
    运行时类，而不是源码模块。
    """
    import threading
    import time

    from web_api.bridge import Bridge

    bridge = Bridge()
    bridge._agent_state = {"events": []}
    request = ConfirmRequest(
        tool_name="run_action",
        tool_desc="映射共享打印机",
        args={"action_id": "restart_spooler"},
        risk="medium",
        requires_typed_confirm=False,
        action_id="restart_spooler",
        command_summary="Restart-Service Spooler",
        reversible=True,
    )

    result = {}
    worker = threading.Thread(
        target=lambda: result.update(approved=bridge._agent_confirm_tool(request)),
        daemon=True,
    )
    worker.start()

    state = bridge._agent_state
    deadline = time.time() + 5
    event = None
    while time.time() < deadline and event is None:
        with bridge._agent_lock:
            for ev in state["events"]:
                if ev.get("type") == "confirm_request":
                    event = ev
                    break
        if event is None:
            time.sleep(0.02)

    assert event is not None, "没有收到 confirm_request 事件"
    assert event["action_id"] == "restart_spooler"
    assert event["command_summary"] == "Restart-Service Spooler"
    assert event["reversible"] is True

    # 放行，避免线程挂在 300 秒等待上
    with bridge._agent_lock:
        state["confirm_answer"] = True
        waiter = state.get("confirm_event")
    if waiter is not None:
        waiter.set()
    worker.join(timeout=5)
    assert result.get("approved") is True


def test_bridge_reversible_none_stays_null():
    """非 run_action 工具没有可回滚信息，reversible 必须是 null 而不是 False。"""
    from web_api.bridge import Bridge

    bridge = Bridge()
    bridge._agent_state = {"events": []}
    request = ConfirmRequest(tool_name="create_snapshot", tool_desc="创建快照",
                             args={}, risk="low", requires_typed_confirm=False)

    import threading
    import time

    worker = threading.Thread(
        target=lambda: bridge._agent_confirm_tool(request), daemon=True)
    worker.start()

    state = bridge._agent_state
    deadline = time.time() + 5
    event = None
    while time.time() < deadline and event is None:
        with bridge._agent_lock:
            event = next((e for e in state["events"]
                          if e.get("type") == "confirm_request"), None)
        if event is None:
            time.sleep(0.02)

    assert event is not None
    assert event["reversible"] is None
    assert event["action_id"] == ""

    with bridge._agent_lock:
        state["confirm_answer"] = False
        waiter = state.get("confirm_event")
    if waiter is not None:
        waiter.set()
    worker.join(timeout=5)
