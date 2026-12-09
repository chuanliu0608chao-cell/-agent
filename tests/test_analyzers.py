# -*- coding: utf-8 -*-
"""八层诊断判定规则测试（整改清单 P0-4 优先级 1）。
纯逻辑测试：构造 DiagnosisData，断言各层 verdict 与明细，不采集真实环境。
"""
from core.analyzers import analyze_layers
from core.models import DiagnosisData
from core.collectors import SPOOLER_DEPENDENCIES, DISCOVERY_SERVICES


def _data(**overrides):
    base = DiagnosisData()
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


def _verdict(layers, prefix):
    for layer in layers:
        if layer.name.startswith(prefix):
            return layer.verdict, layer.detail
    return None, None


def test_spooler_running_pass():
    data = _data(spooler={"status": "Running"})
    verdict, detail = _verdict(analyze_layers(data), "1. Spooler")
    assert verdict == "PASS"
    assert "正在运行" in detail


def test_spooler_stopped_fail():
    data = _data(spooler={"status": "Stopped"})
    verdict, detail = _verdict(analyze_layers(data), "1. Spooler")
    assert verdict == "FAIL"
    assert "已停止" in detail


def test_spooler_unknown_status():
    data = _data(spooler={"status": ""})
    verdict, _ = _verdict(analyze_layers(data), "1. Spooler")
    assert verdict == "UNKNOWN"


def test_dependency_stopped_fails():
    deps = {svc: {"status": "Running"} for svc in SPOOLER_DEPENDENCIES}
    deps["RPCSS"] = {"status": "Stopped"}
    data = _data(spooler={"status": "Running", "dependencies": deps})
    verdict, detail = _verdict(analyze_layers(data), "2. 依赖服务")
    assert verdict == "FAIL"
    assert "RPCSS 已停止" in detail


def test_dependencies_ok_pass():
    deps = {svc: {"status": "Running"} for svc in SPOOLER_DEPENDENCIES}
    data = _data(spooler={"status": "Running", "dependencies": deps})
    verdict, _ = _verdict(analyze_layers(data), "2. 依赖服务")
    assert verdict == "PASS"


def test_no_printers_warn():
    verdict, detail = _verdict(analyze_layers(_data()), "3. 打印机清单")
    assert verdict == "WARN"
    assert "未检测到" in detail


def test_printers_count_pass():
    data = _data(printers=[{"Name": "HP"}, {"Name": "Canon"}])
    verdict, detail = _verdict(analyze_layers(data), "3. 打印机清单")
    assert verdict == "PASS"
    assert "2 台" in detail


def test_no_drivers_warn_and_count_pass():
    verdict, _ = _verdict(analyze_layers(_data()), "4. 驱动")
    assert verdict == "WARN"
    data = _data(drivers=[{"Name": "X"}])
    verdict, detail = _verdict(analyze_layers(data), "4. 驱动")
    assert verdict == "PASS"
    assert "1 个" in detail


def test_network_public_fail():
    for category in ("0", "Public", "公用"):
        data = _data(network={"NetworkCategory": category})
        verdict, _ = _verdict(analyze_layers(data), "5. 网络配置")
        assert verdict == "FAIL", category


def test_network_private_pass():
    for category in ("1", "2", "Private", "专用", "Domain", "域"):
        data = _data(network={"NetworkCategory": category})
        verdict, _ = _verdict(analyze_layers(data), "5. 网络配置")
        assert verdict == "PASS", category


def test_network_unknown():
    data = _data(network={"NetworkCategory": "zzz"})
    verdict, _ = _verdict(analyze_layers(data), "5. 网络配置")
    assert verdict == "UNKNOWN"


def test_firewall_rules_disabled_fail():
    data = _data(firewall={"enabled_count": 0})
    verdict, _ = _verdict(analyze_layers(data), "6. 防火墙规则")
    assert verdict == "FAIL"
    data2 = _data(firewall={"enabled_count": 3})
    verdict2, detail2 = _verdict(analyze_layers(data2), "6. 防火墙规则")
    assert verdict2 == "PASS"
    assert "3 条" in detail2


def test_discovery_service_stopped_fails():
    discovery = {svc: {"status": "Running"} for svc in DISCOVERY_SERVICES}
    discovery["upnphost"] = {"status": "Stopped"}
    data = _data(discovery=discovery)
    verdict, detail = _verdict(analyze_layers(data), "7. 网络发现")
    assert verdict == "FAIL"
    assert "upnphost 已停止" in detail


def test_registry_policy_warnings():
    data = _data(registry={
        "RpcAuthnLevelPrivacyEnabled": "1",
        "RestrictDriverInstallationToAdministrators": "1",
    })
    verdict, detail = _verdict(analyze_layers(data), "8. 注册表策略")
    assert verdict == "WARN"
    assert "0x11b" in detail
    assert "PnP 需管理员" in detail


def test_registry_policy_clean_pass():
    data = _data(registry={"RpcAuthnLevelPrivacyEnabled": "0"})
    verdict, _ = _verdict(analyze_layers(data), "8. 注册表策略")
    assert verdict == "PASS"


def test_all_eight_layers_present():
    layers = analyze_layers(_data())
    assert len(layers) == 10
    assert layers[0].name == "1. Spooler 服务"
    assert layers[7].name == "8. 注册表策略"
    assert layers[8].name == "9. 端口"
    assert layers[9].name == "10. 队列"
