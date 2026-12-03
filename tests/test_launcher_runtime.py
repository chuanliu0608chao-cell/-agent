# -*- coding: utf-8 -*-
"""便携启动器的运行缓存判定。

版本号不变但 exe 重打时，旧解压缓存不能继续用，否则用户拿到的是旧程序。
"""
import zipfile

import launcher


def _make_payload(path, web: bytes, helper: bytes) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("PrinterAgentWeb.exe", web)
        archive.writestr("PrinterAgentHelper.exe", helper)


def test_runtime_ready_requires_all_files(tmp_path, monkeypatch):
    payload = tmp_path / "payload.zip"
    runtime = tmp_path / "runtime"
    _make_payload(payload, b"web-v1", b"helper-v1")
    monkeypatch.setattr(launcher, "_payload", lambda: payload)
    monkeypatch.setattr(launcher, "_runtime_dir", lambda: runtime)

    # 还没解压
    assert launcher._runtime_ready() is False

    runtime.mkdir()
    (runtime / "PrinterAgentWeb.exe").write_bytes(b"web-v1")
    # 只有 Web，没有 Helper
    assert launcher._runtime_ready() is False

    (runtime / "PrinterAgentHelper.exe").write_bytes(b"helper-v1")
    assert launcher._runtime_ready() is True


def test_runtime_ready_detects_rebuilt_binaries(tmp_path, monkeypatch):
    """同名同版本但文件大小变化 -> 必须重新解压。"""
    payload = tmp_path / "payload.zip"
    runtime = tmp_path / "runtime"
    _make_payload(payload, b"web-v1", b"helper-v1")
    monkeypatch.setattr(launcher, "_payload", lambda: payload)
    monkeypatch.setattr(launcher, "_runtime_dir", lambda: runtime)

    runtime.mkdir()
    (runtime / "PrinterAgentWeb.exe").write_bytes(b"web-v1")
    (runtime / "PrinterAgentHelper.exe").write_bytes(b"helper-v1")
    assert launcher._runtime_ready() is True

    # 重新打包了 Web（体积不同）
    _make_payload(payload, b"web-v1-fixed", b"helper-v1")
    assert launcher._runtime_ready() is False


def test_runtime_ready_tolerates_missing_payload(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "_payload", lambda: tmp_path / "nope.zip")
    monkeypatch.setattr(launcher, "_runtime_dir", lambda: tmp_path / "runtime")
    assert launcher._runtime_ready() is False
