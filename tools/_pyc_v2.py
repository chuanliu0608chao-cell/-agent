"""第 10 项 v2：按 def 名定位 .bak 方法体，逐方法验证 'pyc 非 ASCII 串数 == .bak 腐蚀字面量数'。"""
import json
import marshal
import re
import tokenize
import io
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

data = open(HERE / "web_api" / "_bridge_impl.pyc", "rb").read()
code = marshal.loads(data[16:])
bak = open(HERE / "web_api" / "bridge.py.corrupt.bak", encoding="utf-8").read().splitlines()


def find(c, name):
    for x in c.co_consts:
        if hasattr(x, "co_name") and x.co_name == name:
            return x
    return None


bridge = find(code, "Bridge")
methods = [c for c in bridge.co_consts if hasattr(c, "co_name") and c.co_name not in ("<module>",)]


def has_cn(s: str) -> bool:
    return any(ord(ch) > 0x2E7F for ch in s)


def lit_tokens(line: str):
    toks = []
    try:
        for t in tokenize.generate_tokens(io.StringIO(line).readline):
            if t.type == tokenize.STRING:
                toks.append((t.start[1], t.end[1], t.string))
    except Exception:
        pass
    return toks


def method_body(name):
    """按 def 名定位 .bak 方法体行区间。"""
    start = None
    for i, ln in enumerate(bak):
        if re.search(r"def %s\(" % re.escape(name), ln):
            start = i
            break
    if start is None:
        return None
    # 方法体 = 到下一个同级 def 或更浅缩进
    indent = len(bak[start]) - len(bak[start].lstrip())
    end = len(bak)
    for i in range(start + 1, len(bak)):
        ln = bak[i]
        if not ln.strip() or ln.strip().startswith("#"):
            continue
        cur = len(ln) - len(ln.lstrip())
        if cur <= indent and re.match(r"\s*def \w+\(", ln):
            end = i
            break
        if cur < indent and ln.strip():
            end = i
            break
    return start, end


def main():
    rows = []
    for m in methods:
        span = method_body(m.co_name)
        if span is None:
            rows.append({"method": m.co_name, "found": False})
            continue
        s, e = span
        body = bak[s:e]
        lits = []
        for ln in body:
            for _, _, lit in lit_tokens(ln):
                try:
                    lits.append(eval(lit))  # noqa: S307
                except Exception:
                    pass
        pyc_cn = [c for c in m.co_consts if isinstance(c, str) and has_cn(c)]
        bak_corrupt = [v for v in lits if re.search(r"_{3,}", v)]
        rows.append(
            {
                "method": m.co_name,
                "found": True,
                "bak_lines": e - s,
                "pyc_span": sorted({ln for _, _, ln in m.co_lines() if ln is not None}),
                "pyc_cn": len(pyc_cn),
                "bak_corrupt": len(bak_corrupt),
            }
        )
    with open(HERE / "docs" / "_pyc_v2.json", "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    matched = sum(1 for r in rows if r.get("found") and r["pyc_cn"] == r["bak_corrupt"])
    print("total:", len(rows), "found:", sum(1 for r in rows if r.get("found")), "cn-count-matched:", matched)
    for r in rows:
        if r.get("found") and r["pyc_cn"] != r["bak_corrupt"]:
            print(" ", r)


if __name__ == "__main__":
    main()
