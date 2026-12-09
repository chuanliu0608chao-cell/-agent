# -*- coding: utf-8 -*-
"""蓝屏记录与 minidump 解析（只读）。

依赖 MIT 许可的 skelsec/minidump 包；解析失败时退化为“仅列出 dump 文件”。
不读取内存内容、不上传 dump、不删除任何文件。
"""
import glob
import os
import time
from typing import Any, Dict, List

DUMP_DIR = r"C:\Windows\Minidump"
MEMORY_DUMP = r"C:\Windows\MEMORY.DMP"

BUGCHECK_NAMES: Dict[int, Dict[str, str]] = {
    0x0A: {"name": "IRQL_NOT_LESS_OR_EQUAL", "hint": "某个驱动访问了不该访问的内存；常见于网卡、打印或显卡驱动，看 dump 里标红的 .sys 文件"},
    0x1E: {"name": "KMODE_EXCEPTION_NOT_HANDLED", "hint": "内核里冒出没人处理的异常，十有八九是某个驱动不兼容或损坏"},
    0x3B: {"name": "SYSTEM_SERVICE_EXCEPTION", "hint": "系统调用过程出错，多与驱动或显卡相关"},
    0x50: {"name": "PAGE_FAULT_IN_NONPAGED_AREA", "hint": "访问了无效内存页：可能是驱动坏了，也可能是内存条松动/损坏（可拔插清洁或替换）"},
    0x7E: {"name": "SYSTEM_THREAD_EXCEPTION_NOT_HANDLED", "hint": "某个线程异常没人接，重点看参数 1 指向的哪个模块"},
    0x9F: {"name": "DRIVER_POWER_STATE_FAILURE", "hint": "驱动在睡眠/唤醒时出错，常见 USB、网卡、打印机驱动"},
    0xC2: {"name": "BAD_POOL_CALLER", "hint": "驱动错误地申请或释放内存（内存池用法不对）"},
    0xC5: {"name": "DRIVER_CORRUPTED_EXPOOL", "hint": "驱动把系统内存池写坏了，多为越界写"},
    0xD1: {"name": "DRIVER_IRQL_NOT_LESS_OR_EQUAL", "hint": "驱动越界访问了不该碰的内存，多半网卡/显卡/打印驱动没装好或版本冲突（看 dump 标红的 .sys）"},
    0xEF: {"name": "CRITICAL_PROCESS_DIED", "hint": "关键系统进程挂了，可能是系统文件损坏或病毒"},
    0x101: {"name": "CLOCK_WATCHDOG_TIMEOUT", "hint": "CPU 有颗核心卡住超时，多为超频/供电/散热或 BIOS 问题"},
    0x124: {"name": "WHEA_UNCORRECTABLE_ERROR", "hint": "硬件报了不可修复的错误，优先查内存、CPU、供电、散热"},
    0x12B: {"name": "FAULTY_HARDWARE_CORRUPTED_PAGE", "hint": "内存页被硬件损坏，重点查内存条和插槽（拔插清洁或换条）"},
    0x13A: {"name": "KERNEL_MODE_HEAP_CORRUPTION", "hint": "内核堆被写坏，多为驱动越界"},
    0x1A: {"name": "MEMORY_MANAGEMENT", "hint": "内存管理出错，可能是内存条问题或驱动"},
    0x4E: {"name": "PFN_LIST_CORRUPT", "hint": "内存页表被破坏，多为内存条或驱动"},
    0x133: {"name": "DPC_WATCHDOG_VIOLATION", "hint": "某驱动/设备占用 CPU 太久，常见存储、网卡驱动"},
    0x139: {"name": "KERNEL_SECURITY_CHECK_FAILURE", "hint": "内核数据被破坏，多为驱动或恶意程序"},
    0x154: {"name": "UNEXPECTED_STORE_EXCEPTION", "hint": "内存/存储子系统异常，可能是内存条或硬盘"},
}


def _hint(code: int) -> Dict[str, str]:
    info = BUGCHECK_NAMES.get(code)
    if info:
        return info
    return {"name": "UNKNOWN_BUGCHECK", "hint": "未收录的 BugCheck 代码，建议结合事件 1001 参数分析"}


def _module_basename(name: str) -> str:
    text = str(name or "").strip()
    if not text:
        return ""
    return os.path.basename(text.replace("\\", "/")).lower()


def list_dumps() -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    try:
        for path in sorted(glob.glob(os.path.join(DUMP_DIR, "*.dmp")))[-12:]:
            stat = os.stat(path)
            items.append({
"format": "minidump",
        "path": path,
                "name": os.path.basename(path),
                "size_mb": round(stat.st_size / 1048576, 1),
                "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime)),
                "kind": "minidump",
            })
    except Exception as exc:
        return [{"error": "读取 Minidump 目录失败：{}".format(exc)}]
    if os.path.exists(MEMORY_DUMP):
        try:
            stat = os.stat(MEMORY_DUMP)
            items.append({
                "path": MEMORY_DUMP,
                "name": "MEMORY.DMP",
                "size_mb": round(stat.st_size / 1048576, 1),
                "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime)),
                "kind": "memory",
            })
        except Exception:
            pass
    return items


def _pagedump_header(path: str) -> Dict[str, Any]:
    """解析 Windows 的 PAGE/DU64 头，取 BugCheckCode 与四个参数。

    分页转储没有模块列表，这里只给代码与参数；模块名仍需 WinDbg。
    """
    import struct
    with open(path, "rb") as f:
        head = f.read(0x60)
    valid = head[4:8]
    if valid == b"DU64":
        code = struct.unpack_from("<I", head, 0x38)[0]
        params = [struct.unpack_from("<Q", head, 0x40 + i * 8)[0] for i in range(4)]
    else:
        code = struct.unpack_from("<I", head, 0x28)[0]
        params = [struct.unpack_from("<I", head, 0x30 + i * 4)[0] for i in range(4)]
    return {
        "code": int(code),
        "params": [int(x) for x in params],
        "valid": valid.decode("latin-1", errors="replace"),
    }


def analyze_dump(path: str, module_limit: int = 400) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {"ok": False, "error": "文件不存在：{}".format(path)}
    try:
        with open(path, "rb") as handle:
            signature = handle.read(4)
    except Exception as exc:
        return {"ok": False, "error": "读取 dump 失败：{}".format(exc), "path": path}

    if signature == b"PAGE":
        try:
            header = _pagedump_header(path)
        except Exception as exc:
            return {"ok": False, "error": "解析分页转储失败：{}".format(exc), "path": path}
        info = _hint(header["code"])
        return {
            "ok": True,
            "path": path,
            "name": os.path.basename(path),
            "format": "pagedump",
            "format_note": "分页转储（{}），无法读取模块列表".format(header["valid"]),
            "bugcheck": "0x{:08X}".format(header["code"]),
            "bugcheck_name": info["name"],
            "hint": info["hint"],
            "params": ["0x{:X}".format(x) for x in header["params"]],
            "suspects": [],
            "modules_total": 0,
            "os": "",
            "build": 0,
        }

    if signature != b"MDMP":
        return {"ok": False, "error": "未知 dump 头：{}".format(signature), "path": path}

    try:
        from minidump.minidumpfile import MinidumpFile
    except Exception as exc:
        return {"ok": False, "error": "未安装 minidump 解析库：{}".format(exc)}

    try:
        mf = MinidumpFile.parse(path)
    except Exception as exc:
        return {"ok": False, "error": "解析 dump 失败：{}".format(exc), "path": path}

    code = 0
    params: List[int] = []
    try:
        record = mf.exception.exception_records[0].ExceptionRecord
        code = int(getattr(record, "ExceptionCode_raw", 0) or 0)
        params = [int(x) for x in (getattr(record, "ExceptionInformation", None) or [])][:4]
    except Exception:
        pass

    modules = []
    try:
        for module in (getattr(getattr(mf, "modules", None), "modules", None) or [])[:module_limit]:
            base = int(getattr(module, "baseaddress", 0) or 0)
            size = int(getattr(module, "size", 0) or 0)
            modules.append({
                "name": _module_basename(getattr(module, "name", "")),
                "raw": str(getattr(module, "name", "") or ""),
                "base": base,
                "size": size,
            })
    except Exception:
        modules = []

    suspects: List[str] = []
    for addr in params[1:]:
        if addr < 0x10000:
            continue
        for module in modules:
            if module["base"] <= addr < module["base"] + module["size"]:
                if module["name"] and module["name"] not in suspects:
                    suspects.append(module["name"])
                break

    os_info = ""
    build = 0
    try:
        sysinfo = getattr(mf, "sysinfo", None)
        build = int(getattr(sysinfo, "BuildNumber", 0) or 0)
        os_info = str(getattr(sysinfo, "OperatingSystem", "") or "")
    except Exception:
        pass

    info = _hint(code)
    return {
        "ok": True,
        "path": path,
        "name": os.path.basename(path),
        "bugcheck": "0x{:08X}".format(code),
        "bugcheck_name": info["name"],
        "hint": info["hint"],
        "params": ["0x{:X}".format(x) for x in params],
        "suspects": suspects,
        "modules_total": len(modules),
        "os": os_info,
        "build": build,
    }


def scan(limit: int = 4) -> Dict[str, Any]:
    started = time.time()
    dumps = list_dumps()
    error = ""
    if dumps and dumps[0].get("error"):
        error = dumps[0]["error"]
        dumps = []

    analyzed: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    for item in dumps[:limit]:
        if item.get("kind") != "minidump":
            continue
        result = analyze_dump(item["path"])
        if result.get("ok"):
            analyzed.append(result)
        else:
            failed.append({"name": item.get("name"), "error": result.get("error")})

    suspects: List[str] = []
    for item in analyzed:
        for name in item.get("suspects") or []:
            if name not in suspects:
                suspects.append(name)

    return {
        "ok": True,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "dump_dir": DUMP_DIR,
        "dumps": dumps,
        "analyzed": analyzed,
        "failed": failed,
        "suspects": suspects[:10],
        "error": error,
        "elapsed_ms": int((time.time() - started) * 1000),
    }