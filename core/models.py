# -*- coding: utf-8 -*-
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

# ------------------------------------------------------------------ 判定常量
# 诊断结论（Finding）verdict 全链路统一取值：分析器、决策树、pyc 线格式、前端共用。
FINDING_VERDICTS = ("PASS", "WARN", "FAIL", "UNKNOWN", "INFO")
VERDICT_PASS, VERDICT_WARN, VERDICT_FAIL, VERDICT_UNKNOWN, VERDICT_INFO = FINDING_VERDICTS


@dataclass
class Evidence:
    """采集证据：id 与前端层字段路径一致（如 spooler.status），供 Finding.evidence_ids 引用。"""

    id: str
    layer: str
    source: str
    value: Any
    status: str = "ok"
    sensitive: bool = False

    def to_dict(self):
        return asdict(self)


@dataclass
class FindingSuggestion:
    """修复建议：core/decision_tree 生成，pyc 挂到每层 finding.suggestion。"""

    step: str
    verdict: str = "INFO"
    layer: str = ""
    action_id: Optional[str] = None
    action_name: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass
class Finding:
    """诊断发现（Finding）规范模型 —— 全链路唯一的“发现”单元。

    name —— 层级名（与 pyc run_diagnosis 线格式的 'name' 字段一致）
    verdict —— FINDING_VERDICTS 之一
    detail —— 中文结论
    evidence_ids —— 关联的 Evidence.id 列表（collectors 产出，analyzers 回填）
    suggestion —— 修复建议（decision_tree 生成）
    id —— 稳定标识（默认取层键，如 spooler / network）
    """

    name: str
    verdict: str
    detail: str
    evidence_ids: List[str] = field(default_factory=list)
    suggestion: Optional[FindingSuggestion] = None
    id: str = ""

    def to_dict(self):
        return asdict(self)


# 向后兼容：旧名 LayerResult 等价于 Finding
LayerResult = Finding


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
