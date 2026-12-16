# -*- coding: utf-8 -*-
"""tools/check_pyc_sync.py 的测试。

脚本本身的价值在于"能分清真差异与噪声"，所以测试重点验证判定逻辑：
归一化签名必须忽略行号/偏移漂移，但必须抓到真实的语义改动。

不读取真实仓库的 .py/.pyc 状态来断言（那会随开发变化），
只在临时目录里造已知样本。
"""
import ast
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "check_pyc_sync.py"


@pytest.fixture(scope="module")
def mod():
    spec = importlib.util.spec_from_file_location("check_pyc_sync", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_pyc_sync"] = module
    spec.loader.exec_module(module)
    return module


def _compile_src(text):
    """编译一段含单个方法的源码，返回该方法的 code object。

    _signature 比的是方法体，不是模块；直接传模块会拿到 MAKE_FUNCTION 之类的
    外层指令，测不出方法内部的改动。
    """
    tree = ast.parse(text)
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    compiled = compile(module, "<probe>", "exec")
    return next(c for c in compiled.co_consts
                if hasattr(c, "co_name") and c.co_name == node.name)


# ── 签名：忽略位置噪声 ────────────────────────────────────

def test_signature_ignores_line_numbers(mod):
    """只挪动行号不该被判成差异——否则 187 个方法全都会误报。"""
    a = _compile_src("def f():\n    x = 1\n    y = 2\n    return x + y\n")
    b = _compile_src("def f():\n\n\n\n    x = 1\n    y = 2\n    return x + y\n")
    assert mod._signature(a) == mod._signature(b)


def test_signature_ignores_trailing_whitespace(mod):
    a = _compile_src("def f():\n    return 1\n")
    b = _compile_src("def f():\n    return 1   \n")
    assert mod._signature(a) == mod._signature(b)


# ── 签名：抓得到真改动 ────────────────────────────────────

def test_signature_detects_changed_constant(mod):
    a = _compile_src("def f():\n    return 'midnight'\n")
    b = _compile_src("def f():\n    return DEFAULT_THEME\n")
    assert mod._signature(a) != mod._signature(b)


def test_signature_detects_added_call(mod):
    a = _compile_src("def f():\n    return g()\n")
    b = _compile_src("def f():\n    h()\n    return g()\n")
    assert mod._signature(a) != mod._signature(b)


def test_signature_detects_removed_statement(mod):
    a = _compile_src("def f():\n    x = 1\n    y = 2\n    return x + y\n")
    b = _compile_src("def f():\n    return 3\n")
    assert mod._signature(a) != mod._signature(b)


def test_signature_detects_arg_count_change(mod):
    a = _compile_src("def f(x):\n    return x\n")
    b = _compile_src("def f(x, y):\n    return x\n")
    assert mod._signature(a) != mod._signature(b)


def test_explain_names_the_difference(mod):
    a = _compile_src("def f():\n    return 'old-value'\n")
    b = _compile_src("def f():\n    return 'new-value'\n")
    why = mod._explain(b, a)
    assert why, "应当给出可读的原因"
    assert any("常量" in row for row in why)


# ── 源码方法提取 ──────────────────────────────────────────

def test_load_source_methods(tmp_path, mod):
    path = tmp_path / "impl.py"
    path.write_text(
        "class Bridge:\n"
        "    def a(self):\n        return 1\n"
        "    def b(self):\n        return 2\n"
        "class Other:\n"
        "    def c(self):\n        return 3\n",
        encoding="utf-8")
    methods = mod._load_source_methods(path)
    assert set(methods) == {"a", "b"}
    assert methods["a"].lineno == 2


def test_load_source_methods_missing_class(tmp_path, mod):
    path = tmp_path / "impl.py"
    path.write_text("class Other:\n    pass\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        mod._load_source_methods(path)


def test_load_loader_overrides(tmp_path, mod):
    path = tmp_path / "bridge.py"
    path.write_text(
        "class Bridge(Base):\n"
        "    def override_me(self):\n        return 1\n",
        encoding="utf-8")
    assert mod._load_loader_overrides(path) == {"override_me"}


def test_load_loader_overrides_missing_file(tmp_path, mod):
    assert mod._load_loader_overrides(tmp_path / "absent.py") == set()


# ── 真实仓库：报告结构 ────────────────────────────────────

def test_analyze_on_real_repo(mod):
    """对真实仓库跑一遍，报告结构必须完整（具体数量会随开发变化）。"""
    report = mod.analyze()
    for key in ("pyc_methods", "py_methods", "in_sync", "diverged",
                "shadowed", "only_in_pyc", "only_in_source"):
        assert key in report
    assert report["pyc_methods"] > 0
    assert report["py_methods"] > 0
    # 源码方法是字节码的超集（缺的由 _bind_bytecode_gaps 补）
    assert not report["only_in_pyc"], "字节码有源码没有的方法：{}".format(
        report["only_in_pyc"])


def test_diverged_entries_are_explained(mod):
    report = mod.analyze()
    for row in report["diverged"]:
        assert row["method"]
        assert row["line"] > 0
        assert row["why"], "{} 没有给出差异原因".format(row["method"])
        assert not row.get("overridden_by_loader")


def test_shadowed_entries_are_marked(mod):
    report = mod.analyze()
    for row in report["shadowed"]:
        assert row["overridden_by_loader"] is True
