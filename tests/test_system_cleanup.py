# -*- coding: utf-8 -*-
"""日常垃圾清理只碰指定缓存目录，不碰浏览器历史，也不走出根目录。"""
import os
import time

from core import system_cleanup as cleanup


def _tree(tmp_path):
    local = tmp_path / "Local"
    windir = tmp_path / "Windows"
    temp = tmp_path / "Temp"
    cache = local / "Google" / "Chrome" / "User Data" / "Default" / "Cache"
    cache.mkdir(parents=True)
    (cache / "old.bin").write_bytes(b"1234")
    (cache / "nested").mkdir()
    (cache / "nested" / "more.bin").write_bytes(b"ab")
    history = local / "Google" / "Chrome" / "User Data" / "Default" / "History"
    history.write_bytes(b"secret-history")
    explorer = local / "Microsoft" / "Windows" / "Explorer"
    explorer.mkdir(parents=True)
    (explorer / "thumbcache_32.db").write_bytes(b"thumb")
    (explorer / "other.db").write_bytes(b"keep-me")
    (windir / "Temp").mkdir(parents=True)
    (windir / "Temp" / "setup.tmp").write_bytes(b"win")
    (windir / "SoftwareDistribution" / "DeliveryOptimization" / "Cache").mkdir(parents=True)
    temp.mkdir()
    (temp / "user.tmp").write_bytes(b"u")
    env = {
        "LOCALAPPDATA": str(local),
        "SystemRoot": str(windir),
        "TEMP": str(temp),
    }
    return env, history, explorer


def test_scan_counts_caches_and_skips_history(tmp_path):
    env, history, explorer = _tree(tmp_path)
    report = cleanup.scan(environ=env, min_age_seconds=0, now=time.time() + 10)
    assert report["ok"] is True
    by_id = {row["id"]: row for row in report["categories"]}
    assert by_id["browser_cache"]["files"] == 2
    assert by_id["thumbnail_cache"]["files"] == 1
    assert by_id["thumbnail_cache"]["samples"] == ["thumbcache_32.db"]
    assert by_id["windows_temp"]["files"] == 1
    assert by_id["user_temp"]["files"] == 1
    assert history.is_file()
    assert (explorer / "other.db").is_file()
    assert "回收站" in report["summary"]


def test_scan_skips_files_touched_just_now(tmp_path):
    env, _history, _explorer = _tree(tmp_path)
    report = cleanup.scan(environ=env, min_age_seconds=3600, now=time.time())
    assert report["total_files"] == 0
    browser = next(row for row in report["categories"] if row["id"] == "browser_cache")
    assert browser["skipped_recent"] == 2


def test_apply_deletes_only_inside_cache_roots(tmp_path):
    env, history, explorer = _tree(tmp_path)
    result = cleanup.apply(environ=env, min_age_seconds=0, now=time.time() + 10)
    assert result["ok"] is True
    assert result["deleted_files"] == 5
    assert not (tmp_path / "Temp" / "user.tmp").exists()
    assert history.read_bytes() == b"secret-history"
    assert (explorer / "other.db").read_bytes() == b"keep-me"
    again = cleanup.apply(environ=env, min_age_seconds=0, now=time.time() + 10)
    assert again["deleted_files"] == 0


def test_unknown_category_does_not_delete(tmp_path):
    env, history, _explorer = _tree(tmp_path)
    result = cleanup.apply("recycle_bin", environ=env, min_age_seconds=0)
    assert result["ok"] is False
    assert "不认识" in result["error"]
    assert history.is_file()
    assert (tmp_path / "Temp" / "user.tmp").is_file()


def test_apply_refuses_path_outside_root(tmp_path):
    root = tmp_path / "cache"
    root.mkdir()
    inside = root / "a.tmp"
    inside.write_bytes(b"123")
    outside = tmp_path / "keep.tmp"
    outside.write_bytes(b"stay")
    roots = {"user_temp": [str(root), str(outside)]}
    # 第二项不是目录，扫描不会把它当根。再手工确认包含判断。
    assert cleanup._contained(str(root), str(inside))
    assert not cleanup._contained(str(root), str(outside))
    result = cleanup.apply("user_temp", roots=roots, min_age_seconds=0, now=time.time() + 5)
    assert result["deleted_files"] == 1
    assert outside.is_file()
    assert not inside.exists()


def test_browser_roots_ignore_history_file(tmp_path):
    local = tmp_path / "Local"
    default = local / "Microsoft" / "Edge" / "User Data" / "Default"
    (default / "Cache").mkdir(parents=True)
    (default / "History").write_bytes(b"hist")
    (local / "Microsoft" / "Edge" / "User Data" / "Guest Profile").mkdir()
    roots = cleanup.default_roots({"LOCALAPPDATA": str(local), "SystemRoot": str(tmp_path / "Win"), "TEMP": ""})
    assert any(path.endswith(os.path.join("Default", "Cache")) for path in roots["browser_cache"])
    assert not any("History" in path for path in roots["browser_cache"])
    assert not any("Guest" in path for path in roots["browser_cache"])


def test_capability_guide_sends_glary_cleanup_to_the_agent():
    from core.software_capabilities import annotate, guide_text

    text = guide_text("清理垃圾", items=[])
    assert "system_cleanup_scan" in text
    assert "不要 software_launch" in text
    item = annotate({
        "name": "GlaryUtilitiesPortable.exe",
        "file": "GlaryUtilitiesPortable.exe",
        "kind": "installer",
        "folder": "全面系统优化清理工具",
    })
    assert item["absorbed"] is True
    assert item["native_tool"] == "system_cleanup_scan"
