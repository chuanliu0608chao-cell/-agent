# -*- coding: utf-8 -*-
"""检测 web_api/_bridge_impl.py 与 _bridge_impl.pyc 的不同步。

为什么需要这个脚本
------------------
本项目 Bridge 是双轨的：

- ``_bridge_impl.pyc``（字节码）运行期权威，187 个方法；
- ``_bridge_impl.py``（源码）211 个方法，其中 24 个字节码里没有，
  靠 ``web_api/bridge.py:_bind_bytecode_gaps`` 在导入结束时挂上去。

后果：**改源码里字节码已有的方法，不会生效**——跑的还是字节码。
源码看起来是对的，行为却是旧的，这类 bug 极难发现。

本脚本回答一个问题：*源码里有哪些方法已经和字节码不一样了？*
这些方法你改了也白改，必须重新编译 .pyc 或者改到加载层
（``web_api/bridge.py`` 的 ``Bridge`` 子类）里去覆盖。

怎么用
------
    python tools/check_pyc_sync.py          # 报告差异
    python tools/check_pyc_sync.py --json   # 机器可读
    python tools/check_pyc_sync.py --strict # 有差异时退出码 1（可用于 pre-commit）

退出码：0 = 完全同步或只有"源码新增"（正常）；1 = 存在被改坏的已有方法。

判定方法
--------
把每个源码方法单独编译成 code object，与 .pyc 里的同名方法比对
"归一化签名"：指令名序列 + 引用的常量 + 名字集合 + 参数个数。

刻意不比较行号、字节偏移、全局名索引——它们会随无关改动漂移，
直接比 ``co_code`` 会把 187 个方法全判成不一致（实测如此）。

已知局限：只做静态比对，不执行代码。签名一致不等于行为一致
（例如改了字符串常量但指令序列恰好相同——这种情况本脚本能靠常量比对抓到）。
"""
from __future__ import annotations

import argparse
import ast
import dis
import json
import marshal
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
PY_PATH = ROOT / "web_api" / "_bridge_impl.py"
PYC_PATH = ROOT / "web_api" / "_bridge_impl.pyc"
CLASS_NAME = "Bridge"


def _load_pyc_methods(path: Path) -> Dict[str, Any]:
    with open(path, "rb") as handle:
        handle.read(16)  # magic + flags + mtime/size
        code = marshal.load(handle)
    for const in code.co_consts:
        if hasattr(const, "co_name") and const.co_name == CLASS_NAME:
            return {c.co_name: c for c in const.co_consts if hasattr(c, "co_name")}
    raise SystemExit("在 {} 里找不到 class {}".format(path, CLASS_NAME))


def _load_source_methods(path: Path) -> Dict[str, ast.FunctionDef]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == CLASS_NAME:
            return {n.name: n for n in node.body if isinstance(n, ast.FunctionDef)}
    raise SystemExit("在 {} 里找不到 class {}".format(path, CLASS_NAME))


def _signature(code: Any) -> Tuple[Any, ...]:
    """归一化签名：只保留语义，丢掉位置信息。"""
    ops = tuple(ins.opname for ins in dis.get_instructions(code))
    consts = tuple(repr(c) for c in code.co_consts if not hasattr(c, "co_name"))
    names = tuple(sorted(set(code.co_names)))
    return (ops, consts, names, code.co_argcount)


def _compile_method(node: ast.FunctionDef) -> Optional[Any]:
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    try:
        compiled = compile(module, "<probe>", "exec")
    except Exception:
        return None
    for const in compiled.co_consts:
        if hasattr(const, "co_name") and const.co_name == node.name:
            return const
    return None


def _explain(new: Any, old: Any) -> List[str]:
    """指出具体哪一部分不一致，给人看的。"""
    a, b = _signature(new), _signature(old)
    labels = ("指令序列", "常量", "名字引用", "参数个数")
    out = []
    for index, label in enumerate(labels):
        if a[index] != b[index]:
            if label == "指令序列":
                out.append("{}不同（源码 {} 条 / 字节码 {} 条）".format(
                    label, len(a[index]), len(b[index])))
            elif label == "常量":
                added = set(a[index]) - set(b[index])
                removed = set(b[index]) - set(a[index])
                parts = []
                if added:
                    parts.append("源码新增 {}".format(sorted(added)[:3]))
                if removed:
                    parts.append("源码缺少 {}".format(sorted(removed)[:3]))
                out.append("{}不同：{}".format(label, "；".join(parts) or "顺序变化"))
            elif label == "名字引用":
                added = set(a[index]) - set(b[index])
                removed = set(b[index]) - set(a[index])
                parts = []
                if added:
                    parts.append("源码多了 {}".format(sorted(added)[:4]))
                if removed:
                    parts.append("源码少了 {}".format(sorted(removed)[:4]))
                out.append("{}不同：{}".format(label, "；".join(parts) or "顺序变化"))
            else:
                out.append("{}不同（源码 {} / 字节码 {}）".format(label, a[index], b[index]))
    return out


def _load_loader_overrides(path: Path) -> set:
    """web_api/bridge.py 的 Bridge 子类里定义了哪些方法。

    这些方法会覆盖字节码里的同名方法，所以即使源码与字节码不一致也无妨——
    运行期跑的是加载层那份。把它们和"真差异"区分开，否则脚本会一直误报。
    """
    if not path.is_file():
        return set()
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception:
        return set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == CLASS_NAME:
            return {n.name for n in node.body if isinstance(n, ast.FunctionDef)}
    return set()


def analyze() -> Dict[str, Any]:
    if not PY_PATH.is_file():
        raise SystemExit("缺少源码：{}".format(PY_PATH))
    if not PYC_PATH.is_file():
        raise SystemExit("缺少字节码：{}".format(PYC_PATH))

    src = _load_source_methods(PY_PATH)
    pyc = _load_pyc_methods(PYC_PATH)
    overridden = _load_loader_overrides(ROOT / "web_api" / "bridge.py")

    only_pyc = sorted(set(pyc) - set(src))
    only_src = sorted(set(src) - set(pyc))
    diverged: List[Dict[str, Any]] = []
    shadowed: List[Dict[str, Any]] = []
    in_sync: List[str] = []
    uncompilable: List[str] = []

    for name in sorted(set(src) & set(pyc)):
        code = _compile_method(src[name])
        if code is None:
            uncompilable.append(name)
            continue
        if _signature(code) == _signature(pyc[name]):
            in_sync.append(name)
            continue
        row = {
            "method": name,
            "line": src[name].lineno,
            "why": _explain(code, pyc[name]),
        }
        # 加载层已覆盖：源码差异不影响运行期，只提示，不算问题
        if name in overridden:
            row["overridden_by_loader"] = True
            shadowed.append(row)
        else:
            diverged.append(row)

    return {
        "py": str(PY_PATH),
        "pyc": str(PYC_PATH),
        "pyc_methods": len(pyc),
        "py_methods": len(src),
        "in_sync": len(in_sync),
        "diverged": diverged,
        "shadowed": shadowed,
        "only_in_pyc": only_pyc,
        "only_in_source": only_src,
        "uncompilable": uncompilable,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="检查 _bridge_impl.py 与 .pyc 是否同步")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--strict", action="store_true",
                        help="存在被改坏的已有方法时退出码 1")
    ns = parser.parse_args()

    # Windows 控制台默认 GBK，输出里的符号会抛 UnicodeEncodeError
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    report = analyze()

    if ns.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("字节码 {} 个方法，源码 {} 个方法".format(
            report["pyc_methods"], report["py_methods"]))
        print("一致：{} 个".format(report["in_sync"]))

        if report["only_in_source"]:
            print("\n仅源码有（靠 _bind_bytecode_gaps 补挂，改这些是生效的）：{} 个".format(
                len(report["only_in_source"])))
            for name in report["only_in_source"]:
                print("  + {}".format(name))

        if report["only_in_pyc"]:
            print("\n仅字节码有（源码缺，改不了）：{} 个".format(len(report["only_in_pyc"])))
            for name in report["only_in_pyc"]:
                print("  - {}".format(name))

        if report["uncompilable"]:
            print("\n源码方法无法单独编译（跳过比对）：{}".format(
                ", ".join(report["uncompilable"])))

        if report["shadowed"]:
            print("\n源码与字节码不同、但加载层已覆盖（无影响）：{} 个".format(
                len(report["shadowed"])))
            for row in report["shadowed"]:
                print("  ~ {}".format(row["method"]))

        if report["diverged"]:
            print("\n⚠ 源码已改、但字节码没更新、加载层也没覆盖——这些改动不生效：{} 个".format(
                len(report["diverged"])))
            for row in report["diverged"]:
                print("  ! {}  (源码第 {} 行)".format(row["method"], row["line"]))
                for why in row["why"]:
                    print("      {}".format(why))
            print("\n修法二选一：")
            print("  1) 重新编译 _bridge_impl.pyc（动到 187 个在跑的方法，风险高）")
            print("  2) 在 web_api/bridge.py 的 Bridge 子类里覆盖同名方法（推荐，局部改动）")
        else:
            print("\n字节码已有的方法与源码一致（或已被加载层覆盖）。")

    if ns.strict and report["diverged"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
