# -*- coding: utf-8 -*-
"""RPC 桥的安全边界：拒绝名单、下划线方法、token 校验。

不起真实 HTTP 服务，直接驱动 Handler.do_POST 的判定逻辑。
"""
import json
import types

import pytest

import web_api.rpc_server as rs


class FakeHandler(rs.Handler):
    """只保留 do_POST 的判定路径，send/读 body 都打桩。"""

    def __init__(self, method, args=None, token="ok", body=None):
        self.sent = []
        self.path = "/rpc"
        self.headers = {"X-Bridge-Token": token,
                        "Content-Length": str(len(body or b"{}"))}
        self._body = body if body is not None else json.dumps(
            {"method": method, "args": args or []}).encode("utf-8")
        self.rfile = types.SimpleNamespace(read=lambda n: self._body)
        self.close_connection = False

    def _send(self, code, payload):
        self.sent.append((code, payload))

    def send_response(self, *a, **k):
        pass


@pytest.fixture(autouse=True)
def fake_bridge(monkeypatch):
    """替身 Bridge：记录调用，避免真的执行系统动作。"""
    calls = []

    class FakeBridge:
        def reveal_ai_key(self):
            calls.append("reveal_ai_key")
            return {"ok": True, "api_key": "sk-secret-value"}

        def toolbox_wifi_key(self, profile=""):
            calls.append("toolbox_wifi_key")
            return {"ok": True, "key": "wifi-password"}

        def get_bootstrap(self):
            calls.append("get_bootstrap")
            return {"ok": True, "nav": []}

    # BRIDGE 在模块里只有类型注解、没有赋值，用 raising=False 直接挂上替身
    monkeypatch.setattr(rs, "BRIDGE", FakeBridge(), raising=False)
    monkeypatch.setattr(rs, "TOKEN", "ok")
    return calls


@pytest.mark.parametrize("method", sorted(rs.DENIED_METHODS))
def test_secret_methods_denied(method, fake_bridge):
    h = FakeHandler(method)
    h.do_POST()
    code, payload = h.sent[-1]
    assert code == 403
    assert payload["ok"] is False
    assert method not in fake_bridge, "被拒的方法不应被执行"


def test_ordinary_method_still_allowed(fake_bridge):
    h = FakeHandler("get_bootstrap")
    h.do_POST()
    code, payload = h.sent[-1]
    assert code == 200
    assert payload["ok"] is True
    assert fake_bridge == ["get_bootstrap"]


@pytest.mark.parametrize("method", ["_agent_instance", "__class__", "get bootstrap"])
def test_private_and_malformed_methods_rejected(method, fake_bridge):
    h = FakeHandler(method)
    h.do_POST()
    assert h.sent[-1][0] == 400
    assert not fake_bridge


def test_wrong_token_rejected(fake_bridge):
    h = FakeHandler("get_bootstrap", token="bad")
    h.do_POST()
    assert h.sent[-1][0] == 403
    assert not fake_bridge


def test_deny_list_covers_known_secret_returners():
    """拒绝名单必须包含两个返回明文凭据的接口。"""
    assert "reveal_ai_key" in rs.DENIED_METHODS
    assert "toolbox_wifi_key" in rs.DENIED_METHODS
