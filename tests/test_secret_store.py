# -*- coding: utf-8 -*-
"""API Key 静态加密（DPAPI）：往返、落盘不含明文、换机解不开时保留密文。

只做布尔断言，绝不把明文或密文内容打进测试输出。
"""
import json
from unittest import mock

import pytest

import config as app_config
from core import secret_store as ss


@pytest.fixture()
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.setattr(app_config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(app_config, "CONFIG_FILE", tmp_path / "config.json")
    return tmp_path


# ── secret_store 本体 ──────────────────────────────────────

def test_protect_unprotect_roundtrip():
    probe = "sk-probe-" + "x" * 16
    token = ss.protect(probe)
    assert token is not None
    assert ss.is_encrypted(token)
    assert ss.unprotect(token) == probe


def test_ciphertext_does_not_contain_plaintext():
    probe = "sk-probe-" + "y" * 16
    token = ss.protect(probe)
    assert probe not in token


def test_empty_and_invalid_inputs():
    assert ss.protect("") is None
    assert ss.unprotect("") is None
    assert ss.unprotect("plaintext-not-encrypted") is None
    assert ss.unprotect("dpapi:not-base64!!") is None
    assert ss.unprotect("dpapi:" + "A" * 64) is None


def test_is_encrypted_distinguishes_forms():
    assert ss.is_encrypted("dpapi:AAAA")
    assert not ss.is_encrypted("sk-plain-key")
    assert not ss.is_encrypted("")


# ── config 层集成 ──────────────────────────────────────────

def test_key_never_written_in_plaintext(isolated_config):
    probe = "sk-probe-" + "z" * 16
    app_config.set_ai_config({"mode": "cloud", "api_key": probe, "model": "m"})

    raw = (isolated_config / "config.json").read_text(encoding="utf-8")
    assert probe not in raw
    assert "api_key_enc" in json.loads(raw)["ai"]


def test_load_config_returns_plaintext(isolated_config):
    probe = "sk-probe-" + "a" * 16
    app_config.set_ai_config({"mode": "cloud", "api_key": probe, "model": "m"})

    assert app_config.load_config()["ai"]["api_key"] == probe
    assert app_config.get_ai_config()["api_key"] == probe


def test_save_is_idempotent(isolated_config):
    """读出来再存回去，不能把明文写回文件，也不能丢 key。"""
    probe = "sk-probe-" + "b" * 16
    app_config.set_ai_config({"mode": "cloud", "api_key": probe, "model": "m"})

    cfg = app_config.load_config()
    app_config.save_config(cfg)

    raw = (isolated_config / "config.json").read_text(encoding="utf-8")
    assert probe not in raw
    assert app_config.load_config()["ai"]["api_key"] == probe


def test_save_does_not_mutate_caller_dict(isolated_config):
    """调用方（字节码 Bridge）保存后还要继续读 config['ai']['api_key']。"""
    probe = "sk-probe-" + "c" * 16
    cfg = app_config.load_config()
    cfg["ai"]["api_key"] = probe
    app_config.save_config(cfg)
    assert cfg["ai"]["api_key"] == probe


def test_legacy_plaintext_still_readable(isolated_config):
    """历史遗留的明文配置必须继续可读。"""
    probe = "sk-legacy-" + "d" * 16
    (isolated_config / "config.json").write_text(
        json.dumps({"ai": {"mode": "cloud", "api_key": probe, "model": "m"}}),
        encoding="utf-8")
    assert app_config.load_config()["ai"]["api_key"] == probe


def test_empty_key_not_stored(isolated_config):
    app_config.set_ai_config({"mode": "cloud", "api_key": "", "model": "m"})
    ai = json.loads((isolated_config / "config.json").read_text(encoding="utf-8"))["ai"]
    assert not ai.get("api_key")
    assert not ai.get("api_key_enc")


# ── 换机：密文解不开 ───────────────────────────────────────

def test_undecryptable_key_flagged_not_dropped(isolated_config, monkeypatch):
    """U 盘换到另一台电脑：key 解不开，标记提示重填，但密文必须保留。

    密文丢了的话，回到原电脑就再也解不开了。
    """
    probe = "sk-probe-" + "e" * 16
    app_config.set_ai_config({"mode": "cloud", "api_key": probe, "model": "m"})

    # 用上下文管理器只替换 unprotect：不能用 monkeypatch.undo()，
    # 那会把 isolated_config 的配置隔离也一并撤销，测试就去读真实用户配置了。
    with mock.patch.object(ss, "unprotect", lambda token: None):
        ai = app_config.load_config()["ai"]
        assert ai["api_key"] == ""
        assert ai["key_unavailable"] is True

        # 再存一次：密文不能被抹掉
        app_config.save_config(app_config.load_config())
        raw = json.loads((isolated_config / "config.json").read_text(encoding="utf-8"))
        assert raw["ai"].get("api_key_enc")

    # 换回原电脑：还能解开
    assert app_config.load_config()["ai"]["api_key"] == probe


def test_dpapi_unavailable_falls_back_to_plaintext(isolated_config, monkeypatch):
    """非 Windows / 缺 pywin32 时不能把功能弄坏，退回明文。"""
    monkeypatch.setattr(ss, "available", lambda: False)
    probe = "sk-probe-" + "f" * 16
    app_config.set_ai_config({"mode": "cloud", "api_key": probe, "model": "m"})
    assert app_config.load_config()["ai"]["api_key"] == probe
