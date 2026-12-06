# -*- coding: utf-8 -*-
"""8+1 层判定规则。

每个 LayerResult 带一个稳定 key（如 "spooler"、"queue"）：
- key 由本模块在判定时刻写入，不依赖中文层名；
- 一键修复计划、层级建议匹配一律按 key 查表，改层名/文案不会断链；
- 老数据（无 key）的兼容由匹配端做 name→key 回退映射。
"""
from typing import List
from core.models import DiagnosisData, LayerResult
from core.collectors import SPOOLER_DEPENDENCIES, DISCOVERY_SERVICES


def analyze_layers(data: DiagnosisData) -> List[LayerResult]:
    layers = []

    status = data.spooler.get("status", "")
    if status == "Running":
        layers.append(LayerResult("1. Spooler 服务", "PASS", "Print Spooler 正在运行", key="spooler"))
    elif status == "Stopped":
        layers.append(LayerResult("1. Spooler 服务", "FAIL", "Print Spooler 已停止，无法打印", key="spooler"))
    else:
        layers.append(LayerResult("1. Spooler 服务", "UNKNOWN", f"无法读取: {status}", key="spooler"))

    dep_issues = []
    for svc in SPOOLER_DEPENDENCIES:
        dep = data.spooler.get("dependencies", {}).get(svc, {})
        if dep.get("status") == "Stopped":
            dep_issues.append(f"{svc} 已停止")
    if dep_issues:
        layers.append(LayerResult("2. 依赖服务", "FAIL", "；".join(dep_issues), key="dependencies"))
    else:
        layers.append(LayerResult("2. 依赖服务", "PASS", "核心依赖运行正常", key="dependencies"))

    if not data.printers:
        layers.append(LayerResult("3. 打印机清单", "WARN", "未检测到已安装打印机", key="printers"))
    else:
        layers.append(LayerResult("3. 打印机清单", "PASS", f"检测到 {len(data.printers)} 台打印机", key="printers"))

    if not data.drivers:
        layers.append(LayerResult("4. 驱动", "WARN", "未检测到打印驱动", key="drivers"))
    else:
        layers.append(LayerResult("4. 驱动", "PASS", f"已安装 {len(data.drivers)} 个驱动", key="drivers"))

    # 9. 打印队列（新增：队列卡死是高频故障，必须能进一键修复计划）
    stuck = [j for j in data.jobs if str(j.get("JobStatus", "")) not in ("0", "Ready")]
    if stuck:
        names = "；".join(f"{j.get('PrinterName', '?')}#{j.get('Id', '?')}（{j.get('JobStatus', '?')}）"
                          for j in stuck[:5])
        layers.append(LayerResult("9. 打印队列", "FAIL", f"检测到 {len(stuck)} 个未完成作业：{names}",
                                  key="queue"))
    elif data.jobs:
        layers.append(LayerResult("9. 打印队列", "PASS", f"队列中 {len(data.jobs)} 个作业均就绪",
                                  key="queue"))
    else:
        layers.append(LayerResult("9. 打印队列", "PASS", "队列为空", key="queue"))

    net = data.network or {}
    category = str(net.get("NetworkCategory", ""))
    if category in ("0", "Public", "公用"):
        layers.append(LayerResult("5. 网络配置", "FAIL", "当前网络为【公用】，共享打印会被防火墙阻断",
                                  key="network"))
    elif category in ("1", "2", "Private", "专用", "Domain", "域"):
        layers.append(LayerResult("5. 网络配置", "PASS", "网络为专用/域配置，共享可用", key="network"))
    else:
        layers.append(LayerResult("5. 网络配置", "UNKNOWN", f"无法判断: {category}", key="network"))

    enabled = (data.firewall or {}).get("enabled_count", 0)
    if enabled == 0:
        layers.append(LayerResult("6. 防火墙规则", "FAIL", "文件和打印机共享规则未启用", key="firewall"))
    else:
        layers.append(LayerResult("6. 防火墙规则", "PASS", f"共享防火墙规则已启用（{enabled} 条）",
                                  key="firewall"))

    disc_issues = []
    for svc in DISCOVERY_SERVICES:
        if data.discovery.get(svc, {}).get("status") == "Stopped":
            disc_issues.append(f"{svc} 已停止")
    if disc_issues:
        layers.append(LayerResult("7. 网络发现", "FAIL", "；".join(disc_issues), key="discovery"))
    else:
        layers.append(LayerResult("7. 网络发现", "PASS", "网络发现服务运行正常", key="discovery"))

    reg = data.registry or {}
    warnings = []
    if reg.get("RpcAuthnLevelPrivacyEnabled") == "1":
        warnings.append("RpcAuthnLevelPrivacyEnabled=1（可能导致 0x11b）")
    if reg.get("RestrictDriverInstallationToAdministrators") == "1":
        warnings.append("RestrictDriverInstallationToAdministrators=1（PnP 需管理员）")
    if warnings:
        layers.append(LayerResult("8. 注册表策略", "WARN", "；".join(warnings), key="registry"))
    else:
        layers.append(LayerResult("8. 注册表策略", "PASS", "打印相关策略正常", key="registry"))

    return layers
