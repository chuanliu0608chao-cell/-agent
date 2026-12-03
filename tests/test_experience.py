# -*- coding: utf-8 -*-
"""经验库测试：案例归一化、签名、去重合并、动作附加、检索排序与导入导出。"""
import json

import pytest

from core import experience


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    """把经验库与学习目录都指向临时目录，避免污染真实用户数据。"""
    from core import learning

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


LAYERS_FAIL = [
    {"name": "A-设备与驱动", "verdict": "FAIL", "detail": "驱动未安装"},
    {"name": "D-共享链路", "verdict": "PASS", "detail": "正常"},
]


def _case(**kwargs):
    payload = {
        "symptom": "共享打印机无法连接",
        "error_code": "0x0000011b",
        "printer": {"name": "前台打印机", "model": "HP M427fdw"},
        "layers": LAYERS_FAIL,
        "root_cause": "客户端缺少 RPC 补丁",
        "resolution_note": "补丁并重启打印服务",
        "status": "resolved",
    }
    payload.update(kwargs)
    return payload


def test_normalize_layers_filters_empty_and_caps():
    rows = experience.normalize_layers([
        {"name": "A", "verdict": "fail", "detail": "x"},
        {"name": "", "verdict": "PASS"},
        "B",
        {"name": "C", "verdict": "", "detail": "y"},
    ])
    assert rows[0] == {"name": "A", "verdict": "FAIL", "detail": "x"}
    assert rows[1]["name"] == "B" and rows[1]["verdict"] == "UNKNOWN"
    assert rows[2]["verdict"] == "UNKNOWN"
    assert experience.normalize_layers("not-a-list") == []


def test_signature_stable_and_model_insensitive():
    a = experience.signature_for(LAYERS_FAIL, "0x0000011b", {"model": "HP M427fdw"})
    b = experience.signature_for(LAYERS_FAIL, "0000011B", {"model": "hp m427fdw printer"})
    assert a == b
    assert a != experience.signature_for(LAYERS_FAIL, "0x00000709", {"model": "HP M427fdw"})
    # 是否填写型号不能改变故障身份，否则自动诊断案例与人工案例永远聚不到一起
    assert a == experience.signature_for(LAYERS_FAIL, "0x0000011b")
    assert a == experience.signature_for(LAYERS_FAIL, "0x0000011b", "Canon iR2625")


def test_signature_ignores_passing_layers():
    other = [{"name": "D-共享链路", "verdict": "PASS", "detail": "正常"}]
    assert experience.signature_for(LAYERS_FAIL, "0x0000011b") == \
        experience.signature_for(LAYERS_FAIL + other, "0x0000011b")
    assert experience.signature_for([], "") == experience.signature_for([], "", "HP")


def test_record_case_and_get_case():
    case = experience.record_case(_case())
    assert case["id"].startswith("case_")
    assert case["status"] == "resolved"
    assert case["printer"]["model"] == "HP M427fdw"
    assert case["verified"] is True
    assert 0.0 <= case["confidence"] <= 1.0

    loaded = experience.get_case(case["id"])
    assert loaded is not None and loaded["id"] == case["id"]


def test_auto_dedupe_merges_open_cases_of_same_signature():
    first = experience.record_case(_case(status="open", source="diagnosis", symptom="第一次诊断"))
    second = experience.record_case(_case(status="open", source="diagnosis", symptom="第二次诊断"))
    assert second["id"] == first["id"]
    assert second.get("_deduped") is True
    assert second["hits"] == 1
    assert experience.list_cases()["total"] == 1


def test_dedupe_can_be_disabled():
    experience.record_case(_case(status="open"))
    experience.record_case(_case(status="open", dedupe=False))
    assert experience.list_cases()["total"] == 2


def test_update_case_marks_verified_and_refreshes_confidence():
    case = experience.record_case(_case(status="open"))
    updated = experience.update_case(case["id"], {
        "status": "resolved",
        "root_cause": "端口监视器损坏",
        "resolution_note": "重建端口",
    })
    assert updated["status"] == "resolved"
    assert updated["verified"] is True
    assert updated["root_cause"] == "端口监视器损坏"


def test_update_case_ignores_unknown_fields():
    case = experience.record_case(_case())
    updated = experience.update_case(case["id"], {"hits": 999, "signature": "hacked"})
    assert updated["hits"] == case["hits"]
    assert updated["signature"] == case["signature"]


def test_feedback_and_stats():
    case = experience.record_case(_case())
    experience.feedback_case(case["id"], True)
    experience.feedback_case(case["id"], False)
    reloaded = experience.get_case(case["id"])
    assert reloaded["helpful"] == 1 and reloaded["not_helpful"] == 1

    info = experience.stats()
    assert info["total"] == 1
    assert info["counts"]["resolved"] == 1
    assert info["success_rate"] == 1.0


def test_attach_action_appends_once_per_minute():
    case = experience.record_case(_case())
    action = {"id": "restart_spooler", "name": "重启打印服务", "ok": True, "state": "pass"}
    first = experience.attach_action(case["id"], action)
    assert len(first["actions"]) == 1
    second = experience.attach_action(case["id"], dict(action))
    assert len(second["actions"]) == 1


def test_suggest_cases_ranks_matching_signature():
    matched = experience.record_case(_case())
    experience.record_case(_case(error_code="0x00000709", layers=[
        {"name": "G-权限与策略", "verdict": "FAIL", "detail": "策略拦截"}],
        symptom="默认打印机被策略改回", root_cause="GPO 覆盖"))
    rows = experience.suggest_cases(LAYERS_FAIL, "0x0000011b", {"model": "HP M427fdw"})
    assert rows
    assert rows[0]["id"] == matched["id"]
    assert "故障签名完全一致" in rows[0]["_reasons"]
    assert rows[0]["_score"] > 0


def test_suggest_cases_skips_open_by_default():
    experience.record_case(_case(status="open"))
    assert experience.suggest_cases(LAYERS_FAIL, "0x0000011b") == []
    assert experience.suggest_cases(LAYERS_FAIL, "0x0000011b", include_open=True)


def test_suggest_actions_aggregates_success():
    case = experience.record_case(_case())
    experience.attach_action(case["id"], {
        "id": "restart_spooler", "name": "重启打印服务", "ok": True, "state": "pass"})
    rows = experience.suggest_actions(LAYERS_FAIL, "0x0000011b")
    assert rows[0]["id"] == "restart_spooler"
    assert rows[0]["used"] == 1 and rows[0]["rate"] == 1.0


def test_list_cases_filters_status_and_query():
    experience.record_case(_case())
    experience.record_case(_case(status="unresolved", symptom="扫描仪不出纸", dedupe=False))
    assert experience.list_cases(status="resolved")["total"] == 1
    assert experience.list_cases(query="扫描仪")["total"] == 1
    assert experience.list_cases(limit=1)["limit"] == 1


def test_delete_case():
    case = experience.record_case(_case())
    assert experience.delete_case(case["id"]) is True
    assert experience.delete_case(case["id"]) is False
    assert experience.get_case(case["id"]) is None


def test_export_and_import_pack(tmp_path):
    case = experience.record_case(_case())
    pack = experience.export_pack(include_open=True)
    assert pack["ok"] is True
    payload = json.loads((tmp_path / "experience" / "exports" / pack["path"].split("\\")[-1])
                         .read_text(encoding="utf-8"))
    assert payload["format"] == "printer-agent-experience"
    assert payload["cases"][0]["id"] == case["id"]

    experience.delete_case(case["id"])
    result = experience.import_pack(pack["path"])
    assert result["ok"] is True
    assert result["added"] == 1
    assert experience.get_case(case["id"]) is not None


def test_import_pack_rejects_foreign_file(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('{"format": "other"}', encoding="utf-8")
    assert experience.import_pack(str(bad))["ok"] is False
    assert experience.import_pack(str(tmp_path / "missing.json"))["ok"] is False


def test_draft_from_diagnosis_builds_open_case():
    draft = experience.draft_from_diagnosis({
        "timestamp": "2026-11-17 10:00:00",
        "overall": "FAIL",
        "layers": LAYERS_FAIL,
        "printer": {"name": "前台打印机"},
        "summary": {"printers": 2, "drivers": 3, "ports": 2, "jobs": 1},
    })
    assert draft["status"] == "open"
    assert draft["source"] == "diagnosis"
    assert "A-设备与驱动" in draft["symptom"]
    assert "2 台" in draft["notes"]


def test_stats_tolerates_corrupt_jsonl():
    path = experience.CASES_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"id": "x", "status": "resolved"}\nnot-json\n', encoding="utf-8")
    info = experience.stats()
    assert info["total"] == 1
