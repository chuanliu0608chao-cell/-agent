# -*- coding: utf-8 -*-
"""无边框窗口控制：工作区最大化、还原、最小化、关闭。

用假窗口对象验证几何保存/还原逻辑，不依赖真实 GUI；work_area 可被替换。
"""
import core.desktop_window as dw


class FakeWindow:
    def __init__(self, x=100, y=80, width=1440, height=900):
        self.x = x
        self.y = y
        self.width = width
        self.height = height
        self.calls = []

    def move(self, x, y):
        self.x, self.y = x, y
        self.calls.append(("move", x, y))

    def resize(self, width, height):
        self.width, self.height = width, height
        self.calls.append(("resize", width, height))

    def minimize(self):
        self.calls.append(("minimize",))

    def destroy(self):
        self.calls.append(("destroy",))


def _area(monkeypatch, area=(0, 0, 1920, 1040)):
    monkeypatch.setattr(dw, "work_area", lambda: area)


def test_maximize_fills_work_area_and_remembers_geometry(monkeypatch):
    _area(monkeypatch)
    win = FakeWindow()
    result = dw.toggle_maximize(win)
    assert result == {"ok": True, "maximized": True}
    assert (win.x, win.y, win.width, win.height) == (0, 0, 1920, 1040)
    assert dw.is_maximized(win) is True
    # 第二次切换应该还原，且不重复最大化
    result = dw.toggle_maximize(win)
    assert result["maximized"] is False
    assert (win.x, win.y, win.width, win.height) == (100, 80, 1440, 900)
    assert dw.is_maximized(win) is False


def test_toggle_maximize_twice_returns_to_original(monkeypatch):
    _area(monkeypatch, (0, 0, 1366, 728))
    win = FakeWindow()
    dw.toggle_maximize(win)
    dw.toggle_maximize(win)
    dw.toggle_maximize(win)
    assert (win.x, win.y, win.width, win.height) == (0, 0, 1366, 728)


def test_minimize_and_close_delegate(monkeypatch):
    win = FakeWindow()
    assert dw.minimize(win) == {"ok": True}
    assert dw.close(win) == {"ok": True}
    assert ("minimize",) in win.calls
    assert ("destroy",) in win.calls


def test_none_window_is_safe():
    for func in (dw.minimize, dw.close, dw.maximize, dw.restore, dw.toggle_maximize):
        result = func(None)
        assert result["ok"] is False
        assert result.get("error")


def test_restore_without_geometry_is_noop(monkeypatch):
    _area(monkeypatch)
    win = FakeWindow()
    assert dw.restore(win) == {"ok": True, "maximized": False}
    assert win.calls == []


def test_state_reports_geometry(monkeypatch):
    _area(monkeypatch)
    win = FakeWindow()
    assert dw.state(win)["maximized"] is False
    dw.toggle_maximize(win)
    state = dw.state(win)
    assert state["maximized"] is True
    assert state["geometry"] == [100, 80, 1440, 900]