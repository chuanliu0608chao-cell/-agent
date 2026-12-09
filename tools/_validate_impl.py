"""校验 _bridge_impl.py：逐方法与 pyc 字节码比对 + 模块级指令比对。"""
import importlib
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tools")
import _pyc_v7 as v


def method_code(cls, name):
    return cls.__dict__[name].__code__ if name in cls.__dict__ else None


def main():
    mod = importlib.import_module("web_api._bridge_impl")
    cls = mod.Bridge
    fails = []
    for fn in v.methods:
        new_fn = method_code(cls, fn.co_name)
        if new_fn is None:
            fails.append((fn.co_name, "missing"))
            continue
        o, n = v.norm_instrs(fn), v.norm_instrs(new_fn)
        if o != n:
            for i, (a, b) in enumerate(zip(o, n)):
                if a != b:
                    fails.append((fn.co_name, "diff@%d %r vs %r" % (i, a, b)))
                    break
            else:
                fails.append((fn.co_name, "len %d vs %d" % (len(o), len(n))))
        if fn.co_consts and isinstance(fn.co_consts[0], str):
            nc = new_fn.co_consts
            if not nc or nc[0] != fn.co_consts[0]:
                fails.append((fn.co_name, "docstring mismatch"))
    print("methods checked: %d, fails: %d" % (len(v.methods), len(fails)))
    for name, why in fails[:20]:
        print("  %s %s" % (name, why))
    # 模块级指令比对
    src = open("web_api/_bridge_impl.py", encoding="utf-8").read()
    new_mod = compile(src, "<_bridge_impl>", "exec")
    o, n = v.norm_instrs(v.code), v.norm_instrs(new_mod)
    if o != n:
        print("module-level instr mismatch: len %d vs %d" % (len(o), len(n)))
        for i, (a, b) in enumerate(zip(o, n)):
            if a != b:
                print("  module diff@%d %r vs %r" % (i, a, b))
                break
    else:
        print("module-level instrs: MATCH (%d)" % len(o))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
