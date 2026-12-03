# -*- coding: utf-8 -*-
"""最小 SNMP v2c 客户端（纯标准库，不引第三方）：GET + GETNEXT walk。

只读采集打印机耗材（Printer-MIB prtMarkerSupplies）、型号、序列号、总页数。
BER 编码/解码、UDP 161 收发全部在本文件内实现。
"""
import itertools
import socket
from typing import Any, Dict, List, Tuple

_REQ_ID = itertools.count(1)

OID_SYS_DESCR = "1.3.6.1.2.1.1.1.0"
OID_SYS_NAME = "1.3.6.1.2.1.1.5.0"
OID_SERIAL = "1.3.6.1.2.1.43.5.1.1.17.1"
OID_TOTAL_PAGES = "1.3.6.1.2.1.43.10.2.1.4.1.1"

SUPPLY_BASE = "1.3.6.1.2.1.43.11.1.1.1"
COL_DESCRIPTION = SUPPLY_BASE + ".1"
COL_MAX = SUPPLY_BASE + ".8"
COL_LEVEL = SUPPLY_BASE + ".9"

SNMP_PORT = 161
LEVEL_UNKNOWN = (-3, -1)


# ---------------------------------------------------------------- BER 编码
def _tlv(tag: int, body: bytes) -> bytes:
    length = len(body)
    if length < 0x80:
        return bytes([tag, length]) + body
    encoded = length.to_bytes((length.bit_length() + 7) // 8, "big")
    return bytes([tag, 0x80 | len(encoded)]) + encoded + body


def _encode_int(value: int) -> bytes:
    if value == 0:
        return b"\x00"
    out = bytearray()
    negative = value < 0
    v = -value if negative else value
    while v:
        out.append(v & 0xFF)
        v >>= 8
    out.reverse()
    if negative:
        for i, b in enumerate(out):
            out[i] = (~b) & 0xFF
        for i in range(len(out) - 1, -1, -1):
            out[i] = (out[i] + 1) & 0xFF
            if out[i]:
                break

        return bytes(out)
    if out[0] & 0x80:
        out.insert(0, 0)
    return bytes(out)


def _encode_oid(oid: str) -> bytes:
    arcs = [int(x) for x in str(oid).strip().split(".")]
    if len(arcs) < 2:
        raise ValueError("OID 至少需要两段: {}".format(oid))
    out = bytearray([arcs[0] * 40 + arcs[1]])
    for arc in arcs[2:]:
        if arc < 0x80:
            out.append(arc)
        else:
            chunk = bytearray([arc & 0x7F])
            arc >>= 7
            while arc:
                chunk.append((arc & 0x7F) | 0x80)
                arc >>= 7
            out.extend(reversed(chunk))
    return bytes(out)


def _request_pdu(tag: int, req_id: int, varbind_oids: List[str]) -> bytes:
    binds = b"".join(
        _tlv(0x30, _tlv(0x06, _encode_oid(oid)) + _tlv(0x05, b""))
        for oid in varbind_oids)
    pdu = _encode_int(req_id) + _encode_int(0) + _encode_int(0) + _tlv(0x30, binds)
    return _tlv(tag, pdu)


def _snmp_packet(community: str, pdu: bytes) -> bytes:
    return _tlv(0x30, _tlv(0x02, _encode_int(1)) +
                _tlv(0x04, community.encode("ascii", "ignore")) + pdu)


# ---------------------------------------------------------------- BER 解码
def _read_tlv(data: bytes, pos: int) -> Tuple[int, bytes, int]:
    tag = data[pos]
    pos += 1
    length = data[pos]
    pos += 1
    if length & 0x80:
        n = length & 0x7F
        length = int.from_bytes(data[pos:pos + n], "big")
        pos += n
    return tag, data[pos:pos + length], pos + length


def _parse_children(body: bytes) -> List[Tuple[int, bytes]]:
    items = []
    pos = 0
    while pos < len(body):
        tag, value, pos = _read_tlv(body, pos)
        items.append((tag, value))
    return items


def _decode_int(raw: bytes) -> int:
    if not raw:
        return 0
    return int.from_bytes(raw, "big", signed=True)


def _decode_oid(raw: bytes) -> str:
    if not raw:
        return ""
    first = raw[0]
    arcs = [first // 40, first % 40]
    value = 0
    for b in raw[1:]:
        value = (value << 7) | (b & 0x7F)
        if not b & 0x80:
            arcs.append(value)
            value = 0
    return ".".join(str(a) for a in arcs)


def _value_of(tag: int, raw: bytes) -> Any:
    if tag == 0x02 or tag in (0x41, 0x42, 0x43, 0x46, 0x47, 0x48):
        return _decode_int(raw)
    if tag == 0x06:
        return _decode_oid(raw)
    if tag in (0x81, 0x82):
        return None
    if tag == 0x05 or raw == b"":
        return None
    return raw.decode("utf-8", "ignore").strip("\x00").strip()


def _parse_response(data: bytes) -> Tuple[int, Dict[str, Any]]:
    tag, body, _ = _read_tlv(data, 0)
    if tag != 0x30:
        raise ValueError("SNMP 包格式异常")
    items = _parse_children(body)
    if len(items) < 3 or items[2][0] != 0xA2:
        raise ValueError("SNMP 响应 PDU 格式异常")
    pitems = _parse_children(items[2][1])
    if len(pitems) < 4:
        raise ValueError("SNMP 响应字段缺失")
    error_status = _decode_int(pitems[1][1])
    values: Dict[str, Any] = {}
    for _, vbody in _parse_children(pitems[3][1]):
        vitems = _parse_children(vbody)
        if len(vitems) < 2 or vitems[0][0] != 0x06:
            continue
        oid = _decode_oid(vitems[0][1])
        values[oid] = _value_of(vitems[1][0], vitems[1][1])
    return error_status, values


# ---------------------------------------------------------------- 网络交互
def snmp_get(host: str, oids: List[str], community: str = "public",
             timeout: float = 0.8, retries: int = 2) -> Dict[str, Any]:
    """对 host 发一次 GET（可多 OID），返回 {oid: value}；超时/错误返回 ok=False。"""
    host = (host or "").strip()
    if not host or not oids:
        return {"ok": False, "error": "主机或 OID 为空"}
    packet = _snmp_packet(community, _request_pdu(0xA0, next(_REQ_ID), oids))
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        for _ in range(retries + 1):
            sock.sendto(packet, (host, SNMP_PORT))
            try:
                data, _ = sock.recvfrom(8192)
            except socket.timeout:
                continue
            error_status, values = _parse_response(data)
            if error_status:
                return {"ok": False,
                        "error": "SNMP 错误状态 {}（OID 不存在或 community 不符）".format(error_status)}
            return {"ok": True, "values": values}
        return {"ok": False, "error": "无响应（设备可能不支持 SNMP、UDP 161 未开放，"
                                      "或 community 不是 {}）".format(community)}
    except Exception as exc:
        return {"ok": False, "error": "SNMP 请求失败：{}".format(exc)}
    finally:
        sock.close()


def snmp_walk(host: str, start_oid: str, community: str = "public",
              timeout: float = 0.8, retries: int = 2, max_items: int = 64) -> Dict[str, Any]:
    """从 start_oid 起逐个 GETNEXT，收集该子树下所有值。"""
    items: List[Tuple[str, Any]] = []
    current = start_oid
    base = start_oid + "."
    for _ in range(max_items):
        result = snmp_get(host, [current], community, timeout, retries)
        if not result.get("ok"):
            if not items:
                return {"ok": False, "error": result.get("error"), "items": items}
            break
        values = result.get("values") or {}
        next_oid = next(iter(values), "")
        value = values.get(next_oid)
        if not next_oid or not next_oid.startswith(base) or value is None:
            break
        items.append((next_oid, value))
        current = next_oid
    return {"ok": True, "items": items}


# ---------------------------------------------------------------- 耗材采集
def collect_supplies(host: str, community: str = "public") -> Dict[str, Any]:
    """采集打印机型号/序列号/总页数与耗材余量（纯只读）。"""
    host = (host or "").strip()
    community = (community or "").strip() or "public"
    if not host:
        return {"ok": False, "error": "未填写打印机 IP"}
    base = snmp_get(host, [OID_SYS_DESCR, OID_SYS_NAME, OID_SERIAL, OID_TOTAL_PAGES],
                    community)
    if not base.get("ok"):
        return {"ok": False, "host": host, "error": base.get("error")}
    values = base.get("values") or {}

    serial = values.get(OID_SERIAL)
    serial = serial.strip() if isinstance(serial, str) else ""
    pages = values.get(OID_TOTAL_PAGES)
    pages = pages if isinstance(pages, int) else None

    def row_index(oid: str, column: str) -> str:
        return oid[len(column) + 1:] if oid.startswith(column + ".") else ""

    descs = snmp_walk(host, COL_DESCRIPTION, community)
    maxs = snmp_walk(host, COL_MAX, community)
    levels = snmp_walk(host, COL_LEVEL, community)
    desc_map = {row_index(o, COL_DESCRIPTION): v
                for o, v in (descs.get("items") or [])} if descs.get("ok") else {}
    max_map = {row_index(o, COL_MAX): v
               for o, v in (maxs.get("items") or [])} if maxs.get("ok") else {}

    supplies = []
    for oid, level in (levels.get("items") or []) if levels.get("ok") else []:
        idx = row_index(oid, COL_LEVEL)
        name = desc_map.get(idx) or "耗材 #{}".format(idx or "?")
        mx = max_map.get(idx)
        supplies.append({"index": idx, "name": str(name), "max": mx, "level": level})

    for item in supplies:
        level, mx = item["level"], item["max"]
        percent = None
        if isinstance(level, int) and level >= 0:
            if isinstance(mx, int) and mx > 0:
                percent = min(100, round(level * 100 / mx))
            elif level <= 100:
                percent = level
        item["percent"] = percent
        if percent is None:
            item["state"] = "无限制" if level == -2 else "未知"
        elif percent <= 20:
            item["state"] = "偏低"
        else:
            item["state"] = "正常"

    return {"ok": True, "host": host,
            "name": str(values.get(OID_SYS_NAME, "") or ""),
            "descr": str(values.get(OID_SYS_DESCR, "") or "")[:120],
            "serial": serial, "pages": pages, "supplies": supplies,
            "note": "SNMP v2c 只读采集；耗材余量按 Printer-MIB level/max 归一为百分比"}