# -*- coding: utf-8 -*-
"""
统一主题入口：封装 themes.COLORS 与 effects，提供应用级样式注册与色彩访问
"""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk
from typing import Dict, Any

# 复用现有科幻主题配色
from ui.themes import COLORS as _BASE_COLORS, apply_theme as _apply_base_theme
# 复用特效引擎
from ui.effects import BootSequence, WindowFade, StatusLights, ScanlineOverlay

# ============================================================
# 导出色彩常量（直接透传 themes.COLORS，外部统一从 ui.theme 导入）
# ============================================================
COLORS: Dict[str, str] = _BASE_COLORS

# 语义化别名，便于组件直接使用语义名而非十六进制
SEMANTIC = {
    # 背景层级
    "bg": _BASE_COLORS["bg_deep"],
    "bg_panel": _BASE_COLORS["bg_panel"],
    "bg_card": _BASE_COLORS["bg_card"],
    "bg_card_hover": _BASE_COLORS["bg_card_hover"],
    "bg_input": _BASE_COLORS["bg_input"],

    # 边框
    "border": _BASE_COLORS["border"],
    "border_glow": _BASE_COLORS["border_glow"],
    "border_soft": _BASE_COLORS["border_soft"],

    # 文字
    "fg": _BASE_COLORS["text_primary"],
    "fg_secondary": _BASE_COLORS["text_secondary"],
    "fg_muted": _BASE_COLORS["text_muted"],
    "fg_accent": _BASE_COLORS["text_accent"],

    # 强调色
    "accent": _BASE_COLORS["neon_cyan"],
    "accent_blue": _BASE_COLORS["neon_blue"],
    "accent_purple": _BASE_COLORS["neon_purple"],
    "accent_green": _BASE_COLORS["neon_green"],
    "accent_amber": _BASE_COLORS["neon_amber"],
    "accent_red": _BASE_COLORS["neon_red"],

    # 状态色
    "pass": _BASE_COLORS["pass"],
    "warn": _BASE_COLORS["warn"],
    "fail": _BASE_COLORS["fail"],
    "unknown": _BASE_COLORS["unknown"],
}

# 字体规范
FONTS = {
    "title": ("Microsoft YaHei UI", 16, "bold"),
    "card_title": ("Microsoft YaHei UI", 11, "bold"),
    "body": ("Microsoft YaHei UI", 10, "normal"),
    "small": ("Microsoft YaHei UI", 9, "normal"),
    "mono": ("Consolas", 9, "normal"),
    "mono_lg": ("Consolas", 10, "normal"),
    "status": ("Consolas", 11, "bold"),
}

# 间距与圆角
SPACING = {
    "page_padding": 24,
    "card_padding": 16,
    "card_gap_v": 12,
    "card_gap_h": 16,
    "component_gap": 8,
    "radius_card": 8,
    "radius_btn": 6,
    "radius_input": 6,
}

# 图标字符（Unicode，无额外资源依赖）
ICONS = {
    "home": "🏠",
    "diagnosis": "🔍",
    "evidence": "📋",
    "repair": "🔧",
    "knowledge": "📚",
    "decision": "🌳",
    "unc": "🔗",
    "ai": "🤖",
    "settings": "⚙️",
    "pass": "✅",
    "warn": "⚠️",
    "fail": "❌",
    "unknown": "❓",
    "high_risk": "🔴",
    "snapshot": "📸",
    "restore": "🔄",
    "chevron_right": "▸",
    "chevron_down": "▾",
    "close": "✕",
    "check": "✓",
    "loading": "⟳",
}


# ============================================================
# 样式注册：在应用启动时一次性调用 setup_style(root, style)
# ============================================================
def setup_style(root: tk.Tk, style: ttk.Style) -> None:
    """
    注册全局 ttk 样式，供所有页面/组件复用。
    必须在创建任何 ttk 控件前调用。
    """
    # 先应用基础主题（设置根窗口背景、全局字体等）
    _apply_base_theme(root, style)

    c = SEMANTIC

    # ---------- Frame ----------
    style.configure("App.TFrame", background=c["bg"])
    style.configure("Panel.TFrame", background=c["bg_panel"])
    style.configure("Card.TFrame", background=c["bg_card"])
    style.configure("CardHover.TFrame", background=c["bg_card_hover"])

    # ---------- Label ----------
    style.configure("App.TLabel", background=c["bg"], foreground=c["fg"], font=FONTS["body"])
    style.configure("Panel.TLabel", background=c["bg_panel"], foreground=c["fg"])
    style.configure("Card.TLabel", background=c["bg_card"], foreground=c["fg"])
    style.configure("Title.TLabel", background=c["bg"], foreground=c["accent"], font=FONTS["title"])
    style.configure("CardTitle.TLabel", background=c["bg_card"], foreground=c["fg"], font=FONTS["card_title"])
    style.configure("Muted.TLabel", background=c["bg_card"], foreground=c["fg_muted"], font=FONTS["small"])
    style.configure("Secondary.TLabel", background=c["bg_card"], foreground=c["fg_secondary"], font=FONTS["body"])

    # 状态标签（供 StatusBadge 组件使用）
    style.configure("StatusPass.TLabel", background=c["bg_card"], foreground=c["pass"], font=FONTS["status"])
    style.configure("StatusWarn.TLabel", background=c["bg_card"], foreground=c["warn"], font=FONTS["status"])
    style.configure("StatusFail.TLabel", background=c["bg_card"], foreground=c["fail"], font=FONTS["status"])
    style.configure("StatusUnknown.TLabel", background=c["bg_card"], foreground=c["unknown"], font=FONTS["status"])

    # ---------- Button ----------
    style.configure("App.TButton", padding=(12, 6), font=FONTS["body"])
    style.map("App.TButton",
              background=[("active", c["bg_card_hover"])],
              foreground=[("active", c["fg"])])

    # 主操作按钮（霓虹青）
    style.configure("Primary.TButton",
                    background=c["accent"], foreground="#05070a",
                    padding=(16, 8), font=FONTS["body"], borderwidth=0)
    style.map("Primary.TButton",
              background=[("active", c["accent_blue"]), ("pressed", "#0369a1")])

    # 次要按钮（幽灵风格）
    style.configure("Ghost.TButton",
                    background=c["bg_card"], foreground=c["fg_secondary"],
                    padding=(12, 6), font=FONTS["body"], borderwidth=1)
    style.map("Ghost.TButton",
              background=[("active", c["bg_card_hover"])],
              foreground=[("active", c["fg"])])

    # 危险按钮（红色）
    style.configure("Danger.TButton",
                    background=c["accent_red"], foreground="#ffffff",
                    padding=(12, 6), font=FONTS["body"], borderwidth=0)
    style.map("Danger.TButton",
              background=[("active", "#ef4444"), ("pressed", "#dc2626")])

    # ---------- Entry / Combobox ----------
    style.configure("App.TEntry",
                    fieldbackground=c["bg_input"], foreground=c["fg"],
                    insertcolor=c["accent"], borderwidth=1, relief="flat",
                    padding=6, font=FONTS["body"])
    style.configure("App.TCombobox",
                    fieldbackground=c["bg_input"], foreground=c["fg"],
                    background=c["bg_card"], font=FONTS["body"])

    # ---------- Progressbar ----------
    style.configure("App.Horizontal.TProgressbar",
                    troughcolor=c["bg_input"], background=c["accent"],
                    thickness=6, borderwidth=0)

    # ---------- Notebook ----------
    style.configure("App.TNotebook", background=c["bg"], borderwidth=0, tabmargins=[0, 0, 0, 0])
    style.configure("App.TNotebook.Tab",
                    background=c["bg_card"], foreground=c["fg_secondary"],
                    padding=(16, 10), font=FONTS["body"])
    style.map("App.TNotebook.Tab",
              background=[("selected", c["bg_panel"])],
              foreground=[("selected", c["accent"])])

    # ---------- LabelFrame ----------
    style.configure("App.TLabelframe",
                    background=c["bg_card"], foreground=c["fg_secondary"],
                    borderwidth=1, relief="solid", padding=12)
    style.configure("App.TLabelframe.Label",
                    background=c["bg_card"], foreground=c["accent"],
                    font=FONTS["card_title"])

    # ---------- Radiobutton / Checkbutton ----------
    style.configure("App.TRadiobutton", background=c["bg_panel"], foreground=c["fg"], font=FONTS["body"])
    style.map("App.TRadiobutton", background=[("active", c["bg_panel"])])
    style.configure("App.TCheckbutton", background=c["bg_panel"], foreground=c["fg"], font=FONTS["body"])

    # ---------- Separator ----------
    style.configure("App.TSeparator", background=c["border"])

    # ---------- Scrollbar ----------
    style.configure("Vertical.TScrollbar",
                    background=c["bg_card"], troughcolor=c["bg"],
                    borderwidth=0, arrowsize=0)
    style.map("Vertical.TScrollbar",
              background=[("active", c["border_soft"])])


# ============================================================
# 便捷函数：获取状态对应的样式名/颜色
# ============================================================
def status_style(verdict: str) -> str:
    """返回对应 verdict 的 ttk 样式名"""
    v = (verdict or "").upper()
    return {
        "PASS": "StatusPass.TLabel",
        "WARN": "StatusWarn.TLabel",
        "FAIL": "StatusFail.TLabel",
        "UNKNOWN": "StatusUnknown.TLabel",
    }.get(v, "StatusUnknown.TLabel")


def status_color(verdict: str) -> str:
    """返回对应 verdict 的十六进制颜色"""
    v = (verdict or "").upper()
    return {
        "PASS": SEMANTIC["pass"],
        "WARN": SEMANTIC["warn"],
        "FAIL": SEMANTIC["fail"],
        "UNKNOWN": SEMANTIC["unknown"],
    }.get(v, SEMANTIC["unknown"])


def risk_style(risk: str) -> str:
    """风险等级对应的边框颜色"""
    r = (risk or "").lower()
    return {
        "low": SEMANTIC["pass"],
        "medium": SEMANTIC["warn"],
        "high": SEMANTIC["fail"],
    }.get(r, SEMANTIC["border"])


def risk_text(risk: str) -> str:
    r = (risk or "").lower()
    return {"low": "低风险", "medium": "中风险", "high": "高风险"}.get(r, "未知")


# ============================================================
# 启动特效集成辅助
# ============================================================
def start_boot_sequence(parent: tk.Widget, on_complete: callable = None) -> BootSequence:
    """启动 BootSequence 启动动画，返回实例供外部控制"""
    bs = BootSequence(parent, on_complete=on_complete,
                      bg=SEMANTIC["bg_panel"], fg=SEMANTIC["accent"],
                      border=SEMANTIC["border_glow"], dim_bg=SEMANTIC["bg"])
    bs.start()
    return bs


def fade_in_window(root: tk.Tk, steps: int = 16, interval_ms: int = 20, on_complete: callable = None) -> WindowFade:
    """窗口淡入"""
    wf = WindowFade(root, steps=steps, interval_ms=interval_ms,
                    start=0.0, end=1.0, on_complete=on_complete)
    wf.fade_in()
    return wf


def create_status_lights(parent: tk.Widget) -> StatusLights:
    """创建顶部状态灯（4灯：SYS/SPLR/NET/AI）"""
    return StatusLights(parent, _BASE_COLORS)


# ============================================================
# 页面层设计令牌（pages/*.py、widgets.py、adapters 依赖，勿删）
# 说明：pages 体系按 palette 字典取色，不与上面的 SEMANTIC 混用。
# ============================================================

# ---- 间距刻度（4 的倍数）----
SP = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32}

UI_FAMILY = "Microsoft YaHei UI"
MONO_FAMILY = "Consolas"


def ui_font(size: int = 10, weight: str = "normal"):
    """界面字体元组。用法：ui_font(11, "bold")。"""
    return (UI_FAMILY, size, weight)


def mono_font(size: int = 9, weight: str = "normal"):
    """等宽字体元组（ID / 路径 / JSON 用）。用法：mono_font(24, "bold")。"""
    return (MONO_FAMILY, size, weight)


# ---- 两套调色板 ----
# 键集合被 widgets.py / pages 全量引用，新增键只能加不能删。
PALETTES: Dict[str, Dict[str, str]] = {
    # 曜石黑（默认）：中性近黑分层 + 靛紫强调色，接近 Linear / Raycast 一类工具型产品
    "obsidian": {
        # 骨架
        "app": "#08080A",
        "sidebar": "#0B0B0E",
        "surface": "#0F0F12",
        "surface_alt": "#15151A",
        # 卡片与描边
        "card": "#121216",
        "card_hover": "#191920",
        "border": "#232329",
        "border_strong": "#33333C",
        "divider": "#1C1C22",
        "input": "#0D0D10",
        # 主操作
        "primary": "#7C7CFF",
        "primary_hover": "#8E8EFF",
        "primary_press": "#6767E8",
        "primary_soft": "#1B1B33",
        "on_primary": "#FFFFFF",
        # 状态语义
        "pass": "#5BD68A",
        "pass_soft": "#11251A",
        "warn": "#E8B45A",
        "warn_soft": "#2A2112",
        "fail": "#F07171",
        "fail_soft": "#2A1517",
        "unknown": "#71717A",
        "unknown_soft": "#1A1A1F",
        # 三级文字
        "text": "#EDEDF2",
        "text_secondary": "#A0A0AC",
        "text_muted": "#6E6E7A",
    },
    # 深蓝灰（旧默认，保留兼容）
    "midnight": {
        # 骨架
        "app": "#0B1220",
        "sidebar": "#080E1A",
        "surface": "#111A2B",
        "surface_alt": "#101827",
        # 卡片与描边
        "card": "#151F32",
        "card_hover": "#1B2740",
        "border": "#22304A",
        "border_strong": "#2F3F5C",
        "divider": "#1C2839",
        "input": "#0E1728",
        # 主操作
        "primary": "#3B82F6",
        "primary_hover": "#2563EB",
        "primary_press": "#1D4ED8",
        "primary_soft": "#17294A",
        "on_primary": "#FFFFFF",
        # 状态语义
        "pass": "#22C55E",
        "pass_soft": "#12291C",
        "warn": "#EAB308",
        "warn_soft": "#2A2410",
        "fail": "#EF4444",
        "fail_soft": "#2C1618",
        "unknown": "#64748B",
        "unknown_soft": "#1A2432",
        # 三级文字
        "text": "#E7EEF9",
        "text_secondary": "#9DB0C7",
        "text_muted": "#6B7D95",
    },
    # 石墨高对比（投屏 / 强光环境）
    "graphite": {
        "app": "#14161A",
        "sidebar": "#0F1114",
        "surface": "#1B1E23",
        "surface_alt": "#1A1D21",
        "card": "#212429",
        "card_hover": "#292D33",
        "border": "#34383F",
        "border_strong": "#474C55",
        "divider": "#2C3036",
        "input": "#1A1D21",
        "primary": "#4F8CFF",
        "primary_hover": "#3B7BF0",
        "primary_press": "#2E6BDB",
        "primary_soft": "#1E293B",
        "on_primary": "#FFFFFF",
        "pass": "#3DDC84",
        "pass_soft": "#16301F",
        "warn": "#F5C518",
        "warn_soft": "#302708",
        "fail": "#FF5C5C",
        "fail_soft": "#331A1A",
        "unknown": "#8A929E",
        "unknown_soft": "#242830",
        "text": "#F2F4F7",
        "text_secondary": "#B3BAC4",
        "text_muted": "#7C838D",
    },
}

DEFAULT_THEME = "obsidian"
THEME_NAMES = tuple(PALETTES.keys())


def get_palette(name: str | None = None) -> Dict[str, str]:
    """按主题名取调色板；未知名或 None 回落到默认主题。"""
    return (PALETTES.get(name or "") or PALETTES[DEFAULT_THEME]).copy()


# ---- 状态语义：verdict -> (主色键, 浅底键, 中文标签) ----
STATUS_COLORS: Dict[str, tuple] = {
    "PASS": ("pass", "pass_soft", "正常"),
    "WARN": ("warn", "warn_soft", "警告"),
    "FAIL": ("fail", "fail_soft", "异常"),
    "UNKNOWN": ("unknown", "unknown_soft", "未知"),
}

# ---- 风险等级：risk -> (主色键, 浅底键, 中文标签) ----
RISK_COLORS: Dict[str, tuple] = {
    "low": ("pass", "pass_soft", "低风险"),
    "medium": ("warn", "warn_soft", "中风险"),
    "high": ("fail", "fail_soft", "高风险"),
}


# ============================================================
# 导出所有公共符号
# ============================================================
__all__ = [
    "COLORS", "SEMANTIC", "FONTS", "SPACING", "ICONS",
    "setup_style", "status_style", "status_color", "risk_style", "risk_text",
    "start_boot_sequence", "fade_in_window", "create_status_lights",
    "BootSequence", "WindowFade", "StatusLights", "ScanlineOverlay",
    # 页面层令牌
    "SP", "ui_font", "mono_font", "UI_FAMILY", "MONO_FAMILY",
    "PALETTES", "DEFAULT_THEME", "THEME_NAMES", "get_palette",
    "STATUS_COLORS", "RISK_COLORS",
]