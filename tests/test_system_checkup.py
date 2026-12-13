"""system_checkup 纯逻辑与采集解析测试（mock run_ps，不访问真实系统）。"""
import json

import core.system_checkup as sc
import core.checkup_collect as cc  # 采集实现在子模块，打桩要落在该模块上


def _patch_json(monkeypatch, payload):
    monkeypatch.setattr(cc, "_json", lambda *a, **k: payload)


def test_group_events_groups_and_limits_samples():
    events = [
        {"provider": "Disk", "id": 7, "level": "错误", "time": "2026-01-01 10:00:00", "message": "bad block A"},
        {"provider": "Disk", "id": 7, "level": "错误", "time": "2026-01-02 10:00:00", "message": "bad block A"},  # dup sample
        {"provider": "Disk", "id": 7, "level": "错误", "time": "2026-01-03 10:00:00", "message": "bad block B"},
        {"provider": "Service Control Manager", "id": 7034, "level": "错误", "time": "2026-01-01 09:00:00", "message": "svc stop"},
    ]
    groups = sc.group_events(events)
    assert len(groups) == 2
    disk = next(g for g in groups if g["id"] == 7)
    assert disk["count"] == 3
    assert disk["last"] == "2026-01-03 10:00:00"
    assert disk["label"] == "磁盘坏块"
    assert disk["samples"] == ["bad block A", "bad block B"]


def test_group_events_respects_limit():
    events = [{"provider": f"P{i}", "id": i, "time": f"2026-01-01 00:00:{i:02d}", "message": "m"} for i in range(20)]
    assert len(sc.group_events(events, limit=5)) == 5


def test_assess_spooler_and_ports_basic():
    ports = {"listening": [{"port": 445, "address": "0.0.0.0", "pid": 4, "process": "System"},
                           {"port": 135, "address": "0.0.0.0", "pid": 900, "process": "svchost"}],
             "total": 10, "time_wait": 2}
    services = [{"name": "Spooler", "status": "Running", "start": "Automatic",
                 "deps": [{"name": "RPCSS", "status": "Running"}]}]
    checks = sc.assess(ports, services, [])
    by = {c["name"]: c for c in checks}
    assert by["Print Spooler 服务"]["status"] == "PASS"
    assert by["Spooler 依赖服务"]["status"] == "PASS"
    assert by["共享端口 445"]["status"] == "PASS"
    assert by["RPC 端口 135"]["status"] == "PASS"
    assert by["RAW 打印端口 9100"]["status"] == "WARN"
    assert by["蓝屏/异常重启"]["status"] == "PASS"
    assert by["服务失败事件"]["status"] == "PASS"


def test_assess_spooler_stopped_and_missing_ports():
    ports = {"listening": [], "total": 0, "time_wait": 0}
    services = [{"name": "Spooler", "status": "Stopped", "start": "Manual", "deps": []}]
    checks = sc.assess(ports, services, [])
    by = {c["name"]: c for c in checks}
    assert by["Print Spooler 服务"]["status"] == "FAIL"
    assert by["Print Spooler 服务"]["action_id"] == "restart_spooler"
    assert by["共享端口 445"]["status"] == "FAIL"
    assert by["共享端口 445"]["action_id"] == "enable_firewall_rules"


def test_assess_detects_bugcheck_and_disk_and_spooler_fail():
    ports = {"listening": [], "total": 0, "time_wait": 0}
    events = [
        {"id": 1001, "provider": "BugCheck", "message": "bsod"},
        {"id": 41, "provider": "Kernel-Power", "message": "power"},
        {"id": 7, "provider": "Disk", "message": "disk"},
        {"id": 7034, "provider": "Service Control Manager", "message": "Print Spooler terminated"},
    ]
    checks = sc.assess(ports, [], events)
    by = {c["name"]: c for c in checks}
    assert by["蓝屏/异常重启"]["status"] == "FAIL"
    assert by["磁盘异常"]["status"] == "WARN"
    assert by["服务失败事件"]["status"] == "FAIL"
    assert by["服务失败事件"]["action_id"] == "restart_spooler"


def test_assess_time_status_synced_and_unsynced():
    base = ({"listening": [], "total": 0, "time_wait": 0}, [], [])
    synced = {"ok": True, "timezone": "China Standard Time", "ntp_source": "time.windows.com", "stratum": "3", "synced": True}
    unsynced = {"ok": True, "timezone": "China Standard Time", "ntp_source": "Local CMOS Clock", "stratum": "", "synced": False}
    err = {"ok": False, "error": "access denied"}
    by1 = {c["name"]: c for c in sc.assess(*base, time_status=synced)}
    by2 = {c["name"]: c for c in sc.assess(*base, time_status=unsynced)}
    by3 = {c["name"]: c for c in sc.assess(*base, time_status=err)}
    assert by1["时间同步"]["status"] == "PASS"
    assert by2["时间同步"]["status"] == "WARN"
    assert by2["时间同步"]["action_id"] == "sync_time"
    assert by3["时间同步"]["status"] == "UNKNOWN"


def test_assess_service_groups_reports_bad_services():
    groups = [
        {"group": "Windows 更新与安装", "items": [
            {"name": "wuauserv", "desc": "", "status": "Stopped", "start": "Manual"},
            {"name": "BITS", "desc": "", "status": "Running", "start": "Automatic"},
        ]},
        {"group": "时间与网络基础", "items": [
            {"name": "W32Time", "desc": "", "status": "Running", "start": "Automatic"},
        ]},
    ]
    checks = sc.assess({"listening": [], "total": 0, "time_wait": 0}, [], [], service_groups=groups)
    by = {c["name"]: c for c in checks}
    assert by["服务组：Windows 更新与安装"]["status"] == "WARN"
    assert by["服务组：Windows 更新与安装"]["action_id"] == "restart_update_services"
    assert "wuauserv" in by["服务组：Windows 更新与安装"]["detail"]
    assert by["服务组：时间与网络基础"]["status"] == "PASS"


def test_assess_runtimes_ok_warn_unknown():
    base = ({"listening": [], "total": 0, "time_wait": 0}, [], [])
    ok = {"framework": [{"name": "v4.x", "version": "4.8", "release": 528040}], "vcredist": [{"version": "14.40", "installed": 1}]}
    low = {"framework": [{"name": "v4.x", "version": "4.5", "release": 378389}], "vcredist": []}
    missing = {"framework": [], "vcredist": []}
    unk = {"framework": [], "vcredist": [], "error": "boom"}
    assert {c["name"]: c for c in sc.assess(*base, runtimes=ok)}[".NET / 运行库"]["status"] == "PASS"
    assert {c["name"]: c for c in sc.assess(*base, runtimes=low)}[".NET / 运行库"]["status"] == "WARN"
    assert {c["name"]: c for c in sc.assess(*base, runtimes=missing)}[".NET / 运行库"]["status"] == "WARN"
    assert {c["name"]: c for c in sc.assess(*base, runtimes=unk)}[".NET / 运行库"]["status"] == "UNKNOWN"


def test_collect_time_status_parses_w32tm(monkeypatch):
    def fake_run(cmd, timeout=30):
        if cmd.startswith("tzutil"):
            return "China Standard Time\r\n"
        return (
            "Leap Indicator: 0(no warning)\r\n"
            "Stratum: 3 (secondary reference)\r\n"
            "Source: time.windows.com,0x9\r\n"
        )
    monkeypatch.setattr(cc, "run_ps", fake_run)
    out = sc.collect_time_status()
    assert out["ok"] is True
    assert out["timezone"] == "China Standard Time"
    assert "time.windows.com" in out["ntp_source"]
    assert out["stratum"].startswith("3")
    assert out["synced"] is True


def test_collect_time_status_local_cmos_not_synced(monkeypatch):
    monkeypatch.setattr(cc, "run_ps", lambda cmd, timeout=30: "China Standard Time" if cmd.startswith("tzutil") else "Source: Local CMOS Clock")
    out = sc.collect_time_status()
    assert out["synced"] is False


def test_collect_service_groups_maps_status(monkeypatch):
    payload = {
        "Spooler": {"status": "Running", "start": "Automatic"},
        "wuauserv": {"status": "Stopped", "start": "Manual"},
        "W32Time": {"status": "Running", "start": "Automatic"},
        # PowerShell 对不存在的服务也会写入 NotFound
        "LanmanServer": {"status": "NotFound", "start": ""},
    }
    _patch_json(monkeypatch, payload)
    groups = sc.collect_service_groups()
    names = {g["group"]: g for g in groups}
    spooler = next(i for i in names["打印与共享"]["items"] if i["name"] == "Spooler")
    wu = next(i for i in names["Windows 更新与安装"]["items"] if i["name"] == "wuauserv")
    missing = next(i for i in names["打印与共享"]["items"] if i["name"] == "LanmanServer")
    assert spooler["status"] == "Running"
    assert wu["status"] == "Stopped"
    assert missing["status"] == "NotFound"


def test_collect_service_groups_missing_key_is_unknown(monkeypatch):
    _patch_json(monkeypatch, {"Spooler": {"status": "Running", "start": "Automatic"}})
    groups = sc.collect_service_groups()
    spooler = next(i for i in groups[0]["items"] if i["name"] == "Spooler")
    other = next(i for i in groups[0]["items"] if i["name"] == "LanmanServer")
    assert spooler["status"] == "Running"
    assert other["status"] == "Unknown"


def test_collect_dotnet_runtimes_normalizes(monkeypatch):
    _patch_json(monkeypatch, {
        "framework": [{"name": "v4.x", "version": "4.8.09032", "release": 533320, "install": 1}],
        "vcredist": [{"key": "HKLM:...x64", "version": "14.40.33810.0", "installed": 1}],
    })
    out = sc.collect_dotnet_runtimes()
    assert out["framework"][0]["release"] == 533320
    assert out["vcredist"][0]["installed"] == 1


def test_collect_dotnet_runtimes_error(monkeypatch):
    _patch_json(monkeypatch, None)
    out = sc.collect_dotnet_runtimes()
    assert out["framework"] == []
    assert out.get("error")


def test_run_checkup_aggregates(monkeypatch):
    monkeypatch.setattr(sc, "collect_ports", lambda: {"listening": [], "total": 0, "time_wait": 0})
    monkeypatch.setattr(sc, "collect_services", lambda: [])
    monkeypatch.setattr(sc, "collect_events", lambda days=7: [])
    monkeypatch.setattr(sc, "collect_time_status", lambda: {"ok": True, "timezone": "UTC", "ntp_source": "time.nist.gov", "stratum": "1", "synced": True, "raw": ""})
    monkeypatch.setattr(sc, "collect_service_groups", lambda: [])
    monkeypatch.setattr(sc, "collect_dotnet_runtimes", lambda: {"framework": [], "vcredist": []})
    monkeypatch.setattr(sc, "collect_disk_health", lambda: {"ok": True, "source": "Get-PhysicalDisk", "disks": [{"disk": "H2000", "size": 512110190592, "media": "SSD", "health": "Healthy", "status": "PASS"}]})
    res = sc.run_checkup(days=3)
    assert res["ok"] is True
    assert res["days"] == 3
    assert res["time_status"]["timezone"] == "UTC"
    assert "service_groups" in res and "runtimes" in res
    assert "disk_health" in res
    assert any(c["name"] == "磁盘健康" for c in res["checks"])
    assert isinstance(res["checks"], list)
    assert sum(res["counts"].values()) == len(res["checks"])


def test_assess_disk_health_worst_status():
    base = ({"listening": [], "total": 0, "time_wait": 0}, [], [])
    healthy = {"ok": True, "disks": [{"disk": "A", "health": "Healthy", "status": "PASS"}]}
    degraded = {"ok": True, "disks": [
        {"disk": "A", "health": "Healthy", "status": "PASS"},
        {"disk": "B", "health": "Degraded", "status": "WARN"},
    ]}
    failing = {"ok": True, "disks": [{"disk": "C", "health": "Predicted Failure", "status": "FAIL"}]}
    err = {"ok": False, "error": "boom", "disks": []}
    assert {c["name"]: c for c in sc.assess(*base, disk_health=healthy)}["磁盘健康"]["status"] == "PASS"
    assert {c["name"]: c for c in sc.assess(*base, disk_health=degraded)}["磁盘健康"]["status"] == "WARN"
    assert {c["name"]: c for c in sc.assess(*base, disk_health=failing)}["磁盘健康"]["status"] == "FAIL"
    assert {c["name"]: c for c in sc.assess(*base, disk_health=err)}["磁盘健康"]["status"] == "UNKNOWN"
    # 未提供 disk_health 时不出现该检查项
    names = {c["name"] for c in sc.assess(*base)}
    assert "磁盘健康" not in names


def test_collect_disk_health_parses_and_maps(monkeypatch):
    _patch_json(monkeypatch, {
        "source": "Get-PhysicalDisk",
        "disks": [
            {"disk": "H2000 SSD 512GB", "size": 512110190592, "health": "Healthy", "media": "SSD", "model": "H2000"},
            {"disk": "WD40", "size": 4000787030016, "health": "Degraded", "media": "HDD", "model": "WDC"},
        ],
    })
    out = sc.collect_disk_health()
    assert out["ok"] is True
    assert len(out["disks"]) == 2
    assert out["disks"][0]["status"] == "PASS"
    assert out["disks"][1]["status"] == "WARN"
    assert out["disks"][1]["health"] == "Degraded"


def test_collect_disk_health_error(monkeypatch):
    _patch_json(monkeypatch, None)
    out = sc.collect_disk_health()
    assert out["ok"] is False
    assert out["disks"] == []
    assert out.get("error")
