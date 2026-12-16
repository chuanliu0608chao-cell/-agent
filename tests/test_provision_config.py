# -*- coding: utf-8 -*-
"""预置 key 注入 config 的测试：生效范围、不落盘、不顶掉本机配置。

只做布尔断言，绝不把明文 key 打进测试输出。
"""
import json

import pytest

import config as app_config
from core import provision


PROVISION_KEY = "sk-provisioned-" + "p" * 12
LOCAL_KEY = "sk-local-" + "l" * 12


@pytest.fixture(autouse=True)
def clean_provision():
    provision.reset_cache()
    yield
    provision.reset_cache()


@pytest.fixture()
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.setattr(app_config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(app_config, "CONFIG_FILE", tmp_path / "config.json")
    return tmp_path


@pytest.fixture()
def provisioned(tmp_path, monkeypatch):
    """写一份预置文件并让 provision 读它。"""
    path = tmp_path / provision.PROVISION_NAME
    path.write_text(json.dumps({
        "enabled": True,
        "schema": provision.SCHEMA,
        "ai": {
            "mode": "cloud",
            "base_url": "https://provisioned.invalid/v1",
            "model": "provisioned-model",
            "api_key": provision.obfuscate(PROVISION_KEY),
        },
        "admin": {},
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(provision, "_candidates", lambda: [path])
    provision.reset_cache()
    return path


# ── 生效 ──────────────────────────────────────────────────

def test_provisioned_key_used_when_machine_has_none(isolated_config, provisioned):
    ai = app_config.load_config()["ai"]
    assert ai["api_key"] == PROVISION_KEY
    assert ai["mode"] == "cloud"
    assert ai["base_url"] == "https://provisioned.invalid/v1"
    assert ai["model"] == "provisioned-model"


def test_provisioned_key_reaches_ai_engine_path(isolated_config, provisioned):
    """智能体走的是 get_ai_config()，预置必须对它可见。"""
    assert app_config.get_ai_config()["api_key"] == PROVISION_KEY


# ── 不落盘 ────────────────────────────────────────────────

def test_provisioned_key_never_written_to_config(isolated_config, provisioned):
    """核心约束：预置 key 属于安装包，不复制进对方机器的 config.json。"""
    app_config.load_config()
    app_config.save_config(app_config.load_config())

    raw = (isolated_config / "config.json").read_text(encoding="utf-8")
    assert PROVISION_KEY not in raw
    assert "api_key" not in json.loads(raw)["ai"]


def test_provisioned_key_survives_unrelated_save(isolated_config, provisioned):
    """别处存一下配置（改角色、改主题）不能把预置 key 弄丢。"""
    app_config.load_config()
    cfg = app_config.load_config()
    cfg["role"] = "printer_host"
    app_config.save_config(cfg)

    assert app_config.load_config()["ai"]["api_key"] == PROVISION_KEY
    assert app_config.load_config()["role"] == "printer_host"


# ── 不顶掉本机配置 ────────────────────────────────────────

def test_local_key_wins_over_provision(isolated_config, provisioned):
    """机器上已有可用 key 时，预置不覆盖——否则会把用户自己的 key 抹掉。"""
    app_config.set_ai_config({"mode": "cloud", "api_key": LOCAL_KEY,
                              "model": "local-model",
                              "base_url": "https://local.invalid/v1"})
    ai = app_config.load_config()["ai"]
    assert ai["api_key"] == LOCAL_KEY
    assert ai["model"] == "local-model"


def test_admin_override_stops_provision(isolated_config, provisioned):
    """管理员显式覆盖过（override）后，预置不再生效。"""
    app_config.set_ai_config({"mode": "cloud", "api_key": LOCAL_KEY, "model": "m"})
    cfg = app_config.load_config()
    cfg["ai"]["api_key"] = ""
    cfg["ai"]["override"] = True
    app_config.save_config(cfg)

    assert app_config.load_config()["ai"]["api_key"] == ""


def test_admin_changing_key_persists_as_override(isolated_config, provisioned):
    """管理员在预置基础上改成别的 key：落盘、标记 override、下次启动不被顶掉。"""
    cfg = app_config.load_config()
    assert cfg["ai"]["api_key"] == PROVISION_KEY

    cfg["ai"]["api_key"] = LOCAL_KEY
    app_config.save_config(cfg)

    raw = json.loads((isolated_config / "config.json").read_text(encoding="utf-8"))
    assert raw["ai"].get("override") is True
    assert LOCAL_KEY not in json.dumps(raw, ensure_ascii=False)  # DPAPI 密文

    assert app_config.load_config()["ai"]["api_key"] == LOCAL_KEY


def test_admin_changed_base_url_not_overwritten(isolated_config, provisioned):
    """管理员改过 base_url 就以本机为准，不能在下次启动时被预置顶回去。"""
    cfg = app_config.load_config()
    cfg["ai"]["base_url"] = "https://admin-changed.invalid/v1"
    app_config.save_config(cfg)

    assert app_config.load_config()["ai"]["base_url"] == "https://admin-changed.invalid/v1"


def test_admin_changed_model_not_overwritten(isolated_config, provisioned):
    cfg = app_config.load_config()
    cfg["ai"]["model"] = "admin-changed-model"
    app_config.save_config(cfg)

    assert app_config.load_config()["ai"]["model"] == "admin-changed-model"


# ── 未预置时零影响 ────────────────────────────────────────

def test_no_provision_means_no_change(isolated_config, tmp_path, monkeypatch):
    monkeypatch.setattr(provision, "_candidates", lambda: [tmp_path / "absent.json"])
    provision.reset_cache()

    ai = app_config.load_config()["ai"]
    assert ai["api_key"] == ""
    assert ai["mode"] == "offline"
    assert "_provisioned_key" not in ai


def test_provision_failure_does_not_break_startup(isolated_config, monkeypatch):
    """预置读取炸了不能让程序起不来。"""
    def boom():
        raise RuntimeError("provision 文件读坏了")

    monkeypatch.setattr(provision, "ai_overrides", boom)
    assert app_config.load_config()["ai"]["mode"] == "offline"


# ── 换机：预置与旧密文共存 ────────────────────────────────

def test_undecryptable_local_key_keeps_ciphertext(isolated_config, provisioned):
    """本机旧密文解不开时用预置 key，但旧密文必须留着——回到原电脑还能解开。"""
    from unittest import mock

    from core import secret_store as ss

    app_config.set_ai_config({"mode": "cloud", "api_key": LOCAL_KEY, "model": "m"})

    with mock.patch.object(ss, "unprotect", lambda token: None):
        ai = app_config.load_config()["ai"]
        assert ai["api_key"] == PROVISION_KEY  # 预置顶上，让对方能直接用
        app_config.save_config(app_config.load_config())
        raw = json.loads((isolated_config / "config.json").read_text(encoding="utf-8"))
        assert raw["ai"].get("api_key_enc"), "旧密文被抹掉了"

    assert app_config.load_config()["ai"]["api_key"] == LOCAL_KEY
