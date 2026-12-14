# -*- coding: utf-8 -*-
"""系统目录里适合收进智能体的维护能力。不碰激活脚本，不执行任意卸载命令。"""
from core.disk_space import folder_bytes, report
from core.installed_apps import list_installed, uninstall_named
from core.monitor_brightness import get_brightness, set_brightness
from core.software_capabilities import annotate, launch_block_reason
from core.skill_desk import load_skill


def _rows():
    return [
        {
            "name": "示例打印工具",
            "version": "1.0",
            "publisher": "Example",
            "uninstall": r"MsiExec.exe /X{11111111-2222-3333-4444-555555555555}",
        },
        {
            "name": "绿色小工具",
            "version": "2",
            "publisher": "Example",
            "uninstall": r'"C:\Program Files\Green\uninstall.exe" /S',
        },
        {
            "name": "安全更新",
            "version": "1",
            "release_type": "Hotfix",
            "uninstall": "msiexec /x {aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee}",
        },
    ]


def test_list_hides_hotfixes_and_marks_msi():
    result = list_installed(rows=_rows())
    names = [item["name"] for item in result["items"]]
    assert names == ["示例打印工具", "绿色小工具"]
    printer = next(item for item in result["items"] if item["name"] == "示例打印工具")
    assert printer["msi"] is True
    assert printer["product_code"].startswith("{11111111-")


def test_uninstall_runs_only_msiexec_for_one_msi():
    called = {}

    def runner(command):
        called["cmd"] = command
        return 0

    result = uninstall_named("示例打印工具", rows=_rows(), runner=runner)
    assert result["ok"] is True
    assert called["cmd"][0] == "msiexec.exe"
    assert called["cmd"][1] == "/x"
    assert called["cmd"][2].startswith("{11111111-")
    refused = uninstall_named("绿色小工具", rows=_rows(), runner=runner)
    assert refused["ok"] is False
    assert "程序和功能" in refused["error"]


def test_disk_space_sums_folder_without_names(tmp_path):
    folder = tmp_path / "Downloads"
    folder.mkdir()
    (folder / "a.bin").write_bytes(b"12345")
    (folder / "sub").mkdir()
    (folder / "sub" / "b.bin").write_bytes(b"12")
    measured = folder_bytes(str(folder))
    assert measured["bytes"] == 7
    result = report(targets=[("下载", str(folder))], volume=str(tmp_path / "missing"))
    assert result["folders"][0]["text"].endswith("B")
    assert "a.bin" not in result["summary"]


def test_brightness_rejects_out_of_range_and_sets_valid_value():
    assert get_brightness(lambda: 40)["percent"] == 40
    assert set_brightness(120, lambda value: value)["ok"] is False
    seen = {}
    result = set_brightness("30", lambda value: seen.setdefault("n", value))
    assert result["ok"] is True
    assert seen["n"] == 30


def test_activation_pack_is_blocked_and_skill_routes_uninstall():
    assert "激活" in launch_block_reason(r"F:\pack\Office激活_Microsoft-Activation-Scripts.rar")
    assert launch_block_reason(r"F:\pack\rufus-4.11p.rar") == ""
    geek = annotate({
        "name": "GeekUninstaller.exe",
        "file": "GeekUninstaller.exe",
        "kind": "installer",
        "folder": "卸载",
    })
    assert geek["native_tool"] == "installed_apps"
    loaded = load_skill(query="帮我卸载这个软件")
    assert loaded["id"] == "desk-maintenance"
    assert "uninstall_app" in loaded["body"]
    assert "不打开" in loaded["body"]
    office = load_skill(query="扫描件上的字帮我识别一下")
    assert office["id"] == "office-equipment"
    assert "Umi-OCR" in office["body"]
    from core.software_capabilities import guide_text
    text = guide_text("识别文字", items=[])
    assert "Umi-OCR" in text
    assert "software_launch" in text
