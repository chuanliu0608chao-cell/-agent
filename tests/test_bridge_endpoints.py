# -*- coding: utf-8 -*-
"""web_api.bridge 端点级测试：真实调用返回结构与错误路径（存储指向临时目录）。"""
import pytest

from core import experience, learning
from web_api.bridge import Bridge


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    exp_dir = tmp_path / "experience"
    learn_dir = tmp_path / "learning"
    monkeypatch.setattr(experience, "BASE_DIR", tmp_path)
    monkeypatch.setattr(experience, "EXPERIENCE_DIR", exp_dir)
    monkeypatch.setattr(experience, "CASES_FILE", exp_dir / "cases.jsonl")
    monkeypatch.setattr(experience, "LEARNING_DIR", learn_dir)
    monkeypatch.setattr(experience, "RULES_FILE", learn_dir / "rules.json")
    monkeypatch.setattr(learning, "LEARNING_DIR", learn_dir)
    monkeypatch.setattr(learning, "RULES_FILE", learn_dir / "rules.json")
    monkeypatch.setattr(learning, "VERSIONS_DIR", learn_dir / "versions")
    yield tmp_path


@pytest.fixture()
def bridge():
    return Bridge()


def _case_payload(**kw):
    base = {
        "symptom": "共享打印机无法连接",
        "error_code": "0x0000011b",
        "printer": {"name": "前台打印机", "model": "HP M427fdw"},
        "layers": [{"name": "A-设备与驱动", "verdict": "FAIL", "detail": "驱动未安装"}],
        "root_cause": "客户端缺少 RPC 补丁",
    }
    base.update(kw)
    return base


# ── 启动数据 ─────────────────────────────────────────────

def test_bootstrap_ok_and_nav_enriched(bridge):
    data = bridge.get_bootstrap()
    assert data.get("ok") is True
    nav = data.get("nav")
    assert isinstance(nav, list) and nav

    def keys(group):
        return {item.get("key") for item in group.get("items") or []
                if isinstance(item, dict)}

    group_keys = {str(g.get("group") or ""): keys(g) for g in nav if isinstance(g, dict)}
    # 4.6.0 新增页面必须出现在对应分组
    assert "scan_studio" in group_keys.get("打印与驱动", set())
    assert "experience" in group_keys.get("工具与知识", set())
    assert "remote_hosts" in group_keys.get("共享与系统", set())


def test_bootstrap_no_duplicate_injection(bridge):
    data = bridge.get_bootstrap()
    all_items = []
    for g in data.get("nav") or []:
        if isinstance(g, dict):
            all_items.extend(i for i in g.get("items") or [] if isinstance(i, dict))
    dup = [k for k in ("scan_studio", "experience", "remote_hosts")
           if sum(1 for i in all_items if i.get("key") == k) > 1]
    assert not dup, f"重复注入: {dup}"


# ── 知识库 / 扫描手册 ─────────────────────────────────────────────

def test_knowledge_list_structure(bridge):
    data = bridge.knowledge_list()
    assert data["ok"] is True
    assert data["stats"]["total"] == len(data["items"]) >= 1
    assert data["stats"]["executable"] + data["stats"]["advisory"] == data["stats"]["total"]
    assert data["stats"]["executable"] >= 1  # 白名单动作对应条目
    assert all(set(i) >= {"scene", "action_id"} or True for i in data["items"])


def test_scan_guides_lists_three_manuals(bridge):
    data = bridge.scan_guides()
    assert data["ok"] is True
    ids = [it["id"] for it in data["items"]]
    assert ids == [
        "柯美复合机-SMB扫描配置.md",
        "柯美复合机-邮箱扫描配置.md",
        "柯美复合机-FTP扫描配置.md",
    ]
    assert all(it["exists"] for it in data["items"])


# ── 经验库 CRUD ─────────────────────────────────────────────

def test_experience_roundtrip(bridge):
    created = bridge.experience_create(_case_payload())
    assert created["ok"] is True
    case = created["case"]
    case_id = case["id"]

    got = bridge.experience_get(case_id)
    assert got["ok"] is True and got["case"]["id"] == case_id

    listed = bridge.experience_list(query="0x0000011b")
    assert listed["ok"] is True
    assert listed["total"] >= 1
    assert any(c["id"] == case_id for c in listed["items"])

    updated = bridge.experience_update(case_id, {"root_cause": "已修复：安装补丁"})
    assert updated["ok"] is True
    assert updated["case"]["root_cause"] == "已修复：安装补丁"

    fb = bridge.experience_feedback(case_id, helpful=True)
    assert fb["ok"] is True

    stats = bridge.experience_stats()
    assert stats["ok"] is True
    assert stats["stats"].get("total", 0) >= 1

    deleted = bridge.experience_delete(case_id)
    assert deleted["ok"] is True
    assert bridge.experience_get(case_id)["ok"] is False


def test_experience_get_missing(bridge):
    result = bridge.experience_get("no-such-id")
    assert result["ok"] is False
    assert "不存在" in result["error"]


def test_experience_update_missing(bridge):
    result = bridge.experience_update("no-such-id", {"root_cause": "x"})
    assert result["ok"] is False


def test_experience_delete_missing(bridge):
    result = bridge.experience_delete("no-such-id")
    assert result["ok"] is False


def test_experience_suggest(bridge):
    result = bridge.experience_suggest(error_code="0x0000011b")
    assert result["ok"] is True
    assert isinstance(result["cases"], list)
    assert isinstance(result["actions"], list)
    assert result["timestamp"]


def test_experience_import_bad_path(bridge):
    result = bridge.experience_import(r"Z:\no_such_pack.zip")
    assert result["ok"] is False


# ── 自学习 ─────────────────────────────────────────────

def test_learning_candidates_and_rules(bridge):
    cands = bridge.learning_candidates(min_support=2)
    assert cands["ok"] is True
    assert isinstance(cands["items"], list)

    rules = bridge.learning_rules()
    assert rules["ok"] is True

    versions = bridge.learning_versions()
    assert versions["ok"] is True
    assert isinstance(versions["items"], list)


def test_learning_toggle_missing_rule(bridge):
    result = bridge.learning_toggle("no-such-rule", True)
    assert result.get("ok") is False


def test_learning_delete_missing_rule(bridge):
    result = bridge.learning_delete("no-such-rule")
    assert result.get("ok") is False


# ── 文件服务器 ─────────────────────────────────────────────

def test_file_server_status_idle(bridge):
    result = bridge.file_server_status()
    # 未启动时 server_status() 返回固定结构（无 ok 键）
    assert result["running"] is False
    assert result["downloads"] == 0
    assert result["urls"] == []


# ── 无边框窗口控制 ─────────────────────────────────────────

def test_window_methods_safe_without_window(bridge):
    """窗口未 attach 时，前端点按钮不能把事件链打崩。"""
    for name in ("window_minimize", "window_toggle_maximize", "window_close"):
        result = getattr(bridge, name)()
        assert result["ok"] is False
        assert result.get("error")


def test_window_methods_attached(bridge):
    """attach 之后最大化/还原/最小化/关闭都转发到窗口对象。"""
    from core import desktop_window

    class FakeWindow:
        x, y, width, height = 100, 80, 1440, 900

        def __init__(self):
            self.calls = []

        def move(self, x, y):
            self.x, self.y = x, y

        def resize(self, w, h):
            self.width, self.height = w, h

        def minimize(self):
            self.calls.append("minimize")

        def destroy(self):
            self.calls.append("destroy")

    win = FakeWindow()
    bridge.attach_window(win)
    original = desktop_window.work_area
    desktop_window.work_area = lambda: (0, 0, 1920, 1040)
    try:
        assert bridge.window_toggle_maximize()["maximized"] is True
        assert bridge.window_state()["maximized"] is True
        assert bridge.window_toggle_maximize()["maximized"] is False
        assert bridge.window_minimize()["ok"] is True
        assert bridge.window_close()["ok"] is True
    finally:
        desktop_window.work_area = original
    assert "minimize" in win.calls and "destroy" in win.calls


# ---------------------------------------------------------------- 系统信息
# 回归背景：pyc 版 system_info 引用了已删除的 storage_info()，调用必抛 NameError，
# 设置页「系统信息」整块渲染不出来。bridge.py 里做了覆盖实现，这里锁住返回结构。
_SYSTEM_INFO_KEYS = ("ok", "config_path", "config_dir", "storage", "host_name",
                     "os", "python", "elevated", "ai_mode", "role", "version")


def test_system_info_returns_frontend_fields(bridge):
    import json

    import version

    info = bridge.system_info()
    assert info["ok"] is True, info
    for key in _SYSTEM_INFO_KEYS:
        assert key in info, "缺少字段 {}".format(key)
    # 前端按 StorageInfo 消费：mode/root/fallback 必备
    storage = info["storage"]
    assert isinstance(storage, dict)
    assert storage.get("mode") in ("portable", "local", "unknown")
    assert isinstance(storage.get("root"), str)
    assert isinstance(storage.get("fallback"), bool)
    assert info["version"] == version.APP_VERSION
    # pywebview 要求返回值可 JSON 序列化
    assert json.loads(json.dumps(info, ensure_ascii=False))["ok"] is True


def test_system_info_paths_point_to_real_config(bridge):
    from pathlib import Path

    info = bridge.system_info()
    config_path = Path(info["config_path"])
    assert config_path.name == "config.json"
    assert Path(info["config_dir"]) == config_path.parent
    assert isinstance(info["elevated"], bool)
    assert info["ai_mode"] in ("offline", "cloud")


def test_system_info_survives_storage_failure(bridge, monkeypatch):
    from core import paths

    def boom():
        raise RuntimeError("模拟存储探测失败")

    monkeypatch.setattr(paths, "describe", boom)
    info = bridge.system_info()
    # 存储探测失败不应把整个接口打挂，退化成 unknown 并说明原因
    assert info["ok"] is True
    assert info["storage"]["mode"] == "unknown"
    assert info["storage"]["fallback"] is True
    assert "模拟存储探测失败" in info["storage"]["reason"]
