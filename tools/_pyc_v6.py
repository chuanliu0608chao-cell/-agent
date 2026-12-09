"""第 10 项 v6：逐行多集回填 + def 行拆分 + 编译逐指令回验。

要点：
1. pyc 把 dict 键元组归到 '{' 起始行，键分散在 .bak 后续行 → 完好行不校验，
   只处理含损坏字面量的行；损坏槽用「pyc 行字符串多集 - 完好值多集」按序回填。
2. .bak 存在注释+def 合并行 → def 行若含 '#' 前缀，拆成注释行 + def 行。
3. 逐方法偏移 = .bak def 行号 - pyc firstline，方法内恒定。
4. 编译重建源码，与 pyc 逐指令比较（跳过 RESUME/行号）。
"""
import dis
import io
import json
import marshal
import re
import sys
import tokenize
from collections import Counter
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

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


def line_strings(fn):
    """按 pyc 行号收集字符串（展开 dict 键元组，跳过 import 元组）。"""
    instrs = list(dis.get_instructions(fn))
    by_line = {}
    for i, op in enumerate(instrs):
        line = op.positions.lineno
        if line is None or op.opname != "LOAD_CONST":
            continue
        val = op.argval
        if isinstance(val, tuple):
            nxt = instrs[i + 1].opname if i + 1 < len(instrs) else ""
            if nxt in ("IMPORT_NAME", "IMPORT_FROM"):
                continue
            for item in val:
                if isinstance(item, str):
                    by_line.setdefault(line, []).append(item)
        elif isinstance(val, str):
            by_line.setdefault(line, []).append(val)
    return by_line


def find_def_line(name):
    for i, ln in enumerate(bak):
        if re.search(r"def %s\(" % re.escape(name), ln):
            return i
    return None


def split_merged_def(ln):
    """注释+def 合并行 → (注释行, def 行)；普通行原样返回。"""
    m = re.search(r"(\s*def %s\()" % re.escape("\\w+"), ln)
    m2 = re.search(r"(def \w+\()", ln)
    if m2 is None:
        return [ln]
    head = ln[: m2.start()]
    if "#" in head:
        indent = len(ln) - len(ln.lstrip())
        return [head, " " * indent + ln[m2.start() :]]
    return [ln]


def rebuild(name):
    fn = find(bridge, name)
    if fn is None:
        return None, "pyc method not found"
    s = find_def_line(name)
    if s is None:
        return None, "bak method not found"
    indent = len(bak[s]) - len(bak[s].lstrip())
    e = len(bak)
    for i in range(s + 1, len(bak)):
        ln = bak[i]
        if not ln.strip() or ln.strip().startswith("#"):
            continue
        cur = len(ln) - len(ln.lstrip())
        if cur <= indent and (re.match(r"\s*def \w+\(", ln) or cur < indent):
            e = i
            break
    body = bak[s:e]
    offset = (s + 1) - fn.co_firstlineno
    by_line = line_strings(fn)
    # docstring：字节码首条 LOAD_CONST str（co_consts[0]）即 docstring
    doc = None
    instrs = list(dis.get_instructions(fn))
    if fn.co_consts and isinstance(fn.co_consts[0], str):
        if instrs and instrs[0].opname == "LOAD_CONST" and instrs[0].argval is fn.co_consts[0]:
            doc = fn.co_consts[0]
    fixed = []
    notes = []
    for rel, ln in enumerate(body):
        src_line = fn.co_firstlineno + rel
        lits = lit_tokens(ln)
        if doc is not None and rel == 1 and lits:
            # def 后第一行是 docstring：整体替换（.bak 的 docstring 可能错位/引号损坏）
            a, b, t = lits[0]
            if "\n" in doc:
                indent = ln[:a]
                lines = ['"""' + seg + '"""' if i == len(doc.splitlines()) - 1 else '"""' + seg for i, seg in enumerate(doc.splitlines())]
                fixed.append(indent + ("\n" + indent).join(lines))
            else:
                fixed.append(ln[:a] + '"""' + doc.replace('"""', "\\'\\'\\'") + '"""' + ln[b:])
            continue
        corrupt = [(a, b, t) for a, b, t in lits if is_corrupt_lit(t)]
        if not corrupt:
            fixed.extend(split_merged_def(ln))
            continue
        expected = by_line.get(src_line, [])
        intact_vals = [eval(t) for _, _, t in lits if not is_corrupt_lit(t)]  # noqa: S307
        exp = Counter(expected)
        for v in intact_vals:
            if exp[v] <= 0:
                notes.append("intact-not-in-pycline L%d %r vs %r" % (s + rel + 1, v, expected))
                fixed.extend(split_merged_def(ln))
                break
            exp[v] -= 1
        else:
            pool = list(exp.elements())
            if len(pool) != len(corrupt):
                notes.append(
                    "slot-mismatch L%d corrupt=%d pool=%d %r vs %r"
                    % (s + rel + 1, len(corrupt), len(pool), [t for _, _, t in corrupt], expected)
                )
                fixed.extend(split_merged_def(ln))
                continue
            out = ln
            for (a, b, t), val in zip(corrupt, pool):
                out = out.replace(t, repr(val), 1)
            fixed.extend(split_merged_def(out))
    src = "\n".join(fixed)
    if notes:
        return src, "; ".join(notes[:3])
    return src, None


def verify(name, src):
    fn = find(bridge, name)
    try:
        compiled = compile(
            "class _Wrap:\n" + "\n".join("    " + ln if ln.strip() else ln for ln in src.splitlines()),
            "<rebuild>",
            "exec",
        )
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
    if orig == new:
        return True, None
    for i, (o, n) in enumerate(zip(orig, new)):
        if o != n:
            return False, "first diff @%d orig=%r new=%r" % (i, o, n)
    return False, "length diff orig=%d new=%d" % (len(orig), len(new))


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
    for r in results:
        if r[1] != "ok":
            print(" ", r[0], r[1], r[2] or "")
    with open(HERE / "docs" / "_pyc_v6.json", "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
