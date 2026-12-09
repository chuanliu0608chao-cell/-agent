# -*- coding: utf-8 -*-
import hashlib
import json
import os
from pathlib import Path
from datetime import datetime
from core.collectors import run_ps
from core.paths import data_root

SNAPSHOT_DIR = data_root() / "snapshots"

REGISTRY_KEYS_TO_SNAPSHOT = [
    r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Print",
    r"HKLM\SOFTWARE\Policies\Microsoft\Windows NT\Printers",
    r"HKLM\SYSTEM\CurrentControlSet\Services\Spooler",
    r"HKLM\SYSTEM\CurrentControlSet\Services\LanmanWorkstation\Parameters",
    r"HKCU\Printers",
]

# 与 core.toolbox 的 replace/restore_print_service_file 白名单保持一致：
# 快照记录这三个文件的 SHA-256 基线，供恢复后做内容级校验。
PRINT_SERVICE_FILE_NAMES = ("spoolsv.exe", "printfilterpipelinesvc.exe", "printconfig.dll")


def ensure_snapshot_dir():
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)


def _collect_smb_shares() -> str:
    """采集 SMB 共享清单（名称/路径/描述/访问 ACL），用于恢复被删除的共享。"""
    return run_ps(
        "$shares = @(Get-SmbShare | ForEach-Object { "
        "$acc = @(Get-SmbShareAccess -Name $_.Name -ErrorAction SilentlyContinue | "
        "Where-Object { $_.AccessControlType -eq 'Allow' } | ForEach-Object { "
        "[ordered]@{ AccountName = [string]$_.AccountName; "
        "AccessRight = [string]$_.AccessRight } }); "
        "[ordered]@{ Name = [string]$_.Name; Path = [string]$_.Path; "
        "Description = [string]$_.Description; Access = $acc } }); "
        "$shares | ConvertTo-Json -Depth 4 -Compress",
        timeout=60,
    )


def _collect_driver_packages() -> str:
    """采集 pnputil 驱动包清单（oemXX.inf 发布名等），供重装与影响评估。"""
    return run_ps("(pnputil.exe /enum-drivers 2>$null | Out-String)", timeout=60)


def _collect_print_service_files() -> dict:
    """采集打印服务关键文件的 SHA-256 基线（缺失的文件记空串）。"""
    sysdir = os.environ.get("SystemRoot", r"C:\Windows") + r"\System32"
    baseline = {}
    for name in PRINT_SERVICE_FILE_NAMES:
        path = os.path.join(sysdir, name)
        digest = ""
        try:
            if os.path.isfile(path):
                h = hashlib.sha256()
                with open(path, "rb") as handle:
                    for chunk in iter(lambda: handle.read(1 << 20), b""):
                        h.update(chunk)
                digest = h.hexdigest()
        except Exception:
            digest = ""
        baseline[name] = digest
    return baseline


def create_snapshot(reason: str = "") -> tuple:
    ensure_snapshot_dir()
    snapshot_id = f"snap_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    snapshot_path = SNAPSHOT_DIR / snapshot_id
    snapshot_path.mkdir(exist_ok=True)

    reg_dir = snapshot_path / "registry"
    reg_dir.mkdir(exist_ok=True)
    for key in REGISTRY_KEYS_TO_SNAPSHOT:
        safe_name = key.replace("\\", "_").replace(":", "")
        reg_file = reg_dir / f"{safe_name}.reg"
        run_ps(f'reg export "{key}" "{reg_file}" /y 2>$null')

    services_state = {}
    for svc in [
        "Spooler", "RPCSS", "DcomLaunch", "LanmanWorkstation", "LanmanServer",
        "FDResPub", "SSDPSRV", "fdPHost", "upnphost",
        "W32Time", "Dhcp", "Dnscache", "NlaSvc",
        "wuauserv", "BITS", "CryptSvc", "msiserver", "TrustedInstaller",
    ]:
        out = run_ps(
            f"Get-Service {svc} -ErrorAction SilentlyContinue | "
            f"Select-Object Status,StartType | ConvertTo-Json -Compress"
        )
        services_state[svc] = out

    net_profile = run_ps(
        "Get-NetConnectionProfile | Select-Object Name,NetworkCategory,InterfaceIndex | ConvertTo-Json -Compress"
    )

    smb_shares = _collect_smb_shares()
    driver_packages = _collect_driver_packages()
    print_service_files = _collect_print_service_files()

    metadata = {
        "snapshot_id": snapshot_id,
        "created_at": datetime.now().isoformat(),
        "reason": reason or "手动快照",
        "services_state": services_state,
        "net_profile": net_profile,
        "smb_shares": smb_shares,
        "driver_packages": driver_packages,
        "print_service_files": print_service_files,
    }
    with open(snapshot_path / "metadata.json", "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)

    return snapshot_id, str(snapshot_path)


def _restore_smb_shares(meta: dict) -> list:
    """按快照重建缺失的 SMB 共享（含原 ACL）；已存在的跳过。"""
    restored = []
    raw = meta.get("smb_shares", "")
    if not raw or raw.startswith("[采集失败]"):
        return restored
    try:
        shares = json.loads(raw)
    except Exception:
        return restored
    if isinstance(shares, dict):
        shares = [shares]
    for share in shares:
        if not isinstance(share, dict):
            continue
        name = str(share.get("Name") or "").strip()
        path = str(share.get("Path") or "").strip()
        if not name or not path:
            continue
        exists = run_ps(
            "(@(Get-SmbShare -Name {} -ErrorAction SilentlyContinue)).Count".format(
                _ps_quote(name))
        ).strip()
        if exists not in ("", "0"):
            continue
        desc = str(share.get("Description") or "").strip()
        cmd = "New-SmbShare -Name {} -Path {} -ErrorAction SilentlyContinue".format(
            _ps_quote(name), _ps_quote(path))
        if desc:
            cmd += " -Description {}".format(_ps_quote(desc))
        run_ps(cmd)
        for acc in share.get("Access") or []:
            if not isinstance(acc, dict):
                continue
            account = str(acc.get("AccountName") or "").strip()
            right = str(acc.get("AccessRight") or "Read").strip()
            if account:
                run_ps(
                    "Grant-SmbShareAccess -Name {} -AccountName {} -AccessRight {} "
                    "-ErrorAction SilentlyContinue".format(
                        _ps_quote(name), _ps_quote(account), _ps_quote(right))
                )
        restored.append("共享 {}".format(name))
    return restored


def _verify_print_service_files(meta: dict) -> list:
    """恢复后用快照 SHA-256 基线核对打印服务关键文件，返回一致性结论。"""
    checks = []
    baseline = meta.get("print_service_files")
    if not isinstance(baseline, dict):
        return checks
    current = _collect_print_service_files()
    for name, expected in baseline.items():
        expected = str(expected or "")
        if not expected:
            continue
        actual = str(current.get(name) or "")
        if actual and actual == expected:
            checks.append("{}: 内容一致".format(name))
        elif actual:
            checks.append("{}: 内容不一致(已变更)".format(name))
        else:
            checks.append("{}: 文件缺失".format(name))
    return checks


def _ps_quote(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def list_snapshots() -> list:
    ensure_snapshot_dir()
    snaps = []
    for d in sorted(SNAPSHOT_DIR.iterdir(), reverse=True):
        if d.is_dir() and d.name.startswith("snap_"):
            meta_file = d / "metadata.json"
            if meta_file.exists():
                try:
                    with open(meta_file, "r", encoding="utf-8") as f:
                        snaps.append(json.load(f))
                except Exception:
                    pass
    return snaps


def restore_snapshot(snapshot_id: str) -> tuple:
    snapshot_path = SNAPSHOT_DIR / snapshot_id
    if not snapshot_path.exists():
        return False, "快照不存在"

    restored = []
    reg_dir = snapshot_path / "registry"
    if reg_dir.exists():
        for reg_file in reg_dir.glob("*.reg"):
            run_ps(f'reg import "{reg_file}" 2>$null')
        restored.append("注册表")

    meta_file = snapshot_path / "metadata.json"
    if meta_file.exists():
        try:
            with open(meta_file, "r", encoding="utf-8") as f:
                meta = json.load(f)
            for svc, state_json in meta.get("services_state", {}).items():
                try:
                    state = json.loads(state_json) if state_json else {}
                    start_type = state.get("StartType") or state.get("StartMode")
                    if start_type:
                        run_ps(f"Set-Service {svc} -StartupType {start_type} -ErrorAction SilentlyContinue")
                    status = state.get("Status")
                    if status == "Running":
                        run_ps(f"Start-Service {svc} -ErrorAction SilentlyContinue")
                    elif status == "Stopped":
                        run_ps(f"Stop-Service {svc} -Force -ErrorAction SilentlyContinue")
                except Exception:
                    pass
            restored.append("服务状态")

            net_raw = meta.get("net_profile", "")
            if net_raw:
                try:
                    net = json.loads(net_raw)
                    if isinstance(net, list):
                        net = net[0] if net else {}
                    category = net.get("NetworkCategory")
                    idx = net.get("InterfaceIndex")
                    if category and idx:
                        run_ps(
                            f"Set-NetConnectionProfile -InterfaceIndex {idx} "
                            f"-NetworkCategory {category} -ErrorAction SilentlyContinue"
                        )
                        restored.append("网络配置")
                except Exception:
                    pass

            try:
                restored.extend(_restore_smb_shares(meta))
            except Exception:
                pass

            try:
                restored.extend(_verify_print_service_files(meta))
            except Exception:
                pass

            if str(meta.get("driver_packages") or "").strip() \
                    and not str(meta.get("driver_packages") or "").startswith("[采集失败]"):
                restored.append("驱动包清单（仅记录，重装需重新导入驱动包）")
        except Exception:
            pass

    run_ps("Restart-Service Spooler -Force -ErrorAction SilentlyContinue")
    return True, f"快照 {snapshot_id} 已恢复：{', '.join(restored)}。请重新诊断验证。"
