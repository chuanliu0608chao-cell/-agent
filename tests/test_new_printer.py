# -*- coding: utf-8 -*-
"""新机安装向导（只读）测试：不访问系统、不安装、不下载。"""
import core.new_printer as np


def _patch_common(monkeypatch, printers, devices, items, model=None):
    monkeypatch.setattr(np, "_installed_printers", lambda: printers)
    monkeypatch.setattr(np, "_pnp_devices", lambda: devices)
    monkeypatch.setattr(np.driver_library, "scan", lambda: {
        "root": "X:/drivers", "items": items, "truncated": False,
    })
    monkeypatch.setattr(np.driver_library, "get_root", lambda: "X:/drivers")


def test_guide_filters_generic_and_matches_local_driver(monkeypatch):
    _patch_common(
        monkeypatch,
        printers=[{"Name": "HP LaserJet M1005", "DriverName": "HP LaserJet M1005", "PortName": "USB001"}],
        devices=[{"name": "USB Printing Support"}, {"name": "HP LaserJet M1005"}],
        items=[{
            "name": "M1005.exe", "path": "X:/drivers/惠普/M1005.exe",
            "rel": "惠普/M1005.exe", "kind": "installer", "size": 10,
        }],
    )
    result = np.guide()
    assert result["ok"] is True
    joined = " ".join(result["candidates"])
    assert "USB Printing Support" not in joined
    assert result["brand"] == "惠普"
    assert result["official_link"].startswith("https://support.hp.com")
    assert result["matches"][0]["path"] == "X:/drivers/惠普/M1005.exe"
    assert result["matches"][0]["hint"]
    assert any("安装" in step["title"] for step in result["steps"])


def test_guide_without_local_match_falls_back_to_official(monkeypatch):
    _patch_common(
        monkeypatch,
        printers=[{"Name": "Canon LBP2900", "DriverName": "Canon LBP2900", "PortName": "USB002"}],
        devices=[],
        items=[],
    )
    result = np.guide("Canon LBP2900")
    assert result["ok"] is True
    assert result["brand"] == "佳能"
    assert result["matches"] == []
    assert result["steps"][0]["title"] == "下载官方驱动"
    assert result["official_link"].startswith("https://www.canon.com.cn")


def test_guide_never_installs_or_opens(monkeypatch):
    _patch_common(
        monkeypatch,
        printers=[{"Name": "Brother MFC-7360", "DriverName": "Brother MFC-7360"}],
        devices=[],
        items=[{
            "name": "brother.exe", "path": "X:/drivers/兄弟/brother.exe",
            "rel": "兄弟/brother.exe", "kind": "installer", "size": 10,
        }],
    )

    def _boom(*_args, **_kwargs):
        raise AssertionError("向导不应调用安装/打开")

    monkeypatch.setattr(np.driver_library, "launch_installer", _boom)
    monkeypatch.setattr(np.driver_library, "open_path", _boom)
    monkeypatch.setattr(np.driver_library, "open_url", _boom)

    result = np.guide()
    assert result["ok"] is True
    assert result["note"]
