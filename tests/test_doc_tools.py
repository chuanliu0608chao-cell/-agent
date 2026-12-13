# -*- coding: utf-8 -*-
"""工具目录与原生文档工具的回归测试。

关注三件事：
1. 92 项清单与 12 个分类数量准确、ID 不重复（防止后续手改数据写错）；
2. 可用性判定正确：Win7 上外挂工具必须标 blocked，不能假装能用；
3. 文档工具真的产出文件，并且不覆盖源文件、错误输入给中文原因。
"""
from __future__ import annotations

import os

import pytest

from core import doc_tools, tool_catalog


# ---------------------------------------------------------------- 目录数据
def test_catalog_has_92_tools_in_12_categories():
    data = tool_catalog.directory(has_plugin=True, legacy=False)
    assert data["counts"]["total"] == 92
    assert len(data["categories"]) == 12
    assert sum(c["count"] for c in data["categories"]) == 92
    # 官方 12 类必须都在
    ids = {c["id"] for c in data["categories"]}
    assert ids == {"pdf", "office", "image", "audio", "video", "text",
                   "calc", "creative", "cleanup", "ai", "hardware", "dev"}


def test_catalog_tool_ids_unique_and_known():
    ids = [t["id"] for t in tool_catalog.TOOLS]
    assert len(ids) == len(set(ids)), "工具 ID 有重复"
    # 抽查几个官方 ID 是否存在
    for known in ("pdf-split", "pdf-merge", "word-to-pdf", "clipboard-history",
                  "file-search", "json-tools", "pdf-to-ppt"):
        assert known in ids, "缺少官方工具 {}".format(known)


def test_catalog_native_tools_are_backed_by_handlers():
    """标成本机可用的，必须真的有实现，否则前端会点出空。"""
    actions = set(tool_catalog.native_actions())
    assert actions == set(doc_tools.HANDLERS.keys())
    assert len(actions) == 9


def test_catalog_win7_blocks_external_tools():
    modern = tool_catalog.directory(has_plugin=True, legacy=False)
    legacy = tool_catalog.directory(has_plugin=True, legacy=True)
    assert modern["counts"]["blocked"] == 0
    assert modern["counts"]["external"] == 83
    assert legacy["counts"]["external"] == 0
    assert legacy["counts"]["blocked"] == 83
    # 原生工具在旧系统上照样可用
    assert legacy["counts"]["native"] == 9
    assert legacy["platform"] == "win7"


def test_catalog_without_plugin_marks_external_hint():
    data = tool_catalog.directory(has_plugin=False, legacy=False)
    external = [t for t in data["tools"] if t["availability"] == "external"]
    assert external and all("未放置 ToolKnit" in t["hint"] for t in external)


# ---------------------------------------------------------------- 页码解析
@pytest.mark.parametrize("spec,total,expected", [
    ("", 5, [0, 1, 2, 3, 4]),
    ("all", 3, [0, 1, 2]),
    ("2-3,5", 5, [1, 2, 4]),
    ("5-99", 5, [4]),
    ("3,1,3", 5, [2, 0]),
    ("1-2,4-5", 5, [0, 1, 3, 4]),
    ("9-99", 5, []),
])
def test_parse_pages(spec, total, expected):
    assert doc_tools.parse_pages(spec, total) == expected


# ---------------------------------------------------------------- 文档工具
@pytest.fixture()
def sample_pdf(tmp_path):
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=595, height=842)
    path = tmp_path / "样本.pdf"
    with open(path, "wb") as fh:
        writer.write(fh)
    return str(path)


@pytest.fixture()
def sample_images(tmp_path):
    from PIL import Image

    paths = []
    for index, color in enumerate(((255, 0, 0), (0, 160, 0), (0, 0, 255))):
        img = Image.new("RGB", (640, 480), color)
        path = tmp_path / "图{}.png".format(index + 1)
        img.save(path)
        paths.append(str(path))
    return paths


def test_pdf_split_by_ranges(sample_pdf, tmp_path):
    out = tmp_path / "拆分"
    res = doc_tools.run("pdf_split", {"src": sample_pdf, "out_dir": str(out), "ranges": "1-2,3"})
    assert res["ok"], res
    assert len(res["outputs"]) == 2
    assert all(os.path.isfile(p) for p in res["outputs"])
    assert "第1-2页" in res["outputs"][0]


def test_pdf_split_each_page(sample_pdf, tmp_path):
    res = doc_tools.run("pdf_split", {"src": sample_pdf, "out_dir": str(tmp_path / "o"), "mode": "each"})
    assert res["ok"], res
    assert len(res["outputs"]) == 3


def test_pdf_merge_keeps_page_count(sample_pdf, tmp_path):
    from pypdf import PdfReader

    first = doc_tools.run("pdf_split", {"src": sample_pdf, "out_dir": str(tmp_path / "s"), "ranges": "1-2"})
    second = doc_tools.run("pdf_split", {"src": sample_pdf, "out_dir": str(tmp_path / "s"), "ranges": "3"})
    res = doc_tools.run("pdf_merge", {"sources": first["outputs"] + second["outputs"]})
    assert res["ok"], res
    assert len(PdfReader(res["outputs"][0]).pages) == 3


def test_pdf_merge_requires_two_files(sample_pdf):
    res = doc_tools.run("pdf_merge", {"sources": [sample_pdf]})
    assert not res["ok"]
    assert "2 个" in res["error"]


def test_pdf_rotate(sample_pdf, tmp_path):
    res = doc_tools.run("pdf_rotate", {"src": sample_pdf, "out_dir": str(tmp_path / "r"),
                                       "angle": 90, "pages": "1"})
    assert res["ok"], res
    assert os.path.isfile(res["outputs"][0])


def test_pdf_rotate_rejects_bad_angle(sample_pdf, tmp_path):
    res = doc_tools.run("pdf_rotate", {"src": sample_pdf, "out_dir": str(tmp_path), "angle": 45})
    assert not res["ok"]
    assert "90" in res["error"]


def test_pdf_to_image(sample_pdf, tmp_path):
    res = doc_tools.run("pdf_to_image", {"src": sample_pdf, "out_dir": str(tmp_path / "img"),
                                          "dpi": 96, "fmt": "png"})
    assert res["ok"], res
    assert len(res["outputs"]) == 3
    assert all(p.endswith(".png") for p in res["outputs"])


def test_pdf_compress_standard(sample_pdf, tmp_path):
    res = doc_tools.run("pdf_compress", {"src": sample_pdf, "out_dir": str(tmp_path / "c")})
    assert res["ok"], res
    assert os.path.isfile(res["outputs"][0])


def test_image_to_pdf(sample_images, tmp_path):
    from pypdf import PdfReader

    res = doc_tools.run("image_to_pdf", {"images": sample_images})
    assert res["ok"], res
    assert len(PdfReader(res["outputs"][0]).pages) == 3


def test_outputs_never_overwrite(sample_pdf, tmp_path):
    out = tmp_path / "重复"
    first = doc_tools.run("pdf_split", {"src": sample_pdf, "out_dir": str(out), "ranges": "1"})
    second = doc_tools.run("pdf_split", {"src": sample_pdf, "out_dir": str(out), "ranges": "1"})
    assert first["ok"] and second["ok"]
    assert first["outputs"][0] != second["outputs"][0], "第二次输出覆盖了第一次的文件"
    assert os.path.isfile(sample_pdf), "源文件必须保留"


@pytest.mark.parametrize("action,params,needle", [
    ("pdf_split", {"src": "does-not-exist.pdf", "out_dir": ""}, "不存在"),
    ("pdf_merge", {"sources": ["a.pdf", "b.pdf"]}, "不存在"),
    ("pdf_to_image", {"src": "x.pdf", "out_dir": ""}, "不存在"),
    ("image_to_pdf", {"images": []}, "图片"),
    ("word_to_pdf", {"src": "x.txt"}, "不是 Word"),
    ("excel_to_pdf", {"src": "x.txt"}, "不是 Excel"),
])
def test_bad_inputs_return_chinese_reason(action, params, needle):
    res = doc_tools.run(action, params)
    assert not res["ok"]
    assert needle in res["error"]


def test_unknown_action():
    res = doc_tools.run("no_such_action", {})
    assert not res["ok"]
    assert "未知" in res["error"]


def test_available_lists_all_handlers():
    items = doc_tools.available()
    assert len(items) == len(doc_tools.HANDLERS)
    assert all(item["label"] for item in items)

# ---------------------------------------------------------------- 图标生成
def _make_logo(path, size=(800, 500), alpha=True):
    """造一张非正方形样本：检验中心裁方不会拉变形。"""
    from PIL import Image, ImageDraw

    mode = "RGBA" if alpha else "RGB"
    img = Image.new(mode, size, (0, 0, 0, 0) if alpha else (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((20, 20, size[0] - 20, size[1] - 20), radius=40,
                           fill=(16, 185, 129, 255) if alpha else (16, 185, 129))
    img.save(path)
    return path


def test_icon_pack_generates_png_set_and_multisize_ico(tmp_path):
    from PIL import Image

    src = _make_logo(tmp_path / "logo.png")
    out = tmp_path / "out"
    res = doc_tools.run("icon_pack", {"src": str(src), "out_dir": str(out)})
    assert res["ok"], res.get("error")
    assert len(res["outputs"]) == 9, "应为 8 张 PNG + 1 个 ICO"

    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        png = out / "logo_{}.png".format(size)
        assert png.is_file(), "缺少 {}px".format(size)
        with Image.open(png) as im:
            assert im.size == (size, size)
            assert im.mode == "RGBA", "PNG 必须保留透明通道"

    ico = out / "logo.ico"
    assert ico.is_file()
    with Image.open(ico) as im:
        sizes = sorted(im.info.get("sizes", []))
    assert (16, 16) in sizes and (256, 256) in sizes
    assert all(s <= 256 for _, s in sizes), "ICO 内不得有 256 以上的尺寸"

    assert src.is_file(), "源文件必须保留"


def test_icon_pack_keeps_square_without_distortion(tmp_path):
    """800×500 应被中心裁成 500×500，而不是压扁成 800×500 比例。"""
    src = _make_logo(tmp_path / "wide.png", size=(800, 500))
    res = doc_tools.run("icon_pack", {"src": str(src), "out_dir": str(tmp_path / "o"),
                                      "sizes": "64"})
    assert res["ok"], res.get("error")
    from PIL import Image

    with Image.open(tmp_path / "o" / "wide_64.png") as im:
        assert im.size == (64, 64)
    assert res["origin"] == 500, "非正方形应先被裁成最短边正方形"


def test_icon_pack_custom_sizes_and_dedup(tmp_path):
    src = _make_logo(tmp_path / "logo.png")
    res = doc_tools.run("icon_pack", {"src": str(src), "out_dir": str(tmp_path / "o"),
                                      "sizes": "32, 32,64,9999,abc"})
    assert res["ok"], res.get("error")
    names = [os.path.basename(p) for p in res["outputs"]]
    assert "logo_32.png" in names and "logo_64.png" in names
    assert not any("9999" in n for n in names), "超出 1024 的尺寸应被忽略"
    assert len([n for n in names if n.startswith("logo_32")]) == 1, "重复尺寸应去重"


def test_icon_pack_rejects_unsupported_inputs(tmp_path):
    svg = tmp_path / "a.svg"
    svg.write_text("<svg/>", encoding="utf-8")
    res = doc_tools.run("icon_pack", {"src": str(svg)})
    assert not res["ok"] and "矢量" in res["error"]

    txt = tmp_path / "a.txt"
    txt.write_text("x", encoding="utf-8")
    res = doc_tools.run("icon_pack", {"src": str(txt)})
    assert not res["ok"] and "不支持" in res["error"]

    res = doc_tools.run("icon_pack", {"src": str(tmp_path / "nope.png")})
    assert not res["ok"] and "不存在" in res["error"]


def test_icon_pack_icon_gen_is_native_and_no_plugin_needed(tmp_path):
    """requirement：图标生成不再依赖 ToolKnit，本机/离线/Win7 都要能用。"""
    data = tool_catalog.directory(has_plugin=False, legacy=True)
    item = next(t for t in data["tools"] if t["id"] == "icon-gen")
    assert item["availability"] == "native"
    assert item["native_action"] == "icon_pack"
