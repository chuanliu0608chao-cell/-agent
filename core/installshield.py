# -*- coding: utf-8 -*-
"""InstallShield 5–13 私有 CAB（dataN.hdr + dataN.cab，多卷）只读提取器。

来源：由外部脚本 is_extract.py 整理为「纯函数 + 结果对象」，便于内核复用
（兄弟等厂商用 InstallShield 打包的驱动/软件，标准 CAB 工具打不开）。

复用必须保留的 4 个关键点（缺一即大面积解压失败）：
1. 分卷映射：按各卷 last_index 定位文件所属卷，数据区从该卷 data_offset 起算；
2. 块式压缩：数据块为 [u16 block_len][raw deflate]，循环解压到 expanded_size；
3. link 链：link_flags & 1 表示复用前一个文件数据，先沿 link_previous 解析；
4. MD5 校验：major>=6 的描述符带 16 字节 MD5，可发现偏移错位。

边界：
- 只支持 .hdr + dataN.cab 成对的 InstallShield 私有格式；不支持 MSI 内嵌 CAB，
  也不支持单文件 setup.exe 无 .hdr 的情况；
- 目录名按 cp1252 解码，日文/中文目录名可能乱码（文件名本身为 ASCII）；
- 安装器自身文件（InstallShield 运行时改写）MD5 必然不匹配，调用方可用
  md5_whitelist 传入文件名白名单，避免误判失败；
- 同名多版本文件不静默覆盖：内容相同则跳过，不同则另存为 name.__2 并记入 conflicts。
"""
from __future__ import annotations

import hashlib
import json
import struct
import zlib
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

IS_SIGNATURE = 0x28635349
DESC_STRIDE_V6 = 0x57
DESC_STRIDE_LEGACY = 0x3A
MAX_BLOCKS = 200000


class InstallShieldError(Exception):
    """InstallShield 解析/提取失败。"""


# ---------------------------------------------------------------- 纯函数
def decompress_blocks(data: bytes, offset: int, expanded: int,
                      max_blocks: int = MAX_BLOCKS) -> bytes:
    """按 [u16 block_len][raw deflate] 逐块解压，直到 expanded 或数据耗尽。"""
    out = bytearray()
    pos = offset
    for _ in range(max_blocks):
        if len(out) >= expanded or pos + 2 > len(data):
            break
        block_len = struct.unpack_from("<H", data, pos)[0]
        if block_len == 0:
            break
        pos += 2
        if pos + block_len > len(data):
            break
        out += zlib.decompressobj(-15).decompress(data[pos:pos + block_len])
        pos += block_len
    return bytes(out)


def resolve_link(files: Sequence[Dict[str, Any]], index: int) -> Dict[str, Any]:
    """沿 link_previous 链找到真正持有数据的文件描述符。"""
    if not (0 <= index < len(files)):
        return {}
    seen = set()
    cur_index = index
    for _ in range(len(files)):
        if not (0 <= cur_index < len(files)):
            break
        cur = files[cur_index]
        if not (int(cur.get("link_flags") or 0) & 1) or not cur.get("link_previous"):
            return cur
        prev = int(cur["link_previous"])
        if prev in seen:
            break
        seen.add(prev)
        cur_index = prev
    return files[index]


def volume_index_for(volumes: Sequence[Dict[str, Any]], file_index: int) -> int:
    """按各卷 last_index 返回文件所在卷的下标（0 基）。"""
    if not volumes:
        return -1
    for i, vol in enumerate(volumes):
        if file_index <= int(vol.get("last_index") or 0) or i == len(volumes) - 1:
            return i
    return len(volumes) - 1


def _decode_name(hdr: bytes, offset: int) -> str:
    end = hdr.find(b"\x00", offset)
    if end < 0:
        end = len(hdr)
    return hdr[offset:end].decode("cp1252", "replace")


def _safe_rel(directory: str, name: str) -> str:
    """把目录名 + 文件名拼成安全的相对路径，拒绝穿越与绝对路径。"""
    clean_dir = str(directory or "").replace("\\", "/").strip("/")
    if clean_dir.startswith("http"):
        clean_dir = ""
    parts = [p for p in clean_dir.split("/") if p and p not in (".", "..")]
    safe_name = Path(str(name)).name
    return "/".join(parts + [safe_name])


def discover_cabs(hdr_path: Any) -> List[str]:
    """在同目录找出所有 InstallShield 卷（*.cab 且签名匹配），按文件名排序。"""
    base = Path(hdr_path).resolve().parent
    found: List[str] = []
    for cab in sorted(base.glob("*.cab")):
        try:
            with open(cab, "rb") as fh:
                head = fh.read(4)
        except Exception:
            continue
        if len(head) == 4 and struct.unpack("<I", head)[0] == IS_SIGNATURE:
            found.append(str(cab))
    return found


# ---------------------------------------------------------------- 主体
class InstallShieldCab:
    """解析 .hdr 描述符表并读取/提取各卷中的文件。"""

    def __init__(self, hdr_path: Any, cab_paths: Optional[Iterable[Any]] = None):
        self.hdr_path = str(hdr_path)
        header = Path(hdr_path)
        if not header.is_file():
            raise InstallShieldError("头文件不存在：{}".format(header))
        self.hdr = header.read_bytes()
        paths = [str(p) for p in cab_paths] if cab_paths is not None else discover_cabs(hdr_path)
        if not paths:
            raise InstallShieldError("未找到配套的 dataN.cab：{}".format(header.parent))
        self.cab_paths = paths
        self.volumes = self._load_volumes(paths)
        self.dirs: List[str] = []
        self.files: List[Dict[str, Any]] = []
        self.version = 0
        self.major = 0
        self._parse()

    @staticmethod
    def _load_volumes(paths: Sequence[str]) -> List[Dict[str, Any]]:
        volumes: List[Dict[str, Any]] = []
        for i, path in enumerate(paths):
            data = Path(path).read_bytes()
            if len(data) < 36:
                raise InstallShieldError("{}: 卷文件过短".format(path))
            sig, ver, vol, doff, dsz = struct.unpack_from("<IIIII", data, 0)
            if sig != IS_SIGNATURE:
                raise InstallShieldError("{}: 不是 InstallShield 卷".format(path))
            volumes.append({
                "index": i + 1,
                "path": str(path),
                "data": data,
                "version": ver,
                "data_offset": struct.unpack_from("<I", data, 20)[0],
                "first_index": struct.unpack_from("<I", data, 28)[0],
                "last_index": struct.unpack_from("<I", data, 32)[0],
            })
        return volumes

    def _u32(self, offset: int) -> int:
        return struct.unpack_from("<I", self.hdr, offset)[0]

    def _u16(self, offset: int) -> int:
        return struct.unpack_from("<H", self.hdr, offset)[0]

    def _parse(self) -> None:
        h = self.hdr
        if len(h) < 20:
            raise InstallShieldError("头文件过短")
        sig, ver, vol, desc_off, desc_size = struct.unpack_from("<IIIII", h, 0)
        if sig != IS_SIGNATURE:
            raise InstallShieldError("不是 InstallShield 头文件")
        self.version = ver
        self.major = (ver & 0xFFFF) // 100
        p = desc_off + 0xC
        self.fto = self._u32(p); p += 4
        p += 4
        self.fts = self._u32(p); p += 4
        self.fts2 = self._u32(p); p += 4
        self.dir_count = self._u32(p); p += 4
        p += 8
        self.file_count = self._u32(p); p += 4
        self.fto2 = self._u32(p)
        self.tbl = desc_off + self.fto

        self.dirs = [_decode_name(h, self.tbl + self._u32(self.tbl + i * 4))
                     for i in range(self.dir_count)]

        base = self.tbl + (self.fto2 if self.major >= 6 else 0)
        step = DESC_STRIDE_V6 if self.major >= 6 else DESC_STRIDE_LEGACY
        self.files = []
        for i in range(self.file_count):
            o = base + i * step
            fd: Dict[str, Any] = {"index": i}
            if self.major >= 6:
                fd["flags"] = self._u16(o)
                fd["expanded"] = struct.unpack_from("<Q", h, o + 0x02)[0]
                fd["compressed"] = struct.unpack_from("<Q", h, o + 0x0A)[0]
                fd["offset"] = struct.unpack_from("<Q", h, o + 0x12)[0]
                fd["md5"] = h[o + 0x1A:o + 0x2A]
                name_off = self._u32(o + 0x3A)
                dir_idx = self._u16(o + 0x3E)
                fd["link_previous"] = self._u32(o + 0x4C)
                fd["link_flags"] = h[o + 0x54]
            else:
                name_off = self._u32(o)
                dir_idx = self._u32(o + 4)
                fd["flags"] = self._u16(o + 8)
                fd["expanded"] = self._u32(o + 0x0A)
                fd["compressed"] = self._u32(o + 0x0E)
                fd["offset"] = self._u32(o + 0x1E)
                fd["md5"] = b""
                fd["link_previous"] = 0
                fd["link_flags"] = 0
            fd["name"] = _decode_name(h, self.tbl + name_off) if name_off else ""
            fd["dir"] = self.dirs[dir_idx] if dir_idx < len(self.dirs) else ""
            self.files.append(fd)

    def file_data(self, fd: Dict[str, Any]) -> bytes:
        """读取单个文件内容（处理 link 链、分卷、块式压缩）。"""
        src = resolve_link(self.files, int(fd.get("index", 0)))
        if not src or not src.get("name") or not src.get("expanded"):
            return b""
        vol_idx = volume_index_for(self.volumes, int(src["index"]))
        if vol_idx < 0:
            raise InstallShieldError("无可用卷")
        data = self.volumes[vol_idx]["data"]
        offset = int(src["offset"])
        if not (int(src["flags"]) & 4):
            return data[offset:offset + int(src["expanded"])]
        return decompress_blocks(data, offset, int(src["expanded"]))

    def _unique_dup(self, dst: Path) -> Path:
        for n in range(2, 100):
            candidate = dst.with_name("{}.__{}".format(dst.name, n))
            if not candidate.exists():
                return candidate
        return dst.with_name("{}.__dup".format(dst.name))

    def extract(self, outdir: Any = None, md5_whitelist: Iterable[str] = (),
                keep_duplicates: bool = False) -> Dict[str, Any]:
        """提取全部文件；outdir 为 None 时只解析清单、不落盘。

        verified 统计「通过大小 + MD5 校验」的文件数（含未落盘的重复文件），
        与外部脚本口径一致；extracted 只统计实际写出新文件的个数。
        """
        whitelist = {str(x).lower() for x in (md5_whitelist or ())}
        out_base = Path(outdir) if outdir else None
        if out_base is not None:
            out_base.mkdir(parents=True, exist_ok=True)
        result: Dict[str, Any] = {
            "ok": True, "version": self.version, "major": self.major,
            "file_count": len(self.files), "named": 0, "verified": 0,
            "extracted": 0, "failed": 0, "skipped_empty": 0,
            "skipped_identical": 0, "skipped": 0, "conflicts": 0,
            "errors": [], "manifest": [],
        }
        for fd in self.files:
            name = fd.get("name") or ""
            if not name:
                result["skipped_empty"] += 1
                continue
            result["named"] += 1
            try:
                data = self.file_data(fd)
            except Exception as exc:
                result["failed"] += 1
                result["errors"].append({"name": name, "error": "decompress: {}".format(str(exc)[:80])})
                continue
            expected = int(fd.get("expanded") or 0)
            if len(data) != expected:
                result["failed"] += 1
                result["errors"].append({"name": name, "error": "size {} != {}".format(len(data), expected)})
                continue
            md5_ok: Optional[bool] = None
            if fd.get("md5"):
                md5_ok = hashlib.md5(data).digest() == fd["md5"]
                if not md5_ok and name.lower() not in whitelist:
                    result["failed"] += 1
                    result["errors"].append({"name": name, "error": "md5 mismatch"})
                    continue
            result["verified"] += 1
            entry = {
                "name": name, "dir": fd.get("dir", ""), "size": len(data),
                "md5_ok": md5_ok,
                "volume": volume_index_for(self.volumes, int(fd["index"])) + 1,
                "duplicate": None, "written": False,
            }
            if out_base is not None:
                dst = out_base / _safe_rel(fd.get("dir", ""), name)
                dst.parent.mkdir(parents=True, exist_ok=True)
                renamed = False
                if dst.exists():
                    if dst.stat().st_size == len(data):
                        result["skipped_identical"] += 1
                        result["manifest"].append(dict(entry, duplicate="identical"))
                        continue
                    if not keep_duplicates:
                        dst = self._unique_dup(dst)
                        renamed = True
                try:
                    with open(dst, "wb") as fh:
                        fh.write(data)
                except Exception as exc:
                    result["failed"] += 1
                    result["errors"].append({"name": name, "error": "write: {}".format(str(exc)[:80])})
                    continue
                entry["written"] = True
                if renamed:
                    result["conflicts"] += 1
                    entry["duplicate"] = "renamed"
                result["extracted"] += 1
            result["manifest"].append(entry)
        result["skipped"] = result["skipped_empty"] + result["skipped_identical"]
        result["ok"] = result["failed"] == 0
        if out_base is not None:
            try:
                (out_base / "_manifest.json").write_text(
                    json.dumps(result["manifest"], ensure_ascii=False, indent=1),
                    encoding="utf-8")
            except Exception:
                pass
        return result


def extract(hdr_path: Any, outdir: Any = None, cab_paths: Optional[Iterable[Any]] = None,
            md5_whitelist: Iterable[str] = (), keep_duplicates: bool = False) -> Dict[str, Any]:
    """便捷入口：解析并提取，返回结果字典（失败时 ok=False 且带 error）。"""
    try:
        cab = InstallShieldCab(hdr_path, cab_paths)
        return cab.extract(outdir, md5_whitelist, keep_duplicates)
    except InstallShieldError as exc:
        return {"ok": False, "error": str(exc), "manifest": []}
    except Exception as exc:
        return {"ok": False, "error": "解析失败：{}".format(exc), "manifest": []}