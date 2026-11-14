# -*- coding: utf-8 -*-
from typing import List
from core.models import DiagnosisData, LayerResult
from core.collectors import SPOOLER_DEPENDENCIES, DISCOVERY_SERVICES


def analyze_layers(data: DiagnosisData) -> List[LayerResult]:
    layers = []

    status = data.spooler.get("status", "")
    if status == "Running":
        layers.append(LayerResult("1. Spooler 服务", "PASS", "Print Spooler 正在运行"))
    elif status == "Stopped":
        layers.append(LayerResult("1. Spooler 服务", "FAIL", "Print Spooler 已停止，无法打印"))
    else:
        layers.append(LayerResult("1. Spooler 服务", "UNKNOWN", f"无法读取: {status}"))

    dep_issues = []
    for svc in SPOOLER_DEPENDENCIES:
        dep = data.spooler.get("dependencies", {}).get(svc, {})
        if dep.get("status") == "Stopped":
            dep_issues.append(f"{svc} 已停止")
    if dep_issues:
        layers.append(LayerResult("2. 依赖服务", "FAIL", "；".join(dep_issues)))
    else:
        layers.append(LayerResult("2. 依赖服务", "PASS", "核心依赖运行正常"))

    if not data.printers:
        layers.append(LayerResult("3. 打印机清单", "WARN", "未检测到已安装打印机"))
    else:
        layers.append(LayerResult("3. 打印机清单", "PASS", f"检测到 {len(data.printers)} 台打印机"))

    if not data.drivers:
        layers.append(LayerResult("4. 驱动", "WARN", "未检测到打印驱动"))
    else:
        layers.append(LayerResult("4. 驱动", "PASS", f"已安装 {len(data.drivers)} 个驱动"))

    net = data.network or {}
    category = str(net.get("NetworkCategory", ""))
    if category in ("0", "Public", "公用"):
        layers.append(LayerResult("5. 网络配置", "FAIL", "当前网络为【公用】，共享打印会被防火墙阻断"))
    elif category in ("1", "2", "Private", "专用", "Domain", "域"):
        layers.append(LayerResult("5. 网络配置", "PASS", "网络为专用/域配置，共享可用"))
    else:
        layers.append(LayerResult("5. 网络配置", "UNKNOWN", f"无法判断: {category}"))

    enabled = (data.firewall or {}).get("enabled_count", 0)
    if enabled == 0:
        layers.append(LayerResult("6. 防火墙规则", "FAIL", "文件和打印机共享规则未启用"))
    else:
        layers.append(LayerResult("6. 防火墙规则", "PASS", f"共享防火墙规则已启用（{enabled} 条）"))

    disc_issues = []
    for svc in DISCOVERY_SERVICES:
        if data.discovery.get(svc, {}).get("status") == "Stopped":
            disc_issues.append(f"{svc} 已停止")
    if disc_issues:
        layers.append(LayerResult("7. 网络发现", "FAIL", "；".join(disc_issues)))
    else:
        layers.append(LayerResult("7. 网络发现", "PASS", "网络发现服务运行正常"))

    reg = data.registry or {}
    warnings = []
    if reg.get("RpcAuthnLevelPrivacyEnabled") == "1":
        warnings.append("RpcAuthnLevelPrivacyEnabled=1（可能导致 0x11b）")
    if reg.get("RestrictDriverInstallationToAdministrators") == "1":
        warnings.append("RestrictDriverInstallationToAdministrators=1（PnP 需管理员）")
    if warnings:
        layers.append(LayerResult("8. 注册表策略", "WARN", "；".join(warnings)))
    else:
        layers.append(LayerResult("8. 注册表策略", "PASS", "打印相关策略正常"))

    return layers
