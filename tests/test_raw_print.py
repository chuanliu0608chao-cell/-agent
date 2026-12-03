# -*- coding: utf-8 -*-
"""RAW 打印接收服务：类型识别、队列、重试与失败记录。"""
import io
import socket
import time
import zipfile

import core.raw_print as raw_print


def _xps_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("FixedDocumentSequence.fdseq", "<FixedDocumentSequence/>")
        archive.writestr("Documents/1/Metadata/Page1_1.xml", "<PageContent/>")
    return buffer.getvalue()


def wait_until(check, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def send(port, data, host="127.0.0.1"):
    with socket.create_connection((host, port), timeout=5) as sock:
        sock.sendall(data)
        sock.shutdown(socket.SHUT_WR)


def test_detect_kind_pdf_xps_raw():
    assert raw_print.detect_kind(b"%PDF-1.7\n...") == "pdf"
    assert raw_print.detect_kind(_xps_bytes()) == "xps"
    assert raw_print.detect_kind(b"\x1b%-12345X@PJL") == "raw"
    assert raw_print.detect_kind(b"") == "raw"


def test_classify_honours_forced_mode():
    assert raw_print.classify(b"%PDF-1.7", "raw") == "raw"
    assert raw_print.classify(b"plain", "pdf") == "pdf"
    assert raw_print.classify(b"plain", "auto") == "raw"


def test_server_accepts_pdf_job_and_marks_done():
    seen = {}

    def fake_submit(job):
        seen["kind"] = job["kind"]
        seen["size"] = job["size"]
        seen["data"] = open(job["path"], "rb").read()

    server = raw_print.RawPrintServer(port=0, submit=fake_submit)
    assert server.start()["ok"]
    try:
        send(server.port, b"%PDF-1.4 hello")
        assert wait_until(lambda: server.jobs and server.jobs[0]["status"] == "done")
        job = server.jobs[0]
        assert job["kind"] == "pdf"
        assert job["size"] == len(b"%PDF-1.4 hello")
        assert seen["data"] == b"%PDF-1.4 hello"
    finally:
        server.stop()


def test_server_records_failure_and_retry_succeeds():
    state = {"fail": True}

    def flaky(job):
        if state["fail"]:
            raise RuntimeError("打印机离线")
        return None

    server = raw_print.RawPrintServer(port=0, submit=flaky)
    assert server.start()["ok"]
    try:
        send(server.port, b"RAW-DATA")
        assert wait_until(lambda: server.jobs and server.jobs[0]["status"] == "failed")
        assert "打印机离线" in server.jobs[0]["error"]
        assert server.last_error == "打印机离线"

        state["fail"] = False
        job_id = server.jobs[0]["id"]
        assert server.retry(job_id)["ok"] is True
        assert wait_until(lambda: server.jobs[0]["status"] == "done")
    finally:
        server.stop()


def test_status_reports_counts():
    server = raw_print.RawPrintServer(port=0, submit=lambda job: None)
    assert server.start()["ok"]
    try:
        send(server.port, b"%PDF-1.4 a")
        assert wait_until(lambda: server.jobs and server.jobs[0]["status"] == "done")
        status = server.status()
        assert status["running"] is True
        assert status["total"] == 1
        assert status["failed"] == 0
        assert status["port"] == server.port
    finally:
        server.stop()


def test_retry_rejects_unknown_job():
    server = raw_print.RawPrintServer(port=0, submit=lambda job: None)
    assert server.start()["ok"]
    try:
        result = server.retry(999)
        assert result["ok"] is False
    finally:
        server.stop()


def test_stopped_status_defaults():
    raw_print._server = None
    status = raw_print.server_status()
    assert status["running"] is False
    assert status["port"] == raw_print.DEFAULT_PORT
    assert status["total"] == 0
