# -*- coding: utf-8 -*-
from core.external import _find_local, _split_args, recommended_tools, RECOMMENDED_TOOLS


def test_split_plain_args():
    assert _split_args("a b c") == ["a", "b", "c"]


def test_split_quoted_args():
    assert _split_args('/silent "C:\\Temp\\a b.txt"') == ["/silent", "C:\\Temp\\a b.txt"]


def test_split_empty_args():
    assert _split_args("") == []


def test_recommended_tools_catalog_shape():
    items = recommended_tools()
    assert len(items) == len(RECOMMENDED_TOOLS) == 4
    for item in items:
        for field in ("key", "name", "license", "homepage", "candidate_names",
                      "installed", "local_path"):
            assert field in item
        assert isinstance(item["installed"], bool)


def test_recommended_tools_keys():
    keys = {t["key"] for t in recommended_tools()}
    assert keys == {"dismpp", "driverstoreexplorer", "wumgr", "rustdesk"}


def test_recommended_flags_agpl_not_embedded():
    by_key = {t["key"]: t for t in recommended_tools()}
    assert by_key["rustdesk"]["license"].startswith("AGPL")
    assert "不内嵌" in by_key["rustdesk"]["note"]


def test_find_local_missing_returns_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path))
    monkeypatch.setenv("PROGRAMFILES(X86)", str(tmp_path))
    assert _find_local(["nonexistent-tool-xyz.exe"]) == ""


def test_find_local_finds_installed_exe(tmp_path, monkeypatch):
    target = tmp_path / "Dism++.x64.exe"
    target.write_bytes(b"x")
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path))
    monkeypatch.setenv("PROGRAMFILES(X86)", str(tmp_path))
    assert _find_local(["Dism++.x64.exe"]) == str(target)


def test_split_unclosed_quote_keeps_text():
    assert _split_args('"C:\\a b') == ["C:\\a b"]


def test_split_collapses_extra_spaces():
    assert _split_args("  a   b  ") == ["a", "b"]
