# -*- coding: utf-8 -*-
"""局域网发现的置信度与跨网段分层（纯函数）。"""
import core.print_extra as extra


def test_confidence_arp_only_is_low():
    item = {"sources": ["ARP"], "ports": [], "print_shares": [], "source": "ARP"}
    score, evidence = extra._confidence(item)
    assert score == 5
    assert score < 40
    assert "ARP 邻居存在" in evidence


def test_confidence_share_and_raw_is_high():
    item = {
        "sources": ["ARP", "SSDP"],
        "ports": [9100, 445],
        "print_shares": ["HP404"],
        "server": "HP LaserJet MFP",
    }
    score, evidence = extra._confidence(item)
    assert score >= 70
    assert any("打印共享" in line for line in evidence)
    assert any("9100" in line for line in evidence)


def test_confidence_capped_at_100():
    item = {
        "sources": ["ARP", "SSDP"],
        "ports": [9100, 631, 445],
        "print_shares": ["A", "B"],
        "server": "IPPServer printer",
    }
    score, _ = extra._confidence(item)
    assert score == 100


def test_confidence_needs_credentials_is_evidence_not_score():
    item = {"sources": ["ARP"], "ports": [445], "print_shares": [],
            "needs_credentials": True}
    score, evidence = extra._confidence(item)
    assert score == 15
    assert any("凭据" in line for line in evidence)


def test_apply_candidate_adds_services_and_label():
    item = {"sources": ["ARP"], "ports": [9100, 631], "print_shares": []}
    out = extra._apply_candidate(item)
    assert out["services"] == ["RAW 打印", "IPP/AirPrint"]
    assert out["confidence_label"] == "中"
    assert "confidence" in out and "evidence" in out


def test_subnet_scope_same_neighbor_and_routing():
    subnets = [{"ip": "192.168.1.10", "prefix": 24}]
    assert extra._subnet_scope("192.168.1.99", subnets) == "same_subnet"
    assert extra._subnet_scope("192.168.2.99", subnets) == "neighbor_subnet"
    assert extra._subnet_scope("10.1.1.1", subnets) == "needs_routing"
    assert extra._subnet_scope("not-an-ip", subnets) == "unknown"


def test_subnet_scope_respects_prefix():
    subnets = [{"ip": "10.1.5.10", "prefix": 16}]
    assert extra._subnet_scope("10.1.99.99", subnets) == "same_subnet"
    assert extra._subnet_scope("10.2.1.1", subnets) == "needs_routing"


def test_scope_actions_same_subnet_with_9100():
    actions = extra._scope_actions("same_subnet", [9100])
    assert any("9100" in line for line in actions)
    assert not any("组网" in line for line in actions)


def test_scope_actions_same_subnet_without_ports_mentions_firewall():
    actions = extra._scope_actions("same_subnet", [])
    assert any("防火墙" in line for line in actions)


def test_scope_actions_cross_subnet_prefers_mesh():
    actions = extra._scope_actions("needs_routing", [])
    assert any("组网" in line for line in actions)