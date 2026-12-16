# -*- coding: utf-8 -*-
"""局域网文件服务器（SerFile 式）。

只读浏览 + 下载，可选开启上传；用于在局域网内分发打印机驱动、安装包和脚本。
- 默认根目录：<数据目录>/SerFile（便携模式即 PortableData/SerFile）；
- 可选 token：浏览器访问 http://IP:端口/?token=xxx；
- 只允许访问根目录内的文件，`..`、绝对路径、盘符、符号链接越界一律拒绝；
- 前台线程运行，退出程序即停止，不注册系统服务。
"""
from __future__ import annotations

import hmac
import html
import json
import mimetypes
import os
import re
import secrets
import socket
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import config as app_config
from app_log import get_logger
from core.paths import data_root

logger = get_logger("file_server")

DEFAULT_PORT = 17801
MAX_UPLOAD = 200 * 1024 * 1024
MAX_LIST = 500
SKIP_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}
SKIP_SUFFIX = (".tmp", ".part")


# ------------------------------------------------------------------ 配置
def default_root() -> Path:
    return data_root() / "SerFile"


def get_root() -> str:
    cfg = app_config.load_config()
    section = cfg.get("file_server")
    if isinstance(section, dict) and str(section.get("root") or "").strip():
        return str(section["root"]).strip()
    return str(default_root())


def set_root(path: str) -> Dict[str, Any]:
    text = str(path or "").strip()
    if not text:
        return {"ok": False, "error": "目录不能为空"}
    target = Path(text).expanduser()
    try:
        target.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        return {"ok": False, "error": "目录不可创建：{}".format(exc)}
    if not target.is_dir():
        return {"ok": False, "error": "不是目录：{}".format(target)}
    cfg = app_config.load_config()
    section = cfg.get("file_server")
    if not isinstance(section, dict):
        section = {}
        cfg["file_server"] = section
    section["root"] = str(target.resolve())
    app_config.save_config(cfg)
    server = _server
    if server is not None and server.running:
        server.set_root(str(target.resolve()))
    return {"ok": True, "root": str(target.resolve())}


# ------------------------------------------------------------------ 路径安全
class PathError(ValueError):
    """请求路径越界或非法。"""


def clean_rel(rel: str) -> str:
    text = urllib.parse.unquote(str(rel or "")).replace("\\", "/").strip()
    text = text.strip("/")
    if not text:
        return ""
    parts: List[str] = []
    for part in text.split("/"):
        if part in ("", "."):
            continue
        if part == ".." or part.startswith(".."):
            raise PathError("路径包含上级目录")
        if ":" in part or "\x00" in part:
            raise PathError("路径包含非法字符")
        parts.append(part)
    return "/".join(parts)


def resolve_path(root: str, rel: str) -> Path:
    base = Path(root).resolve()
    clean = clean_rel(rel)
    target = (base / clean).resolve() if clean else base
    if os.path.normcase(str(target)) != os.path.normcase(str(base)) and \
            os.path.commonpath([os.path.normcase(str(base)),
                                os.path.normcase(str(target))]) != os.path.normcase(str(base)):
        raise PathError("路径越界")
    return target


def _visible(name: str) -> bool:
    lower = name.lower()
    if name.startswith(".") or name.startswith("~$"):
        return False
    if lower in SKIP_NAMES or lower.endswith(SKIP_SUFFIX):
        return False
    return True


def _unique_target(directory: Path, filename: str) -> Path:
    target = directory / filename
    if not target.exists():
        return target
    stem = target.stem
    suffix = target.suffix
    for index in range(1, 1000):
        candidate = directory / "{} ({}){}".format(stem, index, suffix)
        if not candidate.exists():
            return candidate
    raise ValueError("同名文件过多")


def _safe_upload_name(raw: str) -> str:
    name = Path(str(raw or "").replace("\\", "/")).name.strip()
    if not name or name in (".", ".."):
        raise ValueError("文件名不合法")
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    if not name:
        raise ValueError("文件名不合法")
    if len(name) > 120:
        stem = Path(name).stem[:100]
        name = stem + Path(name).suffix[:20]
    return name


def _size_text(size: int) -> str:
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return "{:.0f} {}".format(value, unit) if unit == "B" else "{:.1f} {}".format(value, unit)
        value /= 1024
    return "{:.1f} TB".format(value)


def _stamp(ts: float) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
    except Exception:
        return ""


# ------------------------------------------------------------------ HTML
_STYLE = """
*{box-sizing:border-box}
body{margin:0;padding:24px;background:#0f172a;color:#e2e8f0;
font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
.card{max-width:960px;margin:0 auto;background:#111c33;border:1px solid #1e2b47;
border-radius:14px;padding:20px 22px}
h1{margin:0 0 4px;font-size:20px}
p.sub{margin:0 0 16px;color:#8fa3c0;font-size:13px}
a{color:#7cc4ff;text-decoration:none}
a:hover{text-decoration:underline}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{text-align:left;padding:9px 10px;border-bottom:1px solid #1c2a44}
th{color:#8fa3c0;font-weight:600;font-size:12px;letter-spacing:.04em}
td.size,td.time{color:#8fa3c0;white-space:nowrap;font-variant-numeric:tabular-nums}
tr:hover td{background:#152341}
.crumb{margin:14px 0;font-size:13px;color:#8fa3c0}
.crumb a{color:#7cc4ff}
form.up{margin-top:18px;padding-top:16px;border-top:1px solid #1c2a44;
display:flex;gap:10px;flex-wrap:wrap;align-items:center}
input[type=file]{color:#cfe0f5;font-size:13px}
button{padding:9px 16px;border:0;border-radius:8px;background:#2f7df6;color:#fff;
font-size:13px;cursor:pointer}
button:hover{background:#4a90ff}
.note{margin-top:16px;color:#6f83a1;font-size:12px;line-height:1.7}
.empty{padding:26px 0;text-align:center;color:#6f83a1}
"""


def _page(title: str, body: str) -> str:
    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>{}</title><style>{}</style></head><body>"
        "<div class='card'>{}</div></body></html>"
    ).format(html.escape(title), _STYLE, body)


# ------------------------------------------------------------------ 服务
class FileServer:
    """前台文件服务器：只读浏览/下载，可选上传。"""

    def __init__(self, port: int = DEFAULT_PORT, token: str = "",
                 root: str = "", allow_upload: bool = False):
        self.port = int(port or DEFAULT_PORT)
        self.token = str(token or "")
        self.root = str(Path(root or get_root()).resolve())
        self.allow_upload = bool(allow_upload)
        self.downloads = 0
        self.uploads = 0
        self.last_error = ""
        self.started_at = 0.0
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    # -- 生命周期
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def set_root(self, root: str) -> None:
        self.root = str(Path(root).resolve())

    def start(self) -> Dict[str, Any]:
        if self.running:
            return {"ok": True, "message": "文件服务器已在运行"}
        try:
            Path(self.root).mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            return {"ok": False, "error": "服务目录不可用：{}".format(exc)}
        try:
            httpd = ThreadingHTTPServer(("0.0.0.0", self.port), _Handler)
            httpd.daemon_threads = True
            httpd.owner = self
        except Exception as exc:
            logger.exception("文件服务器启动失败")
            return {"ok": False, "error": "端口被占用或无法监听：{}".format(exc)}
        self.port = int(httpd.server_address[1])
        self._httpd = httpd
        self.started_at = time.time()
        self._thread = threading.Thread(target=httpd.serve_forever,
                                        name="FileServer", daemon=True)
        self._thread.start()
        return {"ok": True, "message": "文件服务器已启动：0.0.0.0:{}".format(self.port),
                "urls": web_urls(self.port, self.token)}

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
        return {"ok": True, "message": "文件服务器已停止"}

    def status(self) -> Dict[str, Any]:
        return {
            "running": self.running,
            "port": self.port,
            "root": self.root,
            "token_set": bool(self.token),
            "allow_upload": self.allow_upload,
            "downloads": self.downloads,
            "uploads": self.uploads,
            "urls": web_urls(self.port, self.token) if self.running else [],
            "last_error": self.last_error,
            "uptime": int(time.time() - self.started_at) if self.running and self.started_at else 0,
        }


class _Handler(BaseHTTPRequestHandler):
    server_version = "PrinterAgentFile/1.0"
    protocol_version = "HTTP/1.1"

    # -- 基础
    def log_message(self, *args):
        return

    @property
    def app(self) -> FileServer:
        return self.server.owner  # type: ignore[attr-defined]

    def _token_ok(self, parsed: urllib.parse.ParseResult) -> bool:
        expected = self.app.token
        if not expected:
            return True
        supplied = urllib.parse.parse_qs(parsed.query).get("token", [""])[0]
        if not supplied:
            supplied = self.headers.get("X-File-Token", "")
        return hmac.compare_digest(str(supplied), expected)

    def _html(self, code: int, body: str, head_only: bool = False):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def _json(self, code: int, payload: Dict[str, Any], head_only: bool = False):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def _with_token(self, path: str) -> str:
        if not self.app.token:
            return path
        joiner = "&" if "?" in path else "?"
        return "{}{}token={}".format(path, joiner, urllib.parse.quote(self.app.token))

    # -- 路由
    def do_GET(self):
        self._get(head_only=False)

    def do_HEAD(self):
        self._get(head_only=True)

    def _get(self, head_only: bool):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path or "/"
        try:
            if path == "/health":
                self._json(200, self.app.status(), head_only)
                return
            if not self._token_ok(parsed):
                self._html(403, _page("需要访问令牌", "<h1>需要访问令牌</h1>"
                                           "<p class='sub'>链接缺少 token 或 token 不正确。</p>"),
                           head_only)
                return
            if path in ("/", "/index.html"):
                self._listing("", head_only)
                return
            if path.startswith("/browse/"):
                self._listing(path[len("/browse/"):], head_only)
                return
            if path.startswith("/download/"):
                self._download(path[len("/download/"):], head_only)
                return
            self._html(404, _page("未找到", "<h1>404</h1><p class='sub'>页面不存在。</p>"),
                       head_only)
        except PathError as exc:
            self.app.last_error = str(exc)
            self._html(400, _page("路径非法", "<h1>路径非法</h1><p class='sub'>{}</p>".format(
                html.escape(str(exc)))), head_only)
        except Exception as exc:  # 兜底，避免把异常抛给 socketserver
            self.app.last_error = str(exc)
            logger.exception("文件服务器请求失败: %s", self.path)
            self._html(500, _page("服务器错误", "<h1>服务器错误</h1><p class='sub'>{}</p>".format(
                html.escape(str(exc)))), head_only)

    # -- 目录列表
    def _listing(self, rel: str, head_only: bool):
        target = resolve_path(self.app.root, rel)
        if not target.is_dir():
            self._html(404, _page("未找到", "<h1>目录不存在</h1>"
                                         "<p class='sub'>{}</p>".format(html.escape(rel))),
                       head_only)
            return

        try:
            entries = [entry for entry in os.scandir(str(target)) if _visible(entry.name)]
        except Exception as exc:
            self._html(500, _page("读取失败", "<h1>无法读取目录</h1>"
                                         "<p class='sub'>{}</p>".format(html.escape(str(exc)))),
                       head_only)
            return

        clean = clean_rel(rel)
        dirs = sorted((e for e in entries if e.is_dir(follow_symlinks=False)),
                      key=lambda e: e.name.lower())
        files = sorted((e for e in entries if e.is_file(follow_symlinks=False)),
                       key=lambda e: e.name.lower())
        shown = (dirs + files)[:MAX_LIST]

        crumbs = ["<a href='{}'>根目录</a>".format(self._with_token("/"))]
        acc: List[str] = []
        for part in [p for p in clean.split("/") if p]:
            acc.append(part)
            href = self._with_token("/browse/" + urllib.parse.quote("/".join(acc)))
            crumbs.append("<a href='{}'>{}</a>".format(href, html.escape(part)))

        rows: List[str] = []
        if clean:
            parent = clean.rsplit("/", 1)[0] if "/" in clean else ""
            up = self._with_token("/browse/" + urllib.parse.quote(parent) if parent else "/")
            rows.append("<tr><td><a href='{}'>⬑ 上级目录</a></td><td class='size'>—</td>"
                        "<td class='time'>—</td></tr>".format(up))

        for entry in shown:
            try:
                stat = entry.stat(follow_symlinks=False)
                size = stat.st_size
                mtime = stat.st_mtime
            except Exception:
                size, mtime = 0, 0
            if entry.is_dir(follow_symlinks=False):
                href = self._with_token("/browse/" + urllib.parse.quote(
                    "{}/{}".format(clean, entry.name) if clean else entry.name))
                label = "📁 " + html.escape(entry.name)
                size_text = "—"
            else:
                href = self._with_token("/download/" + urllib.parse.quote(
                    "{}/{}".format(clean, entry.name) if clean else entry.name))
                label = "📄 " + html.escape(entry.name)
                size_text = _size_text(size)
            rows.append("<tr><td><a href='{}'>{}</a></td><td class='size'>{}</td>"
                        "<td class='time'>{}</td></tr>".format(
                            href, label, size_text, _stamp(mtime)))

        if not rows:
            table = "<div class='empty'>此目录为空</div>"
        else:
            table = ("<table><thead><tr><th>名称</th><th>大小</th><th>修改时间</th></tr>"
                     "</thead><tbody>{}</tbody></table>").format("".join(rows))
            if len(dirs) + len(files) > len(shown):
                table += "<div class='note'>仅显示前 {} 项，共 {} 项。</div>".format(
                    len(shown), len(dirs) + len(files))

        upload = ""
        if self.app.allow_upload:
            action = "/upload?path=" + urllib.parse.quote(clean) + (
                "&token=" + urllib.parse.quote(self.app.token) if self.app.token else "")
            upload = (
                "<form class='up' action='{}' method='post' enctype='multipart/form-data'>"
                "<input type='file' name='file' multiple required>"
                "<button type='submit'>上传到此目录</button></form>"
            ).format(action)

        body = (
            "<h1>PrinterAgent 文件服务器</h1>"
            "<p class='sub'>当前目录：{}</p>"
            "<div class='crumb'>{}</div>{}"
            "<div class='note'>仅局域网使用；只提供浏览与下载{}，"
            "不会执行目录中的任何文件。</div>{}"
        ).format(
            html.escape(self.app.root),
            " / ".join(crumbs),
            table,
            "与上传" if self.app.allow_upload else "",
            upload,
        )
        self._html(200, _page("文件服务器", body), head_only)

    # -- 下载
    def _download(self, rel: str, head_only: bool):
        target = resolve_path(self.app.root, rel)
        if not target.is_file():
            self._html(404, _page("未找到", "<h1>文件不存在</h1>"
                                         "<p class='sub'>{}</p>".format(html.escape(rel))),
                       head_only)
            return
        try:
            size = target.stat().st_size
        except Exception as exc:
            self._html(500, _page("读取失败", "<h1>无法读取文件</h1>"
                                         "<p class='sub'>{}</p>".format(html.escape(str(exc)))),
                       head_only)
            return
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Disposition",
                         "attachment; filename*=UTF-8''{}".format(
                             urllib.parse.quote(target.name)))
        self.end_headers()
        if head_only:
            return
        try:
            with open(target, "rb") as handle:
                while True:
                    chunk = handle.read(256 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            self.app.downloads += 1
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            self.app.last_error = str(exc)
            logger.exception("发送文件失败: %s", target)

    # -- 上传
    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/upload":
            self._json(404, {"ok": False, "error": "接口不存在"})
            return
        if not self.app.allow_upload:
            self._html(403, _page("已禁用上传", "<h1>已禁用上传</h1>"
                                           "<p class='sub'>服务端未开启上传功能。</p>"))
            return
        if not self._token_ok(parsed):
            self._html(403, _page("需要访问令牌", "<h1>需要访问令牌</h1>"
                                           "<p class='sub'>token 缺失或不正确。</p>"))
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except Exception:
            length = 0
        if length <= 0:
            self._html(400, _page("上传失败", "<h1>文件为空</h1>"))
            return
        if length > MAX_UPLOAD + 2 * 1024 * 1024:
            self._html(413, _page("上传失败", "<h1>文件超过 200MB</h1>"))
            return
        body = self.rfile.read(length)
        rel = urllib.parse.parse_qs(parsed.query).get("path", [""])[0]
        try:
            folder = resolve_path(self.app.root, rel)
            if not folder.is_dir():
                raise PathError("目标目录不存在")
            filename, data = _multipart_file(body, self.headers.get("Content-Type", ""))
            if not data:
                raise ValueError("没有收到文件内容")
            name = _safe_upload_name(filename)
            target = _unique_target(folder, name)
            _write_atomic(target, data)
            self.app.uploads += 1
            logger.info("文件上传成功: %s（%d 字节）", target, len(data))
            here = clean_rel(rel)
            back = self._with_token("/browse/" + urllib.parse.quote(here) if here else "/")
            self._html(200, _page("上传成功", (
                "<h1>上传成功</h1><p class='sub'>{}</p>"
                "<p><a href='{}'>返回目录</a></p>"
            ).format(html.escape(target.name), back)))
        except PathError as exc:
            self.app.last_error = str(exc)
            self._html(400, _page("上传失败", "<h1>路径非法</h1><p class='sub'>{}</p>".format(
                html.escape(str(exc)))))
        except Exception as exc:
            self.app.last_error = str(exc)
            logger.exception("文件上传失败")
            self._html(500, _page("上传失败", "<h1>上传失败</h1><p class='sub'>{}</p>".format(
                html.escape(str(exc)))))
        finally:
            try:
                self.close_connection = True
            except Exception:
                pass


def _write_atomic(target: Path, data: bytes) -> None:
    """先写临时文件再原子改名，避免上传中途断开留下半截文件。

    写到一半失败时把临时文件清掉，目标目录里不会出现残缺文件。
    """
    tmp = target.with_name(target.name + ".part")
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
        os.replace(str(tmp), str(target))
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
        raise


def _multipart_file(body: bytes, content_type: str) -> Tuple[str, bytes]:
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
        if data.endswith(b"\r\n"):
            data = data[:-2]
        if b'name="file"' not in head:
            continue
        star = re.search(rb"filename\*=UTF-8''([^\r\n;]+)", head)
        plain = re.search(rb'filename="([^"]*)"', head)
        if star:
            filename = urllib.parse.unquote(star.group(1).decode("utf-8", "ignore"))
        elif plain:
            filename = plain.group(1).decode("utf-8", "ignore")
        else:
            filename = ""
        return filename, data
    return "", b""


# ------------------------------------------------------------------ 进程级单例
_server: Optional[FileServer] = None


def start_server(port: int = DEFAULT_PORT, token: str = "", root: str = "",
                 allow_upload: bool = False) -> Dict[str, Any]:
    """启动文件服务器。未给 token 时自动生成一个。

    服务监听 0.0.0.0，不给 token 等于把整个共享目录对局域网匿名开放，
    所以这里不再接受"空 token"这个默认值：调用方没传就现生成一个，
    并在返回结果里带上，供界面展示给用户。
    """
    global _server
    if _server is not None and _server.running:
        _server.stop()
    generated = not str(token or "").strip()
    if generated:
        token = secrets.token_urlsafe(16)
    _server = FileServer(port, token, root or get_root(), allow_upload)
    result = _server.start()
    if result.get("ok") and generated:
        result["token"] = token
        result["token_generated"] = True
    return result


def stop_server() -> Dict[str, Any]:
    if _server is not None:
        return _server.stop()
    return {"ok": True, "message": "文件服务器未运行"}


def server_status() -> Dict[str, Any]:
    if _server is None:
        return {
            "running": False, "port": DEFAULT_PORT, "root": get_root(),
            "token_set": False, "allow_upload": False, "downloads": 0,
            "uploads": 0, "urls": [], "last_error": "", "uptime": 0,
        }
    return _server.status()


# ------------------------------------------------------------------ 工具
def local_ips() -> List[str]:
    ips: List[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips or ["127.0.0.1"]


def web_urls(port: int, token: str = "") -> List[str]:
    suffix = "/?token=" + urllib.parse.quote(token) if token else "/"
    return ["http://{}:{}{}".format(ip, port, suffix) for ip in local_ips()]
