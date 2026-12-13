# -*- coding: utf-8 -*-
"""系统体检的判定规则层：把采集结果折叠成 PASS / WARN / FAIL 条目（纯函数）。

从 core/system_checkup.py 拆出。不发起任何系统调用，输入即输出，便于单元测试。"""

from typing import Any, Dict, List

from core.checkup_collect import LOG_FOCUS


def group_events(events: List[Dict[str, Any]], limit: int = 12) -> List[Dict[str, Any]]:
    buckets: Dict[tuple, Dict[str, Any]] = {}
    for item in events:
        key = (str(item.get("provider") or ""), int(item.get("id") or 0))
        bucket = buckets.get(key)
        if bucket is None:
            bucket = {
                "provider": key[0],
                "id": key[1],
                "count": 0,
                "last": "",
                "level": item.get("level") or "",
                "label": (LOG_FOCUS.get(key[1]) or {}).get("label", ""),
                "samples": [],
            }
            buckets[key] = bucket
        bucket["count"] += 1
        moment = str(item.get("time") or "")
        if moment > bucket["last"]:
            bucket["last"] = moment
        message = str(item.get("message") or "").strip()
        if message and message not in bucket["samples"] and len(bucket["samples"]) < 3:
            bucket["samples"].append(message)
    ordered = sorted(buckets.values(), key=lambda x: (-x["count"], x["last"]))
    return ordered[:limit]

def _check(name: str, status: str, detail: str, action_id: str = "") -> Dict[str, Any]:
    return {"name": name, "status": status, "detail": detail, "action_id": action_id}

def assess(ports: Dict[str, Any], services: List[Dict[str, Any]],

           events: List[Dict[str, Any]], time_status: Dict[str, Any] = None,
           service_groups: List[Dict[str, Any]] = None,
           runtimes: Dict[str, Any] = None,
           startup_items: Dict[str, Any] = None,
           disk_health: Dict[str, Any] = None) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    by_name = {str(s.get("name") or ""): s for s in services}
    spooler = by_name.get("Spooler")
    if spooler:
        running = str(spooler.get("status") or "").lower() == "running"
        checks.append(_check(
            "Print Spooler 服务",
            "PASS" if running else "FAIL",
            "状态：{}；启动类型：{}".format(spooler.get("status"), spooler.get("start")),
            "" if running else "restart_spooler",
        ))
        bad_deps = [
            str(d.get("name"))
            for d in (spooler.get("deps") or [])
            if str(d.get("status") or "").lower() != "running"
        ]
        checks.append(_check(
            "Spooler 依赖服务",
            "PASS" if not bad_deps else "FAIL",
            "依赖未运行：{}".format("、".join(bad_deps)) if bad_deps
            else "RPCSS / RpcEptMapper / DcomLaunch 均运行",
            "" if not bad_deps else "restart_spooler",
        ))
    else:
        checks.append(_check("Print Spooler 服务", "UNKNOWN", "未读取到 Spooler 服务状态"))
    listening = {int(row.get("port") or 0): row for row in ports.get("listening") or []}
    checks.append(_check(
        "共享端口 445",
        "PASS" if 445 in listening else "FAIL",
        "445 正在监听" if 445 in listening else "445 未监听；共享/UNC 访问会被阻断",
        "" if 445 in listening else "enable_firewall_rules",
    ))
    checks.append(_check(
        "RPC 端口 135",
        "PASS" if 135 in listening else "WARN",
        "135 正在监听" if 135 in listening else "135 未监听；部分共享/打印枚举会失败",
    ))
    raw_print = listening.get(9100)
    checks.append(_check(
        "RAW 打印端口 9100",
        "PASS" if raw_print else "WARN",
        ("9100 被 {}（PID {}）占用".format(raw_print.get("process") or "未知",
                                            raw_print.get("pid")))
        if raw_print else "本机未监听 9100；直连网络打印机时由打印机侧监听",
    ))
    if 631 in listening and not raw_print:
        checks.append(_check(
            "IPP 端口 631",
            "PASS",
            "631 正在监听（{}）".format(listening[631].get("process") or "未知"),
        ))
    bugcheck = [e for e in events if int(e.get("id") or 0) == 1001]
    power = [e for e in events if int(e.get("id") or 0) == 41]
    if bugcheck or power:
        checks.append(_check(
            "蓝屏/异常重启",
            "FAIL" if bugcheck else "WARN",
            "最近 7 天：蓝屏记录 {} 条，异常关机 {} 条".format(len(bugcheck), len(power)),
        ))
    else:
        checks.append(_check(
            "蓝屏/异常重启",
            "PASS",
            "最近 7 天没有 BugCheck 1001 或 Kernel-Power 41 记录",
        ))
    whea = [e for e in events if str(e.get("provider") or "") == "WHEA-Logger"
            or int(e.get("id") or 0) in (17, 18, 19)]
    checks.append(_check(
        "硬件错误（WHEA）",
        "WARN" if whea else "PASS",
        "最近 7 天 {} 条硬件错误，建议检查内存/插槽/供电".format(len(whea)) if whea
        else "未发现硬件纠正/致命错误",
    ))
    disk = [e for e in events if int(e.get("id") or 0) in (7, 11, 51)]
    checks.append(_check(
        "磁盘异常",
        "WARN" if disk else "PASS",
        "最近 7 天 {} 条磁盘错误，建议检查磁盘健康".format(len(disk)) if disk
        else "未发现磁盘坏块/控制器错误",
    ))
    service_fail = [e for e in events if int(e.get("id") or 0) in (7000, 7009, 7011, 7031, 7034)]
    spooler_fail = [e for e in service_fail
                    if "spooler" in str(e.get("message") or "").lower()
                    or "print" in str(e.get("message") or "").lower()]
    checks.append(_check(
        "服务失败事件",
        "FAIL" if spooler_fail else ("WARN" if service_fail else "PASS"),
        "最近 7 天服务失败 {} 条，其中涉及打印 {} 条".format(len(service_fail), len(spooler_fail))
        if service_fail else "最近 7 天没有服务失败事件",
        "restart_spooler" if spooler_fail else "",
    ))
    # 时间同步
    ts = time_status or {}
    if ts.get("ok"):
        src = ts.get("ntp_source") or "未获取"
        synced = bool(ts.get("synced"))
        detail = "时区：{}；时间源：{}".format(ts.get("timezone") or "未知", src)
        if ts.get("stratum"):
            detail += "；层级：{}".format(ts.get("stratum"))
        checks.append(_check(
            "时间同步",
            "PASS" if synced else "WARN",
            detail if synced else detail + "（可能未配置 NTP 或使用本地 CMOS，证书/共享/更新可能受影响）",
            "" if synced else "sync_time",
        ))
    elif ts:
        checks.append(_check("时间同步", "UNKNOWN", "无法读取时间同步状态：{}".format(
            (ts.get("error") or "未知")[:120])))
    # 关键服务组
    for group in (service_groups or []):
        gname = str(group.get("group") or "关键服务")
        items = group.get("items") or []
        down = [i for i in items if str(i.get("status") or "").lower() not in ("running", "notfound")]
        missing = [i for i in items if str(i.get("status") or "").lower() == "notfound"]
        # NotFound 在某些系统版本可能正常，单独提示
        bad = [i for i in items if str(i.get("status") or "").lower() not in ("running", "notfound")]
        running_n = sum(1 for i in items if str(i.get("status") or "").lower() == "running")
        if bad:
            names = "、".join("{}({})".format(i.get("name"), i.get("status")) for i in bad[:6])
            # 仅对更新相关组给出通用重启建议动作（若后续添加），这里先不强绑
            aid = ""
            if gname == "Windows 更新与安装":
                aid = "restart_update_services"
            elif gname == "时间与网络基础":
                aid = "restart_time_service"
            checks.append(_check(
                f"服务组：{gname}",
                "WARN" if gname != "打印与共享" else "FAIL",
                "异常 {}/{}：{}".format(len(bad), len(items), names),
                aid,
            ))
        else:
            note = "全部运行（{}/{}）".format(running_n, len(items))
            if missing:
                note += "；部分服务不存在：{}".format("、".join(i.get("name") for i in missing[:4]))
            checks.append(_check(f"服务组：{gname}", "PASS", note))
    # .NET / 运行库
    rt = runtimes or {}
    if rt.get("error") and not rt.get("framework") and not rt.get("vcredist"):
        checks.append(_check(".NET / 运行库", "UNKNOWN", "无法读取运行库信息：{}".format(rt.get("error"))))
    elif rt:
        fw = rt.get("framework") or []
        vc = rt.get("vcredist") or []
        # 解析 .NET 4.x release
        rel = 0
        ver4 = ""
        for item in fw:
            try:
                r = int(item.get("release") or 0)
                if r > rel:
                    rel = r
                    ver4 = str(item.get("version") or "")
            except Exception:
                pass
        parts = []
        if rel:
            parts.append(".NET Framework 4.x release={}{}".format(rel, f" ({ver4})" if ver4 else ""))
        elif fw:
            parts.append(".NET: {}".format("、".join(str(x.get("name") or x.get("version") or "") for x in fw[:4])))
        else:
            parts.append("未检测到 .NET Framework 注册表项")
        if vc:
            parts.append("VC++ 2015-2022: {}".format("、".join(str(x.get("version") or "") for x in vc[:2])))
        else:
            parts.append("未检测到 VC++ 14 运行库注册表项")
        # .NET 4.6.2=394802, 4.8=528040 常见基线；过低才提示
        status = "PASS"
        if not fw:
            status = "WARN"
        elif rel and rel < 394802:
            status = "WARN"
        checks.append(_check(".NET / 运行库", status, "；".join(parts)))
    # 开机启动项（只读枚举）
    su = startup_items or {}
    if su.get("error") and not su.get("items"):
        checks.append(_check("开机启动项", "UNKNOWN", "无法读取启动项：{}".format(su.get("error"))))
    elif su:
        items = su.get("items") or []
        run_once = [i for i in items if "RunOnce" in str(i.get("source") or "")]
        parts = []
        if items:
            parts.append("共 {} 项".format(len(items)))
        else:
            parts.append("未检测到 Run/RunOnce/启动文件夹项")
        if run_once:
            parts.append("RunOnce 残留 {} 项：{}".format(
                len(run_once),
                "、".join(str(i.get("name") or "?") for i in run_once[:5]),
            ))
        checks.append(_check("开机启动项", "PASS" if not run_once else "WARN", "；".join(parts)))
    # 磁盘健康（只读 SMART / 存储控制器状态）
    dh = disk_health or {}
    if dh.get("error") and not dh.get("disks"):
        checks.append(_check("磁盘健康", "UNKNOWN", "无法读取磁盘健康状态：{}".format(dh.get("error"))))
    elif dh:
        ddisks = dh.get("disks") or []
        parts = []
        worst = "PASS"
        order = {"PASS": 0, "WARN": 1, "UNKNOWN": 1, "FAIL": 2}
        for d in ddisks:
            name = str(d.get("disk") or "?")
            health = str(d.get("health") or "未知")
            status = str(d.get("status") or "UNKNOWN")
            parts.append("{}：{}".format(name, health))
            if order.get(status, 1) > order.get(worst, 0):
                worst = status
        if ddisks:
            tail = "共 {} 块物理磁盘".format(len(ddisks))
            if worst == "FAIL":
                tail += "；存在健康失败/即将故障的磁盘，建议优先备份并更换"
            elif worst == "WARN":
                tail += "；有磁盘处于降级状态，建议关注"
            checks.append(_check("磁盘健康", worst, "；".join(parts[:6]) + ("…" if len(parts) > 6 else "") + "（" + tail + "）"))
    return checks
