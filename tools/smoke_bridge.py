# -*- coding: utf-8 -*-
"""Bridge 冒烟脚本：在临时 LOCALAPPDATA 下验证扫描/经验/自学习接口的形状。

只在开发期手动运行：py tools/smoke_bridge.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

sandbox = Path(tempfile.mkdtemp(prefix="pa_smoke_"))
os.environ["LOCALAPPDATA"] = str(sandbox)

from web_api.bridge import Bridge  # noqa: E402


def show(name, payload):
    if isinstance(payload, dict):
        print("{:<28} ok={} keys={}".format(name, payload.get("ok"), sorted(payload.keys())))
    else:
        print("{:<28} {}".format(name, type(payload)))
    return payload


def main() -> int:
    api = Bridge()
    failures = []

    boot = api.get_bootstrap()
    nav_keys = [item["key"] for group in boot["nav"] for item in group["items"]]
    print("bootstrap nav:", nav_keys)
    if "scan_studio" not in nav_keys or "experience" not in nav_keys:
        failures.append("导航缺少 scan_studio / experience")

    show("scan_config", api.scan_config())
    show("scan_devices", api.scan_devices())
    show("scan_diagnostics", api.scan_diagnostics())
    show("scan_folder_info", api.scan_folder_info())
    show("experience_stats", api.experience_stats())
    show("experience_list", api.experience_list())

    created = api.experience_create({
        "symptom": "共享打印机 0x0000011b 无法连接",
        "error_code": "0x0000011b",
        "printer": {"name": "前台打印机", "model": "HP M427fdw"},
        "layers": [{"name": "D-共享链路", "verdict": "FAIL", "detail": "RPC 未启用"}],
        "root_cause": "缺少 RPC over TCP 补丁",
        "resolution_note": "安装补丁并重启",
        "status": "resolved",
    })
    show("experience_create", created)
    case_id = (created.get("case") or {}).get("id", "")

    show("experience_feedback", api.experience_feedback(case_id, True))
    show("experience_update", api.experience_update(case_id, {"status": "resolved"}))
    show("learning_candidates", api.learning_candidates())
    show("learning_rules", api.learning_rules())
    show("learning_evolve", api.learning_evolve())
    show("learning_versions", api.learning_versions())
    show("experience_export", api.experience_export(True))
    show("knowledge_list", api.knowledge_list())
    show("knowledge_search", api.knowledge_search("0x0000011b"))

    second = api.experience_create({
        "symptom": "共享打印机 0x0000011b 无法连接（第二台）",
        "error_code": "0x0000011b",
        "layers": [{"name": "D-共享链路", "verdict": "FAIL", "detail": "RPC 未启用"}],
        "root_cause": "缺少 RPC over TCP 补丁",
        "status": "resolved",
        "dedupe": False,
    })
    print("second case id:", (second.get("case") or {}).get("id"))
    cands = api.learning_candidates(1, 0.0)
    print("candidates:", [(c["id"], c["support"], c["confidence"]) for c in cands["items"]])
    if cands["items"]:
        adopted = api.learning_adopt(cands["items"][0])
        show("learning_adopt", adopted)
        learned = api.knowledge_list()
        print("learned entries in KB:", learned["stats"].get("learned"))
        if not learned["stats"].get("learned"):
            failures.append("采纳后知识库没有自学习条目")
        rules = api.learning_rules()
        if rules["rules"]:
            rid = rules["rules"][0]["id"]
            show("learning_toggle", api.learning_toggle(rid, False))
            show("learning_delete", api.learning_delete(rid))

    api.experience_delete(case_id)

    overview = api.machine_overview(True)
    show("machine_overview", overview)
    hardware = overview.get("hardware") or {}
    network = overview.get("network") or {}
    print("  hardware:", (hardware.get("os") or {}).get("caption"),
          "cpus", len(hardware.get("cpu") or []),
          "volumes", len(hardware.get("volumes") or []))
    print("  network:", len(network.get("adapters") or []), "adapters",
          len(network.get("neighbors") or []), "neighbors")
    if not overview.get("ok"):
        failures.append("machine_overview 未返回 ok")

    metrics_payload = api.machine_metrics()
    show("machine_metrics", metrics_payload)
    if not metrics_payload.get("ok"):
        failures.append("machine_metrics 未返回 ok")

    import socket as _socket
    probe = _socket.socket()
    probe.bind(("127.0.0.1", 0))
    fs_port = probe.getsockname()[1]
    probe.close()
    fs_start = api.file_server_start(fs_port, "", "", False)
    show("file_server_start", fs_start)
    if not fs_start.get("ok"):
        failures.append("file_server_start 未返回 ok")
    fs_status = api.file_server_status()
    show("file_server_status", fs_status)
    if not fs_status.get("running"):
        failures.append("file_server_status 未显示运行中")
    show("file_server_stop", api.file_server_stop())

    probe = _socket.socket()
    probe.bind(("127.0.0.1", 0))
    raw_port = probe.getsockname()[1]
    probe.close()
    raw_start = api.raw_start(raw_port, "", "raw")
    show("raw_start", raw_start)
    if not raw_start.get("ok"):
        failures.append("raw_start 未返回 ok")
    raw_status = api.raw_status()
    show("raw_status", raw_status)
    if not raw_status.get("running"):
        failures.append("raw_status 未显示运行中")
    drivers = api.print_client_drivers()
    show("print_client_drivers", drivers)
    if not drivers.get("ok"):
        failures.append("print_client_drivers 未返回 ok")
    show("raw_stop", api.raw_stop())

    if failures:
        print("\nFAILED:")
        for item in failures:
            print(" -", item)
        return 1
    print("\nOK: bridge smoke passed, sandbox =", sandbox)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
