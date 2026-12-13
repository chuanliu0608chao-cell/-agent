# -*- coding: utf-8 -*-
"""实用工具箱内核（门面）。

v5.2.3 起按职责拆分为三部分，本模块只做重新导出，对外接口保持不变：

- core/toolbox_actions.py  TOOL_ACTIONS 白名单 + 回滚能力档案（静态数据）
- core/toolbox_query.py    只读采集（打印机/端口/驱动/队列/网络/WiFi）与系统面板入口
- core/toolbox_payload.py  参数化动作消毒、命令拼装、提权执行

安全模型不变：变更类动作一律进白名单，由内核拼命令、Helper 提权、执行后回读验证；
界面层不得自拼任何 PowerShell。与 core/actions.py 的 TOOL_ACTIONS 结构一致，
get_action_by_id() 会一并检索，elevated_helper.execute_action() 无需改动。
"""

from core.toolbox_actions import (
    _SPOOL_DIR,
    TOOL_ACTIONS,
    _ROLLBACK_PROFILE,
    _apply_rollback_profile,
    TOOL_ACTION_INDEX,
    get_tool_action,
    tool_groups,
)
from core.toolbox_query import (
    _json,
    _as_list,
    printers,
    ports,
    drivers,
    jobs,
    spooler,
    adapters,
    ip_config,
    shares,
    neighbors,
    scan_lan,
    ping_host,
    lan_hosts,
    _strip_bom,
    wifi_profiles,
    wifi_profile_key,
    activation_status,
    classic_menu_state,
    default_prefix,
    gather_core,
    gather,
    PANELS,
    open_panel,
)
from core.toolbox_payload import (
    _IP_RE,
    _safe,
    _prefix_len,
    build_ip_plan,
    _ps_single_quote,
    _safe_abs_path,
    _SHARE_NAME_RE,
    _share_name,
    build_tool_payload,
    run_elevated_tool,
)


__all__ = [
    "_SPOOL_DIR",
    "TOOL_ACTIONS",
    "_ROLLBACK_PROFILE",
    "_apply_rollback_profile",
    "TOOL_ACTION_INDEX",
    "get_tool_action",
    "tool_groups",
    "_json",
    "_as_list",
    "printers",
    "ports",
    "drivers",
    "jobs",
    "spooler",
    "adapters",
    "ip_config",
    "shares",
    "neighbors",
    "scan_lan",
    "ping_host",
    "lan_hosts",
    "_strip_bom",
    "wifi_profiles",
    "wifi_profile_key",
    "activation_status",
    "classic_menu_state",
    "default_prefix",
    "gather_core",
    "gather",
    "PANELS",
    "open_panel",
    "_IP_RE",
    "_safe",
    "_prefix_len",
    "build_ip_plan",
    "_ps_single_quote",
    "_safe_abs_path",
    "_SHARE_NAME_RE",
    "_share_name",
    "build_tool_payload",
    "run_elevated_tool",
]
