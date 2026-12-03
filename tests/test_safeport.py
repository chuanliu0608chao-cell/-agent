# -*- coding: utf-8 -*-
"""内置 HTTP 服务端口选择：避开 Chromium 的 ERR_UNSAFE_PORT。"""
import socket

import core.safeport as safeport


def test_chromium_blocked_ports_are_recognized():
    for port in (1, 21, 22, 6665, 6666, 6667, 6668, 6669, 10080):
        assert safeport.is_blocked(port), port
    assert not safeport.is_blocked(5173)
    assert not safeport.is_blocked(17801)


def test_choose_port_is_safe_and_bindable():
    port = safeport.choose_port()
    assert port >= 1024
    assert not safeport.is_blocked(port)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", port))


def test_choose_port_avoids_repeats():
    ports = {safeport.choose_port() for _ in range(5)}
    assert len(ports) >= 3
