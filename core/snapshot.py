# -*- coding: utf-8 -*-
import json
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


def ensure_snapshot_dir():
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)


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

    metadata = {
        "snapshot_id": snapshot_id,
        "created_at": datetime.now().isoformat(),
        "reason": reason or "手动快照",
        "services_state": services_state,
        "net_profile": net_profile,
    }
    with open(snapshot_path / "metadata.json", "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)

    return snapshot_id, str(snapshot_path)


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
        except Exception:
            pass

    run_ps("Restart-Service Spooler -Force -ErrorAction SilentlyContinue")
    return True, f"快照 {snapshot_id} 已恢复：{', '.join(restored)}。请重新诊断验证。"
