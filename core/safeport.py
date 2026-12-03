# -*- coding: utf-8 -*-
"""为内置 HTTP 服务挑选端口。

Chromium 会拦截一批「不安全端口」并返回 ERR_UNSAFE_PORT；pywebview 的
`http_server` 默认从 1023-65535 随机取端口，命中 6665-6669（IRC）等端口时
界面会直接显示「无法访问此页面」。这里改用系统临时端口并再校验一遍黑名单。
"""
from __future__ import annotations

import socket

# Chromium net/base/port_util.cc 中列出的受限端口里，可能落在临时端口区间之外的常见项。
# 系统临时端口（Windows 49152+）通常不会命中，这里显式兜底，便于测试与提示。
BLOCKED_PORTS = frozenset({
    1, 7, 9, 11, 13, 15, 17, 19, 20, 21, 22, 23, 25, 37, 42, 43, 53, 69, 77, 79,
    87, 95, 101, 102, 103, 104, 109, 110, 111, 113, 115, 117, 119, 123, 135, 137,
    138, 139, 143, 161, 179, 389, 427, 465, 512, 513, 514, 515, 526, 530, 531,
    532, 540, 548, 554, 556, 563, 587, 601, 636, 989, 990, 993, 995, 1719, 1720,
    1723, 2049, 3659, 4045, 5060, 5061, 6000, 6566, 6665, 6666, 6667, 6668, 6669,
    6697, 10080,
})


def is_blocked(port: int) -> bool:
    return int(port) < 1024 or int(port) in BLOCKED_PORTS


def choose_port(host: str = "127.0.0.1", attempts: int = 32) -> int:
    """返回一个当前可绑定、且不会被 Chromium 拦截的本地端口。"""
    last = 0
    for _ in range(max(1, attempts)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, 0))
            except OSError:
                continue
            last = int(sock.getsockname()[1])
        if not is_blocked(last):
            return last
    if last:
        return last
    raise OSError("无法分配本地端口")
