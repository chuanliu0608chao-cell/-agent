# -*- coding: utf-8 -*-
"""INF 解析与驱动确定性匹配测试（整改清单 P0-4 优先级 3）。
纯函数测试：read_inf_text / parse_inf_models / score_model / recommend_detailed。
"""
from core import driver_match


SAMPLE_INF = (
    "[Version]\n"
    "Signature=\"$Windows NT$\"\n"
    "[Manufacturer]\n"
    "%MFR%=DeviceSection,NTamd64\n"
    "[DeviceSection.NTamd64]\n"
    "\"HP LaserJet Pro M428fdw\" = HP428, USBPRINT\\HP428\n"
    "\"HP LaserJet Pro M428fdw\" = HP428, USBPRINT\\HP428\n"
    "\"HP LaserJet Pro M479fdw\" = HP479, USBPRINT\\HP479\n"
    "[Strings]\n"
    "MFR=\"ACME\"\n"
)


def test_read_inf_text_utf8(tmp_path):
    path = tmp_path / "a.inf"
    path.write_text(SAMPLE_INF, encoding="utf-8")
    info = driver_match.read_inf_text(path)
    assert info["encoding"] == "utf-8"
    assert "[Strings]" in info["text"]


def test_read_inf_text_utf16le_bom(tmp_path):
    path = tmp_path / "b.inf"
    path.write_bytes(b"\xff\xfe" + SAMPLE_INF.encode("utf-16-le"))
    info = driver_match.read_inf_text(path)
    assert info["encoding"] == "utf-16"
    assert "MFR" in info["text"]


def test_read_inf_text_gbk(tmp_path):
    path = tmp_path / "c.inf"
    path.write_bytes("[Manufacturer]\n厂商=Dev,NT\n".encode("gbk"))
    info = driver_match.read_inf_text(path)
    assert info["encoding"] == "gbk"
    assert "厂商" in info["text"]


def test_parse_inf_models(tmp_path):
    path = tmp_path / "hp428.inf"
    path.write_text(SAMPLE_INF, encoding="utf-8")
    parsed = driver_match.parse_inf_models(path)
    assert parsed["ok"] is True
    models = parsed["models"]
    # 去重后剩 2 个有效型号（%MFR% 行因 hwid 无反斜杠被过滤）
    assert [m["model"] for m in models] == [
        "HP LaserJet Pro M428fdw", "HP LaserJet Pro M479fdw"]
    assert models[0]["hwid"] == r"USBPRINT\HP428"
    assert models[0]["install"] == "HP428"


def test_parse_inf_missing_file(tmp_path):
    parsed = driver_match.parse_inf_models(tmp_path / "nope.inf")
    assert parsed["ok"] is True
    assert parsed["models"] == []


def test_score_model_exact_driver_match():
    score, level, reason = driver_match.score_model(
        "Printer A", "HP LaserJet Pro M428fdw", "HP", "HP LaserJet Pro M428fdw")
    assert score == 100 and level == "exact"
    assert "驱动名" in reason


def test_score_model_exact_printer_match():
    score, level, _ = driver_match.score_model(
        "HP LaserJet Pro M428fdw", "HP LaserJet Pro M428f PCL-6 (V4)", "HP",
        "HP LaserJet Pro M428fdw")
    assert score == 95 and level == "exact"


def test_score_model_substring_90():
    score, level, _ = driver_match.score_model(
        "HP LaserJet Pro M428fdw", "", "HP", "HP LaserJet Pro M428f")
    assert score == 90 and level == "exact"


def test_score_model_known_map_hit():
    score, level, reason = driver_match.score_model(
        "HP LaserJet Pro MFP M428fdw", "", "HP",
        "HP LaserJet Pro MFP M428f PCL-6 (V4)")
    assert score == 100 and level == "exact"
    assert "已知型号映射" in reason


def test_score_model_fuzzy_shared_keywords_with_bonus():
    """多个共享关键词 + 型号号前缀命中 → 分级提升并封顶 105。"""
    score, level, reason = driver_match.score_model(
        "HP LaserJet MFP M428fdw", "HP LaserJet MFP M428fdw", "HP",
        "HP LaserJet Pro M428fdw")
    assert score == 105 and level == "exact"
    assert "型号号前缀对应" in reason


def test_score_model_brand_only_low():
    score, level, reason = driver_match.score_model(
        "My Printer", "", "ACME", "ACME LaserJet 9000")
    assert score == 20 and level == "low"
    assert "品牌" in reason


def test_score_model_no_match():
    score, level, reason = driver_match.score_model(
        "Printer", "", "", "UnknownModel")
    assert score == 0 and level == "" and reason == ""


def test_recommend_detailed_empty_targets():
    assert driver_match.recommend_detailed([], [], []) == []
    assert driver_match.recommend_detailed(None, None, None) == []


def test_recommend_detailed_inf_exact_match(tmp_path):
    inf = tmp_path / "hp428.inf"
    inf.write_text(SAMPLE_INF, encoding="utf-8")
    items = [{"kind": "inf", "path": str(inf), "rel": "drv/hp428.inf",
              "name": "hp428.inf", "ext": ".inf"}]
    rows = driver_match.recommend_detailed(
        [{"Name": "HP LaserJet Pro M428fdw", "DriverName": "", "Manufacturer": "HP"}],
        [], items)
    assert rows and rows[0]["score"] == 95
    assert rows[0]["level"] == "exact"
    assert rows[0]["inf"] == str(inf)
    assert rows[0]["hwid"] == r"USBPRINT\HP428"


def test_recommend_detailed_filename_fallback(tmp_path):
    items = [
        {"kind": "installer", "path": "x", "rel": "hp_m428fdw_driver.exe",
         "name": "HP_M428fdw_driver.exe"},
        {"kind": "dll", "path": "y", "rel": "lib.dll", "name": "lib.dll"},
    ]
    rows = driver_match.recommend_detailed(
        [{"Name": "HP LaserJet Pro MFP M428fdw", "DriverName": "", "Manufacturer": "HP"}],
        [], items)
    assert len(rows) == 1
    assert rows[0]["level"] == "fuzzy"
    assert rows[0]["score"] >= 50
    assert "文件名命中" in rows[0]["reason"]
    assert rows[0]["hint"]  # LEVEL_HINTS 文案


def test_recommend_detailed_limit_and_unusable_kinds(tmp_path):
    items = [
        {"kind": "installer", "path": "p{}".format(i), "rel": "hp_m428fdw_{}.exe".format(i),
         "name": "hp_m428fdw_{}.exe".format(i)}
        for i in range(5)
    ]
    rows = driver_match.recommend_detailed(
        [{"Name": "HP LaserJet Pro MFP M428fdw", "DriverName": "", "Manufacturer": "HP"}],
        [], items, limit=2)
    assert len(rows) == 2
