# -*- coding: utf-8 -*-
"""超级管理员锁在 Bridge 层的测试：未解锁时模型配置接口必须真拒绝。

前端隐藏表单只是表现；真正要守住的是后端——否则任何人改一下前端、
或者直接调桥方法就绕过去了。这几个方法在字节码里已有实现，
所以测试必须跑 web_api.bridge.Bridge（加载层），不能跑 _bridge_impl.py。
"""
import json

import pytest

from core import provision
from web_api.bridge import Bridge


@pytest.fixture(autouse=True)
def clean():
    provision.reset_cache()
    provision.reset_unlock()
    yield
    provision.reset_cache()
    provision.reset_unlock()


@pytest.fixture()
def provisioned(tmp_path, monkeypatch):
    path = tmp_path / provision.PROVISION_NAME
    path.write_text(json.dumps({
        "enabled": True,
        "schema": provision.SCHEMA,
        "ai": {
            "mode": "cloud",
            "base_url": "https://example.invalid/v1",
            "model": "test-model",
            "api_key": provision.obfuscate("sk-provisioned-" + "p" * 12),
        },
        "admin": {"pw_hash": provision.hash_admin("open-sesame-123")},
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(provision, "_candidates", lambda: [path])
    provision.reset_cache()
    return path


@pytest.fixture()
def bridge():
    return Bridge()


# ── 状态 ──────────────────────────────────────────────────

def test_status_reports_locked_without_leaking_key(provisioned, bridge):
    status = bridge.provision_status()
    assert status["ok"] is True
    assert status["enabled"] is True
    assert status["admin"] is True
    assert status["locked"] is True
    assert "sk-provisioned" not in json.dumps(status, ensure_ascii=False)


def test_status_unlocked_when_no_provision(tmp_path, monkeypatch, bridge):
    monkeypatch.setattr(provision, "_candidates", lambda: [tmp_path / "absent.json"])
    provision.reset_cache()
    status = bridge.provision_status()
    assert status["enabled"] is False
    assert status["locked"] is False, "没预置时不能给现有用户加门槛"


# ── 未解锁：一律拒绝 ──────────────────────────────────────

def test_get_ai_config_denied_when_locked(provisioned, bridge):
    res = bridge.get_ai_config()
    assert res["ok"] is False
    assert res.get("locked") is True
    assert "config" not in res


def test_reveal_ai_key_denied_when_locked(provisioned, bridge):
    res = bridge.reveal_ai_key()
    assert res["ok"] is False
    assert res.get("locked") is True
    assert "api_key" not in res


def test_save_ai_config_denied_when_locked(provisioned, bridge):
    res = bridge.save_ai_config({"mode": "cloud", "base_url": "https://evil.invalid/v1"})
    assert res["ok"] is False
    assert res.get("locked") is True


def test_test_ai_connection_denied_when_locked(provisioned, bridge):
    res = bridge.test_ai_connection({"mode": "cloud"})
    assert res["ok"] is False
    assert res.get("locked") is True


def test_locked_endpoints_do_not_write_config(provisioned, bridge, tmp_path, monkeypatch):
    """未解锁时保存必须真的没落盘，而不只是返回失败。"""
    import config as app_config

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setattr(app_config, "CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(app_config, "CONFIG_FILE", cfg_dir / "config.json")
    app_config.load_config()  # 先让默认配置落盘
    before = (cfg_dir / "config.json").read_text(encoding="utf-8")

    assert bridge.save_ai_config({"mode": "cloud", "base_url": "https://evil.invalid/v1"})["ok"] is False

    after = (cfg_dir / "config.json").read_text(encoding="utf-8")
    assert after == before
    assert "evil.invalid" not in after


# ── 解锁 / 重锁 ───────────────────────────────────────────

def test_unlock_then_access(provisioned, bridge):
    assert bridge.admin_unlock("wrong-passphrase")["ok"] is False
    assert bridge.get_ai_config()["ok"] is False

    assert bridge.admin_unlock("open-sesame-123")["ok"] is True
    res = bridge.get_ai_config()
    assert res["ok"] is True
    assert res["config"]["provisioned"] is True
    # 解锁后仍然只给掩码，不是明文
    assert not str(res["config"]["api_key"] or "").startswith("sk-provisioned")


def test_relock_restores_denial(provisioned, bridge):
    bridge.admin_unlock("open-sesame-123")
    assert bridge.get_ai_config()["ok"] is True

    assert bridge.admin_lock()["ok"] is True
    assert bridge.get_ai_config()["ok"] is False
    assert bridge.reveal_ai_key()["ok"] is False


def test_unlock_state_not_persisted(provisioned, bridge, tmp_path, monkeypatch):
    """解锁状态只存在进程内存：预置文件与 config.json 都不能出现任何解锁标记。

    （同进程内新建 Bridge 仍是解锁的——模块级状态，这正是"本次运行有效"的含义；
    真正要守住的是别把解锁写进任何文件。）
    """
    import config as app_config

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setattr(app_config, "CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(app_config, "CONFIG_FILE", cfg_dir / "config.json")

    assert bridge.admin_unlock("open-sesame-123")["ok"] is True

    raw = (cfg_dir / "config.json").read_text(encoding="utf-8") if (cfg_dir / "config.json").exists() else ""
    provision_text = provisioned.read_text(encoding="utf-8")
    for text in (raw, provision_text):
        assert "unlocked" not in text.lower()
        assert "open-sesame-123" not in text, "口令明文绝不能落盘"


def test_repeated_wrong_passphrase_gets_rate_limited(provisioned, bridge):
    for _ in range(provision._MAX_ATTEMPTS):
        assert bridge.admin_unlock("wrong")["ok"] is False
    blocked = bridge.admin_unlock("open-sesame-123")
    assert blocked["ok"] is False
    assert "retry_after" in blocked


# ── 未预置：行为不变 ──────────────────────────────────────

def test_endpoints_work_normally_without_provision(tmp_path, monkeypatch, bridge):
    monkeypatch.setattr(provision, "_candidates", lambda: [tmp_path / "absent.json"])
    provision.reset_cache()

    res = bridge.get_ai_config()
    assert res["ok"] is True
    assert res["config"].get("provisioned") is False
