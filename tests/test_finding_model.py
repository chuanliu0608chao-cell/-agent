# -*- coding: utf-8 -*-
"""Finding 规范模型统一测试（整改清单 P1 第 9 项）。

覆盖：
1. Finding/FindingSuggestion 的 to_dict 与 pyc 线格式字段一致；
2. 分析器产出 Finding 并回填证据（Evidence.layer 精确关联）；
3. verdict 全部落在 FINDING_VERDICTS 常量内；
4. LayerResult 旧名别名兼容；
5. decision_tree 建议步骤 verdict 使用常量。
"""
from core.analyzers import analyze_layers, LAYER_KEYS
from core.decision_tree import build_recommendations
from core.models import (
    DiagnosisData,
    Evidence,
    Finding,
    FindingSuggestion,
    FINDING_VERDICTS,
    VERDICT_INFO,
    LayerResult,
)


def _data(**overrides):
    base = DiagnosisData()
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


def test_finding_to_dict_wire_shape():
    finding = Finding(
        "1. Spooler 服务",
        "PASS",
        "Print Spooler 正在运行",
        evidence_ids=["spooler.status"],
        suggestion=FindingSuggestion(
            step="重启服务",
            layer="1. Spooler 服务",
            action_id="restart_spooler",
            action_name="重启打印服务",
        ),
        id="spooler",
    )
    dumped = finding.to_dict()
    assert set(dumped) == {"name", "verdict", "detail", "evidence_ids", "suggestion", "id"}
    assert dumped["name"] == "1. Spooler 服务"
    assert dumped["verdict"] == "PASS"
    assert dumped["evidence_ids"] == ["spooler.status"]
    assert dumped["suggestion"]["action_id"] == "restart_spooler"
    assert dumped["suggestion"]["step"] == "重启服务"


def test_layer_result_is_finding_alias():
    assert LayerResult is Finding


def test_all_analyzer_verdicts_in_constants():
    layers = analyze_layers(_data(spooler={"status": "Stopped"}, network={"NetworkCategory": "Public"}))
    assert layers
    for layer in layers:
        assert layer.verdict in FINDING_VERDICTS


def test_analyze_layers_links_evidence_by_layer():
    data = _data(
        spooler={"status": "Running", "dependencies": {}},
        evidence=[
            Evidence(id="spooler.status", layer="1. Spooler 服务", source="collect_all", value="Running"),
            Evidence(id="spooler.dependencies", layer="2. 依赖服务", source="collect_all", value={}),
            Evidence(id="network", layer="5. 网络配置", source="collect_all", value={"NetworkCategory": "Private"}),
        ],
    )
    layers = {layer.name: layer for layer in analyze_layers(data)}
    assert layers["1. Spooler 服务"].evidence_ids == ["spooler.status"]
    assert layers["2. 依赖服务"].evidence_ids == ["spooler.dependencies"]
    assert layers["5. 网络配置"].evidence_ids == ["network"]
    assert layers["3. 打印机清单"].evidence_ids == []


def test_analyze_layers_fallback_by_key_when_layer_empty():
    data = _data(
        spooler={"status": "Running"},
        evidence=[Evidence(id="spooler", layer="", source="collect_all", value={})],
    )
    layers = {layer.name: layer for layer in analyze_layers(data)}
    assert layers["1. Spooler 服务"].evidence_ids == ["spooler"]


def test_finding_ids_use_layer_keys():
    layers = analyze_layers(_data(spooler={"status": "Running"}))
    for layer in layers:
        assert layer.id == LAYER_KEYS[layer.name]


def test_decision_tree_uses_info_constant():
    steps = build_recommendations("client", [])
    info_steps = [step for step in steps if step["layer"] == "角色建议"]
    assert info_steps
    assert all(step["verdict"] == VERDICT_INFO for step in info_steps)
