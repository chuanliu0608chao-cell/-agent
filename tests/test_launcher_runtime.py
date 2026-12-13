# -*- coding: utf-8 -*-
"""便携启动器的运行缓存判定。

版本号不变但 exe 重打时，旧解压缓存不能继续用，否则用户拿到的是旧程序。
"""
import zipfile

import launcher


def _make_payload(path, web: bytes, helper: bytes) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("PrinterAgentWeb.exe", web)
        archive.writestr("PrinterAgentHelper.exe", helper)


def test_payload_ready_requires_all_files(tmp_path, monkeypatch):
    payload = tmp_path / "payload.zip"
    runtime = tmp_path / "runtime"
    _make_payload(payload, b"web-v1", b"helper-v1")
    monkeypatch.setattr(launcher, "_payload", lambda: payload)
    monkeypatch.setattr(launcher, "_payload_dir", lambda: runtime)

    # 还没解压
    assert launcher._payload_ready() is False

    runtime.mkdir()
    (runtime / "PrinterAgentWeb.exe").write_bytes(b"web-v1")
    # 只有 Web，没有 Helper
    assert launcher._payload_ready() is False

    (runtime / "PrinterAgentHelper.exe").write_bytes(b"helper-v1")
    assert launcher._payload_ready() is True


def test_payload_ready_detects_rebuilt_binaries(tmp_path, monkeypatch):
    """同名同版本但文件大小变化 -> 必须重新解压。"""
    payload = tmp_path / "payload.zip"
    runtime = tmp_path / "runtime"
    _make_payload(payload, b"web-v1", b"helper-v1")
    monkeypatch.setattr(launcher, "_payload", lambda: payload)
    monkeypatch.setattr(launcher, "_payload_dir", lambda: runtime)

    runtime.mkdir()
    (runtime / "PrinterAgentWeb.exe").write_bytes(b"web-v1")
    (runtime / "PrinterAgentHelper.exe").write_bytes(b"helper-v1")
    assert launcher._payload_ready() is True

    # 重新打包了 Web（体积不同）
    _make_payload(payload, b"web-v1-fixed", b"helper-v1")
    assert launcher._payload_ready() is False


def test_payload_ready_tolerates_missing_payload(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "_payload", lambda: tmp_path / "nope.zip")
    monkeypatch.setattr(launcher, "_payload_dir", lambda: tmp_path / "runtime")
    assert launcher._payload_ready() is False


def test_discover_webview2_runtime_recognizes_both_names(tmp_path):
    """微软默认目录名与项目约定名都应被发现，且必须含 msedgewebview2.exe。"""
    official = tmp_path / "Microsoft.WebView2.FixedVersionRuntime.159.0.4402.55.x64"
    official.mkdir()
    # 空目录（无 exe）不算
    assert launcher.discover_webview2_runtime(tmp_path) is None
    (official / "msedgewebview2.exe").write_bytes(b"exe")
    assert launcher.discover_webview2_runtime(tmp_path) == official

    # 项目约定名也可识别
    conv = tmp_path / "WebView2Runtime"
    conv.mkdir()
    (conv / "msedgewebview2.exe").write_bytes(b"exe")
    assert launcher.discover_webview2_runtime(tmp_path) in (official, conv)


def test_discover_webview2_runtime_prefers_higher_version(tmp_path):
    """多个候选时取主版本号最高者。"""
    for ver in ("109.0.1518.78", "159.0.4402.55"):
        d = tmp_path / "Microsoft.WebView2.FixedVersionRuntime.{}.x64".format(ver)
        d.mkdir()
        (d / "msedgewebview2.exe").write_bytes(b"exe")
    found = launcher.discover_webview2_runtime(tmp_path)
    assert "159" in found.name


def test_child_env_forwards_webview2_runtime(tmp_path, monkeypatch):
    """启动器同级发现运行时后，应注入环境变量给子进程。"""
    monkeypatch.setattr(launcher, "_exe_dir", lambda: tmp_path)
    monkeypatch.delenv(launcher._ENV_WV2, raising=False)
    runtime = tmp_path / "Microsoft.WebView2.FixedVersionRuntime.159.0.4402.55.x64"
    runtime.mkdir()
    (runtime / "msedgewebview2.exe").write_bytes(b"exe")

    env = launcher.child_env()
    assert env[launcher._ENV_WV2] == str(runtime)

    # 用户显式指定时不覆盖
    monkeypatch.setenv(launcher._ENV_WV2, r"H:\my-runtime")
    assert launcher.child_env()[launcher._ENV_WV2] == r"H:\my-runtime"


def test_runtime_dir_prefers_latest_installed(tmp_path, monkeypatch):
    """更新器下载的高版本目录应优先于 payload 内嵌版本被启动。

    版本号按 current + 1 生成，避免每次升版本都要回来改测试；
    _runtime_dir 只认「不低于 payload 内嵌版本」的目录，硬编码旧版本会失效。
    """
    current = launcher._version_key(launcher.APP_VERSION)
    next_major = "{}.0.0".format(current[0] + 1)
    next_minor = "{}.{}.0".format(current[0] + 1, 1)

    runtime = tmp_path / "runtime"
    payload_dir = runtime / launcher.APP_VERSION
    payload_dir.mkdir(parents=True)
    for name in launcher.FILES:
        (payload_dir / name).write_bytes(b"old")
    (payload_dir / ".ready").write_text("ok", encoding="utf-8")
    monkeypatch.setattr(launcher, "runtime_root", lambda: runtime)
    monkeypatch.setattr(launcher, "_payload_dir", lambda: payload_dir)

    # 没有更高版本时用 payload 内嵌版本
    assert launcher._runtime_dir() == payload_dir

    # 模拟更新器下载了更高版本
    updated = runtime / next_major
    updated.mkdir()
    for name in launcher.FILES:
        (updated / name).write_bytes(b"new")
    (updated / ".ready").write_text("ok", encoding="utf-8")
    assert launcher._runtime_dir() == updated

    # 再高一点，应选最高的
    higher = runtime / next_minor
    higher.mkdir()
    for name in launcher.FILES:
        (higher / name).write_bytes(b"newer")
    (higher / ".ready").write_text("ok", encoding="utf-8")
    assert launcher._runtime_dir() == higher
