# -*- coding: utf-8 -*-
"""扫描文件夹共享动作：白名单登记 + payload 参数消毒（界面不得自拼 PowerShell）。"""
import pytest

from core.actions import get_action_by_id, list_all_actions
from core.toolbox import TOOL_ACTIONS, build_tool_payload, get_tool_action


SCAN_IDS = ("share_scan_folder", "unshare_scan_folder")


def test_scan_actions_registered_with_required_fields():
    for action_id in SCAN_IDS:
        action = get_tool_action(action_id)
        assert action is not None, action_id
        assert action["requires_elevation"] is True
        assert action["id"] in {a["id"] for a in TOOL_ACTIONS}


def test_scan_actions_visible_in_global_whitelist():
    ids = {a["id"] for a in list_all_actions()}
    assert set(SCAN_IDS).issubset(ids)
    for action_id in SCAN_IDS:
        assert get_action_by_id(action_id) is not None


def test_scan_actions_are_bounded_risk():
    share = get_tool_action("share_scan_folder")
    unshare = get_tool_action("unshare_scan_folder")
    assert share["risk"] == "medium"
    assert share["reversible"] is True
    assert share.get("security_impact")
    assert unshare["risk"] == "low"
    assert unshare["reversible"] is True


def test_build_share_payload_builds_new_smb_share():
    payload = build_tool_payload("share_scan_folder", {
        "path": r"C:\Users\Public\PrinterScan", "share": "PrinterScan",
    })
    assert payload is not None
    assert payload["id"] == "share_scan_folder"
    assert "New-SmbShare" in payload["command"]
    assert "$n = 'PrinterScan'" in payload["command"]
    assert "-Name $n" in payload["command"]
    assert r"$p = 'C:\Users\Public\PrinterScan'" in payload["command"]
    assert "-Path $p" in payload["command"]
    assert "BUILTIN\\Users" in payload["command"]
    assert payload["expect"] == "PrinterScan"
    assert "PrinterScan" in payload["verify"]
    assert payload["plan"] == {"folder": r"C:\Users\Public\PrinterScan",
                               "share": "PrinterScan"}


def test_build_share_payload_removes_conflicting_share_first():
    payload = build_tool_payload("share_scan_folder", {
        "path": r"D:\Scan", "share": "PrinterScan",
    })
    assert "Remove-SmbShare" in payload["command"]
    assert payload["command"].index("Remove-SmbShare") < payload["command"].index("New-SmbShare")


def test_build_unshare_payload():
    payload = build_tool_payload("unshare_scan_folder", {"share": "PrinterScan"})
    assert payload is not None
    assert payload["id"] == "unshare_scan_folder"
    assert "$n = 'PrinterScan'" in payload["command"]
    assert "Remove-SmbShare -Name $n" in payload["command"]
    assert payload["expect"] == "0"
    assert "Count" in payload["verify"]


@pytest.mark.parametrize("share", [
    "bad name", "evil;calc", "quote'x", "x" * 40, "共享", "a$b", "",
])
def test_build_share_payload_rejects_bad_share_name(share):
    with pytest.raises(ValueError):
        build_tool_payload("share_scan_folder", {"path": r"C:\Scan", "share": share})


@pytest.mark.parametrize("path", [
    "", "relative\\dir", "C:relative", r'C:\bad"quote', r"C:\bad;sep", "C:\\a\nb",
])
def test_build_share_payload_rejects_bad_path(path):
    with pytest.raises(ValueError):
        build_tool_payload("share_scan_folder", {"path": path, "share": "PrinterScan"})


@pytest.mark.parametrize("share", ["bad name", "a;b", "a'b", ""])
def test_build_unshare_payload_rejects_bad_share_name(share):
    with pytest.raises(ValueError):
        build_tool_payload("unshare_scan_folder", {"share": share})


def test_unknown_tool_returns_none():
    assert build_tool_payload("share_scan_folder_missing", {}) is None
