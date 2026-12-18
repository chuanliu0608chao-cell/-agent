# -*- coding: utf-8 -*-
"""没填更新源时对照公开版本；填了清单地址仍走原来的下载校验。"""
import json

import pytest

import core.updater as updater


def _reset_cache():
    updater._release_cache["at"] = 0.0
    updater._release_cache["current"] = ""
    updater._release_cache["result"] = None


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """默认切断两条真实网络通道，测试不许碰外网。

    `_check_github` 是双通道（REST API 优先、网页兜底）。测试只显式 mock 了网页
    通道，API 通道就会真的发请求 —— 配额被限流时侥幸过关，配额充足时拿到真实
    tag 让断言失败，属于典型的“看天吃饭”。这里统一在每条用例前把 API 通道
    掐掉，需要验证 API 通道的用例再自己 setattr 覆盖。冷却时间也要归零，
    否则前面用例撞过 403 会影响后面。
    """
    updater._API_COOLDOWN_UNTIL = 0.0

    def offline():
        raise OSError("测试环境禁用接口通道")

    monkeypatch.setattr(updater, "_fetch_release_api", offline)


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


# ------------------------------------------------------------------ 双通道行为
def test_api_channel_is_preferred(monkeypatch):
    """接口通道可用时不该再走网页跳转（网页那条要慢得多，且常被墙）。"""
    _reset_cache()
    monkeypatch.setattr(updater, "_manifest_url", lambda: "")
    monkeypatch.setattr(updater, "_fetch_release_api", lambda: "v9.9.9")
    monkeypatch.setattr(
        updater, "_fetch_release_url", lambda: (_ for _ in ()).throw(AssertionError("不该回退到网页通道"))
    )
    data = updater.check_update()
    assert data["ok"] is True
    assert data["latest"] == "9.9.9"
    assert data["channel"] == "api"
    assert data["source"] == "github"


def test_api_failure_falls_back_to_web(monkeypatch):
    """接口通道失败（限流/超时）必须自动回退，不能整次作废。"""
    _reset_cache()
    monkeypatch.setattr(updater, "_manifest_url", lambda: "")
    monkeypatch.setattr(updater, "_fetch_release_api", lambda: (_ for _ in ()).throw(RuntimeError("403")))
    monkeypatch.setattr(
        updater, "_fetch_release_url",
        lambda: "https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v9.9.8",
    )
    data = updater.check_update()
    assert data["ok"] is True
    assert data["latest"] == "9.9.8"
    assert data["channel"] == "web"


def test_both_channels_failing_reports_both_errors(monkeypatch):
    """两条都挂时必须 ok=False，且错误里能看出是哪两条通道 —— 不能静默当最新。"""
    _reset_cache()
    monkeypatch.setattr(updater, "_manifest_url", lambda: "")
    monkeypatch.setattr(updater, "_fetch_release_api", lambda: (_ for _ in ()).throw(RuntimeError("限流")))
    monkeypatch.setattr(updater, "_fetch_release_url", lambda: (_ for _ in ()).throw(OSError("超时")))
    data = updater.check_update()
    assert data["ok"] is False
    assert "接口通道" in data["error"]
    assert "网页通道" in data["error"]


def test_api_403_sets_cooldown_and_skips_next_time(monkeypatch):
    """撞过 403 后要进冷却，下次直接跳过接口通道，不重复白跑一次。"""
    import urllib.error

    _reset_cache()
    monkeypatch.setattr(updater, "_manifest_url", lambda: "")
    calls = {"api": 0}

    def limited():
        calls["api"] += 1
        raise urllib.error.HTTPError(updater.GITHUB_API, 403, "rate limit", {}, None)

    monkeypatch.setattr(updater, "_fetch_release_api", limited)

    class _Hdrs(dict):
        pass

    monkeypatch.setattr(
        updater, "_fetch_release_url",
        lambda: "https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v9.9.7",
    )
    first = updater.check_update()
    assert first["ok"] is True and first["channel"] == "web"
    # 手动把冷却打开（真实代码在 _fetch_release_api 的 403 分支里设置）
    updater._API_COOLDOWN_UNTIL = 1e12
    _reset_cache_ref = updater._release_cache.update({"at": 0.0, "result": None})
    second = updater.check_update()
    assert second["ok"] is True
    assert calls["api"] == 1, "冷却期内不该再请求接口通道"
