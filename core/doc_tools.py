# -*- coding: utf-8 -*-
"""原生文档工具：不依赖 ToolKnit，Win7/10/11 与离线环境都能跑。

覆盖 9 项打印现场真用得上的能力：
    pdf_split / pdf_merge / pdf_to_image / pdf_compress / pdf_rotate
    image_to_pdf / word_to_pdf / excel_to_pdf / icon_pack

约定（与项目其它模块一致）：
- 一律不改源文件：输出写到 out_dir，重名自动加 _1/_2 后缀；
- 全部函数返回 dict，失败给中文原因，不抛异常到前端；
- 依赖按需 import，缺库只影响单个功能；
- 体积与页数设上限，避免客户拿一份 500MB 扫描件把内存打满。
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

MAX_PDF_BYTES = 300 * 1024 * 1024
MAX_PAGES_RENDER = 200
MAX_IMAGES = 100
MAX_ICON_BYTES = 40 * 1024 * 1024

# 图标标准尺寸：Windows 实际用到 16/24/32/48/64/128/256；
# 512 只做成 PNG（给高清屏与设计稿用），ICO 内不放 512——
# Pillow 与 Windows 的 ICO 规范都只接受 <=256。
ICON_DEFAULT_PNGS = (16, 24, 32, 48, 64, 128, 256, 512)
ICON_ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
ICON_MAX_EDGE = 1024
_ICON_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}


# --------------------------------------------------------------------------
# 公共小工具
# --------------------------------------------------------------------------

def _fail(message: str, **extra: Any) -> Dict[str, Any]:
    out = {"ok": False, "error": message}
    out.update(extra)
    return out


def _ok(message: str, outputs: Optional[List[str]] = None, **extra: Any) -> Dict[str, Any]:
    out = {"ok": True, "message": message, "outputs": outputs or []}
    out.update(extra)
    return out


def _safe_out(out_dir: Path, name: str) -> Path:
    """在 out_dir 下拿到一个不冲突的文件名，绝不覆盖已有文件。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(name).stem
    suffix = Path(name).suffix
    target = out_dir / name
    index = 1
    while target.exists():
        target = out_dir / "{}_{}{}".format(stem, index, suffix)
        index += 1
        if index > 999:
            break
    return target


def _check_pdf(src: str) -> Optional[Dict[str, Any]]:
    path = Path(str(src or "")).expanduser()
    if not path.is_file():
        return _fail("文件不存在：{}".format(src))
    if path.suffix.lower() != ".pdf":
        return _fail("不是 PDF 文件：{}".format(path.name))
    try:
        size = path.stat().st_size
    except Exception as exc:
        return _fail("读不到文件信息：{}".format(exc))
    if size > MAX_PDF_BYTES:
        return _fail("文件太大（{} MB），请控制在 300MB 以内".format(round(size / 1048576)))
    if size == 0:
        return _fail("文件是空的（0 字节）")
    return None


def _reader(src: str):
    """打开 PDF；加密的先试空密码，失败给可读提示。"""
    from pypdf import PdfReader
    reader = PdfReader(src)
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            return None, _fail("这份 PDF 有打开密码，请先在「PDF 解密」里处理，或提供密码")
    return reader, None


def parse_pages(spec: str, total: int) -> List[int]:
    """把 "1-3,5,7-9" 解析成 0 基页索引列表；按输入顺序去重。

    空或 "all" 表示全部页。越界页会被跳过而不是报错——现场常遇到
    客户按 PDF 阅读器上的页数（含封面）填，宽容一点更实用。
    """
    text = str(spec or "").strip()
    if not text or text.lower() in ("all", "*", "全部"):
        return list(range(total))
    picked: List[int] = []
    seen = set()
    for chunk in re.split(r"[,，;；\s]+", text):
        if not chunk:
            continue
        m = re.fullmatch(r"(\d+)\s*[-~至]\s*(\d+)", chunk)
        if m:
            start, end = int(m.group(1)), int(m.group(2))
            if start > end:
                start, end = end, start
            for n in range(start, end + 1):
                idx = n - 1
                if 0 <= idx < total and idx not in seen:
                    seen.add(idx)
                    picked.append(idx)
        elif chunk.isdigit():
            idx = int(chunk) - 1
            if 0 <= idx < total and idx not in seen:
                seen.add(idx)
                picked.append(idx)
    return picked


# --------------------------------------------------------------------------
# PDF：拆分 / 合并 / 旋转
# --------------------------------------------------------------------------

def pdf_split(src: str, out_dir: str, ranges: str = "", mode: str = "ranges") -> Dict[str, Any]:
    """按区间拆成多个文件；mode=each 表示一页一个文件。"""
    bad = _check_pdf(src)
    if bad:
        return bad
    reader, err = _reader(src)
    if err:
        return err
    total = len(reader.pages)
    if total == 0:
        return _fail("这份 PDF 没有页面")
    out = Path(str(out_dir or Path(src).parent)).expanduser()
    sources = Path(src)
    outputs: List[str] = []

    if mode == "each":
        groups = [[i] for i in range(total)]
        for idx_list in groups:
            writer = _writer_from(reader, idx_list)
            target = _safe_out(out, "{}_第{}页.pdf".format(sources.stem, idx_list[0] + 1))
            with open(target, "wb") as fh:
                writer.write(fh)
            outputs.append(str(target))
        return _ok("已按页拆成 {} 个文件".format(len(outputs)), outputs)

    if not str(ranges or "").strip():
        return _fail("请填写要拆开的页码区间，例如 1-3,5,8-10")
    # 分段：每段一个文件
    segments: List[List[int]] = []
    for chunk in re.split(r"[,，;；]+", str(ranges)):
        chunk = chunk.strip()
        if not chunk:
            continue
        pages = parse_pages(chunk, total)
        if pages:
            segments.append(pages)
    if not segments:
        return _fail("没有解析出有效页码，本文件共 {} 页".format(total))

    for seg in segments:
        writer = _writer_from(reader, seg)
        label = "第{}{}页".format(
            seg[0] + 1,
            "" if len(seg) == 1 else "-{}".format(seg[-1] + 1),
        )
        target = _safe_out(out, "{}_{}.pdf".format(sources.stem, label))
        with open(target, "wb") as fh:
            writer.write(fh)
        outputs.append(str(target))
    return _ok("已拆成 {} 个文件".format(len(outputs)), outputs)


def _writer_from(reader, page_indexes: Sequence[int]):
    from pypdf import PdfWriter
    writer = PdfWriter()
    for idx in page_indexes:
        writer.add_page(reader.pages[idx])
    return writer


def pdf_merge(sources: Sequence[str], out_path: str = "") -> Dict[str, Any]:
    files = [str(s) for s in (sources or []) if str(s).strip()]
    if len(files) < 2:
        return _fail("至少选 2 个 PDF 才能合并")
    readers = []
    for path in files:
        bad = _check_pdf(path)
        if bad:
            return bad
        reader, err = _reader(path)
        if err:
            return err
        readers.append(reader)
    from pypdf import PdfWriter
    writer = PdfWriter()
    total = 0
    for reader in readers:
        for page in reader.pages:
            writer.add_page(page)
            total += 1
    first = Path(files[0])
    target = Path(str(out_path)) if str(out_path or "").strip() else _safe_out(
        first.parent, "{}_合并.pdf".format(first.stem))
    if target.exists() and not str(out_path or "").strip():
        target = _safe_out(first.parent, target.name)
    with open(target, "wb") as fh:
        writer.write(fh)
    return _ok("已把 {} 个文件合并成 {} 页".format(len(readers), total), [str(target)])


def pdf_rotate(src: str, out_dir: str, angle: int = 90, pages: str = "") -> Dict[str, Any]:
    bad = _check_pdf(src)
    if bad:
        return bad
    try:
        angle = int(angle)
    except Exception:
        angle = 90
    angle = angle % 360
    if angle not in (90, 180, 270):
        return _fail("旋转角度只能是 90 / 180 / 270 度")
    reader, err = _reader(src)
    if err:
        return err
    total = len(reader.pages)
    picked = parse_pages(pages, total)
    if not picked:
        return _fail("没有解析出有效页码，本文件共 {} 页".format(total))
    from pypdf import PdfWriter
    writer = PdfWriter()
    wanted = set(picked)
    for idx in range(total):
        page = reader.pages[idx]
        if idx in wanted:
            rotated = page.rotate(angle)
            if rotated is not None:
                page = rotated
        writer.add_page(page)
    source = Path(src)
    out = Path(str(out_dir or source.parent)).expanduser()
    target = _safe_out(out, "{}_旋转{}.pdf".format(source.stem, angle))
    with open(target, "wb") as fh:
        writer.write(fh)
    return _ok("已旋转 {} 页（{} 度）".format(len(picked), angle), [str(target)])


# --------------------------------------------------------------------------
# PDF：压缩
# --------------------------------------------------------------------------

def pdf_compress(src: str, out_dir: str, level: str = "standard") -> Dict[str, Any]:
    """standard：重写对象 + 压缩流（保留文字层）；strong：渲染成图片重建。"""
    bad = _check_pdf(src)
    if bad:
        return bad
    source = Path(src)
    out = Path(str(out_dir or source.parent)).expanduser()
    before = source.stat().st_size

    if level == "strong":
        return _pdf_compress_by_render(source, out, before)

    reader, err = _reader(src)
    if err:
        return err
    from pypdf import PdfWriter
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    try:
        for page in writer.pages:
            page.compress_content_streams()
    except Exception:
        pass
    try:
        writer.compress_identical_objects(remove_identicals=True, remove_orphans=True)
    except Exception:
        pass
    target = _safe_out(out, "{}_压缩.pdf".format(source.stem))
    with open(target, "wb") as fh:
        writer.write(fh)
    after = target.stat().st_size
    return _ok(
        "压缩完成：{} MB → {} MB（保留文字层）".format(
            round(before / 1048576, 1), round(after / 1048576, 1)),
        [str(target)],
        before=before, after=after,
    )


def _pdf_compress_by_render(source: Path, out: Path, before: int) -> Dict[str, Any]:
    """强力压缩：逐页渲染成 JPEG 再拼回 PDF。会丢文字层，需在 UI 里说明。"""
    import pypdfium2 as pdfium
    from PIL import Image
    doc = pdfium.PdfDocument(str(source))
    total = len(doc)
    if total > MAX_PAGES_RENDER:
        return _fail("页数太多（{} 页），强力压缩建议控制在 {} 页内".format(total, MAX_PAGES_RENDER))
    images = []
    try:
        for idx in range(total):
            page = doc[idx]
            bitmap = page.render(scale=1.5)
            pil = bitmap.to_pil()
            if pil.mode != "RGB":
                pil = pil.convert("RGB")
            images.append(pil)
    finally:
        try:
            doc.close()
        except Exception:
            pass
    target = _safe_out(out, "{}_压缩_图片版.pdf".format(source.stem))
    if not images:
        return _fail("渲染失败，没有可输出的页面")
    first, rest = images[0], images[1:]
    first.save(target, "PDF", resolution=150.0, save_all=True, append_images=rest,
               quality=60, optimize=True)
    after = target.stat().st_size
    return _ok(
        "强力压缩完成：{} MB → {} MB（文字层已转成图片，不能再选中文字）".format(
            round(before / 1048576, 1), round(after / 1048576, 1)),
        [str(target)],
        before=before, after=after,
    )


# --------------------------------------------------------------------------
# PDF → 图片
# --------------------------------------------------------------------------

def pdf_to_image(src: str, out_dir: str, dpi: int = 150,
                 fmt: str = "png", pages: str = "") -> Dict[str, Any]:
    bad = _check_pdf(src)
    if bad:
        return bad
    try:
        dpi = max(72, min(int(dpi), 400))
    except Exception:
        dpi = 150
    fmt = "jpg" if str(fmt).lower() in ("jpg", "jpeg") else "png"
    import pypdfium2 as pdfium
    source = Path(src)
    out = Path(str(out_dir or source.parent)).expanduser()
    doc = pdfium.PdfDocument(str(source))
    total = len(doc)
    picked = parse_pages(pages, total)
    if not picked:
        return _fail("没有解析出有效页码，本文件共 {} 页".format(total))
    if len(picked) > MAX_PAGES_RENDER:
        return _fail("一次最多导出 {} 页，请用页码筛选".format(MAX_PAGES_RENDER))
    scale = dpi / 72.0
    outputs: List[str] = []
    try:
        for idx in picked:
            page = doc[idx]
            bitmap = page.render(scale=scale)
            pil = bitmap.to_pil()
            if fmt == "jpg" and pil.mode != "RGB":
                pil = pil.convert("RGB")
            target = _safe_out(out, "{}_第{}页.{}".format(source.stem, idx + 1, fmt))
            if fmt == "jpg":
                pil.save(target, "JPEG", quality=88, optimize=True)
            else:
                pil.save(target, "PNG", optimize=True)
            outputs.append(str(target))
    finally:
        try:
            doc.close()
        except Exception:
            pass
    return _ok("已导出 {} 张图片（{} DPI）".format(len(outputs), dpi), outputs)


# --------------------------------------------------------------------------
# 图片 → PDF
# --------------------------------------------------------------------------

def image_to_pdf(images: Sequence[str], out_path: str = "", page: str = "a4",
                 margin_mm: float = 10.0) -> Dict[str, Any]:
    files = [str(p) for p in (images or []) if str(p).strip()]
    if not files:
        return _fail("请先选择图片（JPG / PNG / BMP / WebP）")
    if len(files) > MAX_IMAGES:
        return _fail("最多 {} 张图片".format(MAX_IMAGES))
    from PIL import Image
    dpi = 150.0
    mm = dpi / 25.4
    if str(page).lower() == "fit":
        size_mode = "fit"
        box = None
    else:
        size_mode = "a4"
        box = (int(210 * mm), int(297 * mm))
    margin = int(float(margin_mm) * mm)

    pages_pil = []
    for path in files:
        p = Path(path)
        if not p.is_file():
            return _fail("图片不存在：{}".format(path))
        try:
            im = Image.open(str(p))
            im.load()
        except Exception as exc:
            return _fail("打不开图片 {}：{}".format(p.name, exc))
        if getattr(im, "n_frames", 1) > 1:
            im.seek(0)  # 动图只取首帧
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            background = Image.new("RGB", im.size, (255, 255, 255))
            background.paste(im, mask=im.split()[-1])
            im = background
        elif im.mode != "RGB":
            im = im.convert("RGB")

        if size_mode == "fit":
            pages_pil.append(im)
            continue
        inner_w = max(box[0] - margin * 2, 100)
        inner_h = max(box[1] - margin * 2, 100)
        ratio = min(inner_w / im.width, inner_h / im.height)
        new_size = (max(int(im.width * ratio), 1), max(int(im.height * ratio), 1))
        resized = im.resize(new_size, Image.LANCZOS)
        canvas = Image.new("RGB", box, (255, 255, 255))
        canvas.paste(resized, ((box[0] - new_size[0]) // 2, (box[1] - new_size[1]) // 2))
        pages_pil.append(canvas)

    if str(out_path or "").strip():
        target = Path(str(out_path))
        target.parent.mkdir(parents=True, exist_ok=True)
    else:
        target = _safe_out(Path(files[0]).parent, "{}.pdf".format(Path(files[0]).stem))
    first, rest = pages_pil[0], pages_pil[1:]
    first.save(target, "PDF", resolution=dpi, save_all=True, append_images=rest)
    size_mb = round(target.stat().st_size / 1048576, 1)
    return _ok("已把 {} 张图片合成 PDF（{} MB）".format(len(pages_pil), size_mb), [str(target)])


# --------------------------------------------------------------------------
# 图标生成：一张方图 → 多尺寸 PNG + 一个多尺寸 ICO
# --------------------------------------------------------------------------

def _parse_sizes(spec: str, fallback: Sequence[int]) -> List[int]:
    """解析 "16,32,48" 这类尺寸串；非法项忽略，全空则用默认值。"""
    text = str(spec or "").strip()
    if not text:
        return list(fallback)
    picked = []
    for piece in re.split(r"[,，;；\sxX*]+", text):
        if not piece or not piece.isdigit():
            continue
        size = int(piece)
        if 8 <= size <= ICON_MAX_EDGE:
            picked.append(size)
    return sorted(set(picked)) or list(fallback)


def _square(img):
    """取中心正方形：图标必须 1:1，直接压扁会把 logo 拉变形。"""
    width, height = img.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    return img.crop((left, top, left + side, top + side))


def icon_pack(src: str, out_dir: str = "", sizes: str = "") -> Dict[str, Any]:
    """生成图标包：多尺寸 PNG + 一个含多档尺寸的 ICO。

    典型用途：客户做门头招牌 / 名片 / 网页 favicon / 程序 exe 图标，
    拿来一张方图就能一次出全套，不用再装一堆小工具。
    """
    path = Path(str(src or "")).expanduser()
    if not path.is_file():
        return _fail("文件不存在：{}".format(src))
    ext = path.suffix.lower()
    if ext == ".svg":
        return _fail("SVG 是矢量图，需要先导出成 PNG 再用。"
                     "（可用浏览器打开 SVG 右键另存，或让设计给 1024×1024 的 PNG）")
    if ext not in _ICON_EXT:
        return _fail("不支持的图片格式：{}".format(ext or "无扩展名"))
    try:
        if path.stat().st_size > MAX_ICON_BYTES:
            return _fail("图片超过 {} MB，请先压缩再生成".format(MAX_ICON_BYTES // (1024 * 1024)))
    except OSError as exc:
        return _fail("读不到这个文件：{}".format(exc))

    try:
        from PIL import Image
    except Exception as exc:
        return _fail("缺少图像库 Pillow：{}".format(exc))

    try:
        with Image.open(str(path)) as raw:
            raw.load()
            base = raw.convert("RGBA")
    except Exception as exc:
        return _fail("这张图片打不开：{}".format(exc))

    base = _square(base)
    origin = base.size[0]
    png_sizes = _parse_sizes(sizes, ICON_DEFAULT_PNGS)
    target_dir = Path(str(out_dir or "")).expanduser() if str(out_dir or "").strip() else path.parent
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
    stem = path.stem or "icon"

    outputs: List[str] = []
    try:
        for size in png_sizes:
            canvas = base.resize((size, size), resample)
            target = _safe_out(target_dir, "{}_{}.png".format(stem, size))
            canvas.save(str(target), format="PNG", optimize=True)
            outputs.append(str(target))
        ico_target = _safe_out(target_dir, "{}.ico".format(stem))
        base.save(str(ico_target), format="ICO", sizes=[(s, s) for s in ICON_ICO_SIZES])
        outputs.append(str(ico_target))
    except Exception as exc:
        return _fail("生成图标失败：{}".format(exc))

    message = "已生成 {} 张 PNG + 1 个多尺寸 ICO（{}-{}px 共 {} 档）".format(
        len(png_sizes), png_sizes[0], png_sizes[-1], len(ICON_ICO_SIZES))
    warnings: List[str] = []
    if origin < 1024:
        warnings.append("原图 {}×{}，放大到 512 会偏模糊；做成品建议 1024×1024 起".format(origin, origin))
    return _ok(message, outputs, warnings=warnings, origin=origin)


# --------------------------------------------------------------------------
# Office（Word / Excel / PPT）→ PDF：走本机 COM
# --------------------------------------------------------------------------

_WORD_EXT = {".doc", ".docx", ".rtf", ".odt"}
_EXCEL_EXT = {".xls", ".xlsx", ".xlsm", ".ods"}
_PPT_EXT = {".ppt", ".pptx", ".odp"}


def _office_kind(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in _WORD_EXT:
        return "word"
    if ext in _EXCEL_EXT:
        return "excel"
    if ext in _PPT_EXT:
        return "ppt"
    return ""


def office_to_pdf(src: str, out_dir: str = "") -> Dict[str, Any]:
    """用本机装的 Office 转 PDF：排版最接近原文件，客户打印不会错位。"""
    path = Path(str(src or "")).expanduser()
    if not path.is_file():
        return _fail("文件不存在：{}".format(src))
    kind = _office_kind(path)
    if not kind:
        return _fail("只支持 Word / Excel / PPT 文件：{}".format(path.suffix or "无扩展名"))
    try:
        import pythoncom  # noqa: F401  pywin32
        import win32com.client as win32
    except Exception:
        return _fail("本机缺少 pywin32 组件，Office 转 PDF 不可用")

    out = Path(str(out_dir or path.parent)).expanduser()
    target = _safe_out(out, "{}.pdf".format(path.stem))
    import pythoncom

    app = None
    doc = None
    try:
        pythoncom.CoInitialize()
        if kind == "word":
            app = win32.DispatchEx("Word.Application")
            app.Visible = False
            app.DisplayAlerts = 0
            doc = app.Documents.Open(str(path.resolve()), ReadOnly=True)
            doc.ExportAsFixedFormat(str(target.resolve()), 17)  # 17 = PDF
        elif kind == "excel":
            app = win32.DispatchEx("Excel.Application")
            app.Visible = False
            app.DisplayAlerts = False
            doc = app.Workbooks.Open(str(path.resolve()), ReadOnly=True)
            doc.ExportAsFixedFormat(0, str(target.resolve()))  # 0 = PDF
        else:
            app = win32.DispatchEx("PowerPoint.Application")
            doc = app.Presentations.Open(str(path.resolve()), WithWindow=False)
            doc.SaveAs(str(target.resolve()), 32)  # 32 = PDF
    except Exception as exc:
        return _fail("转换失败，本机可能没装 Office：{}".format(exc))
    finally:
        try:
            if doc is not None:
                doc.Close(False)
        except Exception:
            pass
        try:
            if app is not None:
                app.Quit()
        except Exception:
            pass
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass

    if not target.is_file():
        return _fail("没有生成 PDF，请检查本机 Office 是否可用")
    return _ok("已转成 PDF：{}".format(target.name), [str(target)])


def word_to_pdf(src: str, out_dir: str = "") -> Dict[str, Any]:
    path = Path(str(src or "")).expanduser()
    if path.suffix.lower() not in _WORD_EXT:
        return _fail("这不是 Word 文件")
    return office_to_pdf(src, out_dir)


def excel_to_pdf(src: str, out_dir: str = "") -> Dict[str, Any]:
    path = Path(str(src or "")).expanduser()
    if path.suffix.lower() not in _EXCEL_EXT:
        return _fail("这不是 Excel 文件")
    return office_to_pdf(src, out_dir)


# --------------------------------------------------------------------------
# 统一入口
# --------------------------------------------------------------------------

HANDLERS = {
    "pdf_split": pdf_split,
    "pdf_merge": pdf_merge,
    "pdf_to_image": pdf_to_image,
    "pdf_compress": pdf_compress,
    "pdf_rotate": pdf_rotate,
    "image_to_pdf": image_to_pdf,
    "word_to_pdf": word_to_pdf,
    "excel_to_pdf": excel_to_pdf,
    "icon_pack": icon_pack,
}

LABELS = {
    "pdf_split": "PDF 拆分",
    "pdf_merge": "PDF 合并",
    "pdf_to_image": "PDF 转图片",
    "pdf_compress": "PDF 压缩",
    "pdf_rotate": "页面旋转",
    "image_to_pdf": "图片转 PDF",
    "word_to_pdf": "Word 转 PDF",
    "excel_to_pdf": "Excel 转 PDF",
    "icon_pack": "图标生成",
}


def run(action: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """按动作 ID 执行；params 直接透传给对应函数。"""
    key = str(action or "").strip()
    handler = HANDLERS.get(key)
    if handler is None:
        return _fail("未知的文档动作：{}".format(action or "(空)"))
    data = dict(params or {})
    try:
        return handler(**data)
    except TypeError as exc:
        return _fail("参数不对：{}".format(exc))
    except Exception as exc:
        return _fail("{} 执行失败：{}".format(LABELS.get(key, key), exc))


def available() -> List[Dict[str, Any]]:
    """列出本机可用的原生文档动作（供前端展示能力边界）。"""
    items = []
    for action in HANDLERS:
        items.append({"action": action, "label": LABELS.get(action, action)})
    return items