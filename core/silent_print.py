# -*- coding: utf-8 -*-
"""静默打印服务（局域网最小版）。

架构参考 U 盘打印工具包：
- 服务端：监听 TCP 端口，接收 PDF，保存到临时目录后交给系统默认打印；
- 客户端：把 PDF 发送到服务端；
- 仅局域网使用，可选 token；前台运行，退出程序即停止。
"""
import json
import os
import re
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

from app_log import get_logger
from core.office_convert import OFFICE_EXT, convert_to_pdf, converters

logger = get_logger("silent_print")

DEFAULT_PORT = 17798
MAX_BYTES = 50 * 1024 * 1024
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}
SPOOL_DIR = Path(tempfile.gettempdir()) / "PrinterAgent" / "spool"


def _recv_exact(conn: socket.socket, size: int) -> bytes:
    chunks = []
    remaining = size
    while remaining > 0:
        data = conn.recv(min(65536, remaining))
        if not data:
            raise ConnectionError("连接提前断开")
        chunks.append(data)
        remaining -= len(data)
    return b"".join(chunks)


class SilentPrintServer:
    """前台静默打印服务：单进程线程模型，不注册为系统服务。"""

    def __init__(self, port: int = DEFAULT_PORT, token: str = "",
                 printer: str = "", on_event=None):
        self.port = int(port or DEFAULT_PORT)
        self.token = str(token or "")
        self.printer = str(printer or "")
        self.on_event = on_event
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.jobs = 0
        self.last_job = ""
        self.last_error = ""

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop.is_set()

    def start(self) -> Dict[str, Any]:
        if self.running:
            return {"ok": True, "message": "服务已在运行"}
        try:
            SPOOL_DIR.mkdir(parents=True, exist_ok=True)
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("0.0.0.0", self.port))
            sock.listen(8)
            sock.settimeout(1.0)
        except Exception as exc:
            logger.exception("静默打印服务启动失败")
            return {"ok": False, "error": str(exc)}

        self._sock = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="SilentPrintServer", daemon=True)
        self._thread.start()
        self._event("服务已启动，端口 {}".format(self.port))
        return {"ok": True, "message": "静默打印服务已启动：0.0.0.0:{}".format(self.port)}

    def stop(self) -> Dict[str, Any]:
        self._stop.set()
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        self._event("服务已停止")
        return {"ok": True, "message": "静默打印服务已停止"}

    def status(self) -> Dict[str, Any]:
        return {
            "running": self.running,
            "port": self.port,
            "jobs": self.jobs,
            "last_job": self.last_job,
            "last_error": self.last_error,
        }

    def _event(self, text: str):
        logger.info("静默打印: %s", text)
        if self.on_event:
            try:
                self.on_event(text)
            except Exception:
                pass

    def _loop(self):
        while not self._stop.is_set():
            sock = self._sock
            if sock is None:
                break
            try:
                conn, addr = sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(conn, addr), daemon=True).start()

    def _handle(self, conn: socket.socket, addr):
        with conn:
            conn.settimeout(20)
            name = "job.pdf"
            pending = 0
            try:
                header_len = struct.unpack(">I", _recv_exact(conn, 4))[0]
                if header_len <= 0 or header_len > 65536:
                    raise ValueError("头部长度非法")
                header = json.loads(_recv_exact(conn, header_len).decode("utf-8"))
                if self.token and str(header.get("token") or "") != self.token:
                    pending = int(header.get("size") or 0)
                    raise PermissionError("token 校验失败")

                size = int(header.get("size") or 0)
                if size <= 0 or size > MAX_BYTES:
                    raise ValueError("文件大小非法或超过 50MB")
                pending = size
                name = Path(str(header.get("name") or "job.pdf")).name or "job.pdf"
                data = _recv_exact(conn, size)

                stamp = time.strftime("%Y%m%d_%H%M%S")
                target = SPOOL_DIR / "{}_{}".format(stamp, name)
                with open(target, "wb") as handle:
                    handle.write(data)

                self._print_pdf(target)
                self.jobs += 1
                self.last_job = "{}（来自 {}）".format(name, addr[0])
                result = {"ok": True, "message": "已接收并发送打印：{}".format(name)}
                conn.sendall(json.dumps(result, ensure_ascii=False).encode("utf-8"))
                self._event("已接收 {}，来自 {}".format(name, addr[0]))
            except Exception as exc:
                self.last_error = str(exc)
                logger.exception("处理静默打印任务失败")
                try:
                    if 0 < pending <= MAX_BYTES:
                        # 排空剩余字节再回包：缓冲里有未读数据时半关连接
                        # 会触发 RST，把错误响应冲掉，客户端只看到 10054
                        _recv_exact(conn, pending)
                    conn.sendall(json.dumps({"ok": False, "error": str(exc)},
                                            ensure_ascii=False).encode("utf-8"))
                except Exception:
                    pass

    def _print_pdf(self, path: Path):
        _print_pdf_path(path, self.printer)


def _print_pdf_path(path: Path, printer: str = ""):
    if printer:
        sumatra = _find_sumatra()
        if sumatra:
            subprocess.run([sumatra, "-print-to", printer, str(path)],
                           timeout=120, creationflags=0x08000000)
            return
    os.startfile(str(path), "print")


def _find_sumatra() -> Optional[str]:
    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "SumatraPDF" / "SumatraPDF.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "SumatraPDF" / "SumatraPDF.exe",
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def send_pdf(host: str, port: int, path: str, token: str = "",
             timeout: float = 15.0) -> Dict[str, Any]:
    target = Path(path)
    if not target.is_file():
        return {"ok": False, "error": "文件不存在：{}".format(path)}
    if target.suffix.lower() != ".pdf":
        return {"ok": False, "error": "静默打印只支持 PDF 文件"}
    size = target.stat().st_size
    if size <= 0 or size > MAX_BYTES:
        return {"ok": False, "error": "PDF 为空或超过 50MB"}
    header = json.dumps({
        "name": target.name,
        "size": size,
        "token": token or "",
    }, ensure_ascii=False).encode("utf-8")
    try:
        with socket.create_connection((host, int(port or DEFAULT_PORT)), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(struct.pack(">I", len(header)))
            sock.sendall(header)
            with open(target, "rb") as handle:
                while True:
                    chunk = handle.read(65536)
                    if not chunk:
                        break
                    sock.sendall(chunk)
            raw = sock.recv(4096)
        if not raw:
            return {"ok": False, "error": "服务端未返回结果"}
        return json.loads(raw.decode("utf-8"))
    except Exception as exc:
        logger.exception("发送静默打印任务失败")
        return {"ok": False, "error": str(exc)}


def test_connection(host: str, port: int, timeout: float = 3.0) -> Dict[str, Any]:
    try:
        with socket.create_connection((host, int(port or DEFAULT_PORT)), timeout=timeout):
            return {"ok": True, "message": "端口可连接：{}:{}".format(host, port)}
    except Exception as exc:
        return {"ok": False, "error": "无法连接 {}:{}：{}".format(host, port, exc)}


def local_ips() -> List[str]:
    ips = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips or ["127.0.0.1"]

_server: Optional[SilentPrintServer] = None


def start_server(port: int = DEFAULT_PORT, token: str = "",
                 printer: str = "") -> Dict[str, Any]:
    global _server
    if _server is None or not _server.running:
        _server = SilentPrintServer(port, token, printer)
    return _server.start()


def stop_server() -> Dict[str, Any]:
    if _server is not None:
        return _server.stop()
    return {"ok": True, "message": "服务未运行"}


def server_status() -> Dict[str, Any]:
    if _server is None:
        return {"running": False, "port": DEFAULT_PORT, "jobs": 0,
                "last_job": "", "last_error": ""}
    return _server.status()

# ------------------------------------------------------------------ 手机扫码打印
def _parse_multipart(body: bytes, content_type: str):
    match = re.search(r'boundary=(?:"([^"]+)"|([^;]+))', content_type or "")
    if not match:
        return "", b""
    boundary = (match.group(1) or match.group(2) or "").strip()
    if not boundary:
        return "", b""
    delimiter = b"--" + boundary.encode("utf-8")
    for part in body.split(delimiter):
        if b"\r\n\r\n" not in part:
            continue
        head, data = part.split(b"\r\n\r\n", 1)
        if b'name="file"' not in head:
            continue
        name_match = re.search(rb'filename="([^"]*)"', head)
        filename = name_match.group(1).decode("utf-8", "ignore") if name_match else ""
        if data.endswith(b"\r\n"):
            data = data[:-2]
        return filename, data
    return "", b""


def _image_to_pdf(path: Path) -> Optional[Path]:
    try:
        from PIL import Image
        image = Image.open(str(path))
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        target = path.with_suffix(".pdf")
        image.save(str(target), "PDF", resolution=150.0)
        return target
    except Exception:
        return None


def _web_page(token: str) -> str:
    action = "/upload"
    if token:
        action += "?token=" + urllib.parse.quote(token)
    conv = converters()
    office_ready = bool(conv.get("office_com") or conv.get("filee") or conv.get("libreoffice"))
    office_hint = "Office 转换可用" if office_ready else "Office 转换未配置（仅 PDF/图片）"
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>PrinterAgent 手机打印</title>"
        "<style>body{{font-family:system-ui;background:#f4f7fb;margin:0;padding:24px;color:#0f172a}}"
        ".card{{max-width:420px;margin:0 auto;background:#fff;border:1px solid #dce3ed;"
        "border-radius:12px;padding:20px}}h2{{margin:0 0 8px}}p{{color:#64748b;font-size:14px}}"
        "input[type=file]{{width:100%;margin:16px 0}}"
        "button{{width:100%;padding:12px;border:0;border-radius:8px;background:#1890ff;"
        "color:#fff;font-size:16px}}small{{color:#94a3b8}}</style></head><body>"
        "<div class='card'><h2>手机打印</h2>"
        "<p>选择 PDF、图片或 Office 文件上传。图片会自动转 PDF；{office_hint}。</p>"
        "<form action='{action}' method='post' enctype='multipart/form-data'>"
        "<input type='file' name='file' accept='application/pdf,image/*,.docx,.xlsx,.pptx,.doc,.xls,.ppt' required>"
        "<button type='submit'>上传并打印</button></form>"
        "<p><small>只在可信局域网使用；不要暴露到公网。</small></p></div></body></html>"
    ).format(action=action, office_hint=office_hint)


class _WebHandler(BaseHTTPRequestHandler):
    server_version = "PrinterAgentWeb/1.0"

    def log_message(self, *args):
        return

    def _token(self, parsed):
        return urllib.parse.parse_qs(parsed.query).get("token", [""])[0]

    def _html(self, code: int, body: str):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path not in ("/", "/index.html"):
            self.send_error(404)
            return
        token = self._token(parsed)
        expected = getattr(self.server, "token", "")
        if expected and token != expected:
            self._html(403, "<h3>token 校验失败</h3>")
            return
        self._html(200, _web_page(token))

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/upload":
            self.send_error(404)
            return
        token = self._token(parsed)
        expected = getattr(self.server, "token", "")
        if expected and token != expected:
            self._html(403, "<h3>token 校验失败</h3>")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except Exception:
            length = 0
        if length <= 0 or length > MAX_BYTES + 2 * 1024 * 1024:
            self._html(413, "<h3>文件为空或超过 50MB</h3>")
            return
        body = self.rfile.read(length)
        filename, data = _parse_multipart(body, self.headers.get("Content-Type", ""))
        suffix = Path(filename).suffix.lower()
        if suffix not in ({".pdf"} | IMAGE_EXT | OFFICE_EXT) or not data:
            self._html(400, "<h3>只支持 PDF、图片或 Office 文件</h3>")
            return
        try:
            SPOOL_DIR.mkdir(parents=True, exist_ok=True)
            safe = Path(filename).name or ("phone.pdf" if suffix == ".pdf" else "phone.png")
            target = SPOOL_DIR / "web_{}_{}".format(time.strftime("%Y%m%d_%H%M%S"), safe)
            target.write_bytes(data)
            if suffix in IMAGE_EXT:
                converted = _image_to_pdf(target)
                if converted is None:
                    self._html(500, "<h3>图片转 PDF 失败</h3>")
                    return
                target = converted
            elif suffix in OFFICE_EXT:
                converted = convert_to_pdf(str(target), str(SPOOL_DIR))
                if not converted.get("ok"):
                    self._html(500, "<h3>Office 转 PDF 失败</h3><p>{}</p>".format(
                        converted.get("error", "")))
                    return
                target = Path(converted["path"])
            _print_pdf_path(target, getattr(self.server, "printer", ""))
            self._html(200, "<h3>已提交打印</h3><p>可以关闭此页面。</p>")
        except Exception as exc:
            self._html(500, "<h3>打印失败</h3><p>{}</p>".format(exc))


class WebPrintServer:
    def __init__(self, port: int = 17800, token: str = "", printer: str = ""):
        self.port = int(port or 17800)
        self.token = str(token or "")
        self.printer = str(printer or "")
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> Dict[str, Any]:
        if self.running:
            return {"ok": True, "message": "手机打印页已在运行"}
        try:
            httpd = ThreadingHTTPServer(("0.0.0.0", self.port), _WebHandler)
            httpd.daemon_threads = True
            httpd.token = self.token
            httpd.printer = self.printer
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever, name="WebPrintServer",
                                        daemon=True)
        self._thread.start()
        return {"ok": True, "message": "手机打印页已启动"}

    def stop(self) -> Dict[str, Any]:
        httpd = self._httpd
        self._httpd = None
        self._thread = None
        if httpd is not None:
            try:
                httpd.shutdown()
                httpd.server_close()
            except Exception:
                pass
        return {"ok": True, "message": "手机打印页已停止"}

    def status(self) -> Dict[str, Any]:
        return {"running": self.running, "port": self.port,
                "urls": web_urls(self.port, self.token) if self.running else []}


def web_urls(port: int, token: str = "") -> List[str]:
    suffix = "/?token=" + urllib.parse.quote(token) if token else "/"
    return ["http://{}:{}{}".format(ip, port, suffix) for ip in local_ips()]


_web_server: Optional[WebPrintServer] = None


def start_web_server(port: int = 17800, token: str = "", printer: str = "") -> Dict[str, Any]:
    global _web_server
    if _web_server is not None and _web_server.running:
        _web_server.stop()
    _web_server = WebPrintServer(port, token, printer)
    return _web_server.start()


def stop_web_server() -> Dict[str, Any]:
    if _web_server is not None:
        return _web_server.stop()
    return {"ok": True, "message": "手机打印页未运行"}


def web_status() -> Dict[str, Any]:
    if _web_server is None:
        return {"running": False, "port": 17800, "urls": []}
    return _web_server.status()
