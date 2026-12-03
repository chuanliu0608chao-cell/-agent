# -*- coding: utf-8 -*-
"""P0 共享修复动作与知识库条目：白名单登记、写入前备份、可检索。"""
from core.actions import HIGH_ACTIONS, get_action_by_id, list_all_actions
from core.knowledge import match_error_code


P0_IDS = ("fix_point_and_print_policy", "recreate_spooler_service")


def test_p0_actions_registered_as_high_risk():
    for action_id in P0_IDS:
        action = get_action_by_id(action_id)
        assert action is not None, action_id
        assert action in HIGH_ACTIONS
        assert action["risk"] == "high"
        assert action["requires_elevation"] is True
        assert action["reversible"] is True
        assert action.get("verify_expected") or action.get("verify_expected_min")
        assert action.get("security_impact")


def test_pnp_action_backs_up_before_write():
    action = get_action_by_id("fix_point_and_print_policy")
    command = action["command"]
    assert "RestrictDriverInstallationToAdministrators" in command
    assert "reg export" in command
    assert command.index("reg export") < command.index("Set-ItemProperty")
    assert action["verify_expected_min"] == "4"
    for key in ("NoWarningNoElevationOnInstall", "NoWarningNoElevationOnUpdate", "TrustedServers"):
        assert key in command, key
    assert "reg import" in action["security_impact"]


def test_spooler_recreate_uses_system_binary_and_dependency():
    action = get_action_by_id("recreate_spooler_service")
    command = action["command"]
    assert "spoolsv.exe" in command
    assert "BINARY_MISSING" in command
    assert "sc.exe config Spooler depend= RPCSS" in command
    assert "Get-Service Spooler" in action["verify"]


def test_p0_actions_visible_in_global_whitelist():
    ids = {action["id"] for action in list_all_actions()}
    assert set(P0_IDS).issubset(ids)


def test_guest_host_share_knowledge_entry():
    hits = match_error_code("forceguest")
    assert hits
    entry = hits[0]
    assert entry["code"] == "主机端来宾共享被拒"
    assert entry["risk"] == "high"
    assert "restrictanonymous" in entry["root_cause"]
    assert "forceguest" in entry["root_cause"]


def test_spooler_missing_entry_points_to_recreate_action():
    hits = match_error_code("spooler服务不存在")
    assert hits
    entry = hits[0]
    assert entry["code"] == "Spooler服务缺失"
    assert entry["action_id"] == "recreate_spooler_service"
    assert get_action_by_id(entry["action_id"]) is not None


def test_2021_oct_patch_entry_avoids_dll_rollback():
    hits = match_error_code("KB5006670")
    assert hits
    entry = hits[0]
    assert entry["code"] == "2021-10补丁共享失效"
    assert entry["action_id"] in {"fix_error_11b", "set_rpc_auth_level"}
    assert "win32spl" in entry["action"]