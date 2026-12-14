# -*- coding: utf-8 -*-
"""对话优先之后的软件库和现场动作。不改真实注册表，不启动安装包。"""
import os

from web_api.bridge import Bridge


class _MemoryReg:
    def __init__(self, values):
        self.values = dict(values)
        self.written = []

    def read(self):
        return dict(self.values)

    def write(self, name, path):
        self.written.append((name, path))
        self.values[name] = path


def test_essentials_use_https_and_match_local_installer():
    from core import software_shelf as shelf

    for row in shelf.ESSENTIALS:
        assert str(row["url"]).startswith("https://")
    found = shelf.essentials([
        {
            "name": "7-Zip",
            "file": "7z2301-x64.exe",
            "rel": r"03-电脑运维\7z2301-x64.exe",
            "path": r"F:\lib\7z2301-x64.exe",
            "kind": "installer",
        }
    ])
    rows = {item["id"]: item for item in found["items"]}
    assert rows["7zip"]["local"] is True
    assert rows["7zip"]["path"].endswith("7z2301-x64.exe")
    assert rows["wechat"]["local"] is False


def test_carried_shelf_wins_over_saved_root(tmp_path, monkeypatch):
    from core import software_shelf as shelf

    usb = tmp_path / "tools" / "收藏软件库"
    usb.mkdir(parents=True)
    monkeypatch.setattr(shelf, "_program_bases", lambda: [tmp_path])
    monkeypatch.setattr(shelf, "software_repo_root", lambda: r"F:\收藏软件库")
    assert shelf.carried_shelf() == str(usb)
    assert shelf.get_root() == str(usb)

    monkeypatch.setattr(shelf, "_program_bases", lambda: [tmp_path / "missing"])
    assert shelf.carried_shelf() == ""
    assert shelf.get_root() == r"F:\收藏软件库"


def test_pin_and_usage_sort_ahead_of_name(tmp_path, monkeypatch):
    from core import software_shelf as shelf

    kept = tmp_path / "02-打印扫描"
    kept.mkdir()
    first = kept / "aaa.exe"
    second = kept / "zzz.exe"
    first.write_bytes(b"a")
    second.write_bytes(b"z")
    monkeypatch.setattr(shelf, "get_root", lambda: str(tmp_path))
    monkeypatch.setattr(shelf, "_usage_file", lambda: tmp_path / "usage.json")
    shelf.clear_cache()

    assert shelf.record_use(str(second))["ok"] is True
    assert shelf.set_pinned(str(first), True)["ok"] is True
    shelf.clear_cache()
    rows = shelf.search(limit=10)["items"]
    assert [os.path.basename(row["path"]) for row in rows[:2]] == ["aaa.exe", "zzz.exe"]
    assert rows[0]["pinned"] is True
    assert rows[1]["use_count"] == 1


def test_core_scope_hides_extra_and_absorbed_tools(tmp_path, monkeypatch):
    from core import software_shelf as shelf

    (tmp_path / "02-打印扫描").mkdir()
    (tmp_path / "09-影音图像").mkdir()
    (tmp_path / "03-电脑运维").mkdir()
    (tmp_path / "02-打印扫描" / "hp.exe").write_bytes(b"h")
    (tmp_path / "09-影音图像" / "player.exe").write_bytes(b"p")
    (tmp_path / "03-电脑运维" / "错误代码查询.exe").write_bytes(b"e")
    monkeypatch.setattr(shelf, "get_root", lambda: str(tmp_path))
    monkeypatch.setattr(shelf, "_usage_file", lambda: tmp_path / "usage.json")
    shelf.clear_cache()
    names = [row["file"] for row in shelf.search(scope="core", limit=20)["items"]]
    assert "hp.exe" in names
    assert "player.exe" not in names
    assert "错误代码查询.exe" not in names
    everything = [row["file"] for row in shelf.search(scope="all", limit=20)["items"]]
    assert "player.exe" in everything
    assert "错误代码查询.exe" in everything


def test_search_finds_driver_nested_deeper_than_the_shelf_index(tmp_path, monkeypatch):
    from core import software_shelf as shelf

    nested = tmp_path / "02-打印扫描" / "打印机驱动" / "激光打印机" / "惠普"
    nested.mkdir(parents=True)
    (nested / "1020.exe").write_bytes(b"h")
    (tmp_path / "04-办公软件").mkdir()
    (tmp_path / "04-办公软件" / "wechat.exe").write_bytes(b"w")
    monkeypatch.setattr(shelf, "get_root", lambda: str(tmp_path))
    monkeypatch.setattr(shelf, "_usage_file", lambda: tmp_path / "usage.json")
    shelf.clear_cache()
    shallow = {row["file"] for row in shelf._items()}
    assert "1020.exe" not in shallow
    found = shelf.search(query="1020", limit=8)
    assert any(row["file"] == "1020.exe" for row in found["items"])


def test_reveal_opens_the_shelf_and_refuses_paths_outside_it(tmp_path, monkeypatch):
    from core import software_shelf as shelf

    root = tmp_path / "shelf"
    folder = root / "02-打印扫描" / "打印软件" / "示例"
    folder.mkdir(parents=True)
    target = folder / "tool.exe"
    target.write_bytes(b"MZ")
    (folder / "说明.txt").write_text("这是一个现场安装包。\n只在软件库里打开。", encoding="utf-8")
    outside = tmp_path / "outside.exe"
    outside.write_bytes(b"MZ")
    monkeypatch.setattr(shelf, "get_root", lambda: str(root))

    opened = []
    selected = []
    root_open = shelf.reveal("", start_dir=lambda path: opened.append(path))
    assert root_open["ok"] is True
    assert root_open["kind"] == "dir"
    assert os.path.normcase(opened[0]) == os.path.normcase(str(root))

    file_open = shelf.reveal(str(target), select_file=lambda path: selected.append(path))
    assert file_open["ok"] is True
    assert file_open["kind"] == "file"
    assert os.path.normcase(selected[0]) == os.path.normcase(str(target))

    denied = shelf.reveal(str(outside), select_file=lambda path: selected.append(path))
    assert denied["ok"] is False
    assert len(selected) == 1

    info = shelf.detail(str(target))
    assert info["ok"] is True
    assert "现场安装包" in info["note"]
    assert shelf.detail(str(outside))["ok"] is False


def test_display_names_keep_versions_and_folder_ids(tmp_path, monkeypatch):
    from core import software_shelf as shelf

    assert shelf.category_label("02-打印扫描") == "打印扫描"
    assert shelf.category_label("未分类") == "未分类"
    assert shelf.display_name("ChromeSetup.exe", "Chrome") == "Chrome"
    assert shelf.display_name("WPS_Setup_28043.exe", "WPS") == "WPS 28043"
    assert shelf.display_name("WPS_Setup_28505.exe", "WPS") == "WPS 28505"
    assert shelf.display_name("WePE_32_V2.3.exe", "微PE") != shelf.display_name("WePE_64_V2.3.exe", "微PE")
    printer = shelf.display_name("printer-install-v4.0.3-x64.exe", "打印机复印扫描工具")
    assert printer.startswith("打印机复印扫描工具")
    assert "4.0.3" in printer
    naps_old = shelf.display_name("naps2-7.4.0-win-x64.msi", "扫描与云打印")
    naps_new = shelf.display_name("naps2-8.6.1-win-x64.msi", "扫描与云打印")
    assert naps_old != naps_new
    assert "7.4.0" in naps_old and "8.6.1" in naps_new
    marked = shelf.display_name("傲梅轻松备份v7.2.1技术师增强版[微信公众号：Tacit0924].exe", "备份")
    assert "公众号" not in marked
    assert "傲梅" in marked

    root = tmp_path / "shelf"
    folder = root / "02-打印扫描" / "打印软件" / "打印机复印扫描工具"
    folder.mkdir(parents=True)
    (folder / "printer-install-v4.0.3-x64.exe").write_bytes(b"MZ")
    (folder / "说明.txt").write_text("现场安装包", encoding="utf-8")
    pe = root / "01-系统安装" / "微PE"
    pe.mkdir(parents=True)
    (pe / "WePE_32_V2.3.exe").write_bytes(b"MZ")
    (pe / "WePE_64_V2.3.exe").write_bytes(b"MZ")
    monkeypatch.setattr(shelf, "get_root", lambda: str(root))
    monkeypatch.setattr(shelf, "_usage_file", lambda: tmp_path / "usage.json")
    shelf.clear_cache()

    rows = shelf.search(query="printer-install-v4.0.3-x64", scope="all", limit=10)["items"]
    assert len(rows) == 1
    assert rows[0]["file"] == "printer-install-v4.0.3-x64.exe"
    assert rows[0]["category"] == "02-打印扫描"
    assert rows[0]["category_label"] == "打印扫描"
    assert "4.0.3" in rows[0]["name"]
    by_label = shelf.search(query="打印扫描", scope="all", limit=10)["items"]
    assert any(row["file"] == "printer-install-v4.0.3-x64.exe" for row in by_label)
    filtered = shelf.search(category="02-打印扫描", scope="all", limit=10)["items"]
    assert {row["file"] for row in filtered} == {"printer-install-v4.0.3-x64.exe", "说明.txt"}
    pe_rows = shelf.search(category="01-系统安装", scope="all", limit=10)["items"]
    assert len({row["name"] for row in pe_rows}) == 2
    overview = shelf.overview(force=True)
    labels = {row["name"]: row["label"] for row in overview["categories"]}
    assert labels["02-打印扫描"] == "打印扫描"


def test_relocate_refuses_system_drive_and_copies_without_deleting(tmp_path):
    from core.user_folders import _system_drive, relocate

    reg = _MemoryReg({"Desktop": str(tmp_path / "Desktop")})
    (tmp_path / "Desktop").mkdir()
    (tmp_path / "Desktop" / "note.txt").write_text("keep", encoding="utf-8")
    system = _system_drive().rstrip(":")
    refused = relocate(drive=system, folders="desktop", reg=reg, drive_ready=lambda _letter: True)
    assert refused["ok"] is False
    assert reg.written == []
    assert (tmp_path / "Desktop" / "note.txt").read_text(encoding="utf-8") == "keep"

    copied = {}

    def copy_tree(src, dst):
        copied["src"] = src
        copied["dst"] = dst
        return {"ok": True}

    moved = relocate(
        drive="D",
        folders="桌面",
        reg=reg,
        drive_ready=lambda letter: letter == "D",
        copy_tree=copy_tree,
        dest_root=str(tmp_path / "dest"),
    )
    assert moved["ok"] is True
    assert copied["src"] == str(tmp_path / "Desktop")
    assert copied["dst"].endswith(os.path.join("dest", "桌面"))
    assert reg.written[0][0] == "Desktop"
    assert (tmp_path / "Desktop" / "note.txt").exists()


def test_connect_hp1020_plan_is_read_only(monkeypatch):
    import core.office_printer as office

    monkeypatch.setattr(
        "core.new_printer.guide",
        lambda _model: {"ok": True, "installed": [], "official_link": "https://support.hp.com/cn-zh/drivers", "matches": []},
    )
    monkeypatch.setattr(
        "core.software_shelf.search",
        lambda **_kwargs: {"ok": True, "items": [{"name": "HP1020", "path": r"H:\tools\1020.exe", "rel": r"02\1020.exe"}]},
    )
    plan = office.connect_plan("办公室的惠普1020")
    assert plan["ok"] is True
    assert "没有网口" in plan["note"]
    assert plan["shelf"][0]["path"].endswith("1020.exe")
    assert plan["official_link"].startswith("https://")
    assert any(row["id"] == "fix_error_11b" for row in plan["share_actions"])


def test_capability_guide_points_error_lookup_at_the_agent():
    from core.software_capabilities import guide_text

    text = guide_text("错误代码", items=[])
    assert "error_code_lookup" in text
    assert "不要 software_launch" in text


def test_skill_desk_loads_by_name_and_query():
    from core.skill_desk import list_skills, load_skill

    catalog = list_skills()
    ids = {row["id"] for row in catalog["items"]}
    assert "connect-office-printer" in ids
    assert "printer-share-repair" in ids
    loaded = load_skill(name="connect-office-printer")
    assert loaded["ok"] is True
    assert "connect_printer" in loaded["body"]
    assert "没有网口" in loaded["body"]
    matched = load_skill(query="我需要链接我们办公室的惠普1020打印机")
    assert matched["id"] == "connect-office-printer"
    missing = load_skill(name="../windows")
    assert missing["ok"] is False
    toshiba = load_skill(query="东芝美版大容量纸盒 LT改A4")
    assert toshiba["id"] == "toshiba-lcf-lt-a4"
    assert "08 SETTING MODE" in toshiba["body"]
    assert "4104" in toshiba["body"]
    assert "不要套用" in toshiba["body"]


def test_agent_exposes_field_tools():
    from ai.agent import SYSTEM_PROMPT, TOOL_INDEX, _system_prompt

    for name in (
        "essential_software",
        "user_folders_status",
        "relocate_user_folders",
        "share_printer_status",
        "connect_printer",
        "load_skill",
        "system_cleanup_scan",
        "system_cleanup_apply",
        "installed_apps",
        "disk_space",
        "monitor_brightness",
    ):
        assert name in TOOL_INDEX
    assert TOOL_INDEX["relocate_user_folders"].readonly is False
    assert TOOL_INDEX["connect_printer"].readonly is True
    assert "惠普 1020" in SYSTEM_PROMPT
    assert "relocate_user_folders" in SYSTEM_PROMPT
    assert TOOL_INDEX["load_skill"].readonly is True
    assert TOOL_INDEX["system_cleanup_scan"].readonly is True
    assert TOOL_INDEX["system_cleanup_apply"].readonly is False
    assert "system_cleanup_scan" in SYSTEM_PROMPT
    live = _system_prompt()
    assert "connect-office-printer" in live
    assert "load_skill" in live


def test_open_web_page_rejects_non_https():
    bridge = Bridge()
    assert bridge.open_web_page("http://example.com/app")["ok"] is False
    assert bridge.open_web_page(r"file:///C:/Windows/notepad.exe")["ok"] is False
    assert bridge.open_web_page("https://user:pass@example.com/a")["ok"] is False
