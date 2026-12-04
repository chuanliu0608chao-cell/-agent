# -*- coding: utf-8 -*-
"""decision_tree + analyzers 纯逻辑测试。"""
import pytest

from core.decision_tree import (
    DECISION_TREE,
    _match_action,
    build_recommendations,
    get_tree_start,
)
from core.analyzers import analyze_layers
from core.models import DiagnosisData, LayerResult


# ── decision_tree ─────────────────────────────────────────────

def test_tree_start_is_start():
    assert get_tree_start() == "start"


def test_tree_all_nodes_reachable():
    visited = set()
    stack = ["start"]
    while stack:
        node_id = stack.pop()
        assert node_id in DECISION_TREE, f"悬空引用: {node_id}"
        if node_id in visited:
            continue
        visited.add(node_id)
        node = DECISION_TREE[node_id]
        if node.get("is_conclusion"):
            continue
        assert "yes" in node and "no" in node, f"节点 {node_id} 缺 yes/no"
        stack.append(node["yes"])
        stack.append(node["no"])
    assert "conclusion_power" in visited
    assert "conclusion_printer" in visited


def test_tree_conclusions_have_flag():
    for node_id, node in DECISION_TREE.items():
        if node_id.startswith("conclusion_"):
            assert node["is_conclusion"] is True
        else:
            assert not node.get("is_conclusion")


@pytest.mark.parametrize("layer_name,expected", [
    ("Print Spooler 服务", "restart_spooler"),
    ("spooler 未运行", "restart_spooler"),
    ("网络发现服务", "enable_discovery"),
    ("发现", "enable_discovery"),
    ("打印队列", "clear_queue_and_restart"),
    ("防火墙规则", "enable_firewall_rules"),
    ("网络配置", "set_network_private"),
    ("依赖服务", "restart_spooler"),
    ("完全无关的层", None),
    ("", None),
    (None, None),
])
def test_match_action(layer_name, expected):
    assert _match_action(layer_name) == expected


def test_match_action_discovery_before_network():
    assert _match_action("网络发现") == "enable_discovery"


def _layer(name, verdict, detail=""):
    return LayerResult(name=name, verdict=verdict, detail=detail)


def test_recommendations_skips_pass():
    steps = build_recommendations("unknown", [_layer("Spooler", "PASS", "ok")])
    assert steps == []


def test_recommendations_empty_layers():
    assert build_recommendations("unknown") == []
    assert build_recommendations("unknown", []) == []


def test_recommendations_fail_layer_with_action():
    steps = build_recommendations("unknown", [_layer("Print Spooler 服务", "FAIL", "已停止")])
    assert len(steps) == 1
    assert steps[0]["action_id"] == "restart_spooler"
    assert steps[0]["verdict"] == "FAIL"
    assert "Spooler" in steps[0]["layer"]
    assert steps[0]["action_name"]  # 白名单里有


def test_recommendations_warn_layer():
    steps = build_recommendations("unknown", [_layer("打印机清单", "WARN", "未检测到")])
    assert len(steps) == 1
    assert steps[0]["verdict"] == "WARN"


def test_recommendations_unknown_layer_no_action():
    steps = build_recommendations("unknown", [_layer("XYZ", "UNKNOWN", "无法读取")])
    assert len(steps) == 1
    assert steps[0]["action_id"] is None


def test_recommendations_printer_host_role():
    steps = build_recommendations("printer_host", [])
    assert len(steps) == 1
    assert "打印主机" in steps[0]["step"]


def test_recommendations_client_role():
    steps = build_recommendations("client", [])
    assert len(steps) == 1
    assert "客户机" in steps[0]["step"]


def test_recommendations_unknown_role_no_extra():
    steps = build_recommendations("unknown", [])
    assert steps == []


# ── analyzers ─────────────────────────────────────────────

def _diag(**kw):
    defaults = dict(
        spooler={"status": "Running", "dependencies": {}},
        printers=[{"Name": "HP"}],
        drivers=[{"Name": "HP v4"}],
        network={"NetworkCategory": "1"},
        firewall={"enabled_count": 2},
        discovery={"FDResPub": {"status": "Running"}},
        registry={},
    )
    defaults.update(kw)
    return DiagnosisData(**defaults)


def test_analyze_all_pass():
    layers = analyze_layers(_diag())
    verdicts = {l.name: l.verdict for l in layers}
    assert verdicts["1. Spooler 服务"] == "PASS"
    assert verdicts["2. 依赖服务"] == "PASS"
    assert verdicts["3. 打印机清单"] == "PASS"
    assert verdicts["4. 驱动"] == "PASS"
    assert verdicts["5. 网络配置"] == "PASS"
    assert verdicts["6. 防火墙规则"] == "PASS"
    assert verdicts["7. 网络发现"] == "PASS"
    assert verdicts["8. 注册表策略"] == "PASS"


def test_analyze_spooler_stopped():
    layers = analyze_layers(_diag(spooler={"status": "Stopped", "dependencies": {}}))
    assert layers[0].verdict == "FAIL"
    assert "已停止" in layers[0].detail


def test_analyze_spooler_unknown():
    layers = analyze_layers(_diag(spooler={"status": "Unknown", "dependencies": {}}))
    assert layers[0].verdict == "UNKNOWN"


def test_analyze_dependency_stopped():
    spooler = {
        "status": "Running",
        "dependencies": {"RPCSS": {"status": "Stopped"}},
    }
    layers = analyze_layers(_diag(spooler=spooler))
    dep_layer = next(l for l in layers if "依赖" in l.name)
    assert dep_layer.verdict == "FAIL"
    assert "RPCSS" in dep_layer.detail


def test_analyze_no_printers():
    layers = analyze_layers(_diag(printers=[]))
    p = next(l for l in layers if "打印机清单" in l.name)
    assert p.verdict == "WARN"


def test_analyze_printers_count():
    layers = analyze_layers(_diag(printers=[{"Name": "A"}, {"Name": "B"}]))
    p = next(l for l in layers if "打印机清单" in l.name)
    assert "2" in p.detail


def test_analyze_no_drivers():
    layers = analyze_layers(_diag(drivers=[]))
    d = next(l for l in layers if "驱动" in l.name)
    assert d.verdict == "WARN"


def test_analyze_network_public():
    layers = analyze_layers(_diag(network={"NetworkCategory": "Public"}))
    n = next(l for l in layers if "网络配置" in l.name)
    assert n.verdict == "FAIL"


def test_analyze_network_private():
    layers = analyze_layers(_diag(network={"NetworkCategory": "Private"}))
    n = next(l for l in layers if "网络配置" in l.name)
    assert n.verdict == "PASS"


def test_analyze_network_domain():
    layers = analyze_layers(_diag(network={"NetworkCategory": "Domain"}))
    n = next(l for l in layers if "网络配置" in l.name)
    assert n.verdict == "PASS"


def test_analyze_network_unknown():
    layers = analyze_layers(_diag(network={"NetworkCategory": "Weird"}))
    n = next(l for l in layers if "网络配置" in l.name)
    assert n.verdict == "UNKNOWN"


def test_analyze_firewall_disabled():
    layers = analyze_layers(_diag(firewall={"enabled_count": 0}))
    f = next(l for l in layers if "防火墙" in l.name)
    assert f.verdict == "FAIL"


def test_analyze_firewall_enabled():
    layers = analyze_layers(_diag(firewall={"enabled_count": 3}))
    f = next(l for l in layers if "防火墙" in l.name)
    assert f.verdict == "PASS"
    assert "3" in f.detail


def test_analyze_discovery_stopped():
    layers = analyze_layers(_diag(discovery={"FDResPub": {"status": "Stopped"}}))
    d = next(l for l in layers if "网络发现" in l.name)
    assert d.verdict == "FAIL"
    assert "FDResPub" in d.detail


def test_analyze_registry_warning():
    reg = {"RpcAuthnLevelPrivacyEnabled": "1", "RestrictDriverInstallationToAdministrators": "1"}
    layers = analyze_layers(_diag(registry=reg))
    r = next(l for l in layers if "注册表" in l.name)
    assert r.verdict == "WARN"
    assert "0x11b" in r.detail
    assert "PnP" in r.detail


def test_analyze_registry_clean():
    layers = analyze_layers(_diag(registry={}))
    r = next(l for l in layers if "注册表" in l.name)
    assert r.verdict == "PASS"
