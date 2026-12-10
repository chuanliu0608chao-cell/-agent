# -*- coding: utf-8 -*-
"""OnePrinter 打印桥接测试：只本地、只选中文件、白名单、审计。不真的打印。"""
import base64
from pathlib import Path

import core.oneprinter_print as op


def _file(tmp_path, name, content=b"hello"):
    path = tmp_path / name
    path.write_bytes(content)
    return str(path)


def test_rejects_unsupported_extension(tmp_path):
    path = _file(tmp_path, "a.txt")
    result = op.print_files([path])
    assert result["ok"] is False
    assert "不支持" in result["error"]


def test_rejects_oversize(tmp_path, monkeypatch):
    monkeypatch.setattr(op, "MAX_FILE_BYTES", 3)
    path = _file(tmp_path, "a.png", b"12345")
    result = op.print_files([path])
    assert result["ok"] is False
    assert "超过单文件" in result["error"]


def test_rejects_too_many_pages(tmp_path, monkeypatch):
    path = _file(tmp_path, "a.pdf", b"%PDF-1.4")
    monkeypatch.setattr(op, "_pdf_pages", lambda _p: 201)
    result = op.print_files([path])
    assert result["ok"] is False
    assert "页" in result["error"]


def test_payload_is_base64_and_local_only(tmp_path, monkeypatch):
    path = _file(tmp_path, "a.png", b"hello")
    monkeypatch.setattr(op, "audit_path", lambda: tmp_path / "audit.jsonl")
    seen = {}

    def fake_post(port, payload, timeout=120):
        seen["port"] = port
        seen["payload"] = payload
        return 200, "ok"

    monkeypatch.setattr(op, "_post", fake_post)
    result = op.print_files([path], copies=2)

    assert result["ok"] is True
    assert result["ok_count"] == 1
    assert seen["port"] == 10081
    assert "url" not in seen["payload"]
    assert base64.b64decode(seen["payload"]["base64"]) == b"hello"
    assert seen["payload"]["copies"] == 2
    audit = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "a.png" in audit and result["audit"]


def test_falls_back_to_second_port(tmp_path, monkeypatch):
    path = _file(tmp_path, "a.jpg", b"x")
    monkeypatch.setattr(op, "audit_path", lambda: tmp_path / "audit.jsonl")
    calls = []

    def fake_post(port, payload, timeout=120):
        calls.append(port)
        if port == 10081:
            raise ConnectionError("refused")
        return 200, "ok"

    monkeypatch.setattr(op, "_post", fake_post)
    result = op.print_files([path])
    assert result["ok"] is True
    assert calls == [10081, 10082]


def test_picker_cancel(monkeypatch):
    monkeypatch.setattr(op, "_PICKER", lambda: [])
    result = op.pick_and_print()
    assert result["ok"] is False
    assert result.get("cancelled") is True


def test_no_picker(monkeypatch):
    monkeypatch.setattr(op, "_PICKER", None)
    result = op.pick_and_print()
    assert result["ok"] is False
    assert "不支持" in result["error"]
