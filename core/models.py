# -*- coding: utf-8 -*-
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


@dataclass
class Evidence:
    id: str
    layer: str
    source: str
    value: Any
    status: str = "ok"
    sensitive: bool = False

    def to_dict(self):
        return asdict(self)


@dataclass
class LayerResult:
    name: str
    verdict: str
    detail: str
    key: str = ""
    evidence_ids: List[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


@dataclass
class DiagnosisData:
    timestamp: str = ""
    role: str = "unknown"
    system: Dict = field(default_factory=dict)
    spooler: Dict = field(default_factory=dict)
    printers: List[Dict] = field(default_factory=list)
    drivers: List[Dict] = field(default_factory=list)
    ports: List[Dict] = field(default_factory=list)
    jobs: List[Dict] = field(default_factory=list)
    network: Dict = field(default_factory=dict)
    firewall: Dict = field(default_factory=dict)
    discovery: Dict = field(default_factory=dict)
    registry: Dict = field(default_factory=dict)
    smb: Dict = field(default_factory=dict)
    events: List[Dict] = field(default_factory=list)
    target_probe: Optional[Dict] = None
    layers: List[LayerResult] = field(default_factory=list)
    evidence: List[Evidence] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)
