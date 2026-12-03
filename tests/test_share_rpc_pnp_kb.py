# -*- coding: utf-8 -*-
"""RPC 双路径、Point-and-Print 四值、知识库动作引用完整性。"""
from core.actions import get_action_by_id, list_all_actions
from core.knowledge import ALL_KB, match_error_code

CONTROL_PRINT = "SYSTEM\\CurrentControlSet\\Control\\Print"
POLICY_RPC = "SOFTWARE\\Policies\\Microsoft\\Windows NT\\Printers\\RPC"


def test_fix_error_11b_writes_both_rpc_locations():
    action = get_action_by_id("fix_error_11b")
    assert action is not None
    for field in ("command", "verify"):
        assert CONTROL_PRINT in action[field], field
        assert POLICY_RPC in action[field], field
    assert action["verify_expected"] == "0,0"


def test_set_rpc_auth_level_writes_both_rpc_locations():
    action = get_action_by_id("set_rpc_auth_level")
    assert action is not None
    for field in ("command", "verify"):
        assert CONTROL_PRINT in action[field], field
        assert POLICY_RPC in action[field], field
    assert action["verify_expected"] == "0,0"


def test_rpc_actions_no_longer_target_legacy_key_only():
    for action_id in ("fix_error_11b", "set_rpc_auth_level"):
        command = get_action_by_id(action_id)["command"]
        assert "CurrentVersion\\Print" not in command, action_id


def test_pnp_action_writes_four_policy_values():
    action = get_action_by_id("fix_point_and_print_policy")
    command = action["command"]
    for value in ("RestrictDriverInstallationToAdministrators",
                  "NoWarningNoElevationOnInstall",
                  "NoWarningNoElevationOnUpdate",
                  "TrustedServers"):
        assert value in command, value
    assert action["verify_expected_min"] == "4"
    assert command.index("reg export") < command.index("Set-ItemProperty")


def test_all_knowledge_action_ids_resolve():
    ids = {action["id"] for action in list_all_actions()}
    dangling = [(entry["code"], entry["action_id"]) for entry in ALL_KB
                if entry.get("action_id") and entry["action_id"] not in ids]
    assert dangling == []


def test_6d9_knowledge_entry():
    hits = match_error_code("0x000006d9")
    assert hits
    assert hits[0]["code"] == "0x000006d9"
    assert hits[0]["action_id"] == "restart_spooler"


def test_remapped_knowledge_entries_point_to_real_actions():
    expected = {
        "0x80070035": "lan_share_full_fix",
        "WSD端口离线": "client_raw_printer_add",
        "Spooler无法启动": "recreate_spooler_service",
        "0x0000007e": "import_driver_package",
        "0x8007007e": "remove_print_driver_package",
    }
    by_code = {entry["code"]: entry for entry in ALL_KB}
    for code, action_id in expected.items():
        assert by_code[code]["action_id"] == action_id, code