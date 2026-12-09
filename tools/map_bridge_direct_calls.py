# -*- coding: utf-8 -*-
"""把 frontend/src/views 里的直调 call<...>('method', ...) 映射到 bridge-api.ts 包装函数。

用法：python tools/map_bridge_direct_calls.py [--apply]
默认 dry-run 打印报告；--apply 时执行替换（call<Type>('method'  ->  api.<wrapper>(）。
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIDGE = ROOT / "frontend" / "src" / "api" / "bridge-api.ts"
VIEWS = ROOT / "frontend" / "src" / "views"


def build_map(text: str) -> dict:
    """按 export function 分块，块内找第一个 call('...') 方法字面量，得到精确映射。"""
    chunks = re.split(r"(?=export function )", text)
    mapping = {}
    for chunk in chunks:
        head = re.match(r"export function ([A-Za-z0-9_]+)", chunk)
        if not head:
            continue
        name = head.group(1)
        found = re.search(r"call\s*<(?s:.*?)>\s*\(\s*['\"]([^'\"]+)['\"]", chunk) \
            or re.search(r"call\s*\(\s*['\"]([^'\"]+)['\"]", chunk)
        if found:
            mapping.setdefault(found.group(1), name)
    return mapping


def direct_call_methods(view_text: str) -> list:
    return re.findall(r"call\s*<(?s:.*?)>\s*\(\s*['\"]([^'\"]+)['\"]", view_text)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    mapping = build_map(BRIDGE.read_text(encoding="utf-8"))
    print(f"bridge 包装映射: {len(mapping)} 个方法")

    missing = {}
    per_file = {}
    total = 0
    for vue in sorted(VIEWS.glob("*.vue")):
        text = vue.read_text(encoding="utf-8")
        methods = direct_call_methods(text)
        if not methods:
            continue
        per_file[vue.name] = len(methods)
        total += len(methods)
        for method in methods:
            if method not in mapping:
                missing.setdefault(method, []).append(vue.name)

    print(f"视图直调点: {total} 处 / {len(per_file)} 个文件")
    for name, count in sorted(per_file.items(), key=lambda kv: -kv[1]):
        print(f"  {name}: {count}")
    if missing:
        print(f"\n缺包装的方法（{len(missing)} 个）:")
        for method, files in sorted(missing.items()):
            print(f"  {method}: {', '.join(sorted(set(files)))}")
    else:
        print("\n全部直调方法均有包装函数")

    if not args.apply:
        print("\n(dry-run：加 --apply 执行替换)")
        return 0

    applied = 0
    for vue in sorted(VIEWS.glob("*.vue")):
        text = vue.read_text(encoding="utf-8")
        orig = text

        def repl(match: re.Match) -> str:
            method = match.group(1)
            wrapper = mapping.get(method)
            if not wrapper:
                return match.group(0)
            return f"api.{wrapper}("

        text = re.sub(
            r"call\s*<(?s:.*?)>\s*\(\s*['\"]([^'\"]+)['\"]",
            repl,
            text,
        )
        text = re.sub(r"\bapi\.([A-Za-z0-9_]+)\(\s*,", r"api.\1(", text)
        if text != orig:
            vue.write_text(text, encoding="utf-8")
            applied += 1
    print(f"\n已替换: {applied} 个文件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
