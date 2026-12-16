# -*- coding: utf-8 -*-
"""文件服务器（SerFile）测试：路径安全、鉴权、目录列表、下载、上传。"""
import http.client
import json
import os
import socket
import time
import urllib.parse
from pathlib import Path

import pytest

import core.file_server as file_server


# ------------------------------------------------------------------ 路径安全
@pytest.mark.parametrize("raw", ["", ".", "./", "a/b", "/a/b/", "驱动/HP"])
def test_clean_rel_accepts_relative(raw):
    cleaned = file_server.clean_rel(raw)
    assert ".." not in cleaned.split("/")


@pytest.mark.parametrize("raw", ["..", "../etc", "a/../../b", "%2e%2e/secret", "..%2fsecret"])
def test_clean_rel_rejects_traversal(raw):
    with pytest.raises(file_server.PathError):
        file_server.clean_rel(raw)


@pytest.mark.parametrize("raw", ["C:/Windows/win.ini", "a/b:c", "x\x00y"])
def test_clean_rel_rejects_drive_and_control(raw):
    with pytest.raises(file_server.PathError):
        file_server.clean_rel(raw)


def test_resolve_path_stays_inside_root(tmp_path):
    root = tmp_path / "SerFile"
    root.mkdir()
    (root / "驱动").mkdir()
    assert file_server.resolve_path(str(root), "驱动") == (root / "驱动").resolve()
    outside = tmp_path / "outside.txt"
    outside.write_text("x", encoding="utf-8")
    with pytest.raises(file_server.PathError):
        file_server.resolve_path(str(root), "../outside.txt")


def test_visible_filters_system_files():
    assert file_server._visible("HP驱动.exe")
    assert not file_server._visible("desktop.ini")
    assert not file_server._visible(".hidden")
    assert not file_server._visible("~$文档.docx")
    assert not file_server._visible("setup.exe.part")


def test_safe_upload_name_strips_paths():
    assert file_server._safe_upload_name(r"..\..\evil.exe") == "evil.exe"
    assert file_server._safe_upload_name("驱动/HP.exe") == "HP.exe"
    cleaned = file_server._safe_upload_name("a:b?.exe")
    assert ":" not in cleaned and "?" not in cleaned and cleaned.endswith(".exe")
    with pytest.raises(ValueError):
        file_server._safe_upload_name("...")


# ------------------------------------------------------------------ 服务
@pytest.fixture
def server(tmp_path):
    root = tmp_path / "SerFile"
    root.mkdir()
    (root / "驱动").mkdir()
    (root / "驱动" / "hp.txt").write_text("driver-bytes", encoding="utf-8")
    (root / "readme.md").write_text("# hello", encoding="utf-8")
    (root / ".secret").write_text("hidden", encoding="utf-8")

    instance = file_server.FileServer(port=0, token="", root=str(root), allow_upload=False)
    result = instance.start()
    assert result["ok"], result
    base = "http://127.0.0.1:{}".format(instance.port)
    try:
        yield instance, base, root
    finally:
        instance.stop()


def _get(base, path, token=""):
    parsed = urllib.parse.urlparse(base)
    conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
    url = path
    if token:
        url += ("&" if "?" in url else "?") + "token=" + urllib.parse.quote(token)
    conn.request("GET", url)
    response = conn.getresponse()
    body = response.read()
    headers = dict(response.getheaders())
    conn.close()
    return response.status, headers, body


def _post_upload(base, folder, filename, data, token=""):
    boundary = "----pa-test-boundary"
    body = (
        "--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
        "Content-Type: application/octet-stream\r\n\r\n".format(b=boundary, name=filename)
    ).encode("utf-8") + data + "\r\n--{}--\r\n".format(boundary).encode("utf-8")
    parsed = urllib.parse.urlparse(base)
    conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
    url = "/upload?path=" + urllib.parse.quote(folder)
    if token:
        url += "&token=" + urllib.parse.quote(token)
    conn.request("POST", url, body=body,
                 headers={"Content-Type": "multipart/form-data; boundary=" + boundary,
                          "Content-Length": str(len(body))})
    response = conn.getresponse()
    payload = response.read()
    conn.close()
    return response.status, payload


def test_listing_shows_files_and_dirs(server):
    _, base, _ = server
    status, headers, body = _get(base, "/")
    text = body.decode("utf-8")
    assert status == 200
    assert "text/html" in headers["Content-Type"]
    assert "readme.md" in text
    assert "驱动" in text
    assert ".secret" not in text
    assert "上传到此目录" not in text


def test_download_returns_bytes_and_disposition(server):
    _, base, _ = server
    status, headers, body = _get(base, "/download/%E9%A9%B1%E5%8A%A8/hp.txt")
    assert status == 200
    assert body == b"driver-bytes"
    assert "attachment" in headers["Content-Disposition"]
    assert "hp.txt" in urllib.parse.unquote(headers["Content-Disposition"])


def test_download_rejects_traversal(server):
    _, base, _ = server
    for path in ("/download/../outside.txt", "/download/%2e%2e/outside.txt",
                 "/download/..%2Foutside.txt"):
        status, _, _ = _get(base, path)
        assert status in (400, 404), path


def test_health_endpoint(server):
    instance, base, _ = server
    status, headers, body = _get(base, "/health")
    payload = json.loads(body.decode("utf-8"))
    assert status == 200
    assert payload["running"] is True
    assert payload["port"] == instance.port
    assert payload["allow_upload"] is False


def test_token_required(tmp_path):
    root = tmp_path / "SerFile"
    root.mkdir()
    (root / "a.txt").write_text("ok", encoding="utf-8")
    instance = file_server.FileServer(port=0, token="secret", root=str(root))
    assert instance.start()["ok"]
    base = "http://127.0.0.1:{}".format(instance.port)
    try:
        assert _get(base, "/")[0] == 403
        assert _get(base, "/download/a.txt")[0] == 403
        assert _get(base, "/", token="wrong")[0] == 403
        status, _, body = _get(base, "/", token="secret")
        assert status == 200
        assert b"a.txt" in body
        assert _get(base, "/health")[0] == 200
    finally:
        instance.stop()


def test_upload_disabled_returns_403(server):
    _, base, root = server
    status, _ = _post_upload(base, "", "new.bin", b"data")
    assert status == 403
    assert not (root / "new.bin").exists()


def test_upload_enabled_writes_file_and_dedupes(tmp_path):
    root = tmp_path / "SerFile"
    root.mkdir()
    instance = file_server.FileServer(port=0, root=str(root), allow_upload=True)
    assert instance.start()["ok"]
    base = "http://127.0.0.1:{}".format(instance.port)
    try:
        assert _post_upload(base, "", "驱动包.zip", b"payload")[0] == 200
        assert (root / "驱动包.zip").read_bytes() == b"payload"
        assert _post_upload(base, "", "驱动包.zip", b"payload2")[0] == 200
        assert (root / "驱动包 (1).zip").read_bytes() == b"payload2"
        assert instance.uploads == 2
        assert "上传到此目录" in _get(base, "/")[2].decode("utf-8")
    finally:
        instance.stop()


def test_upload_rejects_script_names(tmp_path):
    root = tmp_path / "SerFile"
    root.mkdir()
    instance = file_server.FileServer(port=0, root=str(root), allow_upload=True)
    assert instance.start()["ok"]
    base = "http://127.0.0.1:{}".format(instance.port)
    try:
        # 文件名本身不限制扩展名，但必须落在根目录内，且不允许路径
        status, _ = _post_upload(base, "", r"..\..\escape.exe", b"x")
        assert status == 200
        assert not (root.parent.parent / "escape.exe").exists()
        assert (root / "escape.exe").exists()
    finally:
        instance.stop()


def test_upload_into_missing_folder_fails(tmp_path):
    root = tmp_path / "SerFile"
    root.mkdir()
    instance = file_server.FileServer(port=0, root=str(root), allow_upload=True)
    assert instance.start()["ok"]
    base = "http://127.0.0.1:{}".format(instance.port)
    try:
        status, _ = _post_upload(base, "不存在的目录", "a.txt", b"x")
        assert status == 400
    finally:
        instance.stop()


def test_status_when_stopped():
    file_server._server = None
    status = file_server.server_status()
    assert status["running"] is False
    assert status["port"] == file_server.DEFAULT_PORT
    assert status["urls"] == []


def test_set_root_persists_and_rejects_empty(monkeypatch, tmp_path):
    state = {}

    monkeypatch.setattr(file_server.app_config, "load_config", lambda: {"file_server": {}})
    monkeypatch.setattr(file_server.app_config, "save_config",
                        lambda cfg: state.update(cfg))

    assert file_server.set_root("")["ok"] is False
    target = tmp_path / "共享驱动"
    result = file_server.set_root(str(target))
    assert result["ok"] is True
    assert target.is_dir()
    assert state["file_server"]["root"] == str(target.resolve())


# ------------------------------------------------------------------ 默认鉴权
def test_start_server_generates_token_when_missing(tmp_path):
    """不给 token 时必须自动生成，不能对局域网匿名开放。"""
    root = tmp_path / "SerFile"
    root.mkdir()
    (root / "a.txt").write_text("ok", encoding="utf-8")
    file_server._server = None
    try:
        result = file_server.start_server(port=0, token="", root=str(root))
        assert result["ok"] is True
        assert result.get("token_generated") is True
        assert len(result.get("token") or "") >= 16
        base = "http://127.0.0.1:{}".format(file_server.server_status()["port"])
        # 无 token 访问必须被拒
        assert _get(base, "/")[0] == 403
        assert _get(base, "/", token=result["token"])[0] == 200
    finally:
        file_server.stop_server()
        file_server._server = None


def test_start_server_keeps_explicit_token(tmp_path):
    """显式给了 token 就原样使用，不覆盖。"""
    root = tmp_path / "SerFile"
    root.mkdir()
    file_server._server = None
    try:
        result = file_server.start_server(port=0, token="mysecret", root=str(root))
        assert result["ok"] is True
        assert result.get("token_generated") is None
        base = "http://127.0.0.1:{}".format(file_server.server_status()["port"])
        assert _get(base, "/", token="mysecret")[0] == 200
        assert _get(base, "/", token="wrong")[0] == 403
    finally:
        file_server.stop_server()
        file_server._server = None


def test_start_server_blank_token_also_generated(tmp_path):
    """只含空白的 token 同样视为未提供。"""
    root = tmp_path / "SerFile"
    root.mkdir()
    file_server._server = None
    try:
        result = file_server.start_server(port=0, token="   ", root=str(root))
        assert result.get("token_generated") is True
        assert result.get("token")
    finally:
        file_server.stop_server()
        file_server._server = None


def test_write_atomic_leaves_no_partial_file(tmp_path, monkeypatch):
    """上传写入必须是原子的：失败时不留半截文件。"""
    target = tmp_path / "big.bin"
    file_server._write_atomic(target, b"complete")
    assert target.read_bytes() == b"complete"
    assert not (tmp_path / "big.bin.part").exists()

    # 改名阶段失败：目标文件不得出现，临时文件必须清掉
    second = tmp_path / "second.bin"

    def fail_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(file_server.os, "replace", fail_replace)
    with pytest.raises(OSError):
        file_server._write_atomic(second, b"half-written")

    assert not second.exists()
    assert not (tmp_path / "second.bin.part").exists()
