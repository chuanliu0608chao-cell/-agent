# -*- coding: utf-8 -*-
"""远程服务管理：查看、启停、重启服务。"""
from __future__ import annotations

import json
from typing import Any, Dict, List

from core.remote_core import run_remote_ps, run_service_list, check_host


def list_services(host: str, user: str, password: str,
                  port: int = 5985) -> Dict[str, Any]:
    return run_service_list(host, user, password, port)


def start_service(host: str, user: str, password: str,
                  service_name: str, port: int = 5985) -> Dict[str, Any]:
    cmd = f'Start-Service -Name "{service_name}" -ErrorAction Stop; "started {service_name}"'
    return run_remote_ps(host, user, password, cmd, port)


def stop_service(host: str, user: str, password: str,
                 service_name: str, port: int = 5985) -> Dict[str, Any]:
    cmd = f'Stop-Service -Name "{service_name}" -Force -ErrorAction Stop; "stopped {service_name}"'
    return run_remote_ps(host, user, password, cmd, port)


def restart_service(host: str, user: str, password: str,
                    service_name: str, port: int = 5985) -> Dict[str, Any]:
    cmd = f'Restart-Service -Name "{service_name}" -Force -ErrorAction Stop; "restarted {service_name}"'
    return run_remote_ps(host, user, password, cmd, port)


def set_service_startup(host: str, user: str, password: str,
                        service_name: str, mode: str,
                        port: int = 5985) -> Dict[str, Any]:
    cmd = f'Set-Service -Name "{service_name}" -StartupType {mode} -ErrorAction Stop; "set {mode}"'
    return run_remote_ps(host, user, password, cmd, port)


def list_processes(host: str, user: str, password: str,
                   port: int = 5985) -> Dict[str, Any]:
    return run_process_list(host, user, password, port)


def kill_process(host: str, user: str, password: str,
                 pid: int, port: int = 5985) -> Dict[str, Any]:
    cmd = f'Stop-Process -Id {pid} -Force -ErrorAction Stop; "killed {pid}"'
    return run_remote_ps(host, user, password, cmd, port)


def disk_health(host: str, user: str, password: str,
                port: int = 5985) -> Dict[str, Any]:
    return run_disk_health(host, user, password, port)


def net_test(host: str, user: str, password: str,
             targets: List[str], port: int = 5985) -> Dict[str, Any]:
    return run_net_test(host, user, password, targets, port)