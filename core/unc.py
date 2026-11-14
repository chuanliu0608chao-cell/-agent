# -*- coding: utf-8 -*-
"""UNC → 本地 Local Port 映射（迁移自 printer_agent_v0.3_backup.py §UNC 映射向导）

安全约束：
- 所有用户输入先经 _safe_arg 消毒，拒绝引号/分号/管道/`$`/反引号等注入字符；
- 映射前自动创建快照（可回滚）；
- 本函数需在提权上下文执行（Add-PrinterPort / Add-Printer 需管理员）。
"""
import re
from typing import Dict, Any

from core.collectors import run_ps
from core.snapshot import create_snapshot

# 允许的字符：字母数字、点、短横、下划线、空格（路径/名称）
_SAFE_RE = re.compile(r"^[A-Za-z0-9.\-_ ]+$")


def _safe_arg(value: str, field: str) -> str:
    value = (value or "").strip()
    if not value:
        raise ValueError(f"{field} 不能为空")
    if not _SAFE_RE.match(value):
        raise ValueError(f"{field} 含非法字符，仅允许字母/数字/._- 和空格")
    return value


def map_unc(host: str, share: str, driver: str, printer_name: str) -> Dict[str, Any]:
    """把 \\\\host\\share 映射为本地 Local Port + 打印机。返回结果 dict。"""
    try:
        host = _safe_arg(host, "主机名")
        share = _safe_arg(share, "共享名")
        driver = _safe_arg(driver, "驱动")
        printer_name = _safe_arg(printer_name, "打印机名")
    except ValueError as e:
        return {"ok": False, "error": str(e)}

    unc_path = f"\\\\{host}\\{share}"

    # 先快照（回滚点）
    sid = None
    try:
        sid, _ = create_snapshot(f"UNC映射: {unc_path}")
    except Exception:
        sid = None

    port_out = run_ps(
        f"Add-PrinterPort -Name '{unc_path}' -ErrorAction SilentlyContinue; "
        f"if ($?) {{ '端口创建成功' }} else {{ '端口已存在或失败' }}"
    )
    printer_out = run_ps(
        f"Add-Printer -Name '{printer_name}' -DriverName '{driver}' "
        f"-PortName '{unc_path}' -ErrorAction SilentlyContinue; "
        f"if ($?) {{ '打印机创建成功' }} else {{ '打印机创建失败' }}"
    )

    ok = "失败" not in str(port_out) and "失败" not in str(printer_out)
    return {
        "ok": ok,
        "unc_path": unc_path,
        "port": str(port_out)[:200],
        "printer": str(printer_out)[:200],
        "snapshot_id": sid,
        "message": ("映射完成" if ok else "映射未完全成功，请查看输出"),
    }
