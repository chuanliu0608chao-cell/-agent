# -*- coding: utf-8 -*-
"""预置配置 + 超级管理员锁的测试。

三条底线：
1. 预置 key 只存在于安装包，不复制进对方机器的 config.json；
2. 未解锁时，模型配置相关接口一律拒绝（前端隐藏表单只是表现，后端必须真拒绝）；
3. 没预置 / 没配口令时，行为与改动前完全一致——不给现有用户加门槛。
"""
import json

import pytest

from core import provision


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    provision.reset_cache()
    provision.reset_unlock()
    yield
    provision.reset_cache()
    provision.reset_unlock()


def _write_provision(root, *, key="sk-test-1234567890", pw="correct horse battery",
                     enabled=True):
    payload = {
        "enabled": enabled,
        "schema": provision.SCHEMA,
        "ai": {
            "mode": "cloud",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
            "api_key": provision.obfuscate(key) if key else "",
        },
        "admin": {"pw_hash": provision.hash_admin(pw)} if pw else {},
    }
    path = root / provision.PROVISION_NAME
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


# ── 混淆 ──────────────────────────────────────────────────

def test_obfuscate_roundtrip():
    plain = "sk-abcdefghijklmnop"
    assert provision.obfuscate(plain) != plain
    assert provision.deobfuscate(provision.obfuscate(plain)) == plain


def test_obfuscate_not_plaintext():
    """混淆后不能直接被 grep 到明文——这是它唯一的实际作用。"""
    token = provision.obfuscate("sk-verysecretvalue")
    assert "sk-verysecretvalue" not in token
    assert token.startswith("obf1:")


def test_deobfuscate_rejects_garbage():
    assert provision.deobfuscate("") is None
    assert provision.deobfuscate("not-a-token") is None
    assert provision.deobfuscate("obf1:!!!not-base64!!!") is None


# ── 口令哈希 ──────────────────────────────────────────────

def test_admin_hash_never_stores_plaintext():
    hashed = provision.hash_admin("hunter2hunter2")
    assert "hunter2hunter2" not in hashed
    assert hashed.startswith("pbkdf2_sha256$")


def test_admin_hash_uses_unique_salt():
    a = provision.hash_admin("same-passphrase")
    b = provision.hash_admin("same-passphrase")
    assert a != b, "相同口令不应产生相同哈希（盐必须随机）"
    assert provision._verify_admin("same-passphrase", a)
    assert provision._verify_admin("same-passphrase", b)


def test_verify_admin_rejects_wrong_and_malformed():
    hashed = provision.hash_admin("right-passphrase")
    assert provision._verify_admin("wrong-passphrase", hashed) is False
    assert provision._verify_admin("", hashed) is False
    assert provision._verify_admin("right-passphrase", "") is False
    assert provision._verify_admin("right-passphrase", "garbage") is False
    assert provision._verify_admin("right-passphrase", "pbkdf2_sha256$0$x$y") is False


def test_hash_admin_rejects_empty():
    with pytest.raises(ValueError):
        provision.hash_admin("")


# ── 读取 ──────────────────────────────────────────────────

def test_load_returns_none_without_file(tmp_path, monkeypatch):
    monkeypatch.setattr(provision, "_candidates", lambda: [tmp_path / "nope.json"])
    assert provision.load() is None
    assert provision.enabled() is False
    assert provision.admin_configured() is False
    assert provision.ai_overrides() == {}


def test_disabled_flag_is_ignored(tmp_path, monkeypatch):
    path = _write_provision(tmp_path, enabled=False)
    monkeypatch.setattr(provision, "_candidates", lambda: [path])
    assert provision.load() is None
    assert provision.enabled() is False


def test_corrupt_file_is_ignored(tmp_path, monkeypatch):
    path = tmp_path / provision.PROVISION_NAME
    path.write_text("{ not json", encoding="utf-8")
    monkeypatch.setattr(provision, "_candidates", lambda: [path])
    assert provision.load() is None


def test_overrides_restore_key(tmp_path, monkeypatch):
    path = _write_provision(tmp_path, key="sk-provisioned")
    monkeypatch.setattr(provision, "_candidates", lambda: [path])
    over = provision.ai_overrides()
    assert over["api_key"] == "sk-provisioned"
    assert over["mode"] == "cloud"
    assert over["base_url"] == "https://example.invalid/v1"
    assert over["model"] == "test-model"


def test_describe_never_leaks_key(tmp_path, monkeypatch):
    path = _write_provision(tmp_path, key="sk-should-not-appear")
    monkeypatch.setattr(provision, "_candidates", lambda: [path])
    info = provision.describe()
    assert info["enabled"] is True
    assert info["has_key"] is True
    assert "sk-should-not-appear" not in json.dumps(info, ensure_ascii=False)


# ── 解锁状态 ──────────────────────────────────────────────

def test_unlock_success_and_lock(tmp_path, monkeypatch):
    path = _write_provision(tmp_path, pw="open-sesame-123")
    monkeypatch.setattr(provision, "_candidates", lambda: [path])
    assert provision.unlocked() is False
    assert provision.unlock("open-sesame-123")["ok"] is True
    assert provision.unlocked() is True
    provision.lock()
    assert provision.unlocked() is False


def test_unlock_rejects_wrong_passphrase(tmp_path, monkeypatch):
    path = _write_provision(tmp_path, pw="open-sesame-123")
    monkeypatch.setattr(provision, "_candidates", lambda: [path])
    assert provision.unlock("wrong")["ok"] is False
    assert provision.unlocked() is False


def test_unlock_lockout_after_repeated_failures(tmp_path, monkeypatch):
    path = _write_provision(tmp_path, pw="open-sesame-123")
    monkeypatch.setattr(provision, "_candidates", lambda: [path])
    for _ in range(provision._MAX_ATTEMPTS):
        assert provision.unlock("wrong")["ok"] is False
    blocked = provision.unlock("open-sesame-123")
    assert blocked["ok"] is False
    assert "retry_after" in blocked, "连续失败后必须进入冷却，正确口令也不放行"


def test_unlock_fails_without_admin_config(tmp_path, monkeypatch):
    path = _write_provision(tmp_path, pw="")
    monkeypatch.setattr(provision, "_candidates", lambda: [path])
    assert provision.unlock("anything")["ok"] is False


def test_unlocked_true_when_no_admin_configured(tmp_path, monkeypatch):
    """没配口令就不拦：普通用户装自己那份程序，行为不能变。"""
    path = _write_provision(tmp_path, pw="")
    monkeypatch.setattr(provision, "_candidates", lambda: [path])
    assert provision.unlocked() is True


def test_unlocked_true_when_not_provisioned(tmp_path, monkeypatch):
    monkeypatch.setattr(provision, "_candidates", lambda: [tmp_path / "nope.json"])
    assert provision.unlocked() is True
