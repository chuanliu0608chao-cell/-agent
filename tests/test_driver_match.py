# -*- coding: utf-8 -*-
import copy

from core.driver_match import (
    parse_inf_models, recommend_detailed, score_model,
    _model_number_tokens, _tokens,
)

INF_TEXT = '''[Version]
Signature="$Windows NT$"
Class=Printer

[Manufacturer]
%HP%=HP,NTamd64

[HP.NTamd64]
"HP LaserJet Pro 200 color MFP M276 PCL 6" = hp276.GPD, USBPRINT\\Hewlett-PackardHP_La1234
"HP LaserJet M404" = hp404.GPD, USBPRINT\\Hewlett-PackardHP_La5678

[Strings]
HP="Hewlett-Packard"
HP_Mombi_Driver_Name="惠普激光打印机驱动"
'''


def _write(tmp_path, text: str, encoding: str):
    path = tmp_path / "test.inf"
    path.write_bytes(text.encode(encoding))
    return path


def _inf_item(path):
    return {
        "name": path.name, "path": str(path), "rel": "HP\\" + path.name,
        "ext": ".inf", "kind": "inf", "size": path.stat().st_size,
        "brand": "惠普", "category": "激光打印机",
    }


def test_parse_gbk_inf(tmp_path):
    info = parse_inf_models(_write(tmp_path, INF_TEXT, "gbk"))
    assert info["ok"] is True
    assert info["encoding"] == "gbk"
    models = {m["model"] for m in info["models"]}
    assert models == {"HP LaserJet Pro 200 color MFP M276 PCL 6", "HP LaserJet M404"}
    m404 = next(m for m in info["models"] if m["model"] == "HP LaserJet M404")
    assert m404["hwid"].startswith("USBPRINT\\")


def test_parse_utf16_inf(tmp_path):
    info = parse_inf_models(_write(tmp_path, INF_TEXT, "utf-16"))
    assert "HP LaserJet M404" in {m["model"] for m in info["models"]}


def test_exact_by_printer_name():
    score, level, _ = score_model("HP LaserJet M404", "", "", "HP LaserJet M404")
    assert (score, level) == (95, "exact")


def test_exact_by_driver_name():
    name = "HP Universal Printing PCL 6"
    score, level, _ = score_model("", name, "", name)
    assert (score, level) == (100, "exact")


def test_model_substring_is_exact():
    score, level, _ = score_model("HP LaserJet M404dn", "", "", "HP LaserJet M404")
    assert level == "exact"
    assert score >= 90


def test_fuzzy_by_two_keywords():
    score, level, _ = score_model("HP LaserJet Pro M404", "", "", "HP LaserJet M404")
    assert level in ("fuzzy", "exact")
    assert score >= 60


def test_low_by_manufacturer_only():
    score, level, _ = score_model("", "", "Hewlett-Packard", "Hewlett-Packard DesignJet")
    assert (score, level) == (20, "low")


def test_no_match_returns_zero():
    score, level, _ = score_model("Canon iR2520", "", "", "HP LaserJet M404")
    assert score == 0
    assert level == ""


def test_recommend_prefers_inf_model(tmp_path):
    item = _inf_item(_write(tmp_path, INF_TEXT, "gbk"))
    out = recommend_detailed([{"Name": "HP LaserJet M404"}], [], [item])
    assert out and out[0]["level"] == "exact"
    assert out[0]["model"] == "HP LaserJet M404"
    assert out[0]["hwid"].startswith("USBPRINT\\")


def test_recommend_falls_back_to_filename(tmp_path):
    exe = tmp_path / "HP_LaserJet_M404_driver.exe"
    exe.write_bytes(b"x")
    item = {"name": exe.name, "path": str(exe), "rel": "HP\\" + exe.name,
            "ext": ".exe", "kind": "installer", "size": 1,
            "brand": "惠普", "category": "激光打印机"}
    out = recommend_detailed([{"Name": "HP LaserJet M404"}], [], [item])
    assert out and out[0]["level"] == "fuzzy"
    assert "文件名命中" in out[0]["reason"]


def test_recommend_without_targets_returns_empty(tmp_path):
    item = _inf_item(_write(tmp_path, INF_TEXT, "gbk"))
    assert recommend_detailed([], [], [item]) == []


def test_recommend_does_not_mutate_items(tmp_path):
    item = _inf_item(_write(tmp_path, INF_TEXT, "gbk"))
    before = copy.deepcopy(item)
    recommend_detailed([{"Name": "HP LaserJet M404"}], [], [item])
    assert item == before

def test_recommend_skips_binary_files(tmp_path):
    dll = tmp_path / "HP_LaserJet_M404.dll"
    dll.write_bytes(b"x")
    item = {"name": dll.name, "path": str(dll), "rel": "HP\\" + dll.name,
            "ext": ".dll", "kind": "other", "size": 1,
            "brand": "惠普", "category": "激光打印机"}
    assert recommend_detailed([{"Name": "HP LaserJet M404"}], [], [item]) == []


def test_known_model_map_exact(tmp_path):
    """已知型号映射（prinstall known_matches 思路）：fdw 精确对应 f 系列驱动。"""
    inf_text = ('[Version]\nSignature="$Windows NT$"\n\n[Manufacturer]\n'
                '%HP%=HP,NTamd64\n\n[HP.NTamd64]\n'
                '"HP LaserJet Pro MFP M428f PCL-6 (V4)" = m428.GPD, USBPRINT\\HP_M428\n\n'
                '[Strings]\nHP="Hewlett-Packard"\n')
    item = _inf_item(_write(tmp_path, inf_text, "utf-8"))
    out = recommend_detailed(
        [{"Name": "HP LaserJet Pro MFP M428fdw"}],
        [{"Name": "HP LaserJet Pro MFP M428f PCL-6 (V4)"}],
        [item])
    assert out and out[0]["level"] == "exact"
    assert "已知型号映射命中" in out[0]["reason"]


def test_model_number_prefix_bumps_fuzzy_to_exact():
    """型号号前缀匹配（m428fdw 对 m428f）把 fuzzy 提升为 exact。"""
    score, level, reason = score_model(
        "HP LaserJet Pro M428fdw", "", "", "HP LaserJet Pro MFP M428f PCL 6")
    assert level == "exact"
    assert "型号号前缀对应" in reason


def test_noise_tokens_filtered():
    assert "mfp" not in _tokens("HP MFP M428fdw")
    assert "m428fdw" in _model_number_tokens("HP LaserJet M428fdw")


def test_recommend_rows_carry_hint(tmp_path):
    item = _inf_item(_write(tmp_path, INF_TEXT, "gbk"))
    out = recommend_detailed([{"Name": "HP LaserJet M404"}], [], [item])
    assert out and out[0]["hint"]
    assert "高置信" in out[0]["hint"]
