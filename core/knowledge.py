# -*- coding: utf-8 -*-
"""错误码知识库（迁移自 printer_agent_v0.3_backup.py §知识层）

每条结构：code / aliases / scene / root_cause / checks / action / risk / action_id
action_id 关联 core/actions.py 中已有白名单动作；不存在者仅作建议提示，不可执行。
"""
from typing import List, Dict, Any

ERROR_CODE_KB: List[Dict[str, Any]] = [
    # ---- 场景 A：共享打印 ----
    {
        "code": "0x0000011b",
        "aliases": ["0x11b", "11b"],
        "scene": "A-共享打印",
        "root_cause": "CVE-2021-1678 后 RPC 认证等级提升，导致客户机无法连接共享打印机",
        "checks": ["RpcAuthnLevelPrivacyEnabled 注册表值", "系统补丁版本", "主机/客户机版本差"],
        "action": "Compatibility 级：临时调整 RPC 认证策略（需二次确认 + 快照）",
        "risk": "high",
        "action_id": "set_rpc_auth_level",
    },
    {
        "code": "0x00000709",
        "aliases": ["0x709", "709"],
        "scene": "A-共享打印",
        "root_cause": "Point-and-Print 驱动提权限制 / ghost handle 残留",
        "checks": ["HKCU\\Printers\\Connections 残留", "驱动架构匹配", "PrintService 事件日志"],
        "action": "先清 ghost 连接 → 临时放宽 PnP（用完还原）→ Local Port UNC 回退",
        "risk": "medium",
        "action_id": "clear_ghost_connections",
    },
    {
        "code": "0x00000006",
        "aliases": ["0x6", "6", "0x7c", "7c"],
        "scene": "A-共享打印",
        "root_cause": "PrintNightmare 后 Point-and-Print 需管理员提权 / ghost handle",
        "checks": ["HKCU 残留连接", "Point and Print 策略", "驱动架构"],
        "action": "清 ghost 连接 → Local Port UNC 回退",
        "risk": "medium",
        "action_id": "clear_ghost_connections",
    },
    {
        "code": "0x00000bc4",
        "aliases": ["0xbc4", "bc4"],
        "scene": "A-共享打印",
        "root_cause": "Win11 默认 RPC over TCP 而非命名管道",
        "checks": ["RpcUseNamedPipeProtocol 策略", "组策略来源"],
        "action": "设置 RPC 命名管道协议（中风险，需确认策略来源）",
        "risk": "medium",
        "action_id": "set_rpc_named_pipe",
    },
    {
        "code": "0x00000040",
        "aliases": ["0x40", "40"],
        "scene": "A-共享打印",
        "root_cause": "SMB 会话超时 / 驱动提供程序断开",
        "checks": ["事件日志", "网络唤醒顺序", "KeepConn 配置"],
        "action": "登录重连 + 网络会话唤醒（低-中）",
        "risk": "low",
        "action_id": "restart_spooler",
    },
    {
        "code": "0x000006d1",
        "aliases": ["0x6d1", "6d1"],
        "scene": "A-共享打印",
        "root_cause": "CSR 客户端呈现崩溃",
        "checks": ["驱动类型", "崩溃事件"],
        "action": "禁用客户端端渲染（中风险）",
        "risk": "medium",
        "action_id": "disable_csr",
    },
    {
        "code": "0x80070035",
        "aliases": ["0x80070035", "80070035", "0x80070043", "0x800704cf"],
        "scene": "A-共享打印",
        "root_cause": "网络发现栈关闭 / 网络配置为公用",
        "checks": ["FDResPub/SSDPSRV/fdPHost 服务状态", "防火墙规则", "网络配置文件"],
        "action": "启动发现服务 + 启用共享防火墙规则 + 网络改专用",
        "risk": "low",
        "action_id": "enable_discovery_and_firewall",
    },
    {
        "code": "0x80070005",
        "aliases": ["0x80070005", "80070005"],
        "scene": "A-共享打印",
        "root_cause": "Spool\\Printers ACL 权限不足",
        "checks": ["目录 ACL", "UAC", "账户类型"],
        "action": "修 ACL 应最小化，不要直接给 Everyone Full Control",
        "risk": "high",
        "action_id": "fix_spool_acl",
    },
    {
        "code": "0x00000002",
        "aliases": ["0x2", "2"],
        "scene": "A-共享打印",
        "root_cause": "驱动文件下发被 CopyFilesPolicy 阻断",
        "checks": ["Point and Print 策略", "共享 spooler 设置"],
        "action": "UseSharedSpooler=1（中风险）",
        "risk": "medium",
        "action_id": "set_use_shared_spooler",
    },
    {
        "code": "0x0000007e",
        "aliases": ["0x7e", "7e"],
        "scene": "A/B-驱动问题",
        "root_cause": "32/64 位驱动架构不匹配 / mscms.dll 缺失",
        "checks": ["驱动架构", "x64\\3 与 W32X86\\3 目录"],
        "action": "补充正确架构驱动（中）；避免复制系统 DLL",
        "risk": "medium",
        "action_id": "reinstall_driver",
    },
    {
        "code": "SMB签名拒绝",
        "aliases": ["smb签名", "签名拒绝", "guest被禁", "来宾被禁"],
        "scene": "A-共享打印",
        "root_cause": "Win11 24H2 起强制 SMB 签名、禁匿名 guest",
        "checks": ["Get-SmbClientConfiguration", "主机 SMB 能力"],
        "action": "优先让主机支持签名 / 改用 IPP；放宽签名 = 高危",
        "risk": "high",
        "action_id": "relax_smb_signing",
    },
    {
        "code": "早晨开机掉线",
        "aliases": ["开机掉线", "早上掉线", "早晨掉线"],
        "scene": "A-共享打印",
        "root_cause": "Spooler 早于网络就绪启动",
        "checks": ["启动顺序", "事件时间线"],
        "action": "登录重连 + 网络会话唤醒（低）",
        "risk": "low",
        "action_id": "restart_spooler",
    },
    # ---- 场景 B：本地安装 ----
    {
        "code": "0x8007007e",
        "aliases": ["0x8007007e", "8007007e", "215"],
        "scene": "B-本地安装",
        "root_cause": "驱动模块缺失、架构不匹配、DriverStore 残留",
        "checks": ["事件日志", "DriverStore", "驱动 INF 路径"],
        "action": "清残留包 → 精确型号/架构重装 → DISM+SFC",
        "risk": "medium",
        "action_id": "clean_driver_store",
    },
    {
        "code": "0x80070002",
        "aliases": ["0x80070002", "80070002"],
        "scene": "B-本地安装",
        "root_cause": "找不到指定文件 / 驱动包不完整",
        "checks": ["驱动包内容", "INF 引用文件"],
        "action": "换完整官方包（低）",
        "risk": "low",
        "action_id": "reinstall_driver",
    },
    {
        "code": "WSD端口离线",
        "aliases": ["wsd离线", "wsd频繁离线", "wSD端口"],
        "scene": "B-本地安装",
        "root_cause": "WSD 发现不稳定 / IP 漂移",
        "checks": ["端口类型", "设备 IP"],
        "action": "改标准 TCP/IP 9100 端口 + 静态 IP（低）",
        "risk": "low",
        "action_id": "create_tcpip_port",
    },
    {
        "code": "安装需管理员",
        "aliases": ["需要管理员", "安装被拒", "restrictdriver"],
        "scene": "B-本地安装",
        "root_cause": "PrintNightmare 后策略、域 GPO / MDM",
        "checks": ["RSoP", "MDM 信号", "RestrictDriverInstallationToAdministrators"],
        "action": "走合规安装路径；不要永久关闭保护",
        "risk": "high",
        "action_id": "adjust_pnp_policy",
    },
    # ---- 场景 C：服务依赖 ----
    {
        "code": "Spooler无法启动",
        "aliases": ["1068", "spooler启动失败", "无法启动打印"],
        "scene": "C-服务依赖",
        "root_cause": "依赖服务未运行 / DependOnService 损坏",
        "checks": ["Get-Service Spooler -RequiredServices", "RPCSS/DcomLaunch 状态", "注册表 DependOnService"],
        "action": "先修依赖服务；改 DependOnService 属高危且需重启",
        "risk": "low",
        "action_id": "fix_spooler_dependencies",
    },
    {
        "code": "队列卡死",
        "aliases": ["作业堆积", "打印队列卡住", "队列清空不了"],
        "scene": "C-服务依赖",
        "root_cause": ".spl/.shd 损坏 / 驱动崩溃",
        "checks": ["Get-PrintJob 队列清单", "Spooler 稳定性"],
        "action": "清队列 + 重启 Spooler（低）",
        "risk": "low",
        "action_id": "clear_queue_and_restart",
    },
    {
        "code": "Spooler反复崩溃",
        "aliases": ["spooler崩溃", "spooler反复停止"],
        "scene": "C-服务依赖",
        "root_cause": "第三方驱动/语言监视器/端口监视器",
        "checks": ["崩溃转储", "PrintService/Admin", "已装驱动"],
        "action": "隔离逐个排查（中），避免直接替换系统 DLL",
        "risk": "medium",
        "action_id": "isolate_driver",
    },
]


def match_error_code(code_input: str) -> List[Dict[str, Any]]:
    """按错误码 / 别名 / 场景 / 根因 / 检查项 / 处置建议匹配知识库条目。

    返回顺序：错误码或别名命中的条目在前，正文文本命中的条目在后；
    正文命中的条目会附加 _hit 字段，说明命中的是哪一类文本（便于界面标注）。
    短别名（长度 < 3，如 "6"/"7c"）只接受精确相等，避免把 "6d9" 之类误命中。
    """
    q = (code_input or "").strip().lower()
    if not q:
        return []
    exact: List[Dict[str, Any]] = []
    fuzzy: List[Dict[str, Any]] = []
    for item in ERROR_CODE_KB:
        code = str(item.get("code", "")).lower()
        aliases = [str(a).lower() for a in (item.get("aliases") or [])]
        hit_code = q == code or q in [a for a in aliases if len(a) < 3]
        if not hit_code:
            hit_code = any(len(a) >= 3 and (q in a or a in q) for a in aliases)
        if not hit_code and len(q) >= 3 and code.startswith(q):
            hit_code = True
        if hit_code:
            exact.append(item)
            continue
        fields = {
            "场景": str(item.get("scene", "")),
            "根因": str(item.get("root_cause", "")),
            "检查项": " ".join(str(x) for x in (item.get("checks") or [])),
            "处置建议": str(item.get("action", "")),
        }
        hit_field = next((name for name, text in fields.items() if q in text.lower()), None)
        if hit_field:
            row = dict(item)
            row["_hit"] = hit_field
            fuzzy.append(row)
    return exact + fuzzy


def get_known_codes() -> List[str]:
    """返回知识库中所有主错误码，用于下拉/提示。"""
    return [item["code"] for item in ERROR_CODE_KB]
