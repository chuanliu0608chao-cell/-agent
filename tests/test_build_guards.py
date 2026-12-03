# -*- coding: utf-8 -*-
"""打包配置回归：Helper 不能被 pdfplumber -> pandas -> scipy 拖进 torch 全家桶。

历史问题：Helper 只做提权动作，但 build.ps1 用 --collect-submodules core 收集了
core.manual_library，PyInstaller 顺着 pdfplumber 的字节码把 pandas / scipy /
torch / transformers 全链打进来，单文件一度达到 2.5 GB。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 必须排除的重依赖（命中任意一项都会导致体积爆炸或启动变慢）
HEAVY = (
    "torch", "transformers", "sklearn", "scipy", "pandas", "numpy",
    "tensorflow", "nltk", "pdfplumber", "pdfminer", "networkx", "optuna",
)


def test_build_script_excludes_heavy_modules_for_helper():
    text = (ROOT / "build.ps1").read_text(encoding="utf-8")
    helper_part = text.split("app_web.spec")[0]
    assert "--exclude-module" in helper_part
    for name in HEAVY:
        assert "'{}'".format(name) in helper_part


def test_helper_spec_has_excludes():
    text = (ROOT / "PrinterAgentHelper.spec").read_text(encoding="utf-8")
    for name in HEAVY:
        assert "'{}'".format(name) in text


def test_web_spec_still_excludes_heavy_modules():
    text = (ROOT / "app_web.spec").read_text(encoding="utf-8")
    for name in ("torch", "transformers", "pandas", "scipy", "pdfplumber"):
        assert "'{}'".format(name) in text
