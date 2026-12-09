"""第 10 项 v4：按行对齐回填 + 编译逐指令回验。

pyc 字节码每行加载的字符串常量（按指令顺序） ↔ .bak 同源行的字面量
（按 token 顺序）。偏移 = .bak def 行号 - pyc firstline（方法体内恒定）。
损坏字面量（含 3+ 下划线）按行内顺序用 pyc 串回填；完好字面量校验一致。
"""
import dis
import io
import json
import marshal
import re
import tokenize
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


def lit_tokens(line: str):
    toks = []
    try:
        for t in tokenize.generate_tokens(io.StringIO(line).readline):
            if t.type == tokenize.STRING:
                toks.append((t.start[1], t.end[1], t.string))
    except Exception:
        pass
    return toks


def is_corrupt_lit(text: str) -> bool:
    return "_" * 3 in text


def method_body(name):
    start = None
    for i, ln in enumerate(bak):
        if re.search(r"def %s\(" % re.escape(name), ln):
            start = i
            break
    if start is None:
        return None
    indent = len(bak[start]) - len(bak[start].lstrip())
    end = len(bak)
    for i in range(start + 1, len(bak)):
        ln = bak[i]
        if not ln.strip() or ln.strip().startswith("#"):
            continue
        cur = len(ln) - len(ln.lstrip())
        if cur <= indent and (re.match(r"\s*def \w+\(", ln) or cur < indent):
            end = i
            break
    return start, end


def line_strings(fn):
    """按行收集字节码加载的字符串序列；跳过 import 元组；展开 dict 键元组。"""
    instrs = list(dis.get_instructions(fn))
    by_line = {}
    for i, op in enumerate(instrs):
        line = op.positions.lineno
        if line is None or op.opname != "LOAD_CONST":
            continue
        val = op.argval
        if isinstance(val, tuple):
            # import 元组：紧跟 IMPORT_NAME，跳过
            nxt = instrs[i + 1].opname if i + 1 < len(instrs) else ""
            if nxt in ("IMPORT_NAME", "IMPORT_FROM"):
                continue
            for item in val:
                if isinstance(item, str):
                    by_line.setdefault(line, []).append(item)
        elif isinstance(val, str):
            by_line.setdefault(line, []).append(val)
    return by_line


def rebuild(name):
    fn = find(bridge, name)
    if fn is None:
        return None, "pyc method not found"
    span = method_body(name)
    if span is None:
        return None, "bak method not found"
    s, e = span
    body = bak[s:e]
    pyc_firstline = fn.co_firstlineno
    offset = (s + 1) - pyc_firstline
    by_line = line_strings(fn)
    fixed = []
    note = []
    for rel, ln in enumerate(body):
        src_line = pyc_firstline + rel
        bak_line_no = s + rel + 1
        expected = by_line.get(src_line, [])
        lits = lit_tokens(ln)
        corrupt = [(a, b, t) for a, b, t in lits if is_corrupt_lit(t)]
        intact = [(a, b, t) for a, b, t in lits if not is_corrupt_lit(t)]
        if not corrupt:
            if expected and intact:
                vals = [eval(t) for _, _, t in intact]  # noqa: S307
                if vals != expected:
                    note.append("intact-mismatch L%d %r vs %r" % (bak_line_no, vals, expected))
            fixed.append(ln)
            continue
        if len(lits) != len(expected):
            note.append(
                "slot-mismatch L%d lits=%d pyc=%d %r vs %r"
                % (bak_line_no, len(lits), len(expected), [t for _, _, t in lits], expected)
            )
            fixed.append(ln)
            continue
        # 全部字面量（含损坏与完好）与 pyc 行序列一一对应
        out = ln
        for (a, b, t), val in zip(lits, expected):
            if is_corrupt_lit(t):
                out = out.replace(t, repr(val), 1)
            else:
                try:
                    if eval(t) != val:  # noqa: S307
                        note.append("intact-mismatch L%d %r vs %r" % (bak_line_no, eval(t), val))
                except Exception:
                    pass
        fixed.append(out)
    src = "\n".join(fixed)
    if note:
        return src, "; ".join(note)
    return src, None


def verify(name, src):
    fn = find(bridge, name)
    try:
        compiled = compile("class _Wrap:\n" + "\n".join("    " + ln if ln.strip() else ln for ln in src.splitlines()), "<rebuild>", "exec")
    except SyntaxError as exc:
        return False, "SyntaxError: %s" % exc

    def find_nested(c, target):
        for x in c.co_consts:
            if hasattr(x, "co_name"):
                if x.co_name == target:
                    return x
                r = find_nested(x, target)
                if r is not None:
                    return r
        return None

    new_fn = find_nested(compiled, name)
    if new_fn is None:
        return False, "compiled method not found"
    orig = [(op.opname, op.argval) for op in dis.get_instructions(fn) if op.opname != "RESUME"]
    new = [(op.opname, op.argval) for op in dis.get_instructions(new_fn) if op.opname != "RESUME"]
    return orig == new, None


def main():
    results = []
    ok = 0
    for m in methods:
        src, err = rebuild(m.co_name)
        if src is None:
            results.append((m.co_name, "rebuild-fail", err))
            continue
        passed, verr = verify(m.co_name, src)
        if passed:
            ok += 1
            results.append((m.co_name, "ok", None))
        else:
            results.append((m.co_name, "verify-fail: %s" % (verr or ""), err))
    print("ok=%d/%d" % (ok, len(methods)))
    for r in results:
        if r[1] != "ok":
            print(" ", r[0], r[1], r[2] or "")
    with open(HERE / "docs" / "_pyc_v4.json", "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
