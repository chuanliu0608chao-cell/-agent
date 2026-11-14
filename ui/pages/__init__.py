# -*- coding: utf-8 -*-
"""
页面包：导出 BasePage 基类，供各页面继承
"""
from ui.components import *  # 组件库也可通过 pages 访问
from ui.theme import *       # 主题常量也可通过 pages 访问

# 基类
class BasePage:
    """所有页面的基类"""
    def __init__(self, parent, app):
        self.parent = parent
        self.app = app

    def on_show(self):
        pass

    def on_hide(self):
        pass

    def refresh(self):
        pass


# 预留：真实页面类的导入入口（M2/M3 启用）
# from .dashboard import DashboardPage
# from .diagnosis import DiagnosisPage
# from .evidence import EvidencePage
# from .repair_center import RepairCenterPage
# from .knowledge import KnowledgePage
# from .decision_tree import DecisionTreePage
# from .unc_mapping import UncMappingPage
# from .ai_analysis import AIAnalysisPage
# from .settings import SettingsPage

__all__ = ["BasePage"]