# -*- coding: utf-8 -*-
"""主标签宿主页：把 11 个旧页面收敛成 5 个主标签。

设计：
- 每个宿主页（SectionPage）自带「标题 + 子页签栏 + 滚动区」；
- 旧页面以 embedded 形态画进宿主滚动区，能力与交互原样保留，不丢失；
- 子页签实例创建后保留（切走 pack_forget，切回 pack），会话状态不丢；
- 旧 key 的跨页跳转（navigate("evidence") 等）由 MainWindow.Legacy 映射兜底，
  代码里对旧 key 的调用无需逐个修改。
"""
import ui.pages.dashboard as dashboard
import ui.pages.diagnosis as diagnosis
import ui.pages.evidence as evidence
import ui.pages.repair as repair
import ui.pages.toolbox as toolbox
import ui.pages.snapshots as snapshots
import ui.pages.knowledge as knowledge
import ui.pages.decision as decision
import ui.pages.unc as unc
import ui.pages.ai_analysis as ai_analysis
import ui.pages.settings as settings

from ui.pages.base import SectionPage


class DiagnoseSection(SectionPage):
    key = "diagnose"
    title = "诊断"
    subtitle = "本机状态总览 · 一键诊断与修复 · 证据与前后对比"

    def __init__(self, parent, app):
        super().__init__(parent, app, [
            ("overview", "总览", dashboard.DashboardPage),
            ("diagnosis", "诊断", diagnosis.DiagnosisPage),
            ("evidence", "证据", evidence.EvidencePage),
        ])


class RepairSection(SectionPage):
    key = "repair"
    title = "智能修复"
    subtitle = "白名单动作 · 一键计划 · 快照回滚"

    def __init__(self, parent, app):
        super().__init__(parent, app, [
            ("center", "修复中心", repair.RepairPage),
            ("snapshots", "快照", snapshots.SnapshotPage),
        ])


class ToolboxSection(SectionPage):
    key = "toolbox"
    title = "工具箱"
    subtitle = "Spooler / 打印机 / 驱动 / 网络与 IP · 共享映射"

    def __init__(self, parent, app):
        super().__init__(parent, app, [
            ("toolbox", "工具箱", toolbox.ToolboxPage),
            ("unc", "共享映射", unc.UncPage),
        ])


class KnowledgeSection(SectionPage):
    key = "knowledge"
    title = "知识库"
    subtitle = "错误码速查 · 排障决策树 · AI 根因分析"

    def __init__(self, parent, app):
        super().__init__(parent, app, [
            ("knowledge", "错误码", knowledge.KnowledgePage),
            ("decision", "决策树", decision.DecisionPage),
            ("ai", "AI 分析", ai_analysis.AiPage),
        ])


class SettingsSection(SectionPage):
    key = "settings"
    title = "设置"
    subtitle = "AI 引擎 · 界面主题 · 本地配置"

    def __init__(self, parent, app):
        super().__init__(parent, app, [
            ("settings", "系统设置", settings.SettingsPage),
        ])
