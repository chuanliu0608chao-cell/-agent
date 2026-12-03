# -*- coding: utf-8 -*-
"""打印服务端（RAW / XPS / PDF 接收）。

对应「Windows 打印客户端」的服务端部分：
- 客户端用标准 TCP/IP 端口把驱动渲染结果（RAW）送到本机 9100；
- 本机把字节流按 RAW 直接写入指定打印机（winspool），不经过任何驱动转换；
- 自动识别 PDF（%PDF）与 XPS（ZIP + FixedDocumentSequence），也可强制按 RAW 处理；
- 只收不发，不解析内容、不执行文件；任务队列串行执行，支持失败重试。

仅 Windows；前台线程运行，退出程序即停止。
"""
from __future__ import annotations

import ctypes
import json
import os
import queue
import socket
import tempfile
import threading
import time
import zipfile
from collections import deque
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional

from app_log import get_logger

logger = get_logger("raw_print")

DEFAULT_PORT = 9100
MAX_BYTES = 64 * 1024 * 1024
RECV_TIMEOUT = 60.0
MAX_JOBS = 50
KEEP_PAYLOADS = 10
SPOOL_DIR = Path(tempfile.gettempdir()) / "PrinterAgent" / "raw_spool"


# ------------------------------------------------------------------ 类型识别
def detect_kind(data: bytes) -> str:
    """按魔数判断任务类型：pdf / xps / raw。"""
    if not data:
        return "raw"
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:2] == b"PK":
        try:
            import io
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = archive.namelist()[:200]
            if any(name.lower().endswith("fixeddocumentsequence.fdseq") for name in names):
                return "xps"
        except Exception:
            pass
    return "raw"


def classify(data: bytes, mode: str = "auto") -> str:
    mode = (mode or "auto").lower()
    if mode in ("raw", "xps", "pdf"):
        return mode
    return detect_kind(data)


# ------------------------------------------------------------------ RAW 打印
class _DOC_INFO_1W(ctypes.Structure):
    _fields_ = [
        ("pDocName", ctypes.c_wchar_p),
        ("pOutputFile", ctypes.c_wchar_p),
        ("pDatatype", ctypes.c_wchar_p),
    ]


def _winspool():
    if os.name != "nt":
        raise RuntimeError("RAW 直写仅支持 Windows")
    return ctypes.WinDLL("winspool.drv", use_last_error=True)


def default_printer() -> str:
    if os.name != "nt":
        return ""
    try:
        winspool = _winspool()
        size = ctypes.c_ulong(0)
        winspool.GetDefaultPrinterW(None, ctypes.byref(size))
        if not size.value:
            return ""
        buf = ctypes.create_unicode_buffer(size.value)
        if winspool.GetDefaultPrinterW(buf, ctypes.byref(size)):
            return buf.value
    except Exception:
        pass
    return ""


def print_raw(printer: str, data: bytes, job_name: str = "PrinterAgent RAW") -> int:
    """把字节流作为 RAW 作业写入打印机，返回写入字节数。"""
    if os.name != "nt":
        raise RuntimeError("RAW 直写仅支持 Windows")
    if not data:
        raise ValueError("空任务")
    target = printer or default_printer()
    if not target:
        raise RuntimeError("未指定打印机，且系统没有默认打印机")

    winspool = _winspool()
    winspool.OpenPrinterW.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p),
                                      ctypes.c_void_p]
    winspool.StartDocPrinterW.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
                                          ctypes.POINTER(_DOC_INFO_1W)]
    winspool.WritePrinter.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong,
                                      ctypes.POINTER(ctypes.c_ulong)]
    winspool.EndDocPrinter.argtypes = [ctypes.c_void_p]
    winspool.ClosePrinter.argtypes = [ctypes.c_void_p]

    handle = ctypes.c_void_p()
    if not winspool.OpenPrinterW(target, ctypes.byref(handle), None):
        raise ctypes.WinError(ctypes.get_last_error())
    written = 0
    try:
        doc = _DOC_INFO_1W(job_name, None, "RAW")
        if not winspool.StartDocPrinterW(handle, 1, ctypes.byref(doc)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not winspool.StartPagePrinter(handle):
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                buffer = ctypes.create_string_buffer(data, len(data))
                size = ctypes.c_ulong(0)
                if not winspool.WritePrinter(handle, buffer, len(data), ctypes.byref(size)):
                    raise ctypes.WinError(ctypes.get_last_error())
                written = int(size.value)
            finally:
                winspool.EndPagePrinter(handle)
        finally:
            winspool.EndDocPrinter(handle)
    finally:
        winspool.ClosePrinter(handle)
    return written


def _print_pdf(printer: str, path: Path) -> None:
    from core.silent_print import _print_pdf_path
    _print_pdf_path(path, printer)


def _print_xps(path: Path) -> None:
    """交给系统已注册的 XPS 打印处理程序；缺失时明确报错。"""
    try:
        os.startfile(str(path), "print")  # type: ignore[attr-defined]
    except Exception as exc:
        raise RuntimeError("系统未安装 XPS 打印支持：{}".format(exc))


# ------------------------------------------------------------------ 服务
class RawPrintServer:
    def __init__(self, port: int = DEFAULT_PORT, printer: str = "", mode: str = "auto",
                 submit: Optional[Callable[[Dict[str, Any]], Any]] = None):
        self.port = int(port or DEFAULT_PORT)
        self.printer = str(printer or "")
        self.mode = (mode or "auto").lower()
        self.submit = submit
        self.jobs: Deque[Dict[str, Any]] = deque(maxlen=MAX_JOBS)
        self.last_error = ""
        self._lock = threading.Lock()
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._worker: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._queue: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue()
        self._seq = 0

    # -- 生命周期
    @property
    def running(self) -> bool:
        return (self._thread is not None and self._thread.is_alive()
                and not self._stop.is_set())

    def start(self) -> Dict[str, Any]:
        if self.running:
            return {"ok": True, "message": "打印接收服务已在运行"}
        try:
            SPOOL_DIR.mkdir(parents=True, exist_ok=True)
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("0.0.0.0", self.port))
            sock.listen(8)
            sock.settimeout(1.0)
        except Exception as exc:
            logger.exception("打印接收服务启动失败")
            return {"ok": False, "error": "端口被占用或无法监听：{}".format(exc)}

        self.port = int(sock.getsockname()[1])
        self._sock = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="RawPrintServer", daemon=True)
        self._worker = threading.Thread(target=self._work, name="RawPrintWorker", daemon=True)
        self._thread.start()
        self._worker.start()
        return {"ok": True, "message": "打印接收服务已启动：0.0.0.0:{}".format(self.port)}

    def stop(self) -> Dict[str, Any]:
        self._stop.set()
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        try:
            self._queue.put_nowait(None)
        except Exception:
            pass
        return {"ok": True, "message": "打印接收服务已停止"}

    def status(self) -> Dict[str, Any]:
        with self._lock:
            jobs = list(self.jobs)
        return {
            "running": self.running,
            "port": self.port,
            "printer": self.printer or default_printer(),
            "mode": self.mode,
            "total": len(jobs),
            "pending": sum(1 for job in jobs if job["status"] in ("queued", "printing")),
            "failed": sum(1 for job in jobs if job["status"] == "failed"),
            "last_error": self.last_error,
        }

    def list_jobs(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(job) for job in list(self.jobs)[:max(1, limit)]]

    def clear_jobs(self) -> Dict[str, Any]:
        with self._lock:
            self.jobs.clear()
        return {"ok": True, "message": "任务记录已清空（不删除正在排队的任务）"}

    def retry(self, job_id: int) -> Dict[str, Any]:
        with self._lock:
            job = next((item for item in self.jobs if item["id"] == int(job_id)), None)
            if job is None:
                return {"ok": False, "error": "任务不存在"}
            if not job.get("path") or not Path(job["path"]).is_file():
                return {"ok": False, "error": "任务原始数据已清理，无法重试"}
            job["status"] = "queued"
            job["error"] = ""
            job["at"] = _now()
        self._queue.put(job)
        return {"ok": True, "message": "已重新排队"}

    # -- 监听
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
            threading.Thread(target=self._receive, args=(conn, addr), daemon=True).start()

    def _receive(self, conn: socket.socket, addr):
        try:
            conn.settimeout(RECV_TIMEOUT)
            chunks: List[bytes] = []
            total = 0
            while True:
                chunk = conn.recv(256 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_BYTES:
                    raise ValueError("任务超过 64MB")
                chunks.append(chunk)
            data = b"".join(chunks)
            if not data:
                return
            self._enqueue(data, addr[0])
        except Exception as exc:
            self.last_error = str(exc)
            logger.warning("接收打印任务失败（来自 %s）: %s", addr[0], exc)
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _enqueue(self, data: bytes, ip: str) -> Dict[str, Any]:
        kind = classify(data, self.mode)
        self._seq += 1
        stamp = time.strftime("%Y%m%d_%H%M%S")
        suffix = {"pdf": ".pdf", "xps": ".xps"}.get(kind, ".raw")
        path = SPOOL_DIR / "{}_{}{}".format(stamp, self._seq, suffix)
        path.write_bytes(data)
        job = {
            "id": self._seq,
            "at": _now(),
            "ip": ip,
            "size": len(data),
            "kind": kind,
            "status": "queued",
            "error": "",
            "path": str(path),
        }
        with self._lock:
            self.jobs.appendleft(job)
        self._queue.put(job)
        self._prune_payloads()
        return job

    def _prune_payloads(self):
        with self._lock:
            removable = [job for job in list(self.jobs)[KEEP_PAYLOADS:]
                         if job["status"] in ("done", "failed")]
        for job in removable:
            try:
                Path(job["path"]).unlink(missing_ok=True)
            except Exception:
                pass
            job["path"] = ""

    # -- 队列
    def _work(self):
        while True:
            job = self._queue.get()
            if job is None:
                break
            if job["status"] != "queued":
                continue
            with self._lock:
                job["status"] = "printing"
            try:
                self._deliver(job)
                with self._lock:
                    job["status"] = "done"
                    job["error"] = ""
            except Exception as exc:
                with self._lock:
                    job["status"] = "failed"
                    job["error"] = str(exc)
                self.last_error = str(exc)
                logger.exception("打印任务 %s 失败", job.get("id"))
            finally:
                self._queue.task_done()

    def _deliver(self, job: Dict[str, Any]):
        path = Path(job["path"])
        data = path.read_bytes()
        if self.submit is not None:
            self.submit(job)
            return
        if job["kind"] == "pdf":
            _print_pdf(self.printer, path)
        elif job["kind"] == "xps":
            _print_xps(path)
        else:
            written = print_raw(self.printer, data,
                                "PrinterAgent RAW #{}".format(job["id"]))
            if written != len(data):
                raise RuntimeError("写入不完整：{}/{} 字节".format(written, len(data)))


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ------------------------------------------------------------------ 进程级单例
_server: Optional[RawPrintServer] = None
_lock = threading.Lock()


def start_server(port: int = DEFAULT_PORT, printer: str = "", mode: str = "auto") -> Dict[str, Any]:
    global _server
    with _lock:
        if _server is not None and _server.running:
            _server.stop()
        _server = RawPrintServer(port, printer, mode)
        return _server.start()


def stop_server() -> Dict[str, Any]:
    with _lock:
        if _server is not None:
            return _server.stop()
    return {"ok": True, "message": "打印接收服务未运行"}


def server_status() -> Dict[str, Any]:
    with _lock:
        server = _server
    if server is None:
        return {
            "running": False, "port": DEFAULT_PORT, "printer": default_printer(),
            "mode": "auto", "total": 0, "pending": 0, "failed": 0, "last_error": "",
        }
    return server.status()


def list_jobs(limit: int = 20) -> List[Dict[str, Any]]:
    with _lock:
        server = _server
    return server.list_jobs(limit) if server is not None else []


def retry_job(job_id: int) -> Dict[str, Any]:
    with _lock:
        server = _server
    if server is None:
        return {"ok": False, "error": "服务未运行"}
    if not server.running:
        return {"ok": False, "error": "服务未运行，无法重试"}
    return server.retry(job_id)


def clear_jobs() -> Dict[str, Any]:
    with _lock:
        server = _server
    if server is None:
        return {"ok": True, "message": "暂无任务记录"}
    return server.clear_jobs()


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


def web_urls(port: int) -> List[str]:
    return ["{}:{}".format(ip, port) for ip in local_ips()]
