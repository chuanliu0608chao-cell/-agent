# -*- coding: utf-8 -*-
"""排障决策树测试（整改清单 P0-4 优先级 2）：树结构可达性 + 分层建议生成。
纯逻辑测试：build_recommendations 用打桩 LayerResult，动作名来自白名单。
"""
from core.decision_tree import (
    DECISION_TREE,
    build_recommendations,
    get_tree_start,
    _match_action,
)
from core.models import LayerResult


def _layer(name, verdict, detail=""):
    return LayerResult(name=name, verdict=verdict, detail=detail)


def test_tree_start_exists():
    assert get_tree_start() == "start"
    assert DECISION_TREE["start"]["question"]


def test_tree_edges_resolve():
    """每个 yes/no 边必须指向存在的节点。"""
    for node_id, node in DECISION_TREE.items():
        if node.get("is_conclusion"):
            continue
        assert node["yes"] in DECISION_TREE, f"{node_id}.yes -> {node['yes']}"
        assert node["no"] in DECISION_TREE, f"{node_id}.no -> {node['no']}"


def test_tree_paths_terminate_at_conclusion():
    """从 start 沿任一边遍历（不重复访问节点）必须收敛到结论节点。"""
    def walk(node_id, visited):
        assert node_id in DECISION_TREE, f"未知节点 {node_id}"
        assert node_id not in visited, f"决策树成环: {node_id}"
        node = DECISION_TREE[node_id]
        if node.get("is_conclusion"):
            assert node["question"], f"结论节点 {node_id} 缺文案"
            return
        for branch in ("yes", "no"):
            walk(node[branch], visited | {node_id})

    walk("start", set())
    # 全部节点都能从 start 触达（决策树无孤立节点）
    reachable = set()

    def collect(node_id, visited):
        if node_id in visited:
            return
        visited.add(node_id)
        reachable.add(node_id)
        node = DECISION_TREE[node_id]
        if not node.get("is_conclusion"):
            collect(node["yes"], visited)
            collect(node["no"], visited)

    collect("start", set())
    assert reachable == set(DECISION_TREE)


def test_match_action_maps_layer_keywords():
    assert _match_action("7. 网络发现") == "enable_discovery"
    assert _match_action("1. Spooler 服务") == "restart_spooler"
    assert _match_action("2. 依赖服务") == "restart_spooler"
    assert _match_action("6. 防火墙规则") == "enable_firewall_rules"
    assert _match_action("队列检查") == "clear_queue_and_restart"
    assert _match_action("5. 网络配置") == "set_network_private"
    assert _match_action("8. 注册表策略") is None


def test_recommendations_skip_pass_layers():
    steps = build_recommendations(layers=[_layer("1. Spooler 服务", "PASS")])
    assert steps == []


def test_recommendations_include_fail_layer_with_action():
    steps = build_recommendations(layers=[_layer("1. Spooler 服务", "FAIL", "已停止")])
    assert len(steps) == 1
    assert steps[0]["action_id"] == "restart_spooler"
    assert steps[0]["action_name"]  # 来自白名单登记
    assert steps[0]["verdict"] == "FAIL"
    assert "已停止" in steps[0]["step"]


def test_recommendations_action_name_resolves_whitelist():
    steps = build_recommendations(layers=[_layer("6. 防火墙规则", "WARN")])
    from core.actions import get_action_by_id
    assert steps[0]["action_id"] == "enable_firewall_rules"
    assert steps[0]["action_name"] == get_action_by_id("enable_firewall_rules")["name"]


def test_recommendations_unknown_layer_no_action():
    steps = build_recommendations(layers=[_layer("8. 注册表策略", "WARN", "策略异常")])
    assert steps[0]["action_id"] is None
    assert steps[0]["action_name"] == ""


def test_recommendations_role_notes():
    steps = build_recommendations(role="printer_host", layers=[])
    assert steps and steps[0]["verdict"] == "INFO"
    assert "共享" in steps[0]["step"]
    steps2 = build_recommendations(role="client", layers=[])
    assert steps2 and "UNC" in steps2[0]["step"]
    steps3 = build_recommendations(role="unknown", layers=[])
    assert steps3 == []
