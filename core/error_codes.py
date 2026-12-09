# -*- coding: utf-8 -*-
"""Windows 错误码查询。

数据源：data/errcodes.db3（取自 WELT / Windows Error Lookup Tool 的 defines.db3）。
四张表 Win32 / NTSTATUS / HRESULT / STOP，字段为 (ErrNum INTEGER, Define TEXT)。
仅做“错误码 → 符号名”的检索，不修改系统。
"""
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

_DB = Path(__file__).resolve().parent.parent / "data" / "errcodes.db3"
_TABLES = ("Win32", "NTSTATUS", "HRESULT", "STOP")


def _add(vals: List[int], v: int) -> None:
    if v not in vals:
        vals.append(v)


def _candidates(q: str) -> List[int]:
    s = str(q or "").strip().lower()
    vals: List[int] = []
    if not s:
        return vals

    def from_hex(h: str) -> None:
        try:
            v = int(h, 16)
        except Exception:
            return
        _add(vals, v)
        if v > 0x7FFFFFFF:
            _add(vals, v - 0x100000000)

    if s.startswith("0x"):
        from_hex(s[2:])
    elif s.startswith("-0x"):
        try:
            _add(vals, -int(s[3:], 16))
        except Exception:
            pass
    else:
        try:
            _add(vals, int(s, 10))
        except Exception:
            pass
        if any(c in "abcdef" for c in s) or len(s) >= 6:
            from_hex(s)
    return vals


def lookup_error_code(code: str) -> Dict[str, Any]:
    q = str(code or "").strip()
    if not q:
        return {"ok": False, "error": "空错误码"}
    if not _DB.is_file():
        return {"ok": False, "error": "错误码库缺失：{}".format(_DB)}
    cands = _candidates(q)
    matches: List[Dict[str, Any]] = []
    try:
        con = sqlite3.connect(str(_DB))
        con.row_factory = sqlite3.Row
        cur = con.cursor()
        looks_name = any(ch.isalpha() for ch in q)
        for t in _TABLES:
            if cands:
                ph = ",".join("?" for _ in cands)
                sql = 'SELECT ErrNum, Define FROM "%s" WHERE ErrNum IN (%s)' % (t, ph)
                for row in cur.execute(sql, cands):
                    matches.append({
                        "domain": t,
                        "code": row["ErrNum"],
                        "define": row["Define"],
                        "hex": hex(row["ErrNum"]),
                    })
            if looks_name:
                for row in cur.execute('SELECT ErrNum, Define FROM "%s" WHERE Define LIKE ? LIMIT 20' % t,
                                       ("%" + q + "%",)):
                    item = {
                        "domain": t,
                        "code": row["ErrNum"],
                        "define": row["Define"],
                        "hex": hex(row["ErrNum"]),
                    }
                    if item not in matches:
                        matches.append(item)
        con.close()
    except Exception as exc:
        return {"ok": False, "error": "查询失败：{}".format(exc)}
    return {"ok": True, "query": q, "count": len(matches), "matches": matches[:40]}
