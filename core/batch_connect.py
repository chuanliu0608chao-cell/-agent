# -*- coding: utf-8 -*-
"""批量接入编排。

边界：
- 只接受“已发现设备/已枚举共享”生成的条目，不接受任意手填 UNC；
- 逐台执行，失败继续，不自动安装驱动；
- 结果分类：success / unreachable / need_credentials / driver_missing / failed。
"""
from typing import Any, Callable, Dict, List, Optional

STATUS_LABELS = {
    "success": "已接入",
    "unreachable": "共享不可达",
    "need_credentials": "需要凭据",
    "permission_denied": "权限不足",
    "share_not_found": "共享不存在",
    "smb_incompatible": "SMB 不兼容",
    "account_locked": "账号锁定",
    "firewall_blocked": "防火墙拦截",
    "driver_missing": "驱动缺失",
    "failed": "其他失败",
    "skipped": "已跳过",
}

# 每种失败状态对应的可执行处理方向（吸收 prinstall「错误必须带下一步」的思路：
# 失败分类不能只告诉用户「是什么」，还要告诉「接下来做什么」）。
STATUS_ADVICE = {
    "need_credentials": "在该机「共享映射」页写入有权限的域账号/本机账号后重试；批量场景建议统一用受控凭据。",
    "unreachable": "先确认对方开机且 445 端口可达（工具箱→Ping/端口）；跨网段/VPN 环境检查路由。",
    "permission_denied": "凭据账号对共享无访问权限：换有「打印/完全控制」权限的账号，或让对方在共享安全选项里加权限。",
    "share_not_found": "共享名可能已改名或取消共享：重新做一次网段扫描核对实际共享名。",
    "smb_incompatible": "对方启用了 SMBv1 或禁用了 SMBv2/3：让服务器侧开启 SMBv2/3（客户端侧禁用 SMBv1 属安全降级，本项目不自动操作）。",
    "account_locked": "账号连续失败被锁定：等锁定策略过期或让管理员解锁，再换正确凭据重试。",
    "firewall_blocked": "对方防火墙拦截了 445：让服务器侧放行「文件和打印机共享」入站规则。",
    "driver_missing": "对方缺少打印机驱动：在「驱动库」按型号匹配驱动包，安装后再接入（匹配结果已按置信度排序）。",
    "failed": "错误信息未识别：把原始报错存入快照，按「智能诊断」页逐层定位。",
}


def _finalize_item(item: Dict[str, Any]) -> Dict[str, Any]:
    """统一补 status_label / advice：三处生成结果的路径都走这里，避免漏挂。"""
    status = item.get("status")
    item["status_label"] = STATUS_LABELS.get(status, status)
    if status not in ("success", "skipped"):
        item["advice"] = STATUS_ADVICE.get(status, STATUS_ADVICE["failed"])
    else:
        item["advice"] = ""
    return item
SKIP_STATUSES = (
    "need_credentials", "unreachable", "permission_denied", "share_not_found",
    "smb_incompatible", "account_locked", "firewall_blocked",
)

MAX_TARGETS = 30


def classify_error(message: Any) -> str:
    """把 UNC/SMB 报错映射到可执行的处理方向。

    判断顺序：账号锁定 → SMB 版本 → 共享不存在 → 防火墙 → 凭据 → 权限 → 驱动 → 不可达。
    先判具体原因，避免“拒绝访问”被笼统归到需要凭据。
    """
    text = str(message or "").lower()
    if any(word in text for word in (
        "账户已被锁定", "账号被锁定", "账号锁定", "locked out", "account locked",
        "0x80070775",
    )):
        return "account_locked"
    if any(word in text for word in (
        "smb", "0x800704f8", "来宾访问", "guest access", "不支持的 smb",
        "smbv1", "smb1",
    )):
        return "smb_incompatible"
    if any(word in text for word in (
        "共享不存在", "找不到网络名", "share not found",
        "network name no longer available", "0x80070043",
    )):
        return "share_not_found"
    if any(word in text for word in ("防火墙", "firewall")):
        return "firewall_blocked"
    if any(word in text for word in (
        "凭据", "credential", "登录失败", "logon failure", "用户名", "password",
        "0x8007052e", "0x80070533",
    )):
        return "need_credentials"
    if any(word in text for word in (
        "拒绝访问", "access is denied", "access denied", "0x80070005",
    )):
        return "permission_denied"
    if any(word in text for word in (
        "驱动", "driver", "0x00000bcb", "0x0000000f", "print processor",
    )):
        return "driver_missing"
    if any(word in text for word in (
        "找不到网络路径", "network path was not found", "无法访问", "不存在",
        "not found", "0x80070035", "超时", "timeout",
        "不可达", "unreachable", "网络错误",
    )):
        return "unreachable"
    return "failed"


def plan_targets(devices: Optional[List[Dict[str, Any]]],
                 selected_ips: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    wanted = {str(item) for item in (selected_ips or [])}
    targets: List[Dict[str, Any]] = []

    for item in devices or []:
        if not isinstance(item, dict):
            continue
        ip = str(item.get("ip") or "").strip()
        if not ip or (wanted and ip not in wanted):
            continue

        shares = [str(share).strip() for share in (item.get("print_shares") or [])
                  if str(share).strip()]
        if shares:
            for share in shares:
                targets.append({
                    "ip": ip, "share": share, "host": ip,
                    "label": "\\\\{}\\{}".format(ip, share),
                    "status": "pending",
                })
            continue

        reason = str(item.get("share_error") or "").strip()
        if not reason and item.get("needs_credentials"):
            reason = "共享枚举被拒，需要先写入凭据"
        status = classify_error(reason) if reason else "unreachable"
        if status == "failed":
            status = "unreachable"
        targets.append({
            "ip": ip, "share": "", "host": ip, "label": ip,
            "status": status, "reason": reason or "未枚举到打印共享",
        })

    return targets


def run_batch(targets: Optional[List[Dict[str, Any]]],
              connect: Callable[[str, str], Dict[str, Any]],
              probe: Callable[[str], Dict[str, Any]],
              max_targets: int = MAX_TARGETS) -> Dict[str, Any]:
    results: List[Dict[str, Any]] = []

    for target in (targets or [])[:max_targets]:
        item = dict(target)
        if item.get("status") in SKIP_STATUSES:
            results.append(_finalize_item(item))
            continue

        if not item.get("share") and item.get("ip"):
            try:
                probed = probe(item["ip"])
            except Exception as exc:
                probed = {"ok": False, "error": str(exc), "shares": []}
            shares = [share for share in (probed.get("shares") or []) if share]
            if not shares:
                status = classify_error(probed.get("error")) if probed.get("error") else "unreachable"
                if status == "failed":
                    status = "unreachable"
                item["status"] = status
                item["reason"] = probed.get("error") or "未枚举到打印共享"
                results.append(_finalize_item(item))
                continue
            item["share"] = shares[0]
            item["label"] = "\\\\{}\\{}".format(item["ip"], shares[0])

        try:
            outcome = connect(item["ip"], item["share"])
        except Exception as exc:
            outcome = {"ok": False, "error": str(exc)}

        if outcome.get("ok"):
            item["status"] = "success"
            item["reason"] = outcome.get("message") or "已接入"
        else:
            status = classify_error(outcome.get("error"))
            item["status"] = status
            item["reason"] = outcome.get("error") or "接入失败"
        results.append(_finalize_item(item))

    summary = {key: 0 for key in STATUS_LABELS}
    for item in results:
        summary[item["status"]] = summary.get(item["status"], 0) + 1

    return {
        "ok": True,
        "results": results,
        "summary": summary,
        "total": len(results),
        "success": summary.get("success", 0),
    }
