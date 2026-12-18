# -*- coding: utf-8 -*-
"""加载层对 .pyc 落后于源码的两处覆盖的测试。

``run_diagnosis`` 与 ``get_theme`` 在字节码里已有实现，``_bind_bytecode_gaps``
不会覆盖它们，所以必须跑 ``web_api.bridge.Bridge``（加载层），
跑 ``_bridge_impl`` 会测到旧字节码、给出假绿。

用桩件替掉采集与配置，不碰真实系统状态。
"""
import pytest

from web_api.bridge import Bridge
import web_api.bridge as wb


class _Layer:
    """够 rank_root_causes 用的最小 Finding 替身。"""

    def __init__(self, id, name, verdict, detail=""):
        self.id = id
        self.name = name
        self.verdict = verdict
        self.detail = detail
        self.evidence_ids = []


class _Data:
    def __init__(self, layers):
        self.layers = layers


@pytest.fixture()
def bridge():
    return Bridge()


@pytest.fixture(autouse=True)
def isolate_history(tmp_path, monkeypatch):
    """诊断历史写入临时目录。

    ``data/diagnosis_history.json`` 是入库文件，测试里跑一次真实的
    ``save_and_diff`` 就会把仓库工作区弄脏——这个隔离必须默认开着。
    """
    import core.diagnosis_history as dh
    monkeypatch.setattr(dh, "_HIST", tmp_path / "diagnosis_history.json")


def _stub_diagnosis(monkeypatch, layers, record_changes):
    """让 super().run_diagnosis() 返回字节码版的结构，并把 layers 落到 _last_data。"""
    calls = {"history": []}

    def fake(self, role="unknown", target=""):
        self._last_data = _Data(layers)
        return {
            "ok": True, "timestamp": "2026-12-16 10:00:00", "role": role,
            "overall": "FAIL",
            "counts": {"PASS": 0, "WARN": 1, "FAIL": 1, "UNKNOWN": 0},
            "layers": [{"name": l.name, "verdict": l.verdict, "detail": l.detail}
                       for l in layers],
            "steps": [], "summary": {}, "elapsed_ms": 1,
        }

    monkeypatch.setattr(wb._BaseBridge, "run_diagnosis", fake)

    class _DH:
        @staticmethod
        def save_and_diff(record):
            calls["history"].append(record)
            return record_changes

    import core.diagnosis_history as dh
    monkeypatch.setattr(dh, "save_and_diff", _DH.save_and_diff)
    return calls


# ── run_diagnosis：补回 root_causes / changes ──────────────

def test_run_diagnosis_adds_root_causes(monkeypatch, bridge):
    layers = [
        _Layer("printers", "4. 打印机", "WARN", "有一台脱机"),
        _Layer("spooler", "1. Spooler", "FAIL", "服务未运行"),
    ]
    _stub_diagnosis(monkeypatch, layers, [])
    result = bridge.run_diagnosis()

    assert result["ok"] is True
    assert "root_causes" in result, "字节码版缺的字段必须补上"
    # 因果优先级：上游的 spooler 排在 printers 前面
    assert [r["id"] for r in result["root_causes"]] == ["spooler", "printers"]


def test_run_diagnosis_adds_changes(monkeypatch, bridge):
    layers = [_Layer("spooler", "1. Spooler", "FAIL", "服务未运行")]
    calls = _stub_diagnosis(monkeypatch, layers,
                            [{"layer": "1. Spooler", "type": "变化",
                              "from": "PASS", "to": "FAIL"}])
    result = bridge.run_diagnosis()

    assert result["changes"] == [{"layer": "1. Spooler", "type": "变化",
                                  "from": "PASS", "to": "FAIL"}]
    # 历史里存的是精简记录，不是整个返回值
    assert len(calls["history"]) == 1
    assert set(calls["history"][0]) == {"timestamp", "overall", "counts", "layers"}


def test_run_diagnosis_keeps_existing_fields(monkeypatch, bridge):
    """覆盖不能吞掉字节码已经返回的字段。"""
    layers = [_Layer("spooler", "1. Spooler", "FAIL", "服务未运行")]
    _stub_diagnosis(monkeypatch, layers, [])
    result = bridge.run_diagnosis(role="printer_host", target="PC01")

    for key in ("timestamp", "role", "overall", "counts", "layers", "steps",
                "summary", "elapsed_ms"):
        assert key in result, key
    assert result["role"] == "printer_host"


def test_run_diagnosis_passes_through_failure(monkeypatch, bridge):
    """采集失败时原样返回，不补字段、不写历史。"""
    def fake(self, role="unknown", target=""):
        return {"ok": False, "error": "诊断失败：采集异常", "elapsed_ms": 3}

    monkeypatch.setattr(wb._BaseBridge, "run_diagnosis", fake)
    result = bridge.run_diagnosis()

    assert result["ok"] is False
    assert "root_causes" not in result
    assert "changes" not in result


def test_run_diagnosis_survives_missing_last_data(monkeypatch, bridge):
    """字节码没往 _last_data 写东西时不能抛异常——补字段是锦上添花。

    历史是空的（隔离到临时目录），所以 changes 应当是空列表。
    """
    def fake(self, role="unknown", target=""):
        return {"ok": True, "layers": [], "counts": {}, "overall": "PASS"}

    monkeypatch.setattr(wb._BaseBridge, "run_diagnosis", fake)
    result = bridge.run_diagnosis()

    assert result["ok"] is True
    assert result["root_causes"] == []
    assert result["changes"] == []


def test_run_diagnosis_yields_when_bytecode_caught_up(monkeypatch, bridge):
    """字节码将来重编后自动让路：不重复算、不重复写历史。"""
    def fake(self, role="unknown", target=""):
        self._last_data = _Data([_Layer("spooler", "1. Spooler", "FAIL", "")])
        return {"ok": True, "root_causes": [{"id": "from-pyc"}],
                "changes": [{"layer": "x"}], "overall": "FAIL"}

    monkeypatch.setattr(wb._BaseBridge, "run_diagnosis", fake)
    result = bridge.run_diagnosis()

    assert result["root_causes"] == [{"id": "from-pyc"}]
    assert result["changes"] == [{"layer": "x"}]


# ── get_theme：配置缺键时不回落字节码的 "midnight" ────────

def test_get_theme_returns_stored_value(monkeypatch, bridge):
    """显式存过的值原样返回，不做归一化。"""
    monkeypatch.setattr(wb.app_config, "load_config",
                        lambda: {"ui": {"theme": "midnight"}})
    assert bridge.get_theme() == {"ok": True, "theme": "midnight"}


def test_get_theme_missing_key_falls_back_to_default_config(monkeypatch, bridge):
    """配置缺 ui.theme 时回落 DEFAULT_CONFIG 的 light，不走字节码的 "midnight"。"""
    monkeypatch.setattr(wb.app_config, "load_config", lambda: {})
    result = bridge.get_theme()

    assert result["ok"] is True
    assert result["theme"] == "light"
    assert result["theme"] != "midnight", "字节码的回落值渲染不了，必须挡住"


def test_get_theme_empty_value_falls_back(monkeypatch, bridge):
    """空串等同没配。"""
    monkeypatch.setattr(wb.app_config, "load_config",
                        lambda: {"ui": {"theme": ""}})
    assert bridge.get_theme()["theme"] == "light"


def test_get_theme_does_not_emit_dopamine(monkeypatch, bridge):
    """源码的 DEFAULT_THEME="dopamine" 在这个构建里用不了。

    字节码的 set_theme 只认 ('midnight','graphite','light')，前端也只按
    ``theme === 'dark'`` 切 .dark class——照抄源码会造出一个既存不进去、
    又渲染不出来的值。
    """
    monkeypatch.setattr(wb.app_config, "load_config", lambda: {})
    allowed = set(getattr(wb._module, "THEMES", ()) or ())
    theme = bridge.get_theme()["theme"]

    assert theme in allowed, "{} 不在 set_theme 允许的集合里".format(theme)
    assert theme != "dopamine"


# ── 两处覆盖确实在加载层生效 ──────────────────────────────

def test_overrides_live_on_loader_class():
    """覆盖必须在加载层；定义在 _bridge_impl.py 里不生效。"""
    assert "run_diagnosis" in vars(Bridge)
    assert "get_theme" in vars(Bridge)
    # 加载层仍然继承字节码实现
    assert Bridge.run_diagnosis is not wb._BaseBridge.run_diagnosis
    assert Bridge.get_theme is not wb._BaseBridge.get_theme
