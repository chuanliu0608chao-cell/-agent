"""第 10 项：把 187 个 pyc 方法重建为可读源码并组装 _bridge_impl.py。"""
import sys

sys.path.insert(0, "tools")
import _pyc_v7 as v


def head_block(class_line):
    """模块头：coding + 重建 docstring + imports + _root/ROOT/NAV_GROUPS/THEMES/_names。"""
    out = []
    i = 0
    mod_doc = v.code.co_consts[0] if v.code.co_consts and isinstance(v.code.co_consts[0], str) else None
    while i < class_line:
        ln = v.bak[i]
        if i == 0 and ln.startswith("\ufeff"):
            ln = ln[1:]
        if mod_doc is not None and ln.lstrip().startswith('"""') and i > 0:
            j = i + 1
            closed = v.doc_closed(ln)
            while not closed and j < class_line:
                closed = v.doc_closed(v.bak[j])
                j += 1
            out.extend(v.render_doc(mod_doc, ""))
            mod_doc = None
            i = j
            continue
        out.append(ln)
        i += 1
    return out


def build():
    class_line = next(i for i, ln in enumerate(v.bak) if ln.startswith("class Bridge"))
    out = head_block(class_line)
    out.append(v.bak[class_line])
    prev_end = class_line + 1
    for fn in v.methods:
        s = v.find_def_line(fn.co_name)
        body = v.method_body(fn.co_name, s)
        for ln in v.bak[prev_end:s]:
            out.append(ln)
        src, err = v.rebuild(fn.co_name)
        if src is None:
            raise RuntimeError("%s rebuild failed: %s" % (fn.co_name, err))
        out.extend(src.splitlines())
        prev_end = s + len(body)
    return "\n".join(out)


def main():
    content = build()
    with open("web_api/_bridge_impl.py", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)
    print("wrote web_api/_bridge_impl.py, %d lines" % len(content.splitlines()))


if __name__ == "__main__":
    main()
