"""第 10 项 v3：.bak 骨架 + pyc LOAD_CONST 字符串按序回填 + 编译逐指令回验。

对齐原理：pyc 方法字节码中 LOAD_CONST 加载字符串的指令顺序，与源码中字符串
字面量出现顺序一致（docstring 为首）。.bak 仅把损坏串换成下划线，字面量
数量与顺序不变，因此按 token 顺序逐位回填。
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


def pyc_load_strings(fn):
    """按指令顺序收集 LOAD_CONST 加载的字符串（含重复）。"""
    out = []
    for op in dis.get_instructions(fn):
        if op.opname == "LOAD_CONST" and isinstance(op.argval, str):
            out.append(op.argval)
    return out


def rebuild(name):
    """返回 (源码文本, 错误信息或 None)。"""
    fn = find(bridge, name)
    if fn is None:
        return None, "pyc method not found"
    span = method_body(name)
    if span is None:
        return None, "bak method not found"
    s, e = span
    body = bak[s:e]
    src_strings = pyc_load_strings(fn)
    # 收集 .bak 字面量与损坏标记（按 token 顺序）
    slots = []  # (line_idx, start, end, lit_text, is_corrupt)
    for li, ln in enumerate(body):
        for start, end, lit in lit_tokens(ln):
            slots.append((li, start, end, lit, is_corrupt_lit(lit)))
    # docstring 处理：pyc 常量首个串即 docstring（若有），.bak 首个字面量对应它
    # 逐位对齐：pyc src_strings 顺序 ↔ slots 顺序（损坏位替换，完好位校验一致）
    if len(src_strings) != len(slots):
        return None, "count mismatch: pyc=%d bak=%d" % (len(src_strings), len(slots))
    replacements = {}
    for idx, (li, start, end, lit, corrupt) in enumerate(slots):
        val = src_strings[idx]
        if corrupt:
            replacements[(li, start, end)] = val
        elif eval(lit) != val:  # noqa: S307
            return None, "intact mismatch at slot %d: bak=%r pyc=%r" % (idx, eval(lit), val)
    out = []
    for li, ln in enumerate(body):
        if not any(sl[0] == li for sl in replacements):
            out.append(ln)
            continue
        pieces = []
        prev = 0
        for start, end, val in sorted(r for r in replacements if r[0] == li):
            _, s_, e_, _v_ = (r for r in replacements if r[0] == li and r[1] == start and r[2] == end)
            pieces.append(ln[prev:s_])
            pieces.append(repr(_v_))
            prev = e_
        pieces.append(ln[prev:])
        out.append("".join(pieces))
    return "\n".join(out), None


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
            results.append((m.co_name, "verify-fail", verr))
    print("ok=%d/%d" % (ok, len(methods)))
    fails = [r for r in results if r[1] != "ok"]
    for r in fails:
        print(" ", r[0], r[1], r[2])
    with open(HERE / "docs" / "_pyc_v3.json", "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
