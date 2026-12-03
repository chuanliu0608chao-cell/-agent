# -*- coding: utf-8 -*-
"""便携模式：数据根目录判定与各模块跟随。

判定规则（core/paths.py）：
1. PRINTER_AGENT_HOME 可写 -> 便携；
2. exe 同级有 portable.flag -> 便携到 PortableData；
3. 其它 -> 本机 %LOCALAPPDATA%\\PrinterAgent。
便携目录不可写时必须退回本机，并把 fallback 标成 True。
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

import core.paths as paths

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _reset_paths(monkeypatch):
    """每个用例前后都清缓存并还原环境，避免污染其它测试。"""
    monkeypatch.delenv(paths.ENV_HOME, raising=False)
    paths.clear_cache()
    yield
    paths.clear_cache()


def _subprocess_env(home: Path = None) -> dict:
    env = os.environ.copy()
    env.pop(paths.ENV_HOME, None)
    if home is not None:
        env[paths.ENV_HOME] = str(home)
    return env


def _run(code: str, home: Path = None) -> str:
    out = subprocess.check_output(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        env=_subprocess_env(home),
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return out.strip()


# ------------------------------------------------------------------ 判定逻辑
def test_env_home_enables_portable(tmp_path, monkeypatch):
    home = tmp_path / "usbdata"
    monkeypatch.setenv(paths.ENV_HOME, str(home))
    paths.clear_cache()

    info = paths.resolve()
    assert info["mode"] == "portable"
    assert info["fallback"] is False
    assert Path(info["root"]) == home.resolve()
    assert home.is_dir()


def test_env_home_unwritable_falls_back(tmp_path, monkeypatch):
    # 用「已存在的文件」占位，mkdir 必然失败，模拟写保护 U 盘
    blocked = tmp_path / "blocked"
    blocked.write_text("x", encoding="utf-8")
    monkeypatch.setenv(paths.ENV_HOME, str(blocked))
    paths.clear_cache()

    info = paths.resolve()
    assert info["mode"] == "local"
    assert info["fallback"] is True
    assert "不可写" in info["reason"]
    assert "PrinterAgent" in info["root"]


def test_flag_beside_exe_enables_portable(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "app_root", lambda: tmp_path)
    (tmp_path / paths.FLAG_NAME).write_text("", encoding="utf-8")
    paths.clear_cache()

    info = paths.resolve()
    assert info["mode"] == "portable"
    assert info["fallback"] is False
    assert Path(info["root"]) == (tmp_path / paths.PORTABLE_DIR).resolve()
    assert (tmp_path / paths.PORTABLE_DIR).is_dir()


def test_flag_with_blocked_dir_falls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "app_root", lambda: tmp_path)
    (tmp_path / paths.FLAG_NAME).write_text("", encoding="utf-8")
    # PortableData 被一个同名文件占住，无法建目录
    (tmp_path / paths.PORTABLE_DIR).write_text("x", encoding="utf-8")
    paths.clear_cache()

    info = paths.resolve()
    assert info["mode"] == "local"
    assert info["fallback"] is True


def test_no_flag_stays_local(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "app_root", lambda: tmp_path)
    paths.clear_cache()

    info = paths.resolve()
    assert info["mode"] == "local"
    assert info["fallback"] is False
    assert info["root"] == str(paths._local_root())


def test_describe_exposes_env_for_ui(tmp_path, monkeypatch):
    home = tmp_path / "usbdata"
    monkeypatch.setenv(paths.ENV_HOME, str(home))
    paths.clear_cache()

    info = paths.describe()
    assert info["mode"] == "portable"
    assert info["printer_agent_home"] == str(home)
    assert info["root"].endswith("usbdata")


def test_clear_cache_rechecks_after_env_change(tmp_path, monkeypatch):
    assert paths.resolve()["mode"] == "local"

    monkeypatch.setenv(paths.ENV_HOME, str(tmp_path / "later"))
    paths.clear_cache()
    assert paths.resolve()["mode"] == "portable"


# ------------------------------------------------------------------ 模块跟随
def test_data_root_and_is_portable_helpers(tmp_path, monkeypatch):
    home = tmp_path / "usbdata"
    monkeypatch.setenv(paths.ENV_HOME, str(home))
    paths.clear_cache()

    assert paths.data_root() == home.resolve()
    assert paths.is_portable() is True


def test_config_experience_logs_follow_env(tmp_path):
    """各模块在 import 时就绑定目录，必须全部跟随 PRINTER_AGENT_HOME。"""
    home = (tmp_path / "usbdata").resolve()
    code = (
        "import config, app_log\n"
        "import core.experience as exp\n"
        "import core.snapshot as snap\n"
        "import core.scanner as scan\n"
        "print(config.CONFIG_DIR)\n"
        "print(config.CONFIG_FILE)\n"
        "print(app_log.LOG_DIR)\n"
        "print(exp.CASES_FILE)\n"
        "print(exp.RULES_FILE)\n"
        "print(snap.SNAPSHOT_DIR)\n"
        "print(scan.SCAN_DEFAULT_DIR)\n"
    )
    lines = _run(code, home).splitlines()
    config_dir, config_file, log_dir, cases, rules, snapshots, scans = lines

    assert Path(config_dir) == home
    assert Path(config_file) == home / "config.json"
    assert Path(log_dir) == home / "logs"
    assert Path(cases) == home / "experience" / "cases.jsonl"
    assert Path(rules) == home / "learning" / "rules.json"
    assert Path(snapshots) == home / "snapshots"
    assert Path(scans) == home / "scans"


def test_local_mode_keeps_localappdata(tmp_path):
    """没有 PRINTER_AGENT_HOME 时仍写本机目录，不能误判成便携。"""
    code = (
        "import os, config, app_log\n"
        "print(config.CONFIG_DIR)\n"
        "print(app_log.LOG_DIR)\n"
    )
    out = subprocess.check_output(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        env=_subprocess_env(),
        text=True,
        encoding="utf-8",
        errors="replace",
    ).strip()
    config_dir, log_dir = out.splitlines()
    local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    assert Path(config_dir) == local / "PrinterAgent"
    assert Path(log_dir) == local / "PrinterAgent" / "logs"


def test_launcher_forwards_home_when_flag_present(tmp_path, monkeypatch):
    import launcher

    monkeypatch.setattr(launcher, "_exe_dir", lambda: tmp_path)
    monkeypatch.delenv(paths.ENV_HOME, raising=False)
    assert paths.ENV_HOME not in launcher.child_env()

    (tmp_path / paths.FLAG_NAME).write_text("", encoding="utf-8")
    env = launcher.child_env()
    assert env[paths.ENV_HOME] == str(tmp_path / paths.PORTABLE_DIR)


def test_launcher_keeps_existing_home(tmp_path, monkeypatch):
    import launcher

    monkeypatch.setattr(launcher, "_exe_dir", lambda: tmp_path)
    monkeypatch.setenv(paths.ENV_HOME, r"D:\MyData")
    (tmp_path / paths.FLAG_NAME).write_text("", encoding="utf-8")

    # 用户显式指定的目录优先，不被 portable.flag 覆盖
    assert launcher.child_env()[paths.ENV_HOME] == r"D:\MyData"
