# -*- coding: utf-8 -*-
"""多机批量诊断：并发采集 + 健康评分 + 汇总报告。"""
from __future__ import annotations

import json
import time
from typing import Any, Dict, List
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.remote_core import (
    check_host, run_diagnosis_remote, run_asset_inventory,
    run_service_list, run_process_list, run_disk_health,
    winrm_available,
)


def health_score(data: Dict[str, Any]) -> int:
    """根据诊断数据计算 0-100 健康分。"""
    score = 100
    spooler = data.get("spooler") or {}
    if spooler.get("status") != "Running":
        score -= 30
    printers = data.get("printers") or []
    if isinstance(printers, str):
        try:
            printers = json.loads(printers)
        except Exception:
            printers = []
    for p in printers:
        if not isinstance(p, dict):
            continue
        if p.get("Default") and p.get("Status") not in ("Idle", "Printing"):
            score -= 5
    jobs = data.get("jobs") or []
    if isinstance(jobs, str):
        try:
            jobs = json.loads(jobs)
        except Exception:
            jobs = []
    if len(jobs) > 10:
        score -= 10
    drivers = data.get("drivers") or []
    if isinstance(drivers, str):
        try:
            drivers = json.loads(drivers)
        except Exception:
            drivers = []
    return max(0, min(100, score))


def batch_diagnosis(
    hosts: List[Dict[str, str]],
    parallel: int = 5,
) -> Dict[str, Any]:
    """批量诊断多台机器。

    hosts: [{"host": "192.168.1.10", "user": "admin", "password": "...", ...}, ...]
    """
    if not winrm_available():
        return {"ok": False, "error": "pywinrm 未安装"}
    results: List[Dict[str, Any]] = []
    errors: List[str] = []

    def _one(host_info: Dict[str, str]) -> Dict[str, Any]:
        host = host_info.get("host", "").strip()
        user = host_info.get("user", "")
        pwd = host_info.get("password", "")
        port = int(host_info.get("port") or 5985)
        if not host:
            return {"host": "", "ok": False, "score": 0, "error": "empty host"}
        check = check_host(host, user, pwd, port)
        if not check.get("ok") or not check.get("details"):
            return {**check, "score": 0}
        diag = run_diagnosis_remote(host, user, pwd, port=port)
        if not diag.get("ok"):
            # 主机已连通，仅诊断失败：仍计为 reachable
            return {**check, "reachable": True,
                    "diagnosis_ok": False, "diagnosis_error": diag.get("error")}
        score = health_score(diag.get("data") or {})
        return {
            "host": host,
            "ok": True,
            "reachable": True,
            "score": score,
            "diagnosis": diag.get("data"),
        }

    started = time.time()
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        futures = {pool.submit(_one, h): h.get("host", "?") for h in hosts}
        for f in as_completed(futures):
            try:
                results.append(f.result())
            except Exception as exc:
                errors.append(f"{futures[f]}: {exc}")
    elapsed = time.time() - started
    results.sort(key=lambda r: r.get("score", 0))
    return {
        "ok": True,
        "total": len(hosts),
        "reachable": sum(1 for r in results if r.get("reachable")),
        "results": results,
        "errors": errors,
        "elapsed_s": round(elapsed, 1),
    }


def batch_asset(hosts: List[Dict[str, str]], parallel: int = 5) -> Dict[str, Any]:
    """批量采集资产信息。"""
    if not winrm_available():
        return {"ok": False, "error": "pywinrm 未安装"}
    results = []
    def _one(hi):
        host = str(hi.get("host", "")).strip()
        if not host:
            return {"host": "", "ok": False, "error": "empty host"}
        check = check_host(host, hi.get("user", ""), hi.get("password", ""))
        if not check.get("ok"):
            return {**check, "asset_ok": False}
        asset = run_asset_inventory(host, hi.get("user", ""), hi.get("password", ""),
                                    port=int(hi.get("port") or 5985))
        return {**check, "asset": asset.get("data") if asset.get("ok") else None}
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        futures = {pool.submit(_one, h): h.get("host", "?") for h in hosts}
        for f in as_completed(futures):
            try:
                results.append(f.result())
            except Exception:
                pass
    return {"ok": True, "total": len(hosts), "results": results}


def export_assets_csv(results: List[Dict[str, Any]]) -> str:
    """将资产清单导出为 CSV。"""
    lines = ["Computer,OS,CPU,Cores,RAM_GB,Disks,Volumes,Software_Count"]
    for r in results:
        if not r.get("ok"):
            continue
        data = r.get("asset") or {}
        os_info = data.get("os") or {}
        comp = data.get("computer") or {}
        cpu = data.get("cpu") or {}
        disks = data.get("disks") or []
        vols = data.get("volumes") or []
        lines.append(f'{r.get("host","?")},{os_info.get("name","?")},{cpu.get("name","?")},'
                     f'{cpu.get("cores",0)},{comp.get("total_ram_gb",0)},{len(disks)},{len(vols)},{data.get("software_count",0)}')
    return "\n".join(lines)
