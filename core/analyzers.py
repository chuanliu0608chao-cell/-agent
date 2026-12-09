# -*- coding: utf-8 -*-
from typing import List, Optional, Tuple
from core.models import DiagnosisData, Evidence, Finding
from core.collectors import SPOOLER_DEPENDENCIES, DISCOVERY_SERVICES

# 层级名 → 稳定标识键（同时是 Finding.id 与证据字段前缀）
LAYER_KEYS = {
    "1. Spooler 服务": "spooler",
    "2. 依赖服务": "spooler.dependencies",
    "3. 打印机清单": "printers",
    "4. 驱动": "drivers",
    "5. 网络配置": "network",
    "6. 防火墙规则": "firewall",
    "7. 网络发现": "discovery",
    "8. 注册表策略": "registry",
    "9. 端口": "ports",
    "10. 队列": "jobs",
    "11. 目标端探测": "target_probe",
    "12. 打印事件": "events",
}


def link_evidence(data: DiagnosisData, layer_name: str) -> List[str]:
    """按层级回填证据 id：优先精确匹配 Evidence.layer；空 layer 时按层键严格回退。"""
    key = LAYER_KEYS.get(layer_name, "")
    ids: List[str] = []
    for item in data.evidence or []:
        if not isinstance(item, Evidence):
            continue
        if item.layer == layer_name or (not item.layer and key and item.id == key):
            ids.append(item.id)
    return ids


# ==========================================================================
# 各层判定规则（纯函数：data -> (verdict, detail)）
# ==========================================================================
def _check_spooler(data: DiagnosisData) -> Tuple[str, str]:
    status = data.spooler.get("status", "")
    if status == "Running":
        return "PASS", "Print Spooler 正在运行"
    if status == "Stopped":
        return "FAIL", "Print Spooler 已停止，无法打印"
    return "UNKNOWN", "无法读取: {}".format(status)


def _check_dependencies(data: DiagnosisData) -> Tuple[str, str]:
    dep_issues = []
    for svc in SPOOLER_DEPENDENCIES:
        dep = data.spooler.get("dependencies", {}).get(svc, {})
        if dep.get("status") == "Stopped":
            dep_issues.append("{} 已停止".format(svc))
    if dep_issues:
        return "FAIL", "；".join(dep_issues)
    return "PASS", "核心依赖运行正常"


def _check_printers(data: DiagnosisData) -> Tuple[str, str]:
    if not data.printers:
        return "WARN", "未检测到已安装打印机"
    port_names = {str(p.get("Name") or "") for p in (data.ports or [])}
    bad_ports = [pr for pr in data.printers
                 if pr.get("PortName") and str(pr.get("PortName")) not in port_names]
    if bad_ports:
        names = "、".join(str(pr.get("Name") or "?") for pr in bad_ports[:5])
        return "FAIL", "{} 台打印机的端口不存在（已安装 {} 个端口），涉及：{}".format(
            len(bad_ports), len(port_names), names)
    return "PASS", "检测到 {} 台打印机，端口绑定正常".format(len(data.printers))


def _check_drivers(data: DiagnosisData) -> Tuple[str, str]:
    if not data.drivers:
        return "WARN", "未检测到打印驱动"
    driver_names = {str(d.get("Name") or "") for d in data.drivers}
    missing_drv = sorted({str(p.get("DriverName") or "") for p in data.printers
                          if p.get("DriverName") and str(p.get("DriverName")) not in driver_names})
    if missing_drv:
        return "FAIL", "打印机引用的驱动缺失：{}（已安装 {} 个驱动）".format(
            "、".join(missing_drv[:5]), len(data.drivers))
    return "PASS", "已安装 {} 个驱动，打印机驱动引用正常".format(len(data.drivers))


def _check_network(data: DiagnosisData) -> Tuple[str, str]:
    net = data.network or {}
    category = str(net.get("NetworkCategory", ""))
    conn = str(net.get("IPv4Connectivity", ""))
    if category in ("0", "Public", "公用"):
        return "FAIL", "当前网络为【公用】，共享打印会被防火墙阻断"
    if category in ("1", "2", "Private", "专用", "Domain", "域"):
        if conn == "NoTraffic":
            return "WARN", "网络为专用但 IPv4 无流量（网线/网关可能异常）"
        return "PASS", "网络为专用/域配置，共享可用"
    return "UNKNOWN", "无法判断: {}".format(category)


def _check_firewall(data: DiagnosisData) -> Tuple[str, str]:
    fw = data.firewall or {}
    enabled = fw.get("enabled_count", 0)
    if enabled == 0:
        return "FAIL", "文件和打印机共享规则未启用"
    ports = fw.get("ports") or []
    if "ports" in fw and ports and "445" not in ports and "Any" not in ports:
        return "WARN", "共享规则已启用（{} 条）但端口未含 445（当前：{}）".format(
            enabled, "、".join(str(p) for p in ports[:6]) or "无")
    return "PASS", "共享防火墙规则已启用（{} 条）".format(enabled)


def _check_discovery(data: DiagnosisData) -> Tuple[str, str]:
    disc_issues = []
    for svc in DISCOVERY_SERVICES:
        if data.discovery.get(svc, {}).get("status") == "Stopped":
            disc_issues.append("{} 已停止".format(svc))
    if disc_issues:
        return "FAIL", "；".join(disc_issues)
    return "PASS", "网络发现服务运行正常"


def _check_registry(data: DiagnosisData) -> Tuple[str, str]:
    reg = data.registry or {}
    warnings = []
    if reg.get("RpcAuthnLevelPrivacyEnabled") == "1":
        warnings.append("RpcAuthnLevelPrivacyEnabled=1（可能导致 0x11b）")
    if reg.get("RestrictDriverInstallationToAdministrators") == "1":
        warnings.append("RestrictDriverInstallationToAdministrators=1（PnP 需管理员）")
    if warnings:
        return "WARN", "；".join(warnings)
    return "PASS", "打印相关策略正常"


def _check_ports(data: DiagnosisData) -> Tuple[str, str]:
    ports = data.ports or []
    if not ports:
        return "WARN", "未检测到打印端口"
    tcp_ports = [p for p in ports
                 if "tcp" in str(p.get("Description") or p.get("Name") or "").lower()]
    no_addr = [p for p in tcp_ports
               if not str(p.get("PrinterHostAddress") or "").strip()]
    if no_addr:
        names = "、".join(str(p.get("Name") or "?") for p in no_addr[:5])
        return "FAIL", "{} 个 TCP/IP 端口缺少主机地址（{}）".format(len(no_addr), names)
    return "PASS", "{} 个端口（其中 {} 个 TCP/IP）".format(len(ports), len(tcp_ports))


def _check_jobs(data: DiagnosisData) -> Tuple[str, str]:
    jobs = data.jobs or []
    if not jobs:
        return "PASS", "打印队列空闲"
    bad_states = ("error", "paused", "blocked", "offline")
    bad = [j for j in jobs if str(j.get("JobStatus") or "").lower() in bad_states]
    if bad:
        names = "、".join(str(j.get("PrinterName") or "?") for j in bad[:5])
        return "FAIL", "{} 个作业异常（涉及：{}）".format(len(bad), names)
    return "PASS", "{} 个作业排队（处理中）".format(len(jobs))


def _check_target_probe(data: DiagnosisData) -> Tuple[str, str]:
    probe = data.target_probe or {}
    status = str(probe.get("status") or "").strip()
    if status:
        return "WARN", status
    host = str(probe.get("host") or "")
    tcp445 = str(probe.get("tcp445") or "").lower()
    tcp135 = str(probe.get("tcp135") or "").lower()
    share = str(probe.get("share_namespace") or "").lower()
    dns = str(probe.get("dns_resolution") or "")
    issues = []
    if tcp445 != "true":
        issues.append("445 端口不通")
    if tcp135 != "true":
        issues.append("135 端口不通")
    if share != "true":
        issues.append("共享路径不可达")
    if issues:
        return "FAIL", "目标 {}：{}（DNS {}）".format(host, "；".join(issues), dns or "?")
    return "PASS", "目标 {} 可达（445/135 通、共享存在）".format(host)


def _check_events(data: DiagnosisData) -> Optional[Tuple[str, str]]:
    events = data.events or []
    err_events = [e for e in events
                  if str(e.get("LevelDisplayName") or "").lower() in ("error", "critical", "错误", "严重")
                  or str(e.get("Level") or "") in ("1", "2")]
    if not err_events:
        return None
    ev_ids = "、".join(str(e.get("Id") or "?") for e in err_events[:5])
    return "WARN", "近 {} 条打印事件中有 {} 条错误/严重（EventID：{}）".format(
        len(events), len(err_events), ev_ids)


# 规则表：层名、稳定 id、判定函数（固定 10 层，顺序与编号一致）
_LAYER_RULES = [
    ("1. Spooler 服务", "spooler", _check_spooler),
    ("2. 依赖服务", "spooler.dependencies", _check_dependencies),
    ("3. 打印机清单", "printers", _check_printers),
    ("4. 驱动", "drivers", _check_drivers),
    ("5. 网络配置", "network", _check_network),
    ("6. 防火墙规则", "firewall", _check_firewall),
    ("7. 网络发现", "discovery", _check_discovery),
    ("8. 注册表策略", "registry", _check_registry),
    ("9. 端口", "ports", _check_ports),
    ("10. 队列", "jobs", _check_jobs),
]


def analyze_layers(data: DiagnosisData) -> List[Finding]:
    layers: List[Finding] = []
    for name, lid, check in _LAYER_RULES:
        verdict, detail = check(data)
        layers.append(Finding(name, verdict, detail,
                              evidence_ids=link_evidence(data, name), id=lid))

    # 条件层：目标端探测（仅 client 角色且有目标）
    if data.target_probe and "client" in str(data.role or ""):
        verdict, detail = _check_target_probe(data)
        layers.append(Finding("11. 目标端探测", verdict, detail,
                              evidence_ids=link_evidence(data, "11. 目标端探测"),
                              id="target_probe"))

    # 条件层：打印事件（存在错误/严重事件时才加入）
    ev = _check_events(data)
    if ev:
        layers.append(Finding("12. 打印事件", ev[0], ev[1],
                              evidence_ids=link_evidence(data, "12. 打印事件"), id="events"))

    return layers


# 因果优先级：越靠前越接近根因（上游故障优先，下游多为结果）
_ROOT_CAUSE_ORDER = [
    "spooler", "spooler.dependencies", "ports", "printers", "drivers",
    "jobs", "network", "firewall", "discovery", "registry", "target_probe",
]


def rank_root_causes(layers: List[Finding]) -> List[dict]:
    """按因果优先级对非 PASS 层排序，返回最可能的根因前 3 项。"""
    order = {k: i for i, k in enumerate(_ROOT_CAUSE_ORDER)}
    bad = [l for l in layers if str(getattr(l, "verdict", "")) in ("FAIL", "WARN")]
    bad.sort(key=lambda l: order.get(str(getattr(l, "id", "")), 99))
    return [{"id": getattr(l, "id", ""), "name": getattr(l, "name", ""),
             "verdict": getattr(l, "verdict", ""), "detail": getattr(l, "detail", "")}
            for l in bad[:3]]
