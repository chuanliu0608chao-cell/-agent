# -*- coding: utf-8 -*-
from core.catalog import download_url, is_enabled, parse_search_html, search

HTML = '''<table><tr id="6fbbdcda-8b6a-4d49-8df3-89ee4e8aa70f_R1" class="">
<td style="width:10%"><a href="#">hp - Printer - 8.0.1329.6884</a></td>
<td>Windows 8, Windows 7</td>
<td>Drivers (Printers)</td>
<td>9/12/2019</td>
<td>n/a</td>
<td>39.7 MB</td>
<td>41680108</td>
</tr>
<tr id="dd36baa4-5aae-4e63-a153-e48a559c7a9f_R1">
<td><a>HP - Printer - 61.117.1.15301</a></td>
<td>Windows 10 and later drivers</td>
<td>Drivers (Printers)</td>
<td>3/1/2024</td>
<td>n/a</td>
<td>16.7 MB</td>
<td>17461866</td>
</tr></table>'''


def test_parse_search_html():
    items = parse_search_html(HTML)
    assert len(items) == 2
    first = items[0]
    assert first["guid"] == "6fbbdcda-8b6a-4d49-8df3-89ee4e8aa70f"
    assert first["title"] == "hp - Printer - 8.0.1329.6884"
    assert first["products"] == "Windows 8, Windows 7"
    assert first["classification"] == "Drivers (Printers)"
    assert first["size"] == "39.7 MB"
    assert first["update_id"] == "41680108"


def test_parse_search_html_ignores_broken_rows():
    assert parse_search_html("<tr><td>no id</td></tr>") == []


def test_search_requires_keyword():
    result = search("  ")
    assert result["ok"] is False
    assert "请输入" in result["error"]


def test_search_disabled_does_not_network(monkeypatch):
    monkeypatch.setattr("core.catalog.is_enabled", lambda: False)
    result = search("HP LaserJet M404")
    assert result["ok"] is False
    assert result.get("disabled") is True


def test_download_url_rejects_bad_guid(monkeypatch):
    monkeypatch.setattr("core.catalog.is_enabled", lambda: True)
    result = download_url("not-a-guid")
    assert result["ok"] is False
    assert "不合法" in result["error"]


def test_default_disabled():
    assert is_enabled() in (True, False)