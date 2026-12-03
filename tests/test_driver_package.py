# -*- coding: utf-8 -*-
import zipfile

from core.driver_package import (build_manifest, extract_package, inspect_package,
                                 parse_enum_drivers, validate_import, write_package)

ENUM = """Microsoft PnP Utility

Published Name:     oem5.inf
Original Name:      prnms009.inf
Provider Name:      Microsoft
Class Name:         Printer
Driver Version:     10/10/2023 1.0
Signer Name:        Microsoft Windows

Published Name:     oem9.inf
Original Name:      hp123.inf
Provider Name:      HP
Class Name:         Printer
Signer Name:        HP Inc.
"""


def test_parse_enum_drivers():
    rows = parse_enum_drivers(ENUM)
    assert len(rows) == 2
    assert rows[0]["published"] == "oem5.inf"
    assert rows[0]["original"] == "prnms009.inf"
    assert rows[1]["provider"] == "HP"
    assert rows[1]["signer"] == "HP Inc."


def test_parse_enum_ignores_usage_text():
    assert parse_enum_drivers("PNPUTIL [/add-driver <...>]\n\nCommands:") == []


def _make_export_dir(tmp_path):
    folder = tmp_path / "export" / "oem5.inf"
    folder.mkdir(parents=True)
    (folder / "prnms009.inf").write_text("[Version]\n", encoding="utf-8")
    (folder / "prnms009.cat").write_bytes(b"cat")
    return tmp_path / "export"


def test_manifest_and_package_roundtrip(tmp_path):
    items = [{
        "driver": "Microsoft Print To PDF", "published": "oem5.inf",
        "original": "prnms009.inf", "provider": "Microsoft",
        "version": "1.0", "signer": "Microsoft Windows",
        "environment": "Windows x64", "exportable": True,
    }]
    manifest = build_manifest(
        items, [{"Name": "PDF", "DriverName": "Microsoft Print To PDF",
                 "PortName": "PORTPROMPT:"}])
    assert manifest["drivers"][0]["inf_rel"] == "oem5.inf\\prnms009.inf"
    assert manifest["printers"][0]["Name"] == "PDF"

    zip_path = tmp_path / "pkg.zip"
    packed = write_package(zip_path, manifest, _make_export_dir(tmp_path))
    assert packed["ok"] is True
    assert packed["size"] > 0

    info = inspect_package(zip_path)
    assert info["ok"] is True
    assert info["entries"][0]["found"] is True
    assert info["entries"][0]["inf_rel"].replace("\\", "/") == "oem5.inf/prnms009.inf"

    check = validate_import(info["entries"])
    assert check["ok"] is True
    assert len(check["valid"]) == 1


def test_manifest_skips_non_exportable():
    items = [{"driver": "内置", "published": "", "exportable": False}]
    manifest = build_manifest(items, [])
    assert manifest["drivers"] == []


def test_validate_import_rejects_bad_names():
    check = validate_import([
        {"published": "evil.inf", "inf_rel": "evil.inf\\evil.inf"},
        {"published": "oem5.inf", "inf_rel": "../oem5.inf"},
        {"published": "oem6.inf", "inf_rel": "oem6.inf\\a.inf"},
    ])
    reasons = [item["reason"] for item in check["invalid"]]
    assert reasons == ["发布名称不合法", "包内路径不合法"]
    assert len(check["valid"]) == 1


def test_extract_rejects_traversal(tmp_path):
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../escape.txt", "x")
    result = extract_package(evil, tmp_path / "out")
    assert result["ok"] is False
    assert "越界" in result["error"]


def test_inspect_missing_manifest(tmp_path):
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("readme.txt", "x")
    assert inspect_package(bad)["ok"] is False


def test_write_package_rejects_missing_dir(tmp_path):
    result = write_package(tmp_path / "x.zip", {}, tmp_path / "missing")
    assert result["ok"] is False