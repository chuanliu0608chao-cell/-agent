# -*- coding: utf-8 -*-
"""秀才 USB 打印服务器：DConfig.ini 端口/开关解析，替代硬编码 9100/1314。"""
import core.print_studio as ps


def _prepare(tmp_path, monkeypatch, ini_text=None, encoding="gbk"):
    exe = tmp_path / "秀才USB打印服务器.exe"
    exe.write_bytes(b"MZ")
    if ini_text is not None:
        (tmp_path / "DConfig.ini").write_text(ini_text, encoding=encoding)
    monkeypatch.setattr(ps, "xiucai_path", lambda: str(exe))
    return exe


def test_reads_ports_and_switches_from_gbk_ini(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch,
             "[打印服务器设置]\n端口=9200\n启动服务=0\n"
             "[文件服务器设置]\n网站端口=1414\n启动服务=1\n")
    ini = ps._xiucai_ini()
    assert ini["print_port"] == 9200
    assert ini["file_port"] == 1414
    assert ini["print_enabled"] is False
    assert ini["file_enabled"] is True
    assert ini["config_ok"] is True
    assert ini["config_path"].endswith("DConfig.ini")


def test_missing_ini_falls_back_to_defaults(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch, None)
    ini = ps._xiucai_ini()
    assert ini["print_port"] == ps.XIUCAI_PRINT_PORT
    assert ini["file_port"] == ps.XIUCAI_FILE_PORT
    assert ini["print_enabled"] is True
    assert ini["file_enabled"] is False
    assert ini["config_ok"] is False


def test_invalid_port_falls_back_to_default(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch,
             "[打印服务器设置]\n端口=70000\n启动服务=1\n"
             "[文件服务器设置]\n网站端口=abc\n启动服务=0\n")
    ini = ps._xiucai_ini()
    assert ini["print_port"] == ps.XIUCAI_PRINT_PORT
    assert ini["file_port"] == ps.XIUCAI_FILE_PORT


def test_utf8_ini_is_accepted(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch,
             "[打印服务器设置]\n端口=9300\n启动服务=1\n", encoding="utf-8-sig")
    assert ps._xiucai_ini()["print_port"] == 9300


def test_status_probes_configured_ports(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch,
             "[打印服务器设置]\n端口=9200\n启动服务=0\n"
             "[文件服务器设置]\n网站端口=1414\n启动服务=1\n")
    probed = []
    monkeypatch.setattr(ps, "_port_open",
                        lambda port, timeout=0.15: probed.append(port) or False)
    status = ps.xiucai_status()
    assert probed == [9200, 1414]
    assert status["print_port"] is False
    assert status["file_port"] is False
    assert status["print_port_number"] == 9200
    assert status["file_port_number"] == 1414
    assert status["print_service_enabled"] is False
    assert status["file_service_enabled"] is True
    assert status["exists"] is True