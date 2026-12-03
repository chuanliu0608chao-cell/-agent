# -*- coding: utf-8 -*-
"""打印扩展工具：证据包、局域网发现、凭据指引、驱动残留、跨网段检测。

只读/只生成指引；不自动删驱动、不自动保存凭据、不自动连接打印机。
"""
import ipaddress
import json
import os
import re
import socket
import subprocess
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config
from app_log import get_logger
from core.collectors import run_ps
from core.silent_print import local_ips

logger = get_logger("print_extra")
EVIDENCE_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) \
    / "PrinterAgent" / "evidence"

LINK_TAILSCALE = "https://tailscale.com/download"
LINK_ZEROTIER = "https://www.zerotier.com/download/"
LINK_WIREGUARD = "https://www.wireguard.com/install/"


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if any(word in str(key).lower() for word in ("api_key", "token", "password", "passwd")):
                out[key] = "***"
            else:
                out[key] = _sanitize(item)
        return out
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    return value


def export_evidence(outcome: Any = None) -> Dict[str, Any]:
    """导出诊断 JSON、脱敏配置、打印机/驱动/端口/服务/端口监听/事件日志。"""
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = EVIDENCE_DIR / "evidence_{}.zip".format(stamp)
    files: Dict[str, str] = {}

    if outcome is not None:
        data = getattr(outcome, "data", None)
        payload = data.to_dict() if hasattr(data, "to_dict") else {}
        files["diagnosis.json"] = json.dumps(payload, ensure_ascii=False, indent=2)
        layers = []
        for layer in getattr(outcome, "layers", []) or []:
            layers.append({
                "name": getattr(layer, "name", ""),
                "verdict": getattr(layer, "verdict", ""),
                "detail": getattr(layer, "detail", ""),
            })
        files["layers.json"] = json.dumps(layers, ensure_ascii=False, indent=2)

    try:
        cfg = app_config.load_config()
        files["config_sanitized.json"] = json.dumps(_sanitize(cfg), ensure_ascii=False, indent=2)
    except Exception:
        pass

    commands = {
        "os.txt": "Get-CimInstance Win32_OperatingSystem | Format-List *",
        "network.txt": "Get-NetIPConfiguration | Format-List *",
        "printers.txt": "Get-Printer | Format-List Name,DriverName,PortName,Shared,ShareName,PrinterStatus",
        "drivers.txt": "Get-PrinterDriver | Format-List Name,Manufacturer,MajorVersion,PrinterEnvironment",
        "ports.txt": "Get-PrinterPort | Format-List Name,Description,PrinterHostAddress,PortNumber",
        "services.txt": "Get-Service Spooler,RPCSS,RpcEptMapper,DcomLaunch,LanmanServer,LanmanWorkstation,FDResPub,fdPHost,SSDPSRV,upnphost,PlugPlay -ErrorAction SilentlyContinue | Select-Object Name,Status,StartType | Format-Table -AutoSize",
        "listening.txt": "Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object {$_.LocalPort -in @(135,139,445,631,9100,5357)} | Select-Object LocalAddress,LocalPort | Format-Table -AutoSize",
        "events.txt": "Get-WinEvent -LogName 'Microsoft-Windows-PrintService/Admin' -MaxEvents 50 -ErrorAction SilentlyContinue | Format-List TimeCreated,Id,LevelDisplayName,Message",
    }
    for name, command in commands.items():
        try:
            files[name] = run_ps(command, timeout=25)
        except Exception as exc:
            files[name] = "[采集失败] {}".format(exc)

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)

    return {"ok": True, "path": str(path), "size": path.stat().st_size}


def _ssdp(timeout: float = 2.5) -> Dict[str, Dict[str, Any]]:
    message = "\r\n".join([
        "M-SEARCH * HTTP/1.1",
        "HOST: 239.255.255.250:1900",
        'MAN: "ssdp:discover"',
        "MX: 2",
        "ST: ssdp:all",
        "", "",
    ])
    found: Dict[str, Dict[str, Any]] = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.settimeout(0.4)
    try:
        sock.sendto(message.encode("utf-8"), ("239.255.255.250", 1900))
        end = time.time() + timeout
        while time.time() < end:
            try:
                data, addr = sock.recvfrom(8192)
            except socket.timeout:
                continue
            text = data.decode("utf-8", "ignore")
            item = found.setdefault(addr[0], {
                "ip": addr[0], "source": "SSDP", "server": "", "st": "", "location": "",
            })
            for line in text.splitlines():
                low = line.lower()
                if low.startswith("server:"):
                    item["server"] = line.split(":", 1)[1].strip()
                elif low.startswith("st:"):
                    item["st"] = line.split(":", 1)[1].strip()
                elif low.startswith("location:"):
                    item["location"] = line.split(":", 1)[1].strip()
    finally:
        sock.close()
    return found


def _arp() -> Dict[str, Dict[str, Any]]:
    found: Dict[str, Dict[str, Any]] = {}
    try:
        result = subprocess.run(["arp", "-a"], capture_output=True, text=True,
                                errors="replace", timeout=10, creationflags=0x08000000)
        for line in (result.stdout or "").splitlines():
            match = re.match(r"\s*(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F-]{17})", line)
            if match:
                found[match.group(1)] = {
                    "ip": match.group(1), "source": "ARP", "mac": match.group(2),
                }
    except Exception:
        pass
    return found


def _probe_ports(ip: str, ports=(9100, 631, 445), timeout: float = 0.35) -> List[int]:
    opened = []
    for port in ports:
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                opened.append(port)
        except Exception:
            continue
    return opened


PRINT_SERVICE_PORTS = {
    9100: "RAW 打印",
    631: "IPP/AirPrint",
    445: "SMB 共享",
    139: "NetBIOS",
}

PRINT_SSDP_WORDS = ("print", "printer", "ipp", "scanner", "mfp", "multifunction")


def _confidence(item: Dict[str, Any]) -> "tuple[int, List[str]]":
    """按证据给设备打分，不把“扫到就算”当成打印机。

    评分只依赖已发生的只读事实：共享枚举、端口开放、SSDP 标识、ARP 邻居。
    """
    score = 0
    evidence: List[str] = []
    ports = set(item.get("ports") or [])
    shares = [str(share) for share in (item.get("print_shares") or []) if share]

    if shares:
        score += 50
        evidence.append("枚举到打印共享：{}".format("、".join(shares[:3])))
    if 9100 in ports:
        score += 25
        evidence.append("9100 端口开放（RAW 直连打印）")
    if 631 in ports:
        score += 15
        evidence.append("631 端口开放（IPP/AirPrint）")
    if 445 in ports:
        score += 10
        evidence.append("445 端口开放（SMB）")

    ssdp_text = "{} {}".format(item.get("server") or "", item.get("st") or "").lower()
    if any(word in ssdp_text for word in PRINT_SSDP_WORDS):
        score += 20
        evidence.append("SSDP 响应含打印标识")
    elif "SSDP" in (item.get("sources") or [item.get("source")]):
        score += 8
        evidence.append("收到 SSDP 响应（未声明打印类型）")

    if "ARP" in (item.get("sources") or [item.get("source")]):
        score += 5
        evidence.append("ARP 邻居存在")

    if item.get("needs_credentials"):
        evidence.append("共享枚举被拒，需写入凭据后复核")

    return min(100, score), evidence


def _confidence_label(score: int) -> str:
    if score >= 70:
        return "高"
    if score >= 40:
        return "中"
    return "低"


def _apply_candidate(item: Dict[str, Any]) -> Dict[str, Any]:
    score, evidence = _confidence(item)
    item["confidence"] = score
    item["confidence_label"] = _confidence_label(score)
    item["evidence"] = evidence
    ports = item.get("ports") or []
    item["services"] = [PRINT_SERVICE_PORTS[port] for port in ports
                        if port in PRINT_SERVICE_PORTS]
    return item


def local_printer_ips() -> List[str]:
    """从本机已装打印机的 TCP/IP 端口收集主机地址（去重、排除回环）。"""
    raw = run_ps(
        "Get-PrinterPort -ErrorAction SilentlyContinue | "
        "Where-Object {$_.PrinterHostAddress} | "
        "Select-Object -ExpandProperty PrinterHostAddress", timeout=15)
    ips: List[str] = []
    for line in (raw or "").splitlines():
        text = line.strip()
        if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", text) and text not in ips \
                and not text.startswith("127."):
            ips.append(text)
    return ips


def _net_view_shares(host: str, timeout: int = 8) -> Dict[str, Any]:
    """对主机执行 net view 枚举共享（只读）；失败时返回错误与是否疑似需要凭据。"""
    host = (host or "").strip().lstrip("\\")
    if not host:
        return {"shares": [], "print_shares": [], "error": "主机为空", "needs_credentials": False}
    try:
        result = subprocess.run(
            ["net", "view", "\\\\{}".format(host), "/all"],
            capture_output=True, text=True, errors="replace",
            timeout=timeout, creationflags=0x08000000)
        text = (result.stdout or "") + "\n" + (result.stderr or "")
    except subprocess.TimeoutExpired:
        return {"shares": [], "print_shares": [], "error": "枚举超时", "needs_credentials": False}
    except Exception as exc:
        return {"shares": [], "print_shares": [], "error": str(exc), "needs_credentials": False}

    shares: List[str] = []
    print_shares: List[str] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("\\\\") or "共享名" in line or "Share name" in line \
                or set(line) <= {"-"}:
            continue
        parts = re.split(r"\s{2,}", line)
        if len(parts) < 2:
            continue
        name, kind = parts[0].strip(), parts[1].strip()
        if not name or name.endswith("$"):
            continue
        if kind in ("打印", "Print") and name not in print_shares:
            print_shares.append(name)
        elif kind in ("磁盘", "Disk") and name not in shares:
            shares.append(name)

    error = ""
    needs_credentials = False
    if not shares and not print_shares:
        low = (text or "").lower()
        if "拒绝访问" in text or re.search(r"系统错误\s*5|access is denied|denied", low):
            error = "访问被拒绝，主机可能需要凭据"
            needs_credentials = True
        else:
            tail = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
            error = tail[-1][:120] if tail else "未枚举到共享"
    return {"shares": shares, "print_shares": print_shares,
            "error": error, "needs_credentials": needs_credentials}


def discover_printers(timeout: float = 2.5) -> Dict[str, Any]:
    own = set(local_ips())
    devices: Dict[str, Dict[str, Any]] = {}
    for found in (_ssdp(timeout), _arp()):
        for ip, item in found.items():
            if ip in own:
                continue
            target = devices.setdefault(ip, {
                "ip": ip, "source": item.get("source", ""), "sources": [],
                "server": "", "st": "", "mac": "", "ports": [],
            })
            if item.get("source") and item["source"] not in target["sources"]:
                target["sources"].append(item["source"])
            for key in ("server", "st", "mac"):
                if item.get(key):
                    target[key] = item[key]

    for ip, item in list(devices.items())[:20]:
        item["ports"] = _probe_ports(ip)

    smb_hosts = [ip for ip, item in devices.items() if 445 in (item.get("ports") or [])][:10]
    if smb_hosts:
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(_net_view_shares, smb_hosts))
        for ip, info in zip(smb_hosts, results):
            item = devices[ip]
            item["shares"] = info.get("shares") or []
            item["print_shares"] = info.get("print_shares") or []
            item["share_error"] = info.get("error") or ""
            item["needs_credentials"] = bool(info.get("needs_credentials"))

    for item in devices.values():
        _apply_candidate(item)

    ordered = sorted(devices.values(),
                     key=lambda item: (-int(item.get("confidence") or 0),
                                       -len(item.get("ports") or []),
                                       -len(item.get("print_shares") or []),
                                       item["ip"]))
    return {"ok": True, "devices": ordered,
            "note": "置信度按打印共享、9100/631/445 端口、SSDP 标识与 ARP 邻居评分；"
                    "低置信度设备可能只是同一网段的电脑或 IoT，需按证据人工确认。"
                    "对开 445 的主机会尝试枚举共享名（只读）；枚举失败多为需要凭据，"
                    "可先在凭据助手写入凭据后重新扫描"}


_HOST_BAD_CHARS = "\\/[]:|<>+=;,?*\"'"

INVALID_TARGET_MSG = "主机名不合法（1-120 字符，不能包含 \\ / [ ] : | < > + = ; , ? * 空格引号）"


def _valid_target(value: str, max_len: int = 120) -> bool:
    value = (value or "").strip()
    if not value or len(value) > max_len:
        return False
    if any(ch in value for ch in _HOST_BAD_CHARS):
        return False
    if any(ord(ch) < 32 for ch in value):
        return False
    return True


def save_credential(host: str, username: str, password: str) -> Dict[str, Any]:
    """把共享主机凭据写入本机凭据管理器（cmdkey，无需管理员、不走提权）。

    密码只经内存传入子进程参数，不写日志、不落盘、不进证据包；cmdkey 输出不回显密码。
    """
    host = (host or "").strip()
    username = (username or "").strip()
    if not _valid_target(host):
        return {"ok": False, "error": INVALID_TARGET_MSG}
    if not username or len(username) > 120 or any(ord(ch) < 32 for ch in username):
        return {"ok": False, "error": "用户名不合法（1-120 字符，不含控制字符）"}
    if not password or len(password) > 128:
        return {"ok": False, "error": "密码不合法（1-128 字符）"}
    try:
        result = subprocess.run(
            ["cmdkey", "/add:" + host, "/user:" + username, "/pass:" + password],
            capture_output=True, text=True, errors="replace", timeout=15,
            creationflags=0x08000000)
    except Exception as exc:
        return {"ok": False, "error": "凭据写入失败：{}".format(exc)}
    output = ((result.stdout or "") + (result.stderr or "")).strip()
    if result.returncode != 0:
        return {"ok": False, "error": output[:300] or
                "cmdkey 返回失败（错误码 {}）".format(result.returncode)}
    return {"ok": True, "message": output[:300] or "凭据已写入本机凭据管理器"}


def remove_credential(host: str) -> Dict[str, Any]:
    """从本机凭据管理器删除指定主机的凭据（cmdkey /delete，不涉及密码）。"""
    host = (host or "").strip()
    if not _valid_target(host):
        return {"ok": False, "error": INVALID_TARGET_MSG}
    try:
        result = subprocess.run(
            ["cmdkey", "/delete:" + host],
            capture_output=True, text=True, errors="replace", timeout=15,
            creationflags=0x08000000)
    except Exception as exc:
        return {"ok": False, "error": "凭据删除失败：{}".format(exc)}
    output = ((result.stdout or "") + (result.stderr or "")).strip()
    if result.returncode != 0:
        return {"ok": False, "error": output[:300] or "未找到该主机的凭据，或删除失败"}
    return {"ok": True, "message": output[:300] or "凭据已删除"}


def credential_guide(host: str, share: str = "") -> Dict[str, Any]:
    host = (host or "").strip()
    share = (share or "").strip()
    target = "\\\\{}\\{}".format(host, share) if share else "\\\\{}".format(host)
    reachable = False
    if host:
        try:
            raw = run_ps("Test-Path '{}'".format(target), timeout=12)
            reachable = str(raw).strip().lower() == "true"
        except Exception:
            reachable = False
    commands = [
        "cmdkey /add:{} /user:<主机用户名> /pass:<密码>".format(host or "<主机>"),
        "net use {} /user:<主机用户名> <密码>".format(target),
    ]
    return {
        "ok": True,
        "target": target,
        "reachable": reachable,
        "commands": commands,
        "steps": [
            "在主机创建与客户端同名的本地账号，并设置相同密码；",
            "把主机共享打印机设为共享，记下共享名；",
            "在客户端用 \\\\主机\\共享名 连接，或先写凭据再连接；",
            "不要使用来宾/无密码共享，优先凭据或同密账号。",
        ],
    }


def open_credential_manager() -> bool:
    try:
        subprocess.Popen(["rundll32.exe", "keymgr.dll,KRShowKeyMgr"], close_fds=True)
        return True
    except Exception:
        return False


def list_driver_packages() -> Dict[str, Any]:
    raw = run_ps("pnputil /enum-drivers", timeout=35)
    entries = []
    current = None
    for line in (raw or "").splitlines():
        match = re.match(r"^\s*(.+?)\s*:\s*(.*)$", line)
        if not match:
            continue
        key, value = match.group(1).strip(), match.group(2).strip()
        if key in ("发布名称", "Published Name"):
            if current:
                entries.append(current)
            current = {"published": value}
        elif current is not None:
            if key in ("原始名称", "Original Name"):
                current["original"] = value
            elif key in ("提供程序名称", "Provider Name"):
                current["provider"] = value
            elif key in ("类名", "Class Name"):
                current["class"] = value
            elif key in ("驱动程序版本", "Driver Version"):
                current["version"] = value
            elif key in ("签名者姓名", "Signer Name"):
                current["signer"] = value
    if current:
        entries.append(current)

    for entry in entries:
        entry["remove_command"] = "pnputil /delete-driver {} /uninstall /force".format(
            entry.get("published", "<oem inf>"))
    return {"ok": True, "entries": entries,
            "note": "可在界面单条确认后经 Helper 用 pnputil 卸载（逐条执行，不批量）；"
                    "也可复制命令到管理员终端手动执行"}


SCOPE_LABELS = {
    "same_subnet": "当前网段",
    "neighbor_subnet": "同一园区、跨广播域",
    "needs_routing": "需路由/跨网段",
    "unknown": "未知",
}


def _local_subnets() -> List[Dict[str, Any]]:
    """读取本机 IPv4 与掩码；拿不到时退回 local_ips() 的 /24 近似。"""
    raw = run_ps(
        "Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | "
        "Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } | "
        "Select-Object IPAddress,PrefixLength | ConvertTo-Json -Compress", timeout=10)
    data = None
    if raw and not raw.startswith("[采集失败]"):
        try:
            data = json.loads(raw)
        except Exception:
            data = None
    rows = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    subnets: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ip = str(row.get("IPAddress") or row.get("ipaddress") or "").strip()
        try:
            prefix = int(row.get("PrefixLength") or row.get("prefixlength") or 24)
        except (TypeError, ValueError):
            prefix = 24
        if not re.fullmatch(r"\d+\.\d+\.\d+\.\d+", ip):
            continue
        subnets.append({"ip": ip, "prefix": max(0, min(32, prefix))})
    if not subnets:
        subnets = [{"ip": ip, "prefix": 24} for ip in local_ips()
                   if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", ip) and not ip.startswith("127.")]
    return subnets


def _subnet_scope(target: str, subnets: List[Dict[str, Any]]) -> str:
    """判断目标与本机的网络层级，不把“前三段相同”当成唯一依据。"""
    try:
        ip = ipaddress.ip_address(target)
    except Exception:
        return "unknown"
    if not subnets:
        return "unknown"
    for item in subnets:
        try:
            network = ipaddress.ip_network(
                "{}/{}".format(item["ip"], item["prefix"]), strict=False)
        except Exception:
            continue
        if ip in network:
            return "same_subnet"

    target_parts = str(ip).split(".")
    if len(target_parts) == 4:
        for item in subnets:
            parts = str(item.get("ip") or "").split(".")
            if len(parts) == 4 and parts[:2] == target_parts[:2]:
                return "neighbor_subnet"
    return "needs_routing"


def _scope_actions(scope: str, ports: List[int]) -> List[str]:
    opened = set(ports or [])
    actions: List[str] = []
    if scope == "same_subnet":
        if 9100 in opened:
            actions.append("同网段且 9100 开放：在打印工作台添加 TCP/IP 端口后打印测试页。")
        if 445 in opened:
            actions.append(r"445 开放：优先用 \\目标IP\共享名 连接已共享的打印机。")
        if 631 in opened:
            actions.append("631 开放：可试 IPP/AirPrint；Windows 客户端用“添加打印机 → 按 IP”验证。")
        if not opened:
            actions.append("同网段但 445/9100/631 均不可达：先确认打印机在线与本机防火墙，"
                           "再检查网线/VLAN；必要时用管理员权限核对入站规则。")
    elif scope == "neighbor_subnet":
        actions.append("同一园区但跨广播域：先 ping 与 tracert 确认路由和 ACL；"
                       "SSDP/ARP 不会跨网段，需手动填 IP。")
        actions.append("确认路由放行后再测 445/9100；仍不通时让网络管理员检查 VLAN 间策略。")
    elif scope == "needs_routing":
        actions.append("跨网段/需路由：优先把打印机接入同一网段，或用 Tailscale/ZeroTier 组网。")
        actions.append("不要把 445/9100 直接映射到公网；确需中继时只开放最小必要端口。")
    else:
        actions.append("目标地址无法解析为 IPv4：检查主机名/IP 写法后再测。")
    return actions


def network_check(target: str) -> Dict[str, Any]:
    target = (target or "").strip()
    own_ips = local_ips()
    subnets = _local_subnets()
    resolved = target
    if target and not re.match(r"^\d+\.\d+\.\d+\.\d+$", target):
        try:
            resolved = socket.gethostbyname(target)
        except Exception:
            resolved = target
    scope = _subnet_scope(resolved, subnets)
    same_subnet = scope == "same_subnet"
    ports = _probe_ports(resolved, (445, 9100, 631)) if resolved else []
    mesh_raw = run_ps(
        "$out=@(); foreach($n in @('Tailscale','ZeroTierOneService')){ "
        "$s=Get-Service $n -ErrorAction SilentlyContinue; if($s){$out += "
        "[ordered]@{name=$s.Name;status=[string]$s.Status;start=[string]$s.StartType}}}; "
        "$out | ConvertTo-Json -Compress", timeout=10)
    try:
        mesh = json.loads(mesh_raw) if mesh_raw and not mesh_raw.startswith("[采集失败]") else []
    except Exception:
        mesh = []
    if isinstance(mesh, dict):
        mesh = [mesh]
    suggestions = [
        {"name": "Tailscale", "url": LINK_TAILSCALE,
         "note": "个人免费额度；两端装客户端加入同一虚拟网络，直接用 UNC/9100"},
        {"name": "ZeroTier", "url": LINK_ZEROTIER,
         "note": "免费版可组虚拟局域网；需要创建网络并加入设备"},
        {"name": "WireGuard", "url": LINK_WIREGUARD,
         "note": "自建免费；需要一台有公网 IP 的服务器"},
    ]
    return {
        "ok": True,
        "target": target,
        "resolved": resolved,
        "own_ips": own_ips,
        "subnets": subnets,
        "scope": scope,
        "scope_label": SCOPE_LABELS.get(scope, scope),
        "same_subnet": same_subnet,
        "ports": ports,
        "next_actions": _scope_actions(scope, ports),
        "elevation_hint": bool(scope == "same_subnet" and not ports),
        "mesh": mesh,
        "suggestions": suggestions,
        "note": "不要把 445/9100 直接映射到公网；优先组网或中继",
    }