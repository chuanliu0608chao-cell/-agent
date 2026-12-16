# -*- coding: utf-8 -*-
"""独立 HTTP JSON-RPC 桥：给 Electron / 其他桌面壳调用现有 Bridge。

用法：
    python web_api/rpc_server.py --port 0

启动后在 stdout 打印一行：
    BRIDGE_READY {"port": 12345, "token": "..."}

约束：
- 只监听 127.0.0.1；
- 每次请求必须带 X-Bridge-Token；
- 只允许调用 Bridge 的公开方法（下划线开头一律拒绝）；
- 返回明文凭据的接口一律拒绝（见 DENIED_METHODS）；
- 单次请求体上限 16 MB，避免误传大文件。
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(str(ROOT))

from web_api.bridge import Bridge  # noqa: E402

MAX_BODY = 16 * 1024 * 1024

# 返回明文秘密的接口，不开放给外部壳。
# Bridge 有 200+ 个公开方法，逐个白名单会不断漏项、且会把 Electron 壳打断，
# 所以只针对"返回值里带明文凭据"这一类做拒绝。
# 这些接口在 pywebview 应用内仍可正常调用（用户点"显示"才回显），
# 差别在于：RPC 面的调用方是任意拿到 token 的本地进程，无法对应一次用户点击。
DENIED_METHODS = frozenset({
    "reveal_ai_key",       # 返回明文 AI API Key
    "toolbox_wifi_key",    # 返回已保存 WiFi 的明文密码
})

BRIDGE: Bridge
TOKEN = ""


def _ok_obj(value: Any) -> Any:
    if value is None:
        return {"ok": True}
    return value


class Handler(BaseHTTPRequestHandler):
    server_version = "PrinterAgentBridge/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        if os.environ.get("PRINTER_AGENT_RPC_LOG"):
            sys.stderr.write("[rpc] " + (fmt % args) + "\n")

    def _send(self, code: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "content-type, x-bridge-token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send(204, {})

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") in ("/health", ""):
            self._send(200, {"ok": True, "service": "printer-agent-bridge"})
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self.path.startswith("/rpc"):
            self._send(404, {"ok": False, "error": "not found"})
            return
        if TOKEN and self.headers.get("X-Bridge-Token") != TOKEN:
            self._send(403, {"ok": False, "error": "invalid token"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            self._send(400, {"ok": False, "error": "empty body"})
            return
        if length > MAX_BODY:
            self._send(413, {"ok": False, "error": "body too large"})
            return
        try:
            request = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self._send(400, {"ok": False, "error": "invalid json"})
            return
        if not isinstance(request, dict):
            self._send(400, {"ok": False, "error": "invalid request"})
            return

        method = str(request.get("method") or "").strip()
        args: List[Any] = request.get("args") or []
        if not isinstance(args, list):
            args = [args]
        if not method or method.startswith("_") or not method.replace("_", "").isalnum():
            self._send(400, {"ok": False, "error": "invalid method"})
            return
        if method in DENIED_METHODS:
            self._send(403, {"ok": False, "error": "该接口不开放给外部壳：{}".format(method)})
            return
        fn = getattr(BRIDGE, method, None)
        if not callable(fn):
            self._send(404, {"ok": False, "error": "unknown method: {}".format(method)})
            return
        try:
            result = fn(*args)
        except TypeError as exc:
            self._send(400, {"ok": False, "error": "bad arguments: {}".format(exc)})
            return
        except Exception as exc:
            self._send(500, {"ok": False, "error": "{}: {}".format(type(exc).__name__, exc)})
            return
        self._send(200, _ok_obj(result))


def main() -> int:
    global BRIDGE, TOKEN
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--token", default="")
    ns = parser.parse_args()

    TOKEN = ns.token or secrets.token_urlsafe(24)
    BRIDGE = Bridge()
    httpd = ThreadingHTTPServer((ns.host, ns.port), Handler)
    httpd.daemon_threads = True
    info: Dict[str, Any] = {"port": httpd.server_address[1], "token": TOKEN}
    sys.stdout.write("BRIDGE_READY " + json.dumps(info, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    try:
        httpd.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
