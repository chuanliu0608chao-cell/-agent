"""第 10 项勘察：验证 '骨架 .bak + pyc 字面量按序回填 + 字节码回验' 路线可行性。"""
import dis
import marshal
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

data = open(HERE / "web_api" / "_bridge_impl.pyc", "rb").read()
code = marshal.loads(data[16:])
bak = open(HERE / "web_api" / "bridge.py.corrupt.bak", encoding="utf-8", errors="replace").read().splitlines()


def find(c, name):
    for x in c.co_consts:
        if hasattr(x, "co_name") and x.co_name == name:
            return x
    return None


bridge = find(code, "Bridge")
fn = find(bridge, "set_theme")
lines = sorted({ln for _, _, ln in fn.co_lines() if ln is not None})
print("== pyc dis set_theme ==")
dis.dis(fn)
print("== bak lines", min(lines), "..", max(lines), "==")
for i in range(min(lines) - 1, max(lines)):
    print(f"{i+1:4d} {bak[i]}")
