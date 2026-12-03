# -*- coding: utf-8 -*-
"""自学习引擎测试：候选聚类、白名单校验、采纳、自动迭代、版本回滚与导入。"""
import pytest

from core import experience, learning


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
    monkeypatch.setattr(learning, "_config", lambda: {
        "min_support": 2, "min_success": 0.6, "auto_adopt": True,
        "auto_confidence": 0.3, "auto_disable": True,
    })
    yield tmp_path


LAYERS = [{"name": "A-设备与驱动", "verdict": "FAIL", "detail": "驱动服务未启动"}]


def _seed(count=2, action_id="restart_spooler", status="resolved"):
    cases = []
    for index in range(count):
        cases.append(experience.record_case({
            "symptom": "驱动服务未启动 {}".format(index),
            "error_code": "0x00000bbb",
            "printer": {"name": "前台打印机", "model": "HP M427fdw"},
            "layers": LAYERS,
            "root_cause": "Print Spooler 被第三方驱动拖死",
            "resolution_note": "重启打印服务并隔离驱动",
            "status": status,
            "dedupe": False,
            "actions": [{"id": action_id, "name": "重启打印服务",
                         "ok": status == "resolved", "state": "pass"}],
        }))
    return cases


def test_candidate_requires_min_support():
    _seed(count=1)
    assert learning.propose_rules(min_support=2, min_success_rate=0.0) == []
    _seed(count=1)
    candidates = learning.propose_rules(min_support=2, min_success_rate=0.0)
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["id"].startswith("learn_")
    assert candidate["support"] == 2
    assert candidate["success_rate"] == 1.0
    assert candidate["status"] == "new"


def test_candidate_rejects_unresolved_samples():
    _seed(count=3, status="open")
    assert learning.propose_rules(min_support=1, min_success_rate=0.0) == []


def test_candidate_ignores_cases_without_failure_evidence():
    for index in range(3):
        experience.record_case({
            "symptom": "随手记一笔 {}".format(index),
            "root_cause": "说不清",
            "status": "resolved",
            "dedupe": False,
            "layers": [],
        })
    assert learning.propose_rules(min_support=2, min_success_rate=0.0) == []


def test_candidate_groups_same_fault_across_models():
    for index, model in enumerate(("HP M427fdw", "Canon iR2625")):
        experience.record_case({
            "symptom": "共享打印机无法连接 {}".format(index),
            "error_code": "0x0000011b",
            "printer": {"model": model},
            "layers": LAYERS,
            "root_cause": "RPC over TCP 未启用",
            "status": "resolved",
            "dedupe": False,
        })
    candidates = learning.propose_rules(min_support=2, min_success_rate=0.0)
    assert len(candidates) == 1
    assert candidates[0]["support"] == 2


def test_candidate_drops_non_whitelisted_action():
    _seed(count=2, action_id="not_a_real_action_id")
    candidate = learning.propose_rules(min_support=2, min_success_rate=0.0)[0]
    assert candidate["action_id"] == ""
    assert "白名单" in candidate["action"] or "人工处置" in candidate["action"]


def test_candidate_keeps_whitelisted_action():
    _seed(count=2, action_id="restart_spooler")
    candidate = learning.propose_rules(min_support=2, min_success_rate=0.0)[0]
    assert candidate["action_id"] == "restart_spooler"
    # 动作描述取自白名单，而不是案例里可能被篡改的name
    assert "Print Spooler" in candidate["action"]


def test_min_success_rate_filter():
    _seed(count=2, status="partial")
    # partial 只算 0.5 成功率，阈值 0.6 时不应产出
    assert learning.propose_rules(min_support=2, min_success_rate=0.6) == []
    assert learning.propose_rules(min_support=2, min_success_rate=0.5)


def test_adopt_rule_writes_state_and_bumps_version():
    _seed(count=2)
    candidate = learning.propose_rules(min_support=2, min_success_rate=0.0)[0]
    result = learning.adopt_rule(candidate)
    assert result["ok"] is True
    assert result["version"] >= 1

    state = learning.list_rules()
    assert state["version"] == result["version"]
    assert len(state["rules"]) == 1
    rule = state["rules"][0]
    assert rule["enabled"] is True
    assert rule["adopted_at"]


def test_adopt_rule_sanitizes_forged_action_id():
    forged = {
        "id": "learn_forged", "code": "伪造规则", "action_id": "evil_action",
        "action": "执行任意命令", "confidence": 0.9, "support": 5,
    }
    result = learning.adopt_rule(forged)
    assert result["ok"] is True
    assert result["rule"]["action_id"] == ""
    assert "白名单" in result["rule"]["action"]


def test_adopt_rule_requires_id():
    assert learning.adopt_rule({})["ok"] is False


def test_evolve_auto_adopts_high_confidence():
    _seed(count=2)
    result = learning.evolve("test")
    assert result["ok"] is True
    assert result["adopted"] == 1
    assert result["changed"] is True
    rules = learning.list_rules()["rules"]
    assert len(rules) == 1


def test_evolve_is_idempotent_when_second_run_today():
    """同一天第二次迭代不应把刚采纳的规则按天衰减掉。"""
    _seed(count=2)
    first = learning.evolve("test")
    second = learning.evolve("test")
    assert second["changed"] is False
    rules = learning.list_rules()["rules"]
    assert rules[0]["support"] == 2
    assert first["version"] == second["version"]


def test_evolve_disables_low_success_rules():
    _seed(count=3, status="partial")
    candidate = learning.propose_rules(min_support=3, min_success_rate=0.4)[0]
    candidate["support"] = 3
    learning.adopt_rule(candidate)
    result = learning.evolve("test")
    assert result["ok"] is True
    rule = learning.list_rules()["rules"][0]
    assert rule["success_rate"] == 0.5


def test_toggle_and_delete_rule():
    _seed(count=2)
    learning.adopt_rule(learning.propose_rules(min_support=2, min_success_rate=0.0)[0])
    rule_id = learning.list_rules()["rules"][0]["id"]

    assert learning.set_rule_enabled(rule_id, False)["ok"] is True
    assert learning.list_rules()["rules"][0]["enabled"] is False
    assert learning.set_rule_enabled("missing", True)["ok"] is False

    assert learning.delete_rule(rule_id)["ok"] is True
    assert learning.list_rules()["rules"] == []
    assert learning.delete_rule(rule_id)["ok"] is False


def test_learned_entries_only_exposes_enabled_rules():
    _seed(count=2)
    learning.adopt_rule(learning.propose_rules(min_support=2, min_success_rate=0.0)[0])
    entries = learning.learned_entries()
    assert len(entries) == 1
    assert entries[0]["_learned"] is True
    assert entries[0]["action_id"] == "restart_spooler"

    rule_id = learning.list_rules()["rules"][0]["id"]
    learning.set_rule_enabled(rule_id, False)
    assert learning.learned_entries() == []


def test_learned_entries_are_searchable_by_knowledge():
    from core.knowledge import ALL_KB, search_entries

    _seed(count=2)
    learning.adopt_rule(learning.propose_rules(min_support=2, min_success_rate=0.0)[0])
    merged = list(ALL_KB) + learning.learned_entries()
    code = learning.learned_entries()[0]["code"]
    hits = search_entries(code, merged)
    assert any(item.get("_learned") for item in hits)


def test_versions_and_rollback():
    _seed(count=2)
    learning.adopt_rule(learning.propose_rules(min_support=2, min_success_rate=0.0)[0])
    version_after_adopt = learning.list_rules()["version"]

    rule_id = learning.list_rules()["rules"][0]["id"]
    learning.delete_rule(rule_id)
    assert learning.list_rules()["rules"] == []

    history = learning.versions()
    assert history[0]["current"] is True
    assert any(item["version"] == version_after_adopt for item in history)

    result = learning.rollback(version_after_adopt)
    assert result["ok"] is True
    assert result["rolled_back_to"] == version_after_adopt
    assert len(learning.list_rules()["rules"]) == 1

    assert learning.rollback(99999)["ok"] is False
    assert learning.rollback("abc")["ok"] is False


def test_import_rules_sanitizes_action_and_skips_older():
    result = learning.import_rules([
        {"id": "learn_imported", "code": "导入规则", "action_id": "evil", "updated_at": "2026-01-01 00:00:00"},
        {"id": "learn_imported", "code": "旧副本", "updated_at": "2025-01-01 00:00:00"},
        {"code": "缺少 id"},
        "not-a-dict",
    ])
    assert result["ok"] is True
    assert result["imported"] == 1
    rules = learning.list_rules()["rules"]
    assert len(rules) == 1
    assert rules[0]["action_id"] == ""
    assert rules[0]["code"] == "导入规则"


def test_import_rules_accepts_non_list():
    assert learning.import_rules(None) == {"ok": True, "imported": 0}


def test_stats_shape():
    _seed(count=2)
    learning.adopt_rule(learning.propose_rules(min_support=2, min_success_rate=0.0)[0])
    info = learning.stats()
    assert info["total"] == 1
    assert info["enabled"] == 1
    assert info["executable"] == 1
    assert 0.0 <= info["avg_confidence"] <= 1.0


def test_rule_normalization_tolerates_bad_numbers():
    rule = learning._normalize_rule({
        "id": "x", "confidence": "n/a", "support": "abc",
        "success": None, "success_rate": "bad", "aliases": "not-a-list",
    })
    assert rule["confidence"] == 0.0
    assert rule["support"] == 0
    assert rule["success_rate"] == 0.0
    assert rule["aliases"] == ["not-a-list"]  # 字符串按单个别名处理，不会被逐字拆开
