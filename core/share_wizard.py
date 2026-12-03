# -*- coding: utf-8 -*-
"""共享专项检测：只读分析最近一次诊断数据，不新增采集命令。"""
from typing import Any, Dict, List


def _text(value: Any) -> str:
    return str(value or "").strip()


def _running(value: Any) -> bool:
    return _text(value).lower() == "running"


def _check(name: str, status: str, detail: str, action_id: str = "") -> Dict[str, Any]:
    return {"name": name, "status": status, "detail": detail, "action_id": action_id}


def _wpp_enabled(registry: Dict[str, Any]) -> bool:
    """WPP 是否被组策略启用（GroupPolicyState=1 或 Mode=1）。"""
    for key in ("WPP_GroupPolicyState", "WPP_Mode"):
        val = _text(registry.get(key))
        if val and val not in ("(未设置/默认)",):
            try:
                if int(val) == 1:
                    return True
            except Exception:
                pass
    return False


def _wpp_checks(data: Any) -> List[Dict[str, Any]]:
    """WPP（Windows 受保护打印）只读判定：启用时限制第三方驱动，是 0x11b 常见诱因。"""
    registry = getattr(data, "registry", {}) or {}
    if not isinstance(registry, dict) or not registry:
        return []
    checks = []
    enabled = _wpp_enabled(registry)
    gp = _text(registry.get("WPP_GroupPolicyState"))
    mode = _text(registry.get("WPP_Mode"))
    if enabled:
        checks.append(_check(
            "Windows 受保护打印 (WPP)",
            "WARN",
            "WPP 已启用（GroupPolicy={}，Mode={}）：仅允许 Windows Ready Print 驱动，"
            "第三方驱动打印机在共享/远程连接时易报 0x0000011b。若该机型无 WPP 合规驱动，"
            "可考虑按域策略关闭（安全降级，需评估）；本项目未内置自动动作，请在域/GPO 侧处理。".format(
                gp or "未设置", mode or "未设置"),
        ))
    else:
        checks.append(_check(
            "Windows 受保护打印 (WPP)",
            "PASS",
            "未检测到 WPP 启用（GroupPolicy={}，Mode={}）；第三方驱动可正常工作。".format(
                gp or "未设置", mode or "未设置"),
        ))
    return checks


def _legacy_checks(data: Any, role: str) -> List[Dict[str, Any]]:
    """Legacy 兼容（只读）：

    - 主机端（printer_host）：LmCompatibilityLevel（本机作为共享主机的认证级别）。
    - 客户端（client）：RpcUseNamedPipeProtocol（打印 RPC Named Pipe 协议回退，
      man612 中为「客户端出站」设置）+ LmCompatibilityLevel（本机出站认证级别）。
    """
    registry = getattr(data, "registry", {}) or {}
    if not isinstance(registry, dict) or not registry:
        return []
    checks = []
    lm = _text(registry.get("LmCompatibilityLevel"))
    rpc_pipe = _text(registry.get("RpcUseNamedPipeProtocol"))
    lm_val = ""
    if lm and lm != "(未设置/默认)":
        try:
            lm_val = str(int(lm))
        except Exception:
            lm_val = lm

    def _lm(status: str, detail: str) -> None:
        checks.append(_check("Legacy：LanManager 认证级别", status, detail))

    if role == "client":
        # 客户端出站：Named Pipe 回退是老旧/异构共享的关键兼容项
        if rpc_pipe == "1":
            checks.append(_check(
                "Legacy：RPC Named Pipe 回退",
                "PASS",
                "RpcUseNamedPipeProtocol = 1：打印 RPC 允许 Named Pipe 协议回退，"
                "对老旧/异构共享更稳。",
            ))
        else:
            checks.append(_check(
                "Legacy：RPC Named Pipe 回退",
                "WARN",
                "RpcUseNamedPipeProtocol = {}：未启用 Named Pipe 协议回退；"
                "连接老旧主机/特定共享时可能受影响，必要时按策略开启（本项目未内置自动动作）。".format(
                    rpc_pipe or "未设置"),
            ))
        _lm(
            "WARN" if lm_val in ("0", "1", "2", "3", "4") else "PASS",
            "LmCompatibilityLevel = {}：{}。".format(
                lm_val or "未设置",
                "低于 5 允许 LM/NTLM 降级认证（更宽松但降低安全）"
                if lm_val in ("0", "1", "2", "3", "4")
                else "默认/NTLM 及以上，无降级风险"),
        )
        return checks

    # 主机端：只关注本机作为共享主机的认证级别
    _lm(
        "WARN" if lm_val in ("0", "1", "2", "3", "4") else "PASS",
        "LmCompatibilityLevel = {}：{}。".format(
            lm_val or "未设置",
            "低于 5 允许 LM/NTLM 降级认证（对老旧客户端更宽松但降低安全）"
            if lm_val in ("0", "1", "2", "3", "4")
            else "默认/NTLM 及以上，无降级风险"),
    )
    return checks


def _common_checks(data: Any) -> List[Dict[str, Any]]:
    checks = []
    spooler = getattr(data, "spooler", {}) or {}
    status = _text(spooler.get("status"))
    checks.append(_check(
        "Print Spooler",
        "PASS" if _running(status) else "FAIL",
        "当前状态：{}".format(status or "未知"),
        "" if _running(status) else "restart_spooler",
    ))

    deps = spooler.get("dependencies") or {}
    bad = [key for key, value in deps.items()
           if isinstance(value, dict) and not _running(value.get("status"))]
    checks.append(_check(
        "Spooler 依赖服务",
        "PASS" if not bad else "FAIL",
        "RPCSS / RpcEptMapper / DcomLaunch：{}".format(
            "全部运行" if not bad else "未运行：" + "、".join(bad)),
        "" if not bad else "restart_spooler",
    ))

    network = getattr(data, "network", {}) or {}
    category = _text(network.get("NetworkCategory"))
    checks.append(_check(
        "网络类别",
        "PASS" if category.lower() == "private" else "WARN",
        "当前：{}；共享打印需要在专用网络".format(category or "未知"),
        "" if category.lower() == "private" else "set_network_private",
    ))

    discovery = getattr(data, "discovery", {}) or {}
    running = [key for key, value in discovery.items()
               if isinstance(value, dict) and _running(value.get("status"))]
    checks.append(_check(
        "网络发现服务",
        "PASS" if len(running) >= 2 else "WARN",
        "运行中：{}".format("、".join(running) if running else "无"),
        "" if len(running) >= 2 else "enable_discovery",
    ))
    return checks


def assess(data: Any, role: str = "printer_host") -> Dict[str, Any]:
    if data is None:
        return {"ready": False, "checks": [], "fails": 0, "warns": 0, "actions": []}

    checks = _common_checks(data)

    if role == "printer_host":
        printers = getattr(data, "printers", []) or []
        shared = [p for p in printers
                  if isinstance(p, dict) and bool(p.get("Shared") or p.get("shared"))]
        checks.append(_check(
            "共享打印机",
            "PASS" if shared else "FAIL",
            "检测到 {} 台共享打印机".format(len(shared)) if shared
            else "没有共享打印机；请先在打印机属性中开启共享",
        ))
        for printer in shared[:5]:
            name = _text(printer.get("Name") or printer.get("name"))
            share = _text(printer.get("ShareName") or printer.get("share_name"))
            good = bool(share) and " " not in share and share.isascii()
            checks.append(_check(
                "共享名：{}".format(name or "未命名"),
                "PASS" if good else "WARN",
                "共享名：{}；建议英文、无空格".format(share or "未设置"),
            ))

        firewall = getattr(data, "firewall", {}) or {}
        count = 0
        try:
            count = int(firewall.get("enabled_count") or 0)
        except Exception:
            count = 0
        checks.append(_check(
            "防火墙共享规则",
            "PASS" if count > 0 else "FAIL",
            "已启用 {} 条文件和打印机共享规则".format(count),
            "" if count > 0 else "enable_firewall_rules",
        ))

        registry = getattr(data, "registry", {}) or {}
        rpc = _text(registry.get("RpcAuthnLevelPrivacyEnabled"))
        checks.append(_check(
            "RPC 认证等级",
            "WARN" if rpc == "0" else "PASS",
            "RpcAuthnLevelPrivacyEnabled = {}".format(rpc or "未设置"),
            "set_rpc_auth_level" if rpc == "0" else "",
        ))

        # WPP 与 legacy 兼容（对照 man612/Windows-Printer-Sharing-Fix 诊断项，只读）
        checks.extend(_wpp_checks(data))
        checks.extend(_legacy_checks(data, "printer_host"))
    else:
        registry = getattr(data, "registry", {}) or {}
        try:
            ghosts = int(_text(registry.get("HKCU_Connections") or "0"))
        except Exception:
            ghosts = 0
        checks.append(_check(
            "Ghost 连接残留",
            "WARN" if ghosts > 0 else "PASS",
            "HKCU\\Printers\\Connections 记录数：{}".format(ghosts),
            "clear_ghost_connections" if ghosts > 0 else "",
        ))

        rpc = _text(registry.get("RpcAuthnLevelPrivacyEnabled"))
        checks.append(_check(
            "RPC 认证等级",
            "WARN" if rpc in ("1", "") else "PASS",
            "RpcAuthnLevelPrivacyEnabled = {}；优先用凭据/同密账号，不直接降级".format(
                rpc or "未设置"),
        ))

        # legacy 兼容（客户端出站）：RPC Named Pipe 回退 + LmCompatibilityLevel
        checks.extend(_legacy_checks(data, "client"))

        target = getattr(data, "target_probe", None)
        if isinstance(target, dict) and target.get("host"):
            host = _text(target.get("host"))
            t445 = _text(target.get("tcp445"))
            t135 = _text(target.get("tcp135"))
            namespace = _text(target.get("share_namespace"))
            ok = t445.lower() == "true" and namespace.lower() == "true"
            checks.append(_check(
                "目标共享探测",
                "PASS" if ok else "FAIL",
                "{}：445={}，135={}，共享路径={}".format(host, t445, t135, namespace),
            ))
        else:
            checks.append(_check(
                "目标共享探测",
                "UNKNOWN",
                r"未填写目标 \\主机\共享名；填写后诊断会探测 445/135 与共享路径",
            ))

        smb = getattr(data, "smb", {}) or {}
        client = smb.get("client") or {}
        raw = client.get("EnableInsecureGuestLogons")
        if raw is None:
            checks.append(_check(
                "SMB 客户端来宾登录",
                "UNKNOWN",
                "未采集到来宾登录状态；签名要求：{}".format(
                    client.get("RequireSecuritySignature")),
            ))
        else:
            allowed = str(raw).strip().lower() in ("true", "1")
            checks.append(_check(
                "SMB 客户端来宾登录",
                "PASS" if allowed else "WARN",
                "来宾登录：{}；签名要求：{}".format(
                    "开启" if allowed else "关闭",
                    client.get("RequireSecuritySignature"))
                + ("" if allowed else "；若目标共享为无密码/来宾模式，会报 0x800704f8"),
                "" if allowed else "allow_insecure_guest",
            ))


    fails = sum(1 for item in checks if item["status"] == "FAIL")
    warns = sum(1 for item in checks if item["status"] == "WARN")
    actions = sorted({item["action_id"] for item in checks if item.get("action_id")})
    return {"ready": True, "checks": checks, "fails": fails, "warns": warns,
            "actions": actions}
