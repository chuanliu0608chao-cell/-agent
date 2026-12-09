# -*- coding: utf-8 -*-
"""office_convert 测试：COM/CLI/soffice 全部打桩，配置指向临时目录。"""
import json
import subprocess
from pathlib import Path

import pytest

from core import office_convert as oc
import config as app_config


@pytest.fixture()
def ocenv(tmp_path, monkeypatch):
    """把 config 的读写与 data_root 指向临时目录，返回命名空间。"""
    ns = type("NS", (), {})()
    ns.tmp = tmp_path
    ns.config = {}

    def load():
        return json.loads(json.dumps(ns.config))  # 深拷贝，避免 save 串味

    def save(cfg):
        ns.config = cfg

    monkeypatch.setattr(app_config, "load_config", load)
    monkeypatch.setattr(app_config, "save_config", save)
    # 屏蔽本机真实安装的 Filee/LibreOffice 候选路径，保证发现逻辑可测
    for var in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)", "TEMP"):
        monkeypatch.delenv(var, raising=False)
    # 屏蔽仓库内相对 __file__ 的 tools/Filee 候选
    monkeypatch.setattr(oc, "__file__", str(tmp_path / "office_convert.py"))
    # soffice/filee 的 which 与候选路径一律不命中，除非显式覆盖
    monkeypatch.setattr(oc.shutil, "which", lambda name: None)
    return ns


# ── 扩展名集合 ─────────────────────────────────────────────

def test_office_ext_members():
    assert oc.WORD_EXT <= oc.OFFICE_EXT
    assert oc.EXCEL_EXT <= oc.OFFICE_EXT
    assert oc.PPT_EXT <= oc.OFFICE_EXT
    assert ".docx" in oc.OFFICE_EXT
    assert ".pdf" not in oc.OFFICE_EXT


# ── filee / soffice 发现 ─────────────────────────────────────────────

def test_find_filee_configured(ocenv, tmp_path, monkeypatch):
    exe = tmp_path / "filee-cli.exe"
    exe.write_bytes(b"x")
    oc.set_filee_path(str(exe))
    assert oc.find_filee() == str(exe)


def test_set_filee_path_persists_and_strips(ocenv, tmp_path):
    oc.set_filee_path("  " + str(tmp_path / "f.exe") + "  ")
    assert ocenv.config["converters"]["filee_path"] == str(tmp_path / "f.exe")


def test_find_filee_none_found(ocenv):
    assert oc.find_filee() == ""


def test_find_soffice_configured_and_missing(ocenv, tmp_path):
    exe = tmp_path / "soffice.exe"
    exe.write_bytes(b"x")
    ocenv.config["converters"] = {"soffice_path": str(exe)}
    assert oc.find_soffice() == str(exe)
    ocenv.config["converters"] = {"soffice_path": str(tmp_path / "nope.exe")}
    assert oc.find_soffice() == ""


def test_office_com_available_flag(monkeypatch):
    import sys
    real = sys.modules.get("win32com.client")

    class _Fake:
        pass

    monkeypatch.setitem(sys.modules, "win32com.client", _Fake)
    assert oc.office_com_available() is True
    monkeypatch.setitem(sys.modules, "win32com.client", None)
    # 置 None 时 import 会抛 ImportError
    assert oc.office_com_available() is False


def test_converters_shape(ocenv, monkeypatch):
    monkeypatch.setattr(oc, "office_com_available", lambda: False)
    shape = oc.converters()
    assert shape["office_com"] is False
    assert shape["filee"] == ""
    assert shape["libreoffice"] == ""
    assert ".docx" in shape["formats"]


# ── _office_com 各分支 ─────────────────────────────────────────────

def _make_com_word(tmp_path):
    """构造一个 Word COM 假对象，ExportAsFixedFormat 时写出 PDF。"""
    events = []

    class Doc:
        def ExportAsFixedFormat(self, path, fmt):
            events.append(("word", fmt))
            Path(path).write_bytes(b"%PDF-1.4")

        def Close(self, save):
            events.append(("close_doc", save))

    class App:
        Visible = True
        DisplayAlerts = 1

        def Documents_open(self, *a):
            return Doc()

        Quit = lambda self: events.append(("quit",))

    app = App()
    type(app).Documents = type("D", (), {"Open": lambda self, *a, **k: Doc()})()

    class Win32:
        @staticmethod
        def DispatchEx(name):
            events.append(("dispatch", name))
            return app

    import types
    fake = types.ModuleType("win32com.client")
    fake.DispatchEx = Win32.DispatchEx
    return fake, events


def test_office_com_word(tmp_path, monkeypatch):
    src = tmp_path / "a.docx"
    src.write_bytes(b"doc")
    pdf = tmp_path / "a.pdf"
    fake, events = _make_com_word(tmp_path)
    import sys, types

    def coinit():
        events.append(("coinit",))

    def counit():
        events.append(("counit",))

    pythoncom = types.ModuleType("pythoncom")
    pythoncom.CoInitialize = coinit
    pythoncom.CoUninitialize = counit
    monkeypatch.setitem(sys.modules, "pythoncom", pythoncom)
    # pythoncom 必须先于 win32com.client 注册：
    # import 语句会经由已存在的 win32com 包对象绑定 client 子模块属性
    monkeypatch.setitem(sys.modules, "win32com.client", fake)
    # 若真实 win32com 包已在会话早期被导入，import win32com.client 会先
    # 命中包对象的 client 属性；把假模块同时挂上去，结束后恢复
    parent = sys.modules.get("win32com")
    if parent is not None:
        monkeypatch.setattr(parent, "client", fake, raising=False)

    assert oc._office_com(src, pdf) is True
    assert pdf.is_file()
    assert ("dispatch", "Word.Application") in events
    assert ("word", 17) in events
    assert ("quit",) in events
    assert ("counit",) in events


def test_office_com_unsupported_ext(tmp_path, monkeypatch):
    import sys, types
    src = tmp_path / "a.txt"
    src.write_bytes(b"x")
    fake, _ = _make_com_word(tmp_path)
    pythoncom = types.ModuleType("pythoncom")
    pythoncom.CoInitialize = lambda: None
    pythoncom.CoUninitialize = lambda: None
    monkeypatch.setitem(sys.modules, "win32com.client", fake)
    monkeypatch.setitem(sys.modules, "pythoncom", pythoncom)
    assert oc._office_com(src, tmp_path / "a.pdf") is False


def test_office_com_dispatch_failure(tmp_path, monkeypatch):
    import sys, types
    src = tmp_path / "a.docx"
    src.write_bytes(b"doc")

    class Win32:
        @staticmethod
        def DispatchEx(name):
            raise OSError("no office")

    fake = types.ModuleType("win32com.client")
    fake.DispatchEx = Win32.DispatchEx
    pythoncom = types.ModuleType("pythoncom")
    pythoncom.CoInitialize = lambda: None
    pythoncom.CoUninitialize = lambda: None
    monkeypatch.setitem(sys.modules, "win32com.client", fake)
    monkeypatch.setitem(sys.modules, "pythoncom", pythoncom)
    assert oc._office_com(src, tmp_path / "a.pdf") is False


# ── _filee / _libreoffice 子进程 ─────────────────────────────────────────────

def _fake_run(mk_pdf):
    def run(cmd, **kw):
        # 按参数里是否带 outdir / -o 决定写哪个
        outdir = None
        for i, a in enumerate(cmd):
            if a == "-o":
                outdir = cmd[i + 1]
            elif a == "--outdir":
                outdir = cmd[i + 1]
        if outdir and mk_pdf:
            stem = Path(cmd[cmd.index(str(Path(cmd[2]))) if False else cmd[-1]]).stem
            (Path(outdir) / (stem + ".pdf")).write_bytes(b"%PDF-1.4")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    return run


def test_filee_convert_ok(tmp_path, monkeypatch):
    exe = tmp_path / "filee-cli.exe"
    src = tmp_path / "report.docx"
    src.write_bytes(b"d")
    outdir = tmp_path / "out"
    outdir.mkdir()

    def run(cmd, **kw):
        (outdir / "report.pdf").write_bytes(b"%PDF")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(oc.subprocess, "run", run)
    got = oc._filee_convert(str(exe), src, outdir)
    assert got is not None and got.name == "report.pdf"


def test_filee_convert_no_output(tmp_path, monkeypatch):
    exe = tmp_path / "filee-cli.exe"
    src = tmp_path / "report.docx"
    src.write_bytes(b"d")
    outdir = tmp_path / "out"
    outdir.mkdir()
    monkeypatch.setattr(oc.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "err"))
    assert oc._filee_convert(str(exe), src, outdir) is None


def test_filee_convert_exception(tmp_path, monkeypatch):
    exe = tmp_path / "filee-cli.exe"
    src = tmp_path / "report.docx"
    src.write_bytes(b"d")
    outdir = tmp_path / "out"
    outdir.mkdir()

    def boom(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 180)

    monkeypatch.setattr(oc.subprocess, "run", boom)
    assert oc._filee_convert(str(exe), src, outdir) is None


def test_libreoffice_convert_ok_and_fail(tmp_path, monkeypatch):
    exe = tmp_path / "soffice.exe"
    src = tmp_path / "old.doc"
    src.write_bytes(b"d")
    outdir = tmp_path / "out"
    outdir.mkdir()

    def run_ok(cmd, **kw):
        (outdir / "old.pdf").write_bytes(b"%PDF")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(oc.subprocess, "run", run_ok)
    got = oc._libreoffice_convert(str(exe), src, outdir)
    assert got is not None and got.name == "old.pdf"

    # 清掉上一阶段的产物，验证失败路径：子进程成功但未生成 PDF
    got.unlink()
    monkeypatch.setattr(oc.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""))
    assert oc._libreoffice_convert(str(exe), src, outdir) is None


# ── convert_to_pdf 主流程 ─────────────────────────────────────────────

def test_convert_missing_file(ocenv, tmp_path):
    r = oc.convert_to_pdf(str(tmp_path / "nope.docx"))
    assert r["ok"] is False
    assert "文件不存在" in r["error"]


def test_convert_unsupported_ext(ocenv, tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"x")
    r = oc.convert_to_pdf(str(f))
    assert r["ok"] is False
    assert "不支持" in r["error"]


def test_convert_no_converter_available(ocenv, tmp_path, monkeypatch):
    f = tmp_path / "a.docx"
    f.write_bytes(b"x")
    monkeypatch.setattr(oc, "office_com_available", lambda: False)
    monkeypatch.setattr(oc, "find_filee", lambda: "")
    monkeypatch.setattr(oc, "find_soffice", lambda: "")
    r = oc.convert_to_pdf(str(f))
    assert r["ok"] is False
    assert "未检测到" in r["error"]


def test_convert_via_office_com(ocenv, tmp_path, monkeypatch):
    import sys, types
    f = tmp_path / "a.docx"
    f.write_bytes(b"x")
    pdf_out = tmp_path / "out"
    pdf_out.mkdir()

    # 让 _office_com 成功
    def fake_com(src, pdf):
        pdf.write_bytes(b"%PDF")
        return True

    monkeypatch.setattr(oc, "office_com_available", lambda: True)
    monkeypatch.setattr(oc, "_office_com", fake_com)
    r = oc.convert_to_pdf(str(f), str(pdf_out))
    assert r["ok"] is True
    assert r["converter"] == "Office COM"
    assert r["path"] == str(pdf_out / "a.pdf")


def test_convert_falls_back_to_filee(ocenv, tmp_path, monkeypatch):
    f = tmp_path / "a.docx"
    f.write_bytes(b"x")
    outdir = tmp_path / "out"
    outdir.mkdir()
    monkeypatch.setattr(oc, "office_com_available", lambda: False)
    monkeypatch.setattr(oc, "find_filee", lambda: str(tmp_path / "filee-cli.exe"))
    monkeypatch.setattr(oc, "find_soffice", lambda: "")

    def filee_ok(exe, src, odir):
        (odir / "a.pdf").write_bytes(b"%PDF")
        return odir / "a.pdf"

    monkeypatch.setattr(oc, "_filee_convert", filee_ok)
    r = oc.convert_to_pdf(str(f), str(outdir))
    assert r["ok"] is True
    assert r["converter"] == "Filee"


def test_convert_falls_back_to_libreoffice(ocenv, tmp_path, monkeypatch):
    f = tmp_path / "a.doc"
    f.write_bytes(b"x")
    outdir = tmp_path / "out"
    outdir.mkdir()
    monkeypatch.setattr(oc, "office_com_available", lambda: False)
    monkeypatch.setattr(oc, "find_filee", lambda: "")
    monkeypatch.setattr(oc, "find_soffice", lambda: str(tmp_path / "soffice.exe"))

    def lo_ok(exe, src, odir):
        (odir / "a.pdf").write_bytes(b"%PDF")
        return odir / "a.pdf"

    monkeypatch.setattr(oc, "_libreoffice_convert", lo_ok)
    r = oc.convert_to_pdf(str(f), str(outdir))
    assert r["ok"] is True
    assert r["converter"] == "LibreOffice"


def test_convert_all_fail_aggregates_errors(ocenv, tmp_path, monkeypatch):
    f = tmp_path / "a.docx"
    f.write_bytes(b"x")
    outdir = tmp_path / "out"
    outdir.mkdir()
    monkeypatch.setattr(oc, "office_com_available", lambda: True)
    monkeypatch.setattr(oc, "_office_com", lambda s, p: False)
    monkeypatch.setattr(oc, "find_filee", lambda: str(tmp_path / "f.exe"))
    monkeypatch.setattr(oc, "_filee_convert", lambda e, s, o: None)
    monkeypatch.setattr(oc, "find_soffice", lambda: str(tmp_path / "s.exe"))
    monkeypatch.setattr(oc, "_libreoffice_convert", lambda e, s, o: None)
    r = oc.convert_to_pdf(str(f), str(outdir))
    assert r["ok"] is False
    assert "Office COM 失败" in r["error"]
    assert "Filee 转换失败" in r["error"]
    assert "LibreOffice 转换失败" in r["error"]
