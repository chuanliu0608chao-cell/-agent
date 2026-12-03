# -*- coding: utf-8 -*-
import copy

import pytest

from core.restore_plan import build_apply_commands, plan_restore, summarize


PAYLOAD = {
    "printers": [
        {"Name": "HP M404", "DriverName": "HP Universal Printing PCL 6",
         "PortName": "IP_10.0.0.5", "Shared": True},
    ],
    "ports": [
        {"Name": "IP_10.0.0.5", "PrinterHostAddress": "10.0.0.5"},
    ],
    "drivers": [
        {"Name": "HP Universal Printing PCL 6"},
    ],
}


def _actions(plan):
    return {(item["kind"], item["name"]): item["action"] for item in plan["items"]}


def test_non_dict_payload_returns_error():
    plan = plan_restore(None)
    assert plan["ok"] is False
    assert plan["items"] == []
    assert "JSON" in plan["error"]


def test_all_existing_items_are_skipped():
    plan = plan_restore(PAYLOAD, current_printers=PAYLOAD["printers"],
                        current_ports=PAYLOAD["ports"],
                        installed_drivers=PAYLOAD["drivers"])
    assert plan["ok"] is True
    assert _actions(plan) == {
        ("port", "IP_10.0.0.5"): "skip",
        ("printer", "HP M404"): "skip",
    }
    assert plan["summary"]["create"] == 0
    assert plan["summary"]["total"] == 2


def test_missing_printer_and_port_are_created():
    plan = plan_restore(PAYLOAD, current_printers=[], current_ports=[],
                        installed_drivers=PAYLOAD["drivers"])
    assert _actions(plan) == {
        ("port", "IP_10.0.0.5"): "create",
        ("printer", "HP M404"): "create",
    }
    assert plan["summary"]["executable"] == 2


def test_port_address_conflict_is_reported():
    current_ports = [{"Name": "IP_OLD", "PrinterHostAddress": "10.0.0.5"}]
    plan = plan_restore(PAYLOAD, current_printers=[], current_ports=current_ports,
                        installed_drivers=PAYLOAD["drivers"])
    assert _actions(plan)[("port", "IP_10.0.0.5")] == "conflict"
    assert "10.0.0.5" in plan["items"][0]["reason"]


def test_printer_without_available_port_conflicts():
    payload = copy.deepcopy(PAYLOAD)
    payload["ports"] = []
    plan = plan_restore(payload, current_printers=[], current_ports=[],
                        installed_drivers=payload["drivers"])
    assert _actions(plan)[("printer", "HP M404")] == "conflict"


def test_incomplete_items_are_skipped():
    payload = {
        "ports": [{"Name": "", "PrinterHostAddress": "10.0.0.9"}],
        "printers": [{"Name": "Only Name"}],
        "drivers": [],
    }
    plan = plan_restore(payload)
    assert plan["ok"] is True
    assert {item["action"] for item in plan["items"]} == {"skip"}
    assert plan["summary"]["total"] == 2


def test_missing_driver_is_warn_only():
    plan = plan_restore(PAYLOAD, current_printers=[], current_ports=[],
                        installed_drivers=[{"Name": "Generic / Text Only"}])
    assert _actions(plan)[("printer", "HP M404")] == "warn"
    assert plan["summary"]["executable"] == 1


def test_only_selected_create_items_become_commands():
    plan = plan_restore(PAYLOAD, current_printers=[], current_ports=[],
                        installed_drivers=PAYLOAD["drivers"])
    commands = build_apply_commands(plan["items"], selected=["port:IP_10.0.0.5"])
    assert len(commands) == 1
    assert commands[0]["kind"] == "port"
    assert "Add-PrinterPort" in commands[0]["command"]
    assert "Add-Printer " not in commands[0]["command"]


def test_skip_and_conflict_never_become_commands():
    plan = plan_restore(PAYLOAD, current_printers=PAYLOAD["printers"],
                        current_ports=PAYLOAD["ports"],
                        installed_drivers=PAYLOAD["drivers"])
    assert build_apply_commands(plan["items"]) == []


@pytest.mark.parametrize("item_count", [0, 1, 3])
def test_summary_total_matches_items(item_count):
    items = [{"action": "create"} for _ in range(item_count)]
    assert summarize(items)["total"] == item_count