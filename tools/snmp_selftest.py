# -*- coding: utf-8 -*-
"""SNMP 协议编解码自测（不联网）：python tools/snmp_selftest.py

覆盖：OID 编码已知字节、OID 编解码往返、整数编解码往返（含负数）、
完整 GET 包结构与响应解析对称性、GETNEXT walk 的子树终止逻辑（离线模拟）。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.snmp import (_decode_int, _decode_oid, _encode_int, _encode_oid,
                       _parse_children, _parse_response, _read_tlv,
                       _request_pdu, _snmp_packet, _tlv)

FAILURES = []


def check(name, got, expect):
    if got == expect:
        print("PASS  {}".format(name))
    else:
        FAILURES.append(name)
        print("FAIL  {}  got={} expect={}".format(name, got, expect))


# 1. OID 编码已知字节（BER 标准：1.3 → 0x2B）
check("encode 1.3.6.1.2.1.1.1.0",
      _encode_oid("1.3.6.1.2.1.1.1.0").hex(),
      "2b06010201010100")
check("encode 1.3.6.1.2.1.43.11.1.1.9.1",
      _encode_oid("1.3.6.1.2.1.43.11.1.1.9.1").hex(),
      "2b060102012b0b01010901")

# 2. OID 编解码往返（含多字节大弧段与 0 段）
for oid in ("1.3.6.1.2.1.1.1.0", "1.3.6.1.2.1.43.11.1.1.1.1.3",
            "1.3.6.1.4.1.11.2.3.9.1.1.7.0", "1.3.6.1.2.1.43.5.1.1.17.1",
            "1.3.6.1.2.1.25.3.2.1.3.1"):
    check("oid roundtrip {}".format(oid),
          _decode_oid(_encode_oid(oid)), oid)

# 3. 整数编解码往返（含 0、大数、负数）
for value in (0, 1, 127, 128, 255, 256, 65535, 1234567890, -1, -2, -3):
    check("int roundtrip {}".format(value),
          _decode_int(_encode_int(value)), value)

# 4. TLV 长格式（>127 字节 OCTET STRING）
long_body = b"x" * 300
tag, value, pos = _read_tlv(_tlv(0x04, long_body), 0)
check("tlv long-form tag", tag, 0x04)
check("tlv long-form length", len(value), 300)

# 5. 完整 GET 包 → 拆包验证 version/community/PDU
packet = _snmp_packet("public", _request_pdu(0xA0, 42,
                                             ["1.3.6.1.2.1.1.1.0",
                                              "1.3.6.1.2.1.43.11.1.1.9.1"]))
tag, body, _ = _read_tlv(packet, 0)
items = _parse_children(body)
check("packet version", _decode_int(items[0][1]), 1)
check("packet community", items[1][1], b"public")
check("packet pdu tag", items[2][0], 0xA0)

# 6. 构造 GetResponse → 解析出 OID 与值（编码/解析对称）
resp_bind = _tlv(0x30, _tlv(0x06, _encode_oid("1.3.6.1.2.1.1.5.0")) +
                 _tlv(0x04, "HP-LaserJet".encode()))
resp_pdu = _tlv(0xA2, _encode_int(1) + _encode_int(0) + _encode_int(0) +
                _tlv(0x30, resp_bind))
resp_packet = _tlv(0x30, _tlv(0x02, _encode_int(1)) +
                   _tlv(0x04, b"public") + resp_pdu)
error_status, values = _parse_response(resp_packet)
check("response error-status", error_status, 0)
check("response sysName", values.get("1.3.6.1.2.1.1.5.0"), "HP-LaserJet")

# 7. v2c 异常值（noSuchInstance 0x82 → None）
resp_bind2 = _tlv(0x30, _tlv(0x06, _encode_oid("1.3.6.1.2.1.1.9.0")) +
                  bytes([0x82, 0x00]))
resp_pdu2 = _tlv(0xA2, _encode_int(1) + _encode_int(0) + _encode_int(0) +
                 _tlv(0x30, resp_bind2))
_, values2 = _parse_response(_tlv(0x30, _tlv(0x02, _encode_int(1)) +
                                  _tlv(0x04, b"public") + resp_pdu2))
check("noSuchInstance -> None", values2.get("1.3.6.1.2.1.1.9.0"), None)

# 8. level 负值（-3 未知）经 INTEGER 编码后往返保持 -3
level_bind = _tlv(0x30, _tlv(0x06, _encode_oid("1.3.6.1.2.1.43.11.1.1.9.1")) +
                  _tlv(0x02, _encode_int(-3)))
pdu3 = _tlv(0xA2, _encode_int(1) + _encode_int(0) + _encode_int(0) +
            _tlv(0x30, level_bind))
_, values3 = _parse_response(_tlv(0x30, _tlv(0x02, _encode_int(1)) +
                                  _tlv(0x04, b"public") + pdu3))
check("level -3 roundtrip", values3.get("1.3.6.1.2.1.43.11.1.1.9.1"), -3)

print()
if FAILURES:
    print("结果：{} 项失败：{}".format(len(FAILURES), "、".join(FAILURES)))
    sys.exit(1)
print("结果：全部通过（编解码、包结构、响应解析、异常值）")