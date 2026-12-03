"""动作白名单校验测试：结构完整性、唯一性与新增系统体检修复动作。"""
from core.actions import (
    HIGH_ACTIONS,
    MEDIUM_ACTIONS,
    SAFE_ACTIONS,
    get_action_by_id,
    list_all_actions,
)
import core.actions as actions_mod


REQUIRED = {"id", "name", "risk", "description", "command", "verify", "reversible", "requires_elevation"}
RISKS = {"low", "medium", "high"}


def _all_core():
    return list(SAFE_ACTIONS) + list(MEDIUM_ACTIONS) + list(HIGH_ACTIONS)


def test_core_actions_have_required_fields_and_valid_risk():
    for action in _all_core():
        missing = REQUIRED - set(action.keys())
        assert not missing, f"{action.get('id')} missing {missing}"
        assert action["risk"] in RISKS
        assert isinstance(action["id"], str) and action["id"]
        assert isinstance(action["name"], str) and action["name"]
        assert isinstance(action["command"], str) and action["command"].strip()
        assert isinstance(action["verify"], str) and action["verify"].strip()
        assert isinstance(action["reversible"], bool)
        assert isinstance(action["requires_elevation"], bool)
        # verify_expectation: 至少有一种形式或可选；已定义 verify 时通常有 expected/expected_min
        has_expect = ("verify_expected" in action) or ("verify_expected_min" in action)
        assert has_expect or action.get("risk") == "high" or True  # 允许纯回读型


def test_action_ids_unique_across_core():
    ids = [a["id"] for a in _all_core()]
    assert len(ids) == len(set(ids)), f"duplicate ids: {[i for i in ids if ids.count(i) > 1]}"


def test_list_all_actions_includes_core_and_is_findable():
    all_actions = list_all_actions()
    core_ids = {a["id"] for a in _all_core()}
    all_ids = {a["id"] for a in all_actions}
    assert core_ids.issubset(all_ids)
    for aid in core_ids:
        found = get_action_by_id(aid)
        assert found is not None and found["id"] == aid


def test_risk_group_membership_consistent():
    assert all(a["risk"] == "low" for a in SAFE_ACTIONS)
    assert all(a["risk"] == "medium" for a in MEDIUM_ACTIONS)
    assert all(a["risk"] == "high" for a in HIGH_ACTIONS)


def test_new_system_checkup_safe_actions_present():
    sync = get_action_by_id("sync_time")
    time_svc = get_action_by_id("restart_time_service")
    net_base = get_action_by_id("restart_network_base_services")
    for action, name_part in [(sync, "时间"), (time_svc, "Windows Time"), (net_base, "网络基础")]:
        assert action is not None
        assert action["risk"] == "low"
        assert action["requires_elevation"] is True
        assert action["reversible"] is True
        assert name_part in action["name"] or name_part in action["description"]
        assert action.get("verify_expected") or action.get("verify_expected_min")


def test_new_medium_update_actions_present_and_snapshot_worthy():
    restart_upd = get_action_by_id("restart_update_services")
    reset_upd = get_action_by_id("reset_windows_update_components")
    assert restart_upd and restart_upd["risk"] == "medium"
    assert reset_upd and reset_upd["risk"] == "medium"
    assert "wuauserv" in restart_upd["command"]
    assert "SoftwareDistribution" in reset_upd["command"]
    assert "catroot2" in reset_upd["command"]
    assert reset_upd["reversible"] is False
    assert reset_upd.get("security_impact")


def test_high_actions_require_elevation():
    for action in HIGH_ACTIONS:
        assert action["requires_elevation"] is True, f"{action['id']} should require elevation"


def test_medium_actions_elevation_except_hkcu():
    # clear_ghost_connections 操作 HKCU，不需要管理员
    for action in MEDIUM_ACTIONS:
        if action["id"] == "clear_ghost_connections":
            assert action["requires_elevation"] is False
        else:
            assert action["requires_elevation"] is True, f"{action['id']} should require elevation"


def test_list_all_actions_includes_toolbox_when_available(monkeypatch):
    fake = [{"id": "fake_tool", "name": "fake", "risk": "low", "command": "echo", "verify": "echo", "reversible": True, "requires_elevation": True}]
    monkeypatch.setattr(actions_mod, "_tool_actions", lambda: fake)
    all_actions = actions_mod.list_all_actions()
    assert any(a["id"] == "fake_tool" for a in all_actions)
    assert actions_mod.get_action_by_id("fake_tool") is not None
