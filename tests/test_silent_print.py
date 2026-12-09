# -*- coding: utf-8 -*-
"""silent_print 测试：本地回环 TCP/HTTP 集成 + 纯函数 + 打印动作打桩。"""
import json
import socket
import struct
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from core import silent_print as sp


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _wait_until(pred, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(0.05)
    return False


# ── 纯函数：协议辅助 ─────────────────────────────────────────────

def test_recv_exact_ok():
    class FakeConn:
        def __init__(self, data):
            self.data = data
            self.pos = 0

        def recv(self, n):
            chunk = self.data[self.pos:self.pos + n]
            self.pos += len(chunk)
            return chunk

    conn = FakeConn(b"abcdef")
    assert sp._recv_exact(conn, 3) == b"abc"
    assert sp._recv_exact(conn, 3) == b"def"


def test_recv_exact_early_close():
    class FakeConn:
        def recv(self, n):
            return b""

    with pytest.raises(ConnectionError):
        sp._recv_exact(FakeConn(), 10)


def test_parse_multipart_pdf():
    boundary = "XY123"
    body = (
        b"--XY123\r\n"
        b'Content-Disposition: form-data; name="file"; filename="a.pdf"\r\n'
        b"Content-Type: application/pdf\r\n\r\n"
        b"%PDF-1.4 data"
        b"\r\n--XY123--\r\n"
    )
    name, data = sp._parse_multipart(body, "multipart/form-data; boundary=XY123")
    assert name == "a.pdf"
    assert data == b"%PDF-1.4 data"


def test_parse_multipart_no_boundary():
    name, data = sp._parse_multipart(b"whatever", "text/plain")
    assert name == "" and data == b""


def test_parse_multipart_skips_non_file_parts():
    body = (
        b"--B\r\n"
        b'Content-Disposition: form-data; name="other"\r\n\r\n'
        b"value\r\n"
        b"--B\r\n"
        b'Content-Disposition: form-data; name="file"; filename="x.png"\r\n\r\n'
        b"IMGDATA\r\n"
        b"--B--\r\n"
    )
    name, data = sp._parse_multipart(body, "multipart/form-data; boundary=B")
    assert name == "x.png"
    assert data == b"IMGDATA"


def test_web_urls_with_and_without_token():
    urls = sp.web_urls(1234, "tok")
    assert all(u.startswith("http://") and ":1234/?token=tok" in u for u in urls)
    urls2 = sp.web_urls(1234)
    assert all(u.endswith(":1234/") for u in urls2)


def test_local_ips_fallback_shape():
    ips = sp.local_ips()
    assert isinstance(ips, list) and len(ips) >= 1
    assert all(ip.count(".") == 3 for ip in ips)


# ── 打印动作打桩 + 服务器回环 ─────────────────────────────────────────────

@pytest.fixture()
def spenv(tmp_path, monkeypatch):
    ns = type("NS", (), {})()
    ns.spool = tmp_path / "spool"
    ns.printed = []
    monkeypatch.setattr(sp, "SPOOL_DIR", ns.spool)
    monkeypatch.setattr(sp, "_print_pdf_path",
                        lambda path, printer="": ns.printed.append((str(path), printer)))
    return ns


def test_server_roundtrip_with_token(spenv):
    port = _free_port()
    events = []
    server = sp.SilentPrintServer(port=port, token="secret", printer="HP-X",
                                  on_event=events.append)
    r = server.start()
    assert r["ok"] is True
    try:
        assert server.running is True
        pdf = b"%PDF-1.4 fake"
        # 错误 token 被拒
        bad = sp.send_pdf("127.0.0.1", port, _tmp_pdf(tmp_pdf_path()), token="wrong")
        assert bad["ok"] is False
        assert "token" in bad["error"]
        # 正确 token 成功
        good = sp.send_pdf("127.0.0.1", port, _tmp_pdf(tmp_pdf_path()), token="secret")
        assert good["ok"] is True
        assert "已接收并发送打印" in good["message"]
        assert len(spenv.printed) == 1
        assert spenv.printed[0][1] == "HP-X"
        Path(spenv.printed[0][0]).is_file()
        assert server.jobs == 1
        assert "127.0.0.1" in server.last_job
        assert any("已启动" in e for e in events)
    finally:
        stop = server.stop()
        assert stop["ok"] is True
        assert server.running is False
        assert server.status()["running"] is False


def tmp_pdf_path() -> Path:
    p = Path(sp.__file__).resolve().parent.parent / "tests" / "_sp_job.pdf"
    p.write_bytes(b"%PDF-1.4 x")
    return p


def _tmp_pdf(p):
    return str(p)


def test_send_pdf_validation():
    assert sp.send_pdf("127.0.0.1", 1, "nope.pdf")["ok"] is False
    txt = Path(sp.__file__).resolve().parent.parent / "tests" / "_sp_job.txt"
    txt.write_bytes(b"x")
    r = sp.send_pdf("127.0.0.1", 1, str(txt))
    assert r["ok"] is False
    assert "只支持 PDF" in r["error"]
    empty = Path(sp.__file__).resolve().parent.parent / "tests" / "_sp_empty.pdf"
    empty.write_bytes(b"")
    r = sp.send_pdf("127.0.0.1", 1, str(empty))
    assert r["ok"] is False
    assert "为空" in r["error"]


def test_send_pdf_no_server():
    p = tmp_pdf_path()
    port = _free_port()
    r = sp.send_pdf("127.0.0.1", port, str(p), timeout=2.0)
    assert r["ok"] is False


def test_test_connection(spenv):
    port = _free_port()
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", port))
    listener.listen(1)
    try:
        r = sp.test_connection("127.0.0.1", port)
        assert r["ok"] is True
        listener.close()
    finally:
        listener.close()
    dead = _free_port()
    r = sp.test_connection("127.0.0.1", dead, timeout=1.0)
    assert r["ok"] is False
    assert "无法连接" in r["error"]


def test_module_level_server_lifecycle(spenv, monkeypatch):
    monkeypatch.setattr(sp, "_server", None)
    assert sp.server_status() == {"running": False, "port": sp.DEFAULT_PORT,
                                  "jobs": 0, "last_job": "", "last_error": ""}
    assert sp.stop_server()["ok"] is True  # 未运行也返回 ok
    port = _free_port()
    r = sp.start_server(port=port, token="t")
    assert r["ok"] is True
    try:
        status = sp.server_status()
        assert status["running"] is True
        assert status["port"] == port
    finally:
        sp.stop_server()
    assert sp.server_status()["running"] is False
    assert sp._server is None or sp._server.running is False


def test_server_start_port_in_use(spenv):
    # 先占住端口
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    port = _free_port()
    blocker.bind(("0.0.0.0", port))
    blocker.listen(1)
    try:
        server = sp.SilentPrintServer(port=port)
        r = server.start()
        # SO_REUSEADDR 下同机可能抢绑成功；两种结果都允许，但结构必须正确
        assert "ok" in r
        if r["ok"]:
            server.stop()
    finally:
        blocker.close()


def test_server_double_start(spenv):
    port = _free_port()
    server = sp.SilentPrintServer(port=port)
    assert server.start()["ok"] is True
    try:
        again = server.start()
        assert again["ok"] is True
        assert "已在运行" in again["message"]
    finally:
        server.stop()


def test_handle_rejects_huge_declared_size(spenv):
    port = _free_port()
    server = sp.SilentPrintServer(port=port)
    server.start()
    try:
        header = json.dumps({"name": "big.pdf", "size": sp.MAX_BYTES + 1}).encode()
        with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
            sock.sendall(struct.pack(">I", len(header)) + header)
            resp = json.loads(sock.recv(4096).decode("utf-8"))
        assert resp["ok"] is False
        assert "50MB" in resp["error"]
    finally:
        server.stop()


# ── 手机扫码 Web 服务 ─────────────────────────────────────────────

def test_image_to_pdf_real_pil(tmp_path):
    from PIL import Image
    img = tmp_path / "pic.png"
    Image.new("RGB", (40, 30), (200, 30, 30)).save(img)
    out = sp._image_to_pdf(img)
    assert out is not None
    assert out.suffix == ".pdf"
    head = out.read_bytes()[:5]
    assert head == b"%PDF-"


def test_web_page_token_and_office_hint(monkeypatch):
    monkeypatch.setattr(sp, "converters", lambda: {"office_com": True, "filee": "", "libreoffice": ""})
    page = sp._web_page("tok123")
    assert "action='/upload?token=tok123'" in page
    assert "Office 转换可用" in page
    monkeypatch.setattr(sp, "converters", lambda: {"office_com": False, "filee": "", "libreoffice": ""})
    page2 = sp._web_page("")
    assert "Office 转换未配置" in page2
    assert "action='/upload'" in page2


def _http(port, path, data=None, headers=None):
    req = urllib.request.Request("http://127.0.0.1:{0}{1}".format(port, path),
                                 data=data, headers=headers or {}, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")


def test_web_server_pdf_and_token(spenv, monkeypatch):
    import urllib.error  # noqa: F401  (供 _http 使用)
    port = _free_port()
    server = sp.WebPrintServer(port=port, token="webtok", printer="HP-W")
    r = server.start()
    assert r["ok"] is True
    try:
        assert server.running is True
        status = server.status()
        assert status["running"] is True
        assert any("/?token=webtok" in u for u in status["urls"])

        # 无 token 被拒
        code, body = _http(port, "/")
        assert code == 403
        # 带 token 正常
        code, body = _http(port, "/?token=webtok")
        assert code == 200
        assert "手机打印" in body
        # 404
        code, _ = _http(port, "/nope")
        assert code == 404

        # POST 一个 PDF
        boundary = "BOUND123"
        pdf_data = b"%PDF-1.4 web"
        multipart = (
            "--{0}\r\n"
            'Content-Disposition: form-data; name="file"; filename="w.pdf"\r\n'
            "Content-Type: application/pdf\r\n\r\n"
            "{1}\r\n--{0}--\r\n"
        ).format(boundary, pdf_data.decode("latin-1"))
        data = multipart.encode("latin-1")
        code, body = _http(
            port, "/upload?token=webtok", data=data,
            headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        assert code == 200
        assert "已提交打印" in body
        assert len(spenv.printed) == 1
        assert spenv.printed[0][1] == "HP-W"
        assert Path(spenv.printed[0][0]).suffix == ".pdf"

        # 非白名单后缀被拒
        multipart = (
            "--{0}\r\n"
            'Content-Disposition: form-data; name="file"; filename="bad.exe"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
            "MZ\r\n--{0}--\r\n"
        ).format(boundary)
        code, _ = _http(
            port, "/upload?token=webtok", data=multipart.encode("latin-1"),
            headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        assert code == 400

        # 错误 token 被拒
        code, _ = _http(port, "/upload?token=WRONG", data=data,
                        headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        assert code == 403
    finally:
        s = server.stop()
        assert s["ok"] is True
        assert server.running is False


def test_web_server_image_autopdf(spenv, monkeypatch):
    from PIL import Image
    import urllib.error  # noqa: F401
    port = _free_port()
    server = sp.WebPrintServer(port=port)
    assert server.start()["ok"] is True
    try:
        img_bytes = _png_bytes()
        boundary = "BOUNDIMG"
        multipart = (
            "--{0}\r\n"
            'Content-Disposition: form-data; name="file"; filename="snap.png"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).format(boundary)
        data = multipart.encode() + img_bytes + ("\r\n--{0}--\r\n".format(boundary)).encode()
        code, body = _http(port, "/upload", data=data,
                           headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        assert code == 200
        assert len(spenv.printed) == 1
        assert Path(spenv.printed[0][0]).suffix == ".pdf"  # 图片已转 PDF
    finally:
        server.stop()


def _png_bytes():
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), (10, 200, 10)).save(buf, "PNG")
    return buf.getvalue()


def test_web_module_lifecycle(spenv, monkeypatch):
    monkeypatch.setattr(sp, "_web_server", None)
    assert sp.web_status() == {"running": False, "port": 17800, "urls": []}
    assert sp.stop_web_server()["ok"] is True
    port = _free_port()
    r = sp.start_web_server(port=port)
    assert r["ok"] is True
    try:
        assert sp.web_status()["running"] is True
    finally:
        sp.stop_web_server()
    assert sp.web_status()["running"] is False
