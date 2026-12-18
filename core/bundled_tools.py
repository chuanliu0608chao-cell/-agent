# -*- coding: utf-8 -*-
"""内置外部工具（tools/ 目录拆包接入，v4.7 新增）。

四个能力：
- Umi-OCR：离线 OCR，启动内置 HTTP 服务（默认 1224 端口）后走 /api/ocr 识别；
- Everything：文件检索，ES 服务 + /es 命令行查询（需在 Everything GUI 里启用 ES 协议）；
- 硬件体检：不依赖外部 exe，直接 WMI/存储 cmdlet 只读采集（CPU/内存/磁盘健康/卷）；
- 硬件外链：CrystalDiskInfo / CPU-Z / DisplayX 三个 GUI exe 的启动入口。

定位规则与 core/office_convert.py 一致：
- 便携模式（frozen）：exe 同级 tools 目录；
- 开发模式：仓库根 tools 目录。
未解包的卡片在前端按「未安装」灰显，不影响其它功能。
"""
import json
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional


def _tools_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "tools"
    return Path(__file__).resolve().parent.parent / "tools"


def _umiocr_dir() -> Path:
    base = _tools_root() / "umioocr"
    if not base.is_dir():
        return base
    for child in base.iterdir():
        if child.is_dir() and (child / "Umi-OCR.exe").is_file():
            return child
    return base


def _umiocr_exe() -> Path:
    return _umiocr_dir() / "Umi-OCR.exe"


def _everything_exe() -> Path:
    base = _tools_root() / "everything"
    if base.is_dir():
        for child in base.iterdir():
            if child.suffix.lower() == ".exe" and "everything" in child.name.lower():
                return child
    return base / "Everything.exe"


def _hwcheck_exe(name: str) -> Path:
    mapping = {
        "crystaldiskinfo": "CrystalDiskInfo.exe",
        "cpuz": "CPU-Z.exe",
        "displayx": "DisplayX.exe",
    }
    target = mapping.get(str(name or "").strip().lower())
    if not target:
        raise ValueError("未知的硬件工具：{}".format(name))
    return _tools_root() / "hwcheck" / target


def _internettest_exe() -> Path:
    base = _tools_root() / "InternetTest"
    if base.is_dir():
        for child in base.iterdir():
            if child.suffix.lower() == ".exe" and "internettest" in child.name.lower():
                return child
    return base / "InternetTest.exe"


_UMIOCR_PROC: Optional[subprocess.Popen] = None
_UMIOCR_PID = 0


def _tools_available() -> Dict[str, Any]:
    umi_dir = _umiocr_dir()
    umi_installed = _umiocr_exe().is_file()
    return {
        "umioocr": {
            "installed": umi_installed,
            "path": str(_umiocr_exe()),
            "data_ready": bool(umi_installed and (umi_dir / "UmiOCR-data").is_dir()),
        },
        "everything": {
            "installed": _everything_exe().is_file(),
            "path": str(_everything_exe()),
        },
        "hwcheck": {
            "crystaldiskinfo": _hwcheck_exe("crystaldiskinfo").is_file(),
            "cpuz": _hwcheck_exe("cpuz").is_file(),
            "displayx": _hwcheck_exe("displayx").is_file(),
            "root": str(_tools_root() / "hwcheck"),
        },
        "internettest": {
            "installed": _internettest_exe().is_file(),
            "path": str(_internettest_exe()),
        },
        "ext": ext_tools_status(),
    }


def _port_open(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return True
    except Exception:
        return False

# ==========================================================================
# 一、Umi-OCR（内置 HTTP 服务 + /api/ocr）
# ==========================================================================
def _umiocr_config_port() -> int:
    """从 .pre_settings 读实际服务端口（默认 1224，被占用时自增并写回配置）。"""
    settings = _umiocr_dir() / "UmiOCR-data" / ".pre_settings"
    try:
        if settings.is_file():
            data = json.loads(settings.read_text(encoding="utf-8"))
            port = int(data.get("server_port") or 1224)
            if 1024 <= port <= 65535:
                return port
    except Exception:
        pass
    return 1224


def umiocr_status() -> Dict[str, Any]:
    for port in sorted({_umiocr_config_port(), 1224, 1225, 1226}):
        if _port_open(port):
            return {"running": True, "port": port, "pid": _UMIOCR_PID,
                    "base_url": "http://127.0.0.1:{}".format(port)}
    return {"running": False, "port": _umiocr_config_port(), "pid": 0, "base_url": ""}


def umiocr_start(timeout_s: int = 90) -> Dict[str, Any]:
    global _UMIOCR_PROC, _UMIOCR_PID
    exe = _umiocr_exe()
    if not exe.is_file() or not (exe.parent / "UmiOCR-data").is_dir():
        return {"ok": False, "error": "Umi-OCR 未解包（tools/umioocr 缺失或不完整）"}
    status = umiocr_status()
    if status["running"]:
        return {"ok": True, "running": True, "port": status["port"], "message": "已在运行"}
    try:
        _UMIOCR_PROC = subprocess.Popen(
            [str(exe)], cwd=str(exe.parent),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=0x08000000,
        )
        _UMIOCR_PID = _UMIOCR_PROC.pid
    except Exception as exc:
        return {"ok": False, "error": "启动失败：{}".format(exc)}
    deadline = time.time() + max(10, int(timeout_s))
    while time.time() < deadline:
        status = umiocr_status()
        if status["running"]:
            return {"ok": True, "running": True, "port": status["port"],
                    "pid": _UMIOCR_PID, "base_url": status["base_url"],
                    "message": "服务已就绪"}
        if _UMIOCR_PROC and _UMIOCR_PROC.poll() is not None:
            return {"ok": False, "error": "Umi-OCR 进程退出（代码 {}），请确认 VC++ 运行库已安装".format(
                _UMIOCR_PROC.returncode)}
        time.sleep(2)
    return {"ok": False, "error": "服务未在 {} 秒内就绪，请重试或检查端口占用".format(timeout_s)}


def umiocr_stop() -> Dict[str, Any]:
    global _UMIOCR_PROC, _UMIOCR_PID
    if _UMIOCR_PROC and _UMIOCR_PROC.poll() is None:
        try:
            _UMIOCR_PROC.terminate()
            _UMIOCR_PROC.wait(timeout=5)
        except Exception:
            try:
                _UMIOCR_PROC.kill()
            except Exception:
                pass
        _UMIOCR_PROC = None
        _UMIOCR_PID = 0
        return {"ok": True, "message": "服务已停止"}
    try:
        out = subprocess.run(
            ["taskkill", "/IM", "Umi-OCR.exe", "/F"],
            capture_output=True, text=True, timeout=10)
        if out.returncode == 0:
            return {"ok": True, "message": "已停止外部运行的服务"}
    except Exception:
        pass
    if not any(_port_open(p) for p in (1224, 1225, 1226)):
        return {"ok": True, "message": "服务未在运行"}
    return {"ok": False, "error": "服务由其它进程持有，请手动关闭 Umi-OCR 后重试"}


def umiocr_recognize(image_path: str, language: str = "简体中文",
                     max_side_len: int = 1024, timeout_s: int = 180) -> Dict[str, Any]:
    status = umiocr_status()
    if not status["running"]:
        return {"ok": False, "error": "Umi-OCR 服务未运行，请先启动"}
    target = Path(str(image_path or "").strip())
    if not target.is_file():
        return {"ok": False, "error": "图片文件不存在"}
    if target.suffix.lower() not in (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tiff", ".gif"):
        return {"ok": False, "error": "仅支持 png/jpg/bmp/webp/tiff/gif"}
    import base64
    import urllib.request
    payload = json.dumps({
        "base64": base64.b64encode(target.read_bytes()).decode("ascii"),
        "options": {"ocr.language": language,
                    "ocr.maxSideLen": int(max_side_len or 1024),
                    "data.format": "text"},
    }).encode("utf-8")
    request = urllib.request.Request(
        status["base_url"] + "/api/ocr", data=payload,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        data = json.loads(body)
    except Exception as exc:
        return {"ok": False, "error": "识别失败：{}".format(exc)}
    code = int(data.get("code") or 0)
    if code != 100:
        return {"ok": False, "error": "识别未成功（code={}）：{}".format(
            code, str(data.get("data"))[:200])}
    raw = data.get("data")
    if isinstance(raw, str):
        text = raw
    elif isinstance(raw, list):
        text = "".join(str(item.get("text") or "") + str(item.get("end") or "")
                       for item in raw if isinstance(item, dict))
    else:
        text = ""
    return {"ok": True, "text": text.strip(), "elapsed": data.get("time"), "path": str(target)}

# ==========================================================================
# 二、Everything（ES 服务 + /es 查询）
# ==========================================================================
_ES_PORTS = (8765, 80)


def everything_running() -> bool:
    return any(_port_open(p) for p in _ES_PORTS)


def everything_start_service() -> Dict[str, Any]:
    exe = _everything_exe()
    if not exe.is_file():
        return {"ok": False, "error": "Everything 未解包（tools/everything 缺失）"}
    if everything_running():
        return {"ok": True, "running": True, "message": "ES 服务已在运行"}
    try:
        proc = subprocess.Popen(
            [str(exe), "-es"], cwd=str(exe.parent),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=0x08000000)
        proc.wait(timeout=1)
    except Exception:
        pass
    for _ in range(10):
        if everything_running():
            return {"ok": True, "running": True, "message": "ES 服务已就绪"}
        time.sleep(2)
    return {"ok": False, "error": "ES 服务未监听 8765。请打开 Everything GUI → 工具 → 选项 → "
                                  "服务 → 勾选「启用 ES 协议」后重启本服务"}


def everything_stop_service() -> Dict[str, Any]:
    if not everything_running():
        return {"ok": True, "message": "服务未在运行"}
    try:
        subprocess.run(["taskkill", "/IM", "Everything64.exe", "/F"],
                       capture_output=True, text=True, timeout=10)
        subprocess.run(["taskkill", "/IM", "Everything.exe", "/F"],
                       capture_output=True, text=True, timeout=10)
    except Exception as exc:
        return {"ok": False, "error": "停止失败：{}".format(exc)}
    time.sleep(1)
    stopped = not everything_running()
    return {"ok": stopped, "message": "服务已停止" if stopped else "停止未生效，仍有进程占用 8765"}


def everything_query(query: str, limit: int = 50, timeout_s: int = 20) -> Dict[str, Any]:
    import json as _json
    import urllib.parse as _urlparse
    import urllib.request as _urlreq
    exe = _everything_exe()
    if not exe.is_file():
        return {"ok": False, "error": "Everything 未解包"}
    port = next((p for p in _ES_PORTS if _port_open(p)), 0)
    if not port:
        return {"ok": False, "error": "Everything HTTP 服务未运行；请在 Everything 选项启用 HTTP 服务器（端口 8765 或 80）"}
    query = str(query or "").strip()
    if not query:
        return {"ok": False, "error": "请输入查询内容"}
    limit = max(1, min(500, int(limit or 50)))
    url = "http://127.0.0.1:{}/?search={}&json=1&path_column=1&c={}".format(
        port, _urlparse.quote(query), limit)
    try:
        with _urlreq.urlopen(url, timeout=timeout_s) as resp:
            data = _json.loads(resp.read().decode("utf-8", "ignore") or "{}")
    except Exception as exc:
        return {"ok": False, "error": "查询失败：{}".format(exc)}
    results = data.get("results") or []
    items = []
    for it in results[:limit]:
        path = str(it.get("path") or "")
        name = str(it.get("name") or "")
        items.append((path + "\\" + name) if path else name)
    return {"ok": True, "query": query,
            "count": data.get("totalResults", len(items)), "items": items}


# ==========================================================================
# 三、硬件体检（只读 WMI / 存储 cmdlet，无外部依赖）
# ==========================================================================
def hardware_summary() -> Dict[str, Any]:
    from core.collectors import run_ps
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$cpu = @(Get-CimInstance Win32_Processor); "
        "$ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1); "
        "$os = Get-CimInstance Win32_OperatingSystem; "
        "$disks = @(Get-PhysicalDisk | ForEach-Object { [ordered]@{ "
        "name=[string]$_.FriendlyName; media=[string]$_.MediaType; bus=[string]$_.BusType; "
        "health=[string]$_.HealthStatus; size_gb=[math]::Round([double]$_.Size/1GB, 1) } }); "
        "$vols = @(Get-Volume | Where-Object { $_.DriveType -eq 'Fixed' } | ForEach-Object { [ordered]@{ "
        "letter=[string]$_.DriveLetter; label=[string]$_.FileSystemLabel; "
        "size_gb=[math]::Round([double]$_.Size/1GB, 1); free_gb=[math]::Round([double]$_.SizeRemaining/1GB, 1) } }); "
        "[ordered]@{ cpu=@([ordered]@{ name=[string]$cpu[0].Name; "
        "cores=[int]$cpu[0].NumberOfCores; logical=[int]$cpu[0].NumberOfLogicalProcessors; "
        "max_mhz=[int]$cpu[0].MaxClockSpeed; count=$cpu.Count }); "
        "ram_gb=$ram; "
        "os=[ordered]@{ caption=([string]$os.Caption).Trim(); version=[string]$os.Version }; "
        "disks=$disks; volumes=$vols } | ConvertTo-Json -Depth 4 -Compress"
    )
    raw = run_ps(cmd, timeout=40)
    if not raw or raw.startswith("[采集失败]"):
        return {"ok": False, "error": "采集失败：{}".format(raw or "无输出")}
    try:
        data = json.loads(raw)
    except Exception:
        return {"ok": False, "error": "采集结果解析失败"}
    disks = data.get("disks") or []
    data["unhealthy_disks"] = [d.get("name") for d in disks
                               if str(d.get("health") or "").lower() != "healthy"]
    data["ok"] = True
    return data


# ==========================================================================
# 四、硬件外链（GUI 启动）
# ==========================================================================
def hwcheck_launch(kind: str) -> Dict[str, Any]:
    exe = _hwcheck_exe(kind)
    if not exe.is_file():
        return {"ok": False, "error": "{} 未解包（tools/hwcheck 缺失）".format(kind)}
    try:
        proc = subprocess.Popen(
            [str(exe)], cwd=str(exe.parent),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except Exception as exc:
        return {"ok": False, "error": "启动失败：{}".format(exc)}
    time.sleep(1.2)
    if proc.poll() is not None:
        return {"ok": False, "error": "程序立即退出（代码 {}），可能缺少运行库或需管理员权限".format(
            proc.returncode)}
    return {"ok": True, "message": "{} 已启动（PID {}）".format(kind, proc.pid)}


# ==========================================================================
# 五、InternetTest（网络连通性测试 GUI 启动入口）
# ==========================================================================
def internettest_status() -> Dict[str, Any]:
    exe = _internettest_exe()
    return {"ok": True, "installed": exe.is_file(), "path": str(exe)}


def internettest_launch() -> Dict[str, Any]:
    exe = _internettest_exe()
    if not exe.is_file():
        return {"ok": False, "error": "InternetTest 未解包（tools/InternetTest 缺失）"}
    try:
        proc = subprocess.Popen(
            [str(exe)], cwd=str(exe.parent),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except Exception as exc:
        return {"ok": False, "error": "启动失败：{}".format(exc)}
    time.sleep(1.0)
    if proc.poll() is not None:
        return {"ok": False, "error": "程序立即退出（代码 {}），可能缺少运行库或需管理员权限".format(
            proc.returncode)}
    return {"ok": True, "message": "InternetTest 已启动（PID {}）".format(proc.pid)}


# ==========================================================================
# 六、外部运维工具集（Speedtest / ChipGenius / DiskGenius / UsbTreeView / 打印后台修复）
# tools/ 下各子目录单 exe；仅启动 GUI，不传参、不提权
# ==========================================================================
_EXT_TOOLS: Dict[str, Dict[str, Any]] = {
    "spooler_repair": {
        "name": "打印后台修复工具 PrintSpoolerRepairTool",
        "dir": "PrintSpoolerRepair",
        "keywords": ("spool",),
    },
    "speedtest": {
        "name": "Speedtest 网络测速",
        "dir": "Speedtest",
        "keywords": ("speedtest",),
    },
    "chipgenius": {
        "name": "ChipGenius U 盘芯片检测",
        "dir": "ChipGenius",
        "keywords": ("chipgenius",),
    },
    "diskgenius": {
        "name": "DiskGenius 分区管理",
        "dir": "DiskGenius",
        "keywords": ("diskgenius",),
    },
    "usbtreeview": {
        "name": "UsbTreeView USB 设备树",
        "dir": "UsbTreeView",
        "keywords": ("usbtree",),
    },
    "hdtunepro": {
        "name": "HDTunePro 硬盘坏道检测",
        "dir": "HDTunePro",
        "keywords": ("hdtune",),
    },
    "wiztree": {
        "name": "WizTree 磁盘空间分析",
        "dir": "WizTree",
        "keywords": ("wiztree",),
    },
    "alldup": {
        "name": "AllDup 重复文件清理",
        "dir": "AllDup",
        "keywords": ("alldup",),
    },
    "windows_update_pause": {
        "name": "Windows 更新暂停器",
        "dir": "WindowsUpdatePause",
        "keywords": ("updatepause",),
    },
    "win11_easy_set": {
        "name": "Windows11 轻松设置",
        "dir": "Win11EasySet",
        "keywords": ("windows11",),
    },
    "win_err_lookup": {
        "name": "Windows 错误代码查询",
        "dir": "WinErrLookup",
        "keywords": ("errorlookup",),
    },
    "mangodisk": {
        "name": "MangoDisk 磁盘清理",
        "dir": "MangoDisk",
        "keywords": ("mangodisk",),
    },
}


def _ext_tool_exe(key: str) -> Path:
    meta = _EXT_TOOLS.get(str(key))
    if not meta:
        raise ValueError("未知外部工具：{}".format(key))
    base = _tools_root() / meta["dir"]
    if base.is_dir():
        exes = [p for p in base.rglob("*.exe") if p.is_file()]
        for child in exes:
            if any(k in child.name.lower() for k in meta["keywords"]):
                return child
        if exes:
            return exes[0]
    return base / "missing.exe"


def ext_tools_status() -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key, meta in _EXT_TOOLS.items():
        try:
            exe = _ext_tool_exe(key)
            installed = bool(exe.is_file())
            path = str(exe)
        except Exception:
            installed = False
            path = ""
        out[key] = {"name": meta["name"], "installed": installed, "path": path}
    return out


def ext_tool_launch(key: str) -> Dict[str, Any]:
    try:
        exe = _ext_tool_exe(key)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if not exe.is_file():
        return {"ok": False, "error": "外部工具未部署：{}".format(key)}
    try:
        proc = subprocess.Popen(
            [str(exe)], cwd=str(exe.parent),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except Exception as exc:
        return {"ok": False, "error": "启动失败：{}".format(exc)}
    time.sleep(1.0)
    if proc.poll() is not None:
        return {"ok": False, "error": "程序立即退出（代码 {}），可能缺少运行库或需管理员权限".format(
            proc.returncode)}
    return {"ok": True, "message": "{} 已启动（PID {}）".format(_EXT_TOOLS[key]["name"], proc.pid)}


# ==========================================================================
# 七、只读体检：4K 对齐 / 电源计划 / 系统还原 / 开机自启项
# ==========================================================================
def system_health_check() -> Dict[str, Any]:
    from core.collectors import run_ps
    cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "$parts = @(Get-Partition | Where-Object { $_.DriveLetter } | ForEach-Object { "
        "[ordered]@{ letter=[string]$_.DriveLetter; disk=[int]$_.DiskNumber; part=[int]$_.PartitionNumber; "
        "aligned=((( [double]$_.Offset ) % 1048576) -eq 0) } }); "
        "$power = [string](powercfg /getactivescheme); "
        "$restore = @(Get-ComputerRestorePoint | Select-Object -First 5 | ForEach-Object { "
        "[ordered]@{ seq=[int]$_.SequenceNumber; desc=[string]$_.Description; time=[string]$_.CreationTime } }); "
        "$startup = @(); "
        "foreach($k in @('HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run',"
        "'HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run')){ "
        "if(Test-Path $k){ $p = Get-ItemProperty $k; $p.PSObject.Properties | "
        "Where-Object { $_.Name -notmatch '^PS' } | ForEach-Object { "
        "$startup += [ordered]@{ source=$k; name=[string]$_.Name; cmd=[string]$_.Value } } } }; "
        "[ordered]@{ partitions=$parts; power=$power; restore_points=$restore; "
        "restore_point_count=@(Get-ComputerRestorePoint).Count; startup=$startup } "
        "| ConvertTo-Json -Depth 5 -Compress"
    )
    raw = run_ps(cmd, timeout=40)
    if not raw or raw.startswith("[采集失败]"):
        return {"ok": False, "error": "体检采集失败：{}".format(raw or "无输出")}
    try:
        data = json.loads(raw)
    except Exception:
        return {"ok": False, "error": "体检结果解析失败"}
    parts = data.get("partitions") or []
    data["misaligned_partitions"] = [p.get("letter") for p in parts if not p.get("aligned", True)]
    data["ok"] = True
    return data
