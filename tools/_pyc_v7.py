"""第 10 项 v7：pyc 逐方法重建 + 逐指令回验（相对 v6 的改进）。

关键机制：
1. docstring 整体重建：.bak docstring 可能折叠/引号损坏 → 用 pyc co_consts[0]
   重新渲染（转义 \\ 与三引号），并按「原始行数 - .bak 行数」修正后续行偏移。
2. 健壮字面量扫描：tokenize 失败（引号被腐蚀为 ? 或丢失）时用字符级扫描，
   允许 ? 作为闭合引号。
3. 多集回填 + 键挂起：pyc 把 dict 常量键元组归到 '{' 行，.bak 键在续行 →
   未匹配的完好串也从「行值多集」按序回填；行键进 pending 供续行认领。
4. 偏移自校正：某行完好串全部未命中（疑似行号错位）时，逐个尝试 off+1..+5。
5. 回验归一化：嵌套 code 对象（genexpr/lambda）递归比指令，docstring 单独比对。
"""
import dis
import io
import json
import marshal
import re
import sys
import tokenize
import types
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

CODE_START = re.compile(r"\b(def |if |elif |else:|return |try:|except |finally:|from |import |for |while |with |class |raise |yield )")


def merged_split(line):
    """comment+code 合并行 → (comment, code)；普通行返回 None。"""
    m = re.match(r"^(\s*)#\s*", line)
    if not m:
        return None
    rest = line[m.end():]
    mm = CODE_START.search(rest)
    if mm is None or mm.start() == 0:
        return None
    return line[:m.end()] + rest[:mm.start()], m.group(1) + rest[mm.start():]


def find_def_line(name):
    for i, ln in enumerate(bak):
        if re.search(r"def %s\(" % re.escape(name), ln):
            return i
    return None


def method_body(name, s):
    indent = len(bak[s]) - len(bak[s].lstrip())
    e = len(bak)
    for i in range(s + 1, len(bak)):
        ln = bak[i]
        spl = merged_split(ln)
        if spl is not None:
            if re.search(r"def \w+\(", ln):
                e = i
                break
            continue
        if not ln.strip() or ln.strip().startswith("#"):
            continue
        cur = len(ln) - len(ln.lstrip())
        if cur <= indent and (re.match(r"\s*def \w+\(", ln) or cur < indent):
            e = i
            break
    return bak[s:e]


def line_strings(fn):
    """→ (vals_by_line, keys_by_line)：字符串常量按字节码行归组，键元组单独标记。"""
    vals, keys = {}, {}
    instrs = list(dis.get_instructions(fn))
    for i, op in enumerate(instrs):
        line = op.positions.lineno
        if line is None or op.opname != "LOAD_CONST":
            continue
        nxt = instrs[i + 1].opname if i + 1 < len(instrs) else ""
        if nxt in ("IMPORT_NAME", "IMPORT_FROM"):
            continue
        val = op.argval
        target = keys if nxt == "BUILD_CONST_KEY_MAP" else vals
        if isinstance(val, tuple):
            for item in val:
                if isinstance(item, str):
                    target.setdefault(line, []).append(item)
        elif isinstance(val, str):
            target.setdefault(line, []).append(val)
    return vals, keys


def is_corrupt(text):
    return "_" * 3 in text


def scan_lits(line):
    """字符级字符串扫描：'?' 后跟结构符/空白/行尾时视为损坏闭合引号。"""
    toks = []
    i, n = 0, len(line)
    while i < n:
        c = line[i]
        if c not in "\"'":
            i += 1
            continue
        q = c
        j = i + 1
        while j < n:
            ch = line[j]
            if ch == "\\" and j + 1 < n:
                j += 2
                continue
            if ch == q:
                toks.append((i, j + 1, line[i:j + 1]))
                i = j + 1
                break
            if ch == "?" and (j + 1 >= n or line[j + 1] in ",)]}:;" or line[j + 1].isspace()):
                toks.append((i, j + 1, line[i:j + 1]))
                i = j + 1
                break
            j += 1
        else:
            toks.append((i, n, line[i:n]))
            break
    return toks


def lit_tokens(line):
    try:
        toks = []
        for t in tokenize.generate_tokens(io.StringIO(line).readline):
            if t.type == tokenize.STRING:
                toks.append((t.start[1], t.end[1], t.string))
        return toks
    except Exception:
        pass
    return scan_lits(line)


def doc_closed(ln):
    s = ln.rstrip()
    if s.count('"""') >= 2:
        return True
    if s.endswith('"""') or s.endswith('""') or s.endswith('?""'):
        return True
    return False


def render_doc(doc, indent):
    safe = doc.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    parts = safe.split("\n")
    out = [indent + '"""' + parts[0]]
    out.extend(parts[1:])
    out[-1] += '"""'
    return out


def fold_chain(body, r, src0, vals_by_line):
    """连续单字符串行，且拼接值命中 src0-2..src0+2 的 pyc 常量 → 返回链结束下标。

    pyc 会把相邻字符串字面量折叠为一条 LOAD_CONST；.bak 若把同一长串拆成多行，
    原样保留即可折叠回同一常量。任何一段含腐蚀（____）则返回 None 交给 fill_line。
    """
    parts = []
    j = r
    n = len(body)
    while j < n:
        ln = body[j]
        if not ln.strip() or ln.strip().startswith("#"):
            break
        toks = lit_tokens(ln)
        if len(toks) != 1:
            break
        try:
            val = eval(toks[0][2])
        except Exception:
            break
        if is_corrupt(toks[0][2]):
            return None
        parts.append(val)
        full = "".join(parts)
        if len(parts) >= 2:
            for d in (-2, -1, 0, 1, 2):
                if full in vals_by_line.get(src0 + d, ()):
                    return j + 1
        j += 1
    return None


def fill_line(ln, vals_by_line, keys_by_line, src, pending, surplus, notes, label):
    """回填一行：返回 (新行, 新 pending, 命中数, 是否有可填槽, 新 surplus)。"""
    lits = lit_tokens(ln)
    ev = Counter(vals_by_line.get(src, ()))
    exp_keys = keys_by_line.get(src, ())
    pending.update(exp_keys)
    if not lits:
        return ln, pending, 0, False, surplus
    slots = []
    matched = 0
    for a, b, t in lits:
        try:
            val = eval(t)
        except Exception:
            val = None
        if val is not None and not is_corrupt(t):
            if ev.get(val, 0) > 0:
                ev[val] -= 1
                matched += 1
                continue
            if val in exp_keys:
                matched += 1
                continue
            if pending.get(val, 0) > 0:
                pending[val] -= 1
                matched += 1
                continue
            if any(val in ev or val in e for e in []):
                pass
            slots.append((t, "intact", val))
        elif val is not None and is_corrupt(t):
            slots.append((t, "corrupt", None))
        else:
            hit = None
            for v in list(ev.elements()) + list(exp_keys):
                if v and v in t:
                    hit = v
                    break
            if hit is not None:
                slots.append((t, "hit", hit))
            elif "_" * 3 in t or t.rstrip().endswith((",", ";", ":", "}", "]", ")")):
                slots.append((t, "corrupt", None))
    pool = list(ev.elements())
    if len(slots) <= len(pool):
        for (t, mode, tv), v in zip(slots, pool[:len(slots)]):
            ln = replace_token(ln, t, mode, tv, v)
        surplus = pool[len(slots):] + surplus
    else:
        rest = []
        for t, mode, tv in slots:
            if mode == "intact" and pending.get(tv, 0) > 0:
                pending[tv] -= 1
            else:
                rest.append((t, mode, tv))
        need = len(rest) - len(pool)
        if need > 0 and surplus:
            take = surplus[:need]
            surplus = surplus[need:]
            pool = pool + take
        if len(rest) <= len(pool):
            for (t, mode, tv), v in zip(rest, pool[:len(rest)]):
                ln = replace_token(ln, t, mode, tv, v)
        else:
            notes.append("unfilled %s L%d slots=%d pool=%d" % (label, src, len(slots), len(pool)))
    return ln, pending, matched, bool(slots), surplus


def replace_token(ln, t, mode, tv, v):
    """把损坏 token 替换为值。值在 token 内且其后为结构符时部分替换，否则整体替换。"""
    if v and v in t and t != '"' + v + '"' and t != "'" + v + "'":
        pos = t.find(v)
        rest = t[pos + len(v):]
        if rest and (rest[0] in ",)]}:;'\"" or rest[0].isspace()):
            return ln.replace(t, repr(v) + rest, 1)
    t2 = t
    while t2 and t2[-1] in ",)]}:;" and not v.endswith(t2[-1]):
        t2 = t2[:-1]
    return ln.replace(t2, repr(v), 1)


def repair_line(ln):
    """结构性腐蚀修复：return {...}, 尾逗号（pyc 无元组构建）。"""
    if re.match(r"^\s*return .*\},\s*$", ln):
        return ln.rstrip().rstrip(",")
    m = re.search(r'("label":\s*")([^"]+?), ("value")', ln)
    if m:
        return ln[: m.start()] + m.group(1) + m.group(2) + '", ' + m.group(3) + ln[m.end() :]
    return ln


def method_defaults(fn):
    """从 Bridge 类字节码取方法的默认参数元组（MAKE_FUNCTION 前置常量）。"""
    instrs = list(dis.get_instructions(bridge))
    for i, op in enumerate(instrs):
        if op.opname == "LOAD_CONST" and op.argval is fn:
            mf = instrs[i + 1] if i + 1 < len(instrs) else None
            flag = mf.arg if mf is not None and mf.opname == "MAKE_FUNCTION" else 0
            if not (flag & 1):
                return None
            for o2 in reversed(instrs[max(0, i - 12):i]):
                if o2.opname == "LOAD_CONST" and isinstance(o2.argval, tuple):
                    if "return" in o2.argval:
                        continue
                    return list(o2.argval)
    return None


def find_nested(c, target):
    for x in c.co_consts:
        if hasattr(x, "co_name"):
            if x.co_name == target:
                return x
            r = find_nested(x, target)
            if r is not None:
                return r
    return None


def structural_indent_fix(name, fn, src):
    """pyc 外层 if 的跳转目标落在嵌套块中间（缩进被腐蚀）→ 目标行 +4 缩进后重编译。"""
    lines = src.splitlines()
    for _ in range(6):
        try:
            compiled = compile(
                "class _Wrap:\n" + "\n".join("    " + ln if ln.strip() else ln for ln in lines),
                "<rebuild>",
                "exec",
            )
        except SyntaxError:
            return src
        new_fn = find_nested(compiled, name)
        if new_fn is None:
            return src
        orig = norm_instrs(fn)
        new = norm_instrs(new_fn)
        if orig == new:
            return "\n".join(lines)
        fixed = False
        for i, (o, n) in enumerate(zip(orig, new)):
            if o == n:
                continue
            if (
                o[0] == n[0]
                and o[0].startswith("POP_JUMP")
                and isinstance(o[1], tuple)
                and o[1][0] == "jmp"
                and isinstance(n[1], tuple)
                and n[1][0] == "jmp"
                and n[1][1] < o[1][1]
            ):
                flat = [op for op in dis.get_instructions(new_fn) if op.opname != "RESUME"]
                if n[1][1] < len(flat):
                    idx = flat[n[1][1]].positions.lineno - 2
                    if 0 <= idx < len(lines):
                        lines[idx] = "    " + lines[idx]
                        fixed = True
            break
        if not fixed:
            break
    return "\n".join(lines)


def rebuild(name):
    fn = find(bridge, name)
    if fn is None:
        return None, "pyc method not found"
    s = find_def_line(name)
    if s is None:
        return None, "bak method not found"
    body = method_body(name, s)
    vals_by_line, keys_by_line = line_strings(fn)
    doc = fn.co_consts[0] if fn.co_consts and isinstance(fn.co_consts[0], str) else None
    off = fn.co_firstlineno - (s + 1)
    pending = Counter()
    surplus = []
    notes = []
    out = []
    r = 0
    def_line = body[0]
    spl = merged_split(def_line)
    if spl:
        out.append(spl[0])
        def_line = spl[1]
    header_lines = [def_line]
    r = 1
    while r < len(body) and not header_lines[-1].rstrip().endswith(":"):
        ln2 = body[r]
        spl2 = merged_split(ln2)
        if spl2:
            out.append(spl2[0])
            header_lines.append(spl2[1])
        else:
            header_lines.append(ln2)
        r += 1
    defaults = method_defaults(fn)
    if defaults:
        dpool = list(defaults)
        for ln2 in header_lines:
            for _, _, t in lit_tokens(ln2):
                try:
                    val = eval(t)
                except Exception:
                    val = None
                if val is not None and not is_corrupt(t) and val in dpool:
                    dpool.remove(val)
        for k, ln2 in enumerate(header_lines):
            for _, _, t in lit_tokens(ln2):
                try:
                    val = eval(t)
                except Exception:
                    val = None
                if val is None or is_corrupt(t):
                    if dpool:
                        header_lines[k] = replace_token(header_lines[k], t, "corrupt", None, dpool.pop(0))
    out.extend(header_lines)
    if doc is not None and r < len(body) and body[r].lstrip().startswith(('"""', "'''", '"', "'")):
        r2 = r
        op = not doc_closed(body[r])
        r += 1
        while op and r < len(body):
            if doc_closed(body[r]):
                op = False
            r += 1
        indent = body[r2][: len(body[r2]) - len(body[r2].lstrip())]
        out.extend(render_doc(doc, indent))
        off += max(0, len(doc.split("\n")) - (r - r2))
    while r < len(body):
        ln = body[r]
        spl = merged_split(ln)
        if spl:
            out.append(spl[0])
            ln = spl[1]
        ln = repair_line(ln)
        src0 = s + r + off + 1
        chain = fold_chain(body, r, src0, vals_by_line)
        if chain is not None:
            for j in range(r, chain):
                out.append(body[j])
            r = chain
            continue
        base = pending.copy()
        base_surplus = list(surplus)
        new_ln, pending, matched, slots, surplus = fill_line(
            ln, vals_by_line, keys_by_line, src0, base.copy(), base_surplus, notes, name
        )
        if slots and matched == 0:
            best = (new_ln, pending, 0)
            best_d = 0
            for d in range(1, 6):
                n2, p2, m2, s2, sp2 = fill_line(
                    ln, vals_by_line, keys_by_line, src0 + d, base.copy(), base_surplus, notes, name
                )
                if m2 > best[2]:
                    best = (n2, p2, m2)
                    best_d = d
            if best_d:
                new_ln, pending, matched = best
                off += best_d
            else:
                notes.append("no-offset-match %s bakL%d" % (name, s + r + 1))
        out.append(new_ln)
        r += 1
    src = structural_indent_fix(name, fn, "\n".join(out))
    return src, "; ".join(notes[:3]) if notes else None


def norm_val(v):
    if isinstance(v, types.CodeType):
        return ("CODE",) + tuple(
            (op.opname, norm_val(op.argval))
            for op in dis.get_instructions(v)
            if op.opname != "RESUME"
        )
    if isinstance(v, tuple):
        return tuple(norm_val(x) for x in v)
    return v


def norm_instrs(fn):
    """归一化指令：跳转目标改为目标指令序号（消除包装类与真实类字节偏移差）。"""
    instrs = [op for op in dis.get_instructions(fn) if op.opname != "RESUME"]
    offsets = {op.offset: i for i, op in enumerate(instrs)}
    out = []
    for op in instrs:
        if isinstance(op.argval, int) and (
            "JUMP" in op.opname or op.opname in ("FOR_ITER", "SEND", "SETUP_FINALLY", "SETUP_CLEANUP", "SETUP_WITH", "SETUP_ASYNC_WITH", "POP_EXCEPT", "RERAISE", "END_ASYNC_FOR", "RETURN_GENERATOR")
        ) and op.argval in offsets:
            out.append((op.opname, ("jmp", offsets[op.argval])))
        else:
            out.append((op.opname, norm_val(op.argval)))
    return out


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
    if fn.co_consts and isinstance(fn.co_consts[0], str):
        nc = new_fn.co_consts
        if nc:
            # 包装类给每个续行加了 4 空格缩进（在字符串值内），去掉后再比较
            got = "\n".join(
                ln[4:] if i > 0 and ln.startswith("    ") else ln
                for i, ln in enumerate(nc[0].split("\n"))
            )
        else:
            got = None
        if got != fn.co_consts[0]:
            return False, "docstring mismatch %r vs %r" % (fn.co_consts[0], got)
    orig = norm_instrs(fn)
    new = norm_instrs(new_fn)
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
    with open(HERE / "docs" / "_pyc_v7.json", "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
