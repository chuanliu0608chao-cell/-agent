# -*- coding: utf-8 -*-
"""没填更新源时对照公开版本；填了清单地址仍走原来的下载校验。"""
import json

import core.updater as updater


def _reset_cache():
    updater._release_cache["at"] = 0.0
    updater._release_cache["current"] = ""
    updater._release_cache["result"] = None


def test_empty_source_reports_newer_public_release_without_download(monkeypatch):
    _reset_cache()
    monkeypatch.setattr(updater, "_manifest_url", lambda: "")
    monkeypatch.setattr(
        updater,
        "_fetch_release_url",
        lambda: "https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v9.9.9",
    )
    data = updater.check_update()
    assert data["ok"] is True
    assert data["update_available"] is True
    assert data["latest"] == "9.9.9"
    assert data["source"] == "github"
    assert data["page_url"] == "https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v9.9.9"
    assert "manifest" not in data
    refused = updater.download_update(data)
    assert refused["ok"] is False


def test_public_release_rejects_a_url_that_is_not_the_release_tag(monkeypatch):
    _reset_cache()
    monkeypatch.setattr(updater, "_manifest_url", lambda: "")
    monkeypatch.setattr(updater, "_fetch_release_url", lambda: "https://evil.example/releases/tag/v9.9.9")
    assert updater.check_update()["ok"] is False
    monkeypatch.setattr(
        updater,
        "_fetch_release_url",
        lambda: "https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v9.9.9?download=1",
    )
    updater._release_cache["at"] = 0.0
    assert updater.check_update()["ok"] is False


def test_public_release_not_newer_has_no_page(monkeypatch):
    _reset_cache()
    monkeypatch.setattr(updater, "_manifest_url", lambda: "")
    monkeypatch.setattr(
        updater,
        "_fetch_release_url",
        lambda: "https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v0.1.0",
    )
    data = updater.check_update()
    assert data["ok"] is True
    assert data["update_available"] is False
    assert "page_url" not in data


def test_public_release_failure_does_not_raise(monkeypatch):
    _reset_cache()
    monkeypatch.setattr(updater, "_manifest_url", lambda: "")

    def boom():
        raise OSError("offline")

    monkeypatch.setattr(updater, "_fetch_release_url", boom)
    data = updater.check_update()
    assert data["ok"] is False
    assert data["error"]


def test_public_release_is_cached(monkeypatch):
    _reset_cache()
    calls = {"n": 0}

    def fetch():
        calls["n"] += 1
        return "https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v9.9.8"

    monkeypatch.setattr(updater, "_manifest_url", lambda: "")
    monkeypatch.setattr(updater, "_fetch_release_url", fetch)
    first = updater.check_update()
    second = updater.check_update()
    assert first["latest"] == second["latest"] == "9.9.8"
    assert calls["n"] == 1


def test_configured_manifest_still_wins(monkeypatch):
    _reset_cache()
    monkeypatch.setattr(updater, "_manifest_url", lambda: "https://example.com/manifest.json")
    monkeypatch.setattr(updater, "_fetch_release_url", lambda: (_ for _ in ()).throw(AssertionError("不应请求公开版本")))
    manifest = {
        "version": "9.1.0",
        "notes": "清单",
        "files": {
            "PrinterAgentWeb.exe": {"url": "https://example.com/web.exe", "sha256": "a" * 64},
            "PrinterAgentHelper.exe": {"url": "https://example.com/helper.exe", "sha256": "b" * 64},
        },
    }
    monkeypatch.setattr(updater, "_fetch_with_retry", lambda url, max_bytes=0: json.dumps(manifest).encode("utf-8"))
    data = updater.check_update()
    assert data["ok"] is True
    assert data["source"] == "manifest"
    assert data["update_available"] is True
    assert data["manifest"]["version"] == "9.1.0"
    assert "page_url" not in data
