# -*- coding: utf-8 -*-
"""运行环境体检：一次调用给出「这台机器能不能正常用」的全部结论。

U 盘便携版的真实痛点不是功能缺失，而是用户换机后不知道程序处于什么状态：
数据落在哪、配置跟没跟着走、AI 能不能连、打印服务在不在。首页据此展示
状态卡片，避免"打开一片空白 + 对话报错"的黑盒体验。

设计约束：
- 任何一项探测失败都不能抛异常，统一降级成 status=bad/warn + 可执行的建议；
- 打印相关要起 PowerShell，稍慢，故带 10 秒进程内缓存；
- 只读：不写配置、不改注册表、不启动服务。
"""
from __future__ import annotations

import json
import os
import platform
import socket
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import CONFIG_FILE, get_ai_config
from core import paths
from version import APP_BUILD, APP_NAME, APP_VERSION

_CACHE: Dict[str, Any] = {"at": 0.0, "data": None}
CACHE_SECONDS = 10.0


# --------------------------------------------------------------------------
# 单项探测
# --------------------------------------------------------------------------

def _is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _machine() -> Dict[str, Any]:
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    return {
        "hostname": socket.gethostname(),
        "user": user,
        "os_name": platform.system(),
        "os_version": platform.version(),
        "os_release": platform.release(),
        "arch": platform.machine(),
        "admin": _is_admin(),
    }


def _host_history(root: Path, portable: bool) -> Dict[str, Any]:
    """U 盘换机检测：把用过的主机记在便携目录里。

    只做"这台电脑是不是第一次用这个 U 盘"的判断，不联网、不上报：
    记录文件就是便携目录下的 hosts.json，随 U 盘走，删掉也无副作用。
    """
    result = {"tracked": False, "new_host": False, "fresh_volume": False,
              "known_hosts": 0, "current": ""}
    if not portable:
        return result
    host = ""
    try:
        host = socket.gethostname()
    except Exception:
        host = ""
    if not host:
        return result
    result["tracked"] = True
    result["current"] = host
    path = Path(root) / "hosts.json"
    seen: Dict[str, Any] = {}
    try:
        if path.is_file():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                seen = {str(k): v for k, v in loaded.items()}
    except Exception:
        seen = {}
    result["known_hosts"] = len(seen)
    if host in seen:
        return result
    result["new_host"] = bool(seen)
    result["fresh_volume"] = not seen
    seen[host] = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        path.write_text(json.dumps(seen, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    result["known_hosts"] = len(seen)
    return result


def _data() -> Dict[str, Any]:
    info = dict(paths.resolve())
    root = Path(info["root"])
    writable = False
    try:
        probe = root / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        writable = True
    except Exception:
        writable = False
    portable = info.get("mode") == "portable" and not info.get("fallback")
    info.update({
        "writable": writable,
        "config_path": str(CONFIG_FILE),
        "config_exists": Path(CONFIG_FILE).is_file(),
        "portable_home": paths.portable_home(),
        "hosts": _host_history(root, portable),
    })
    return info


def _webview2() -> Dict[str, Any]:
    try:
        import webview2_check as wv
        info = wv.status()
        return {"available": bool(info.get("available")),
                "detail": info.get("detail") or "",
                "dir": info.get("dir") or ""}
    except Exception as exc:
        return {"available": False, "detail": "运行时检测失败：{}".format(exc), "dir": ""}


def _ollama_reachable(url: str, timeout: float = 1.5) -> tuple:
    """本地 Ollama 是否可用：返回 (ok, 已装模型列表或错误)。"""
    base = str(url or "http://localhost:11434").rstrip("/")
    try:
        with urllib.request.urlopen(base + "/api/tags", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        models = [str(m.get("name") or "") for m in data.get("models") or []]
        return True, models
    except Exception as exc:
        return False, str(exc)


def _desk_cover(mode: str, message: str, model: str = "") -> Dict[str, Any]:
    """模型不可用时对话仍可用。ready 为真，避免把整台电脑挡在设置页外面。"""
    return {
        "mode": mode,
        "effective": "desk",
        "model": model,
        "base_url": "",
        "has_key": False,
        "ready": True,
        "fallback": True,
        "message": message,
        "hint": "直接在对话里说事。云端 Key 和 Ollama 都是可选的。",
    }


def _ai() -> Dict[str, Any]:
    cfg = get_ai_config() or {}
    mode = str(cfg.get("mode") or "offline")
    if mode == "desk":
        return {
            "mode": mode,
            "effective": "desk",
            "model": "本机单机",
            "base_url": "",
            "has_key": False,
            "ready": True,
            "fallback": False,
            "message": "本机单机，不需要 API Key",
            "hint": "",
        }
    if mode == "cloud":
        has_key = bool(cfg.get("api_key"))
        model = str(cfg.get("model") or "")
        if not has_key:
            covered = _desk_cover(mode, "这台电脑没有可用的 API Key，对话走本机单机", model)
            covered["base_url"] = str(cfg.get("base_url") or "")
            return covered
        return {
            "mode": mode,
            "effective": "cloud",
            "model": model,
            "base_url": str(cfg.get("base_url") or ""),
            "has_key": has_key,
            "ready": True,
            "fallback": False,
            "message": "云端 API 已配置",
            "hint": "",
        }
    url = str(cfg.get("ollama_url") or "http://localhost:11434")
    model = str(cfg.get("ollama_model") or "llama3.2")
    ok, detail = _ollama_reachable(url)
    if ok:
        models = detail if isinstance(detail, list) else []
        installed = any(str(m).split(":")[0] == model.split(":")[0] for m in models)
        if installed:
            return {
                "mode": mode,
                "effective": "offline",
                "model": model,
                "base_url": "",
                "ollama_url": url,
                "has_key": False,
                "ready": True,
                "fallback": False,
                "models": models,
                "message": "本地 Ollama 可用，已装 {}".format(model),
                "hint": "",
            }
        return _desk_cover(mode, "Ollama 在运行，但没找到模型 {}，对话走本机单机".format(model), model)
    return _desk_cover(mode, "本机没有可用的 Ollama，对话走本机单机", model)


def _print() -> Dict[str, Any]:
    """打印子系统：Spooler 状态 + 打印机数 + 卡住作业数（只读）。"""
    result: Dict[str, Any] = {"spooler": "", "start": "", "spool_files": 0,
                              "printers": 0, "jobs": 0, "ok": False}
    if os.name != "nt":
        return result
    try:
        from core.toolbox import spooler
        sp = spooler() or {}
        result["spooler"] = str(sp.get("status") or "")
        result["start"] = str(sp.get("start") or "")
        try:
            result["spool_files"] = int(sp.get("spool_files") or 0)
        except Exception:
            result["spool_files"] = 0
        result["ok"] = result["spooler"].lower() == "running"
    except Exception:
        pass
    try:
        from core.toolbox import printers
        result["printers"] = len(printers() or [])
    except Exception:
        pass
    try:
        from core.toolbox import jobs
        result["jobs"] = len(jobs() or [])
    except Exception:
        pass
    return result


# --------------------------------------------------------------------------
# 结论
# --------------------------------------------------------------------------

def _checks(data: Dict[str, Any], wv: Dict[str, Any], ai: Dict[str, Any],
            pr: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []

    if data["mode"] == "portable" and not data["fallback"]:
        checks.append({
            "key": "portable", "label": "便携模式",
            "status": "ok" if data["writable"] else "bad",
            "detail": ("数据在程序目录（换机跟着走）：{}".format(data["root"])
                       if data["writable"] else "程序目录不可写（U 盘写保护？）"),
            "fix_hint": "" if data["writable"] else "取消 U 盘写保护，或把程序拷到可写目录",
        })
    elif data["mode"] == "local":
        checks.append({
            "key": "portable", "label": "本机模式",
            "status": "warn" if data["fallback"] else "ok",
            "detail": ("便携目录不可写，已回落本机：{}".format(data["root"])
                       if data["fallback"] else "数据在本机：{}".format(data["root"])),
            "fix_hint": "换机使用请把整个程序文件夹拷走，数据才会跟随",
        })

    checks.append({
        "key": "webview2", "label": "WebView2 运行时",
        "status": "ok" if wv["available"] else "bad",
        "detail": wv["detail"] or ("已就绪" if wv["available"] else "未检测到运行时"),
        "fix_hint": "" if wv["available"] else "Win7 需 109 固定版；Win10/11 装 Evergreen 运行时",
    })

    if ai.get("effective") == "desk":
        where = "本机单机"
    elif ai.get("mode") == "cloud":
        where = "云端"
    else:
        where = "本地"
    checks.append({
        "key": "ai", "label": "AI 引擎",
        "status": "ok" if ai["ready"] else "bad",
        "detail": "{} · {}".format(where, ai["message"]),
        "fix_hint": ai.get("hint") or "",
        "route": "/settings",
    })

    checks.append({
        "key": "spooler", "label": "打印服务",
        "status": "ok" if pr["ok"] else "bad",
        "detail": "{} · 打印机 {} 台 · 待处理 {} 个".format(
            pr["spooler"] or "未知", pr["printers"], pr["jobs"]),
        "fix_hint": "" if pr["ok"] else "到「能力中心 → 修复」一键重启 Print Spooler",
        "route": "/capabilities/diagnose",
    })
    return checks


def check(force: bool = False) -> Dict[str, Any]:
    """返回整机环境快照；10 秒内重复调用直接复用缓存。"""
    now = time.time()
    if not force and _CACHE["data"] and now - _CACHE["at"] < CACHE_SECONDS:
        return _CACHE["data"]

    data = _data()
    wv = _webview2()
    ai = _ai()
    pr = _print()
    checks = _checks(data, wv, ai, pr)

    payload: Dict[str, Any] = {
        "ok": True,
        "app": {"name": APP_NAME, "version": APP_VERSION, "build": APP_BUILD,
                "frozen": bool(getattr(__import__("sys"), "frozen", False))},
        "machine": _machine(),
        "data": data,
        "webview2": wv,
        "ai": ai,
        "print": pr,
        "checks": checks,
        "ready": all(c["status"] == "ok" for c in checks),
        "blocking": [c["key"] for c in checks if c["status"] == "bad"],
        "at": int(now),
    }
    _CACHE.update({"at": now, "data": payload})
    return payload


def clear_cache() -> None:
    _CACHE.update({"at": 0.0, "data": None})