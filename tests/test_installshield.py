# -*- coding: utf-8 -*-
"""InstallShield 私有 CAB 提取器：纯函数行为 + 本地样本基准。"""
import os
import struct
import zlib

import pytest

from core.installshield import (
    decompress_blocks,
    extract,
    resolve_link,
    volume_index_for,
    _safe_rel,
)

SAMPLE_HDR = os.environ.get(
    "IS_SAMPLE_HDR",
    r"G:\11-6\brscan_work\extract\install\data\Disk1\data1.hdr",
)
INSTALLER_FILES = ("setup.inx", "setup.exe", "_Setup.dll", "ISSetup.dll", "setup.ini")


def _raw_block(chunk: bytes) -> bytes:
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    packed = compressor.compress(chunk) + compressor.flush()
    return struct.pack("<H", len(packed)) + packed


def test_decompress_blocks_roundtrip():
    chunks = [b"hello ", b"world ", b"!" * 40]
    stream = b"".join(_raw_block(c) for c in chunks)
    expected = b"".join(chunks)
    assert decompress_blocks(stream, 0, len(expected)) == expected


def test_decompress_blocks_stops_on_zero_length():
    stream = _raw_block(b"abc") + b"\x00\x00" + _raw_block(b"should-not-read")
    assert decompress_blocks(stream, 0, 10000) == b"abc"


def test_decompress_blocks_handles_truncated_block():
    stream = struct.pack("<H", 100) + b"xx"
    assert decompress_blocks(stream, 0, 100) == b""


def test_resolve_link_follows_previous():
    # link_previous=0 按原脚本语义视为“无前驱”，不指向文件 0
    files = [
        {"index": 0, "link_flags": 0, "link_previous": 0},
        {"index": 1, "link_flags": 0, "link_previous": 0},
        {"index": 2, "link_flags": 1, "link_previous": 1},
    ]
    assert resolve_link(files, 2)["index"] == 1
    assert resolve_link(files, 1)["index"] == 1
    assert resolve_link(files, 0)["index"] == 0
    assert resolve_link(files, 99) == {}


def test_volume_index_mapping():
    volumes = [{"last_index": 5}, {"last_index": 100}]
    assert volume_index_for(volumes, 3) == 0
    assert volume_index_for(volumes, 6) == 1
    assert volume_index_for([], 1) == -1


def test_safe_rel_blocks_traversal():
    assert _safe_rel("a/b", "c.exe") == "a/b/c.exe"
    assert _safe_rel("..", "c.exe") == "c.exe"
    assert _safe_rel("", "../../etc/passwd") == "passwd"


def test_extract_missing_header():
    result = extract(r"Z:\no\such\data1.hdr")
    assert result["ok"] is False
    assert result["error"]


@pytest.mark.skipif(not os.path.isfile(SAMPLE_HDR), reason="缺少本地 InstallShield 样本")
def test_real_sample_baseline():
    result = extract(SAMPLE_HDR)
    assert result["major"] == 12
    assert result["file_count"] == 1022
    assert result["named"] == 1019
    assert result["verified"] == 1013
    assert result["failed"] == 6
    assert result["skipped_empty"] == 3
    assert {e["name"] for e in result["errors"]} == set(INSTALLER_FILES)


@pytest.mark.skipif(not os.path.isfile(SAMPLE_HDR), reason="缺少本地 InstallShield 样本")
def test_real_sample_whitelist_accepts_installer_files():
    result = extract(SAMPLE_HDR, None, md5_whitelist=INSTALLER_FILES)
    assert result["ok"] is True
    assert result["failed"] == 0
    assert result["verified"] == 1019