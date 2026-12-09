"""第 10 项勘察：量化 .bak 腐蚀面与 pyc 字面量供给，验证重建可行性。"""
import json
import marshal
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

data = open(HERE / "web_api" / "_bridge_impl.pyc", "rb").read()
code = marshal.loads(data[16:])
bak = open(HERE / "web_api" / "bridge.py.corrupt.bak", encoding="utf-8", errors="replace").read().splitlines()


def walk(c, out):
    for x in c.co_consts:
        if hasattr(x, "co_name"):
            out.append(x)
            walk(x, out)


funcs = []
walk(code, funcs)


def find_bridge(name):
    for f in funcs:
        if f.co_name == name:
            return f
    return None


bridge = find_bridge("Bridge")
methods = [c for c in bridge.co_consts if hasattr(c, "co_name") and c.co_name not in ("<module>",)]


def is_corrupt(s):
    return "_" * 3 in s and any(ch == "_" for ch in s)


rows = []
for m in methods:
    fn = find_bridge(m.co_name) if m.co_name != "Bridge" else m
    if m.co_name == "Bridge":
        continue
    line_span = sorted({ln for _, _, ln in m.co_lines() if ln is not None})
    if not line_span:
        continue
    str_consts = [c for c in m.co_consts if isinstance(c, str)]
    corrupt_in_pyc = [s for s in str_consts if is_corrupt(s)]
    rows.append(
        {
            "method": m.co_name,
            "span": [min(line_span), max(line_span)],
            "pyc_strs": len(str_consts),
            "pyc_corrupt": len(corrupt_in_pyc),
            "sample": corrupt_in_pyc[:2],
        }
    )

with open(HERE / "docs" / "_pyc_probe.json", "w", encoding="utf-8") as fh:
    json.dump(rows, fh, ensure_ascii=False, indent=1)
print("methods:", len(rows), "with corrupt consts:", sum(1 for r in rows if r["pyc_corrupt"]))
