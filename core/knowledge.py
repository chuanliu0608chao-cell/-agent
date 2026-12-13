# -*- coding: utf-8 -*-
"""错误码知识库（迁移自 printer_agent_v0.3_backup.py §知识层）

每条结构：code / aliases / scene / root_cause / checks / action / risk / action_id
action_id 关联 core/actions.py 中已有白名单动作；不存在者仅作建议提示，不可执行。
"""
from typing import Any, Dict, List, Optional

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
        "root_cause": (
            "2021-09 补丁后共享打印 RPC 走 TCP 端口冲突 / Point-and-Print 驱动提权限制 / ghost handle 残留；"
            "官方主方案是强制 RPC 走命名管道（RpcUseNamedPipeProtocol=1）"
        ),
        "checks": [
            "RpcUseNamedPipeProtocol（Print\\RPC\\Windows NT\\Printers\\RPC）",
            "主机 135/445 端口可达",
            "HKCU\\Printers\\Connections 残留",
            "驱动架构匹配（优先 v4 驱动）",
        ],
        "action": (
            "首选 fix_error_709_rpc（强制 RPC 走命名管道，带 reg 备份回滚）→ 检查主机 135/445 防火墙 → "
            "再清 ghost 连接 / Local Port UNC 回退；服务重启+清 spool\\PRINTERS 兜底"
        ),
        "risk": "medium",
        "action_id": "fix_error_709_rpc",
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
        "action_id": "",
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
        "action_id": "",
    },
    {
        "code": "0x80070035",
        "aliases": ["0x80070035", "80070035", "0x80070043", "0x800704cf"],
        "scene": "A-共享打印",
        "root_cause": "网络发现栈关闭 / 网络配置为公用",
        "checks": ["FDResPub/SSDPSRV/fdPHost 服务状态", "防火墙规则", "网络配置文件"],
        "action": "启动发现服务 + 启用共享防火墙规则 + 网络改专用",
        "risk": "low",
        "action_id": "lan_share_full_fix",
    },
    {
        "code": "0x80070005",
        "aliases": ["0x80070005", "80070005"],
        "scene": "A-共享打印",
        "root_cause": "Spool\\Printers ACL 权限不足",
        "checks": ["目录 ACL", "UAC", "账户类型"],
        "action": "修 ACL 应最小化，不要直接给 Everyone Full Control",
        "risk": "high",
        "action_id": "",
    },
    {
        "code": "0x00000002",
        "aliases": ["0x2", "2"],
        "scene": "A-共享打印",
        "root_cause": "驱动文件下发被 CopyFilesPolicy 阻断",
        "checks": ["Point and Print 策略", "共享 spooler 设置"],
        "action": "UseSharedSpooler=1（中风险）",
        "risk": "medium",
        "action_id": "",
    },
    {
        "code": "0x0000007e",
        "aliases": ["0x7e", "7e"],
        "scene": "A/B-驱动问题",
        "root_cause": "32/64 位驱动架构不匹配 / mscms.dll 缺失",
        "checks": ["驱动架构", "x64\\3 与 W32X86\\3 目录"],
        "action": "补充正确架构驱动（中）；避免复制系统 DLL",
        "risk": "medium",
        "action_id": "import_driver_package",
    },
    {
        "code": "0x800704f8",
        "aliases": ["800704f8", "0x704f8", "来宾访问", "guest访问", "安全策略阻止"],
        "scene": "A-共享打印",
        "root_cause": "客户端禁止不安全的来宾登录，而对方共享是无密码/来宾模式",
        "checks": ["目标 445 端口", "SMB 客户端来宾登录状态", "对方共享是否需要账号", "网络配置文件"],
        "action": "优先在主机端改为账号访问；设备无法提供账号时，可确认风险后允许来宾登录（中风险，需快照）",
        "risk": "medium",
        "action_id": "allow_insecure_guest",
    },
    {
        "code": "SMB签名拒绝",
        "aliases": ["smb签名", "签名拒绝", "guest被禁", "来宾被禁"],
        "scene": "A-共享打印",
        "root_cause": "Win11 24H2 起强制 SMB 签名、禁匿名 guest",
        "checks": ["Get-SmbClientConfiguration", "主机 SMB 能力"],
        "action": "优先让主机支持签名 / 改用 IPP；放宽签名 = 高危",
        "risk": "high",
        "action_id": "",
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
    {
        "code": "主机端来宾共享被拒",
        "aliases": ["forceguest", "来宾共享被拒", "免密访问被拒", "空密码访问被拒",
                    "restrictanonymous", "limitblankpassworduse", "用户帐户限制"],
        "scene": "A-共享打印",
        "root_cause": "主机端安全策略禁止来宾/空密码访问：restrictanonymous=1、limitblankpassworduse=1、"
                      "forceguest=0（仅经典-本地用户以自己的身份验证）或 Guest 未启用",
        "checks": ["主机 restrictanonymous / limitblankpassworduse / forceguest 三个 Lsa 值",
                   "Guest 账户是否启用",
                   "主机 445/139 是否可达",
                   "客户端对应 allow_insecure_guest 状态"],
        "action": "主机端改为仅来宾模式并允许空密码（restrictanonymous=0、limitblankpassworduse=0、"
                  "forceguest=1、启用 Guest），属降低安全基线，仅可信内网临时使用；"
                  "恢复：三项改回系统默认并禁用 Guest",
        "risk": "high",
        "action_id": "",
    },
    {
        "code": "2021-10补丁共享失效",
        "aliases": ["2021年10月补丁", "10月补丁", "KB5006670", "KB5006674"],
        "scene": "A-共享打印",
        "root_cause": "2021-10 累积更新（Win10 KB5006670、Win11 KB5006674 等）继续强化 CVE-2021-1678 的 "
                      "RPC 认证与 Point-and-Print 提权限制，共享打印出现 0x11b / 0x709 / 0x6",
        "checks": ["系统 build 与已安装更新",
                   "RpcAuthnLevelPrivacyEnabled",
                   "PointAndPrint RestrictDriverInstallationToAdministrators"],
        "action": "优先在主机端更新驱动、客户端使用同密账号；仍失败按序：改 RPC 认证等级 → 放宽 PnP 安装限制；"
                  "不推荐用旧版 win32spl.dll 覆盖系统文件",
        "risk": "high",
        "action_id": "fix_error_11b",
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
        "action_id": "remove_print_driver_package",
    },
    {
        "code": "0x80070002",
        "aliases": ["0x80070002", "80070002"],
        "scene": "B-本地安装",
        "root_cause": "找不到指定文件 / 驱动包不完整",
        "checks": ["驱动包内容", "INF 引用文件"],
        "action": "换完整官方包（低）",
        "risk": "low",
        "action_id": "import_driver_package",
    },
    {
        "code": "WSD端口离线",
        "aliases": ["wsd离线", "wsd频繁离线", "wSD端口"],
        "scene": "B-本地安装",
        "root_cause": "WSD 发现不稳定 / IP 漂移",
        "checks": ["端口类型", "设备 IP"],
        "action": "改标准 TCP/IP 9100 端口 + 静态 IP（低）",
        "risk": "low",
        "action_id": "client_raw_printer_add",
    },
    {
        "code": "安装需管理员",
        "aliases": ["需要管理员", "安装被拒", "restrictdriver"],
        "scene": "B-本地安装",
        "root_cause": "PrintNightmare 后策略、域 GPO / MDM",
        "checks": ["RSoP", "MDM 信号", "RestrictDriverInstallationToAdministrators"],
        "action": "走合规安装路径；不要永久关闭保护",
        "risk": "high",
        "action_id": "",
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
        "action_id": "recreate_spooler_service",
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
        "action_id": "",
    },
    {
        "code": "Spooler服务缺失",
        "aliases": ["spooler服务不存在", "服务被删除", "打印服务没了", "1060", "服务未安装"],
        "scene": "C-服务依赖",
        "root_cause": "优化/清理软件或误操作删除了 Spooler 服务注册项，Get-Service 查不到该服务",
        "checks": ["Get-Service Spooler 是否返回对象",
                   "sc.exe query Spooler",
                   r"System32\\spoolsv.exe 是否存在",
                   "PrintService 事件日志"],
        "action": "先确认 spoolsv.exe 完整 → 按系统自带程序重建服务项（binPath=spoolsv.exe，depend=RPCSS）"
                  "→ 启动并回读 Running",
        "risk": "high",
        "action_id": "recreate_spooler_service",
    },
    {
        "code": "0x000006d9",
        "aliases": ["0x6d9", "6d9", "打印后台处理程序服务没有运行"],
        "scene": "C-服务依赖",
        "root_cause": "Print Spooler 未运行、被禁用或启动即退出，打印请求无法进入队列",
        "checks": ["Get-Service Spooler 状态与启动类型",
                   "RPCSS / DcomLaunch 依赖服务",
                   r"spool\\PRINTERS 是否有卡死作业",
                   "PrintService 事件日志"],
        "action": "启动并设为自动 → 仍失败清队列 → 再失败查依赖与事件日志，必要时重建服务项",
        "risk": "low",
        "action_id": "restart_spooler",
    },
    {
        "code": "0x000006ba",
        "aliases": ["0x6ba", "6ba", "RPC服务器不可用", "RPC 服务器不可用", "共享打印机 6ba"],
        "scene": "A-共享打印",
        "root_cause": (
            "ERROR_RPC_S_SERVER_UNAVAILABLE(1722)：主机端 Print Spooler 未运行或崩溃、RPC 端口 135 "
            "被防火墙/安全软件拦截，客户机连不上打印队列；常与 0x6d9、0x11b 同源"
        ),
        "checks": ["本机 Get-Service Spooler 状态",
                   "主机端 135/tcp 与 445/tcp 可达性",
                   "RPCSS / DcomLaunch 是否运行",
                   "主机 PrintService 事件日志"],
        "action": ("先在本机重启 Spooler（低，restart_spooler）→ 主机端确认 Spooler 运行、放行 135/445 "
                   "→ 仍失败按 Spooler 无法启动 / 0x11b 路径处理主机服务与策略"),
        "risk": "low",
        "action_id": "restart_spooler",
    },
    {
        "code": "0x000003e3",
        "aliases": ["0x3e3", "3e3", "操作中止", "连接共享打印机 3e3"],
        "root_cause": (
            "ERROR_OPERATION_ABORTED(995)：添加共享打印机过程中驱动下发/连接被中止；"
            "多见于 Point-and-Print 提权被拦、服务端驱动与客户机架构不匹配、Spooler 中途重启或作业残留阻塞"
        ),
        "scene": "A-共享打印",
        "checks": ["PrintService 事件日志（中止时间点与模块）",
                   "PointAndPrint 四个策略值",
                   "服务端驱动架构与客户机是否一致",
                   "spool\\PRINTERS 是否有残留作业"],
        "action": ("先清打印暂存文件并重启 Spooler（低，repair_print_files）→ 两端型号/架构对齐后重新添加 "
                   "→ 确认被策略拦截再评估放宽 Point-and-Print（高，需二次确认 + 注册表备份）"),
        "risk": "low",
        "action_id": "repair_print_files",
    },
    {
        "code": "0x00000bcb",
        "aliases": ["0xbcb", "bcb", "找不到打印机驱动程序", "打印机驱动程序未知", "共享报bcb"],
        "scene": "A-共享打印",
        "root_cause": (
            "ERROR_UNKNOWN_PRINTER_DRIVER(3019)：客户机没有该型号打印驱动，且 Windows 拒绝自动下发 "
            "Point-and-Print 驱动（CVE-2021-34527 后的提权限制），或服务端驱动架构与客户机不符"
        ),
        "checks": ["主机共享名对应的驱动型号与版本",
                   "客户机是否已安装同型号驱动（含 DriverStore）",
                   "主机驱动架构（x64 客户机需 x64 驱动）",
                   "PointAndPrint 四个策略值"],
        "action": (
            "首选：在客户机先本地安装与服务端同型号驱动，再连接共享（无需改策略）；"
            "辅助：清暂存并重启 Spooler（低，repair_print_files）；"
            "仍被拦截才评估放宽 Point-and-Print（高，fix_point_and_print_policy，需二次确认 + 备份）"
        ),
        "risk": "low",
        "action_id": "repair_print_files",
    },
    {
        "code": "0x00000075",
        "aliases": ["0x75", "075", "文件已存在", "添加打印机 075", "打印文件冲突"],
        "scene": "B-本地安装",
        "root_cause": (
            "ERROR_FILE_EXISTS(117)：安装打印驱动或复制驱动文件时目标文件已存在；"
            "常见于旧驱动残留、同版本驱动重复安装、spool 目录残留文件与新作业同名冲突"
        ),
        "checks": ["已装同型号驱动版本（打印管理 / DriverStore）",
                   "spool\\PRINTERS 与 drivers 目录残留",
                   "PrintService 事件日志中报失败的文件名"],
        "action": ("先清打印暂存文件并重启 Spooler（低，repair_print_files）→ 卸载同型号旧驱动后重装 "
                   "→ 仍失败按驱动残留深度清理（打印服务器属性里删驱动包）"),
        "risk": "low",
        "action_id": "repair_print_files",
    },
    {
        "code": "0x00000057",
        "aliases": ["0x57", "57", "添加打印机参数错误", "无法连接到打印机 0x57"],
        "scene": "B-本地安装",
        "root_cause": (
            "ERROR_INVALID_PARAMETER：添加/连接打印机时传入参数非法。"
            "最常见是 Print Spooler 未运行或异常（常与 0x6d9 同时出现）、驱动架构不匹配"
            "（32/64 位）、端口参数损坏或驱动残留，少部分为系统文件损坏导致打印子系统异常"
        ),
        "checks": ["Get-Service Spooler 状态（先排除 0x6d9）",
                   "驱动架构与系统位数是否一致",
                   "DriverStore / 已装驱动残留",
                   "端口类型与参数",
                   "PrintService 事件日志"],
        "action": (
            "先重启 Print Spooler（低，restart_spooler）→ 仍失败则清驱动残留、按系统位数重装"
            "匹配型号驱动 → 检查/重建标准 TCP/IP 端口 → 最后用 DISM+SFC 修系统文件。"
            "系统文件修复为高风险手工步骤，不在白名单自动执行"
        ),
        "risk": "low",
        "action_id": "restart_spooler",
    },
    {
        "code": "系统文件损坏",
        "aliases": ["sfc无法修复", "sfc 无法修复", "资源保护找到损坏文件",
                    "CBS.log", "组件存储损坏", "DISM失败", "系统文件损坏"],
        "scene": "D-系统组件",
        "root_cause": (
            "sfc /scannow 报『找到损坏文件但部分无法修复』，多为组件存储(WinSxS/CBS)损坏；"
            "系统文件损坏会连带引发打印子系统异常（Spooler 启动失败、0x6d9、0x57）"
        ),
        "checks": [r"C:\Windows\Logs\CBS\CBS.log 具体报错",
                   "DISM /Online /Cleanup-Image /AnalyzeComponentStore",
                   "系统版本与已装更新"],
        "action": (
            "高风险手工修复，不在白名单自动执行：①管理员执行 "
            "DISM /Online /Cleanup-Image /RestoreHealth（在线源不可用则用本地镜像 "
            "/Source:wim:...:1 /LimitAccess）；②再执行 sfc /scannow；"
            "③在线均失败时进 WinRE 离线修复 sfc /scannow /offbootdir=C:\\ /offwindir=C:\\Windows。"
            "修完重启并重新验证打印服务"
        ),
        "risk": "high",
        "action_id": "",
    },
]


def _search_pool(q: str, pool: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """在给定条目池上按错误码 / 别名 / 场景 / 根因 / 检查项 / 处置建议匹配。

    返回顺序：错误码或别名命中的条目在前，正文文本命中的条目在后；
    正文命中的条目会附加 _hit 字段，说明命中的是哪一类文本（便于界面标注）。
    短别名（长度 < 3，如 "6"/"7c"）只接受精确相等，避免把 "6d9" 之类误命中。
    """
    exact: List[Dict[str, Any]] = []
    fuzzy: List[Dict[str, Any]] = []
    for item in pool:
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


def match_error_code(code_input: str) -> List[Dict[str, Any]]:
    """按错误码 / 别名 / 场景 / 根因 / 检查项 / 处置建议匹配内置+外部知识库。"""
    q = (code_input or "").strip().lower()
    if not q:
        return []
    return _search_pool(q, ALL_KB)


def search_entries(code_input: str, entries: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """在自定义条目池上检索（如学习规则派生的条目合并进知识库后的联合检索）。

    entries 为 None 时等价于 match_error_code(ALL_KB)。
    """
    q = (code_input or "").strip().lower()
    if not q:
        return []
    pool = list(entries) if entries is not None else ALL_KB
    return _search_pool(q, pool)


def get_known_codes() -> List[str]:
    """返回知识库中所有主错误码，用于下拉/提示。"""
    return [item["code"] for item in ALL_KB]


# ------------------------------------------------------------------ 外部手册
try:
    from pathlib import Path as _Path
    from core.knowledge_md import load_knowledge_dir as _load_knowledge_dir

    _KNOWLEDGE_DIR = _Path(__file__).resolve().parent.parent / "data" / "knowledge"
    _EXTERNAL_KB = _load_knowledge_dir(str(_KNOWLEDGE_DIR))
except Exception:
    _EXTERNAL_KB = []

_BUILTIN_CODES = {str(item.get("code", "")).strip().lower() for item in ERROR_CODE_KB}
_EXTERNAL_KB = [
    entry for entry in _EXTERNAL_KB
    if str(entry.get("code", "")).strip().lower() not in _BUILTIN_CODES
]
ALL_KB: List[Dict[str, Any]] = ERROR_CODE_KB + _EXTERNAL_KB
