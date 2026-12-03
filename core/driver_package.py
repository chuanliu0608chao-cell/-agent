# -*- coding: utf-8 -*-
"""驱动包导出/导入（L1 受限）。

边界：
- 导出只处理当前打印机用到的 OEM 驱动（pnputil Published Name = oemXX.inf）；
- 内置驱动（无 oem 映射）只提示、不导出；
- 导入必须校验清单、相对路径与签名，逐包执行；
- 本模块只做只读采集与清单处理，提权命令由 core.toolbox 生成、Helper 执行。
"""
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.collectors import run_ps

MANIFEST_NAME = "manifest.json"
PACKAGE_VERSION = 1
OEM_INF_RE = re.compile(r"^oem\d+\.inf$", re.IGNORECASE)
SAFE_REL_RE = re.compile(r"^[^\\/:*?\"<>|]+\\[^\\/:*?\"<>|]+$")

BLOCK_KEYS = {
    "published name": "published",
    "original name": "original",
    "provider name": "provider",
    "class name": "class_name",
    "driver version": "version",
    "signer name": "signer",
}

_STATE_SCRIPT = (
    "$out=[ordered]@{"
    "printers=@(Get-Printer -ErrorAction SilentlyContinue | Select-Object Name,DriverName,PortName);"
    "drivers=@(Get-PrinterDriver -ErrorAction SilentlyContinue | Select-Object Name,InfPath,Manufacturer,PrinterEnvironment)};"
    "$out | ConvertTo-Json -Depth 4 -Compress"
)


def parse_enum_drivers(text: str) -> List[Dict[str, str]]:
    """把 pnputil /enum-drivers 的文本块解析成结构化列表。"""
    drivers: List[Dict[str, str]] = []
    current: Dict[str, str] = {}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            if current.get("published"):
                drivers.append(current)
                current = {}
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        field = BLOCK_KEYS.get(key.strip().lower())
        if not field:
            continue
        if field == "published" and current.get("published"):
            drivers.append(current)
            current = {}
        current[field] = value.strip()
    if current.get("published"):
        drivers.append(current)
    return drivers


def collect_related_drivers() -> Dict[str, Any]:
    """只读采集：当前打印机用到的驱动，并映射到 pnputil 的 oemXX.inf。"""
    raw = run_ps(_STATE_SCRIPT, timeout=30)
    try:
        data = json.loads(raw) if raw and not raw.startswith("[采集失败]") else {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        return {"ok": False, "error": "无法读取打印机/驱动信息", "items": []}

    printers = [p for p in (data.get("printers") or []) if isinstance(p, dict)]
    drivers = [d for d in (data.get("drivers") or []) if isinstance(d, dict)]
    used = {str(p.get("DriverName") or "").strip() for p in printers}
    used.discard("")

    enum_raw = run_ps("pnputil.exe /enum-drivers", timeout=30)
    enum = parse_enum_drivers(enum_raw)
    by_original = {str(d.get("original") or "").lower(): d for d in enum}

    items: List[Dict[str, Any]] = []
    for driver in drivers:
        name = str(driver.get("Name") or "").strip()
        if not name:
            continue
        if used and name not in used:
            continue
        inf_path = str(driver.get("InfPath") or "").strip()
        original = Path(inf_path).name.lower() if inf_path else ""
        match = by_original.get(original) if original else None
        items.append({
            "driver": name,
            "manufacturer": str(driver.get("Manufacturer") or ""),
            "environment": str(driver.get("PrinterEnvironment") or ""),
            "inf_path": inf_path,
            "original": original,
            "published": str((match or {}).get("published") or ""),
            "provider": str((match or {}).get("provider") or driver.get("Manufacturer") or ""),
            "version": str((match or {}).get("version") or ""),
            "signer": str((match or {}).get("signer") or ""),
            "exportable": bool(match),
            "builtin": not bool(match),
        })

    return {"ok": True, "items": items, "printers": printers,
            "enum_count": len(enum), "error": ""}


def build_manifest(items: List[Dict[str, Any]], printers: List[Dict[str, Any]],
                   source_host: str = "") -> Dict[str, Any]:
    exportable = [i for i in items if i.get("exportable") and i.get("published")]
    return {
        "package_version": PACKAGE_VERSION,
        "created_at": source_host,
        "scope": "current_printers",
        "drivers": [
            {
                "driver": i.get("driver"),
                "published": i.get("published"),
                "original": i.get("original"),
                "inf_rel": "{}\\{}".format(i.get("published") or "", i.get("original") or ""),
                "provider": i.get("provider"),
                "version": i.get("version"),
                "signer": i.get("signer"),
                "environment": i.get("environment"),
            }
            for i in exportable
        ],
        "printers": [
            {"Name": p.get("Name"), "DriverName": p.get("DriverName"),
             "PortName": p.get("PortName")}
            for p in printers if isinstance(p, dict)
        ],
    }


def write_package(zip_path: Any, manifest: Dict[str, Any],
                  export_dir: Any) -> Dict[str, Any]:
    """把 Helper 导出的驱动目录与清单打成 zip（普通权限即可）。"""
    target = Path(zip_path)
    source = Path(export_dir)
    if not source.is_dir():
        return {"ok": False, "error": "导出目录不存在：{}".format(source)}
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(source.rglob("*")):
                if path.is_file():
                    zf.write(path, path.relative_to(source))
            zf.writestr(MANIFEST_NAME,
                        json.dumps(manifest, ensure_ascii=False, indent=2))
    except Exception as exc:
        return {"ok": False, "error": "打包失败：{}".format(exc)}
    return {"ok": True, "path": str(target),
            "size": target.stat().st_size if target.exists() else 0}


def inspect_package(zip_path: Any) -> Dict[str, Any]:
    """读取包内清单并做结构校验，不执行任何安装。"""
    target = Path(zip_path)
    if not target.is_file():
        return {"ok": False, "error": "驱动包不存在：{}".format(target)}
    try:
        with zipfile.ZipFile(target) as zf:
            names = zf.namelist()
            manifest = json.loads(zf.read(MANIFEST_NAME).decode("utf-8"))
    except KeyError:
        return {"ok": False, "error": "包内缺少 {}".format(MANIFEST_NAME)}
    except Exception as exc:
        return {"ok": False, "error": "读取驱动包失败：{}".format(exc)}

    drivers = manifest.get("drivers") or []
    entries = []
    for driver in drivers:
        if not isinstance(driver, dict):
            continue
        published = str(driver.get("published") or "")
        inf_rel = str(driver.get("inf_rel") or "")
        if inf_rel:
            inf_files = [n for n in names
                         if n.replace("/", "\\").lower() == inf_rel.lower()]
        else:
            inf_files = [n for n in names if n.lower().endswith(".inf")
                         and Path(n).name.lower() == published.lower()]
        entries.append({
            "driver": driver.get("driver", ""),
            "published": published,
            "provider": driver.get("provider", ""),
            "version": driver.get("version", ""),
            "signer": driver.get("signer", ""),
            "found": bool(inf_files),
            "inf_rel": inf_files[0] if inf_files else "",
        })
    return {"ok": True, "path": str(target), "manifest": manifest,
            "entries": entries, "file_count": len(names),
            "size": target.stat().st_size}


def validate_import(entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """导入前校验：只允许 oemXX.inf，路径必须在包内且无穿越。"""
    valid, invalid = [], []
    for entry in entries or []:
        published = str(entry.get("published") or "")
        rel = str(entry.get("inf_rel") or "")
        if not OEM_INF_RE.match(published):
            invalid.append({"published": published, "reason": "发布名称不合法"})
            continue
        if not rel or ".." in rel or rel.startswith(("/", "\\")):
            invalid.append({"published": published, "reason": "包内路径不合法"})
            continue
        valid.append(entry)
    return {"ok": bool(valid), "valid": valid, "invalid": invalid}

def extract_package(zip_path: Any, target: Any) -> Dict[str, Any]:
    """安全解压：拒绝越界路径，返回解压目录。"""
    source = Path(zip_path)
    base = Path(target).resolve()
    if not source.is_file():
        return {"ok": False, "error": "驱动包不存在"}
    base.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(source) as zf:
            for name in zf.namelist():
                resolved = (base / name).resolve()
                if not str(resolved).startswith(str(base)):
                    return {"ok": False, "error": "包内路径越界：{}".format(name)}
            zf.extractall(base)
    except Exception as exc:
        return {"ok": False, "error": "解压失败：{}".format(exc)}
    return {"ok": True, "dir": str(base)}


def verify_signatures(extract_dir: Any) -> Dict[str, Any]:
    """检查解压目录内所有 .cat 的 Authenticode 状态（只读）。"""
    base = str(extract_dir or "").strip()
    if not base:
        return {"ok": False, "error": "缺少解压目录"}
    script = (
        "$s = Get-ChildItem -Path {base} -Filter *.cat -Recurse -ErrorAction SilentlyContinue "
        "| ForEach-Object {{ (Get-AuthenticodeSignature -FilePath $_.FullName).Status }} "
        "| Sort-Object -Unique; $s -join ','"
    ).format(base="'" + base.replace("'", "''") + "'")
    raw = run_ps(script, timeout=60)
    statuses = [s.strip() for s in str(raw or "").split(",") if s.strip()]
    bad = [s for s in statuses if s.lower() in ("invalid", "hashmismatch", "notsupported")]
    return {"ok": not bad, "statuses": statuses, "bad": bad,
            "error": "签名校验失败：{}".format(", ".join(bad)) if bad else ""}