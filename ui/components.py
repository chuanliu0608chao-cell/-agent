# -*- coding: utf-8 -*-
"""
通用 UI 组件库：Card、StatusBadge、ActionCard、ProgressBar、StepWizard、
SearchBox、JsonViewer、Tooltip、ConfirmDialog、SnapshotCard、LayerListItem、StatusBar
全部基于 tkinter/ttk，无额外依赖，风格统一使用 ui.theme

另含页面层（ui/pages、ui/widgets、ui/nav）依赖的底层绘制原语：
- round_rect(canvas, x1, y1, x2, y2, radius, **kwargs)  圆角矩形
- draw_icon(canvas, name, cx, cy, size, color, width)    16px 网格线性矢量图标
"""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
from typing import Callable, Dict, Any, List, Optional, Tuple
import json
import threading
import time

from ui.theme import (
    SEMANTIC, FONTS, SPACING, ICONS,
    status_style, status_color, risk_style, risk_text,
    setup_style,
)


# ============================================================
# 基础混入：圆角绘制辅助（Canvas 实现）
# ============================================================
def _draw_rounded_rect(canvas: tk.Canvas, x1, y1, x2, y2, radius, **kwargs):
    """在 Canvas 上绘制圆角矩形"""
    points = [
        x1 + radius, y1,
        x2 - radius, y1,
        x2, y1,
        x2, y1 + radius,
        x2, y2 - radius,
        x2, y2,
        x2 - radius, y2,
        x1 + radius, y2,
        x1, y2,
        x1, y2 - radius,
        x1, y1 + radius,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


# ============================================================
# 1. Card - 统一卡片容器
# ============================================================
class Card(tk.Frame):
    """
    统一卡片组件，支持：
    - 标题栏（可选图标、状态徽标、右侧操作按钮）
    - 内容区
    - 可折叠
    - 悬停高亮
    - 点击回调
    """
    def __init__(
        self,
        parent,
        title: str = "",
        subtitle: str = "",
        status: str = "",           # PASS/WARN/FAIL/UNKNOWN
        icon: str = "",
        collapsible: bool = False,
        default_expanded: bool = True,
        on_click: Callable = None,
        on_toggle: Callable = None,
        show_border: bool = True,
        **kwargs
    ):
        super().__init__(parent, bg=SEMANTIC["bg_card"], **kwargs)
        self._collapsible = collapsible
        self._expanded = default_expanded
        self._on_click = on_click
        self._on_toggle = on_toggle

        # 外层边框效果
        if show_border:
            self.config(highlightbackground=SEMANTIC["border"], highlightthickness=1)
        else:
            self.config(highlightthickness=0)

        # 绑定点击
        if on_click:
            self.bind("<Button-1>", lambda e: on_click())
            for child in self.winfo_children():
                child.bind("<Button-1>", lambda e: on_click())

        # ---- 头部 ----
        self.header = tk.Frame(self, bg=SEMANTIC["bg_card"])
        self.header.pack(fill=tk.X, padx=SPACING["card_padding"], pady=(SPACING["card_padding"], 8))

        # 左侧：图标 + 标题
        left = tk.Frame(self.header, bg=SEMANTIC["bg_card"])
        left.pack(side=tk.LEFT, fill=tk.X, expand=True)

        if icon:
            tk.Label(left, text=icon, bg=SEMANTIC["bg_card"], fg=SEMANTIC["accent"], font=FONTS["card_title"]).pack(side=tk.LEFT, padx=(0, 8))

        self.title_lbl = tk.Label(left, text=title, bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg"], font=FONTS["card_title"])
        self.title_lbl.pack(side=tk.LEFT, anchor=tk.W)

        if subtitle:
            tk.Label(left, text=subtitle, bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg_muted"], font=FONTS["small"]).pack(side=tk.LEFT, padx=(8, 0))

        # 右侧：状态徽标 + 折叠箭头
        right = tk.Frame(self.header, bg=SEMANTIC["bg_card"])
        right.pack(side=tk.RIGHT)

        if status:
            self.badge = StatusBadge(right, verdict=status, size="sm")
            self.badge.pack(side=tk.LEFT, padx=(0, 8))

        if collapsible:
            self.chevron = tk.Label(right, text=ICONS["chevron_down"] if default_expanded else ICONS["chevron_right"],
                                    bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg_muted"], font=FONTS["body"], cursor="hand2")
            self.chevron.pack(side=tk.LEFT)
            self.chevron.bind("<Button-1>", self._toggle)
            self.header.bind("<Button-1>", self._toggle)

        # ---- 内容区 ----
        self.content = tk.Frame(self, bg=SEMANTIC["bg_card"])
        if default_expanded:
            self.content.pack(fill=tk.BOTH, expand=True, padx=SPACING["card_padding"], pady=(0, SPACING["card_padding"]))
        else:
            self.content.pack_forget()

        # 悬停效果
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def _toggle(self, event=None):
        self._expanded = not self._expanded
        if self._expanded:
            self.content.pack(fill=tk.BOTH, expand=True, padx=SPACING["card_padding"], pady=(0, SPACING["card_padding"]))
            self.chevron.config(text=ICONS["chevron_down"])
        else:
            self.content.pack_forget()
            self.chevron.config(text=ICONS["chevron_right"])
        if self._on_toggle:
            self._on_toggle(self._expanded)

    def _on_enter(self, event):
        self.config(highlightbackground=SEMANTIC["border_glow"], highlightthickness=2)

    def _on_leave(self, event):
        self.config(highlightbackground=SEMANTIC["border"], highlightthickness=1)

    def add(self, widget: tk.Widget, **pack_kwargs):
        """向内容区添加子控件"""
        widget.pack(**pack_kwargs)
        return widget

    def clear(self):
        for w in self.content.winfo_children():
            w.destroy()


# ============================================================
# 2. StatusBadge - 状态徽标
# ============================================================
class StatusBadge(tk.Frame):
    """小型状态指示器：圆点 + 文字"""
    def __init__(self, parent, verdict: str, size: str = "md", show_text: bool = True):
        super().__init__(parent, bg=SEMANTIC["bg_card"])
        color = status_color(verdict)
        text = verdict.upper()

        # 尺寸配置
        sizes = {
            "sm": (8, 8, 7),
            "md": (10, 10, 9),
            "lg": (14, 14, 11),
        }
        dot_size, _, font_size = sizes.get(size, sizes["md"])

        # 圆点
        canvas = tk.Canvas(self, width=dot_size, height=dot_size, bg=SEMANTIC["bg_card"], highlightthickness=0, bd=0)
        canvas.create_oval(2, 2, dot_size - 2, dot_size - 2, fill=color, outline="")
        canvas.pack(side=tk.LEFT)

        if show_text:
            tk.Label(self, text=text, bg=SEMANTIC["bg_card"], fg=color,
                     font=("Consolas", font_size, "bold")).pack(side=tk.LEFT, padx=(4, 0))


# ============================================================
# 3. ActionCard - 修复动作专用卡片
# ============================================================
class ActionCard(Card):
    """
    修复动作卡片：渲染 core.actions 字典的所有字段
    - 风险等级色标
    - 说明、原理、影响
    - 可逆/需提权 标签
    - 执行按钮 + 结果反馈区
    """
    def __init__(
        self,
        parent,
        action: Dict[str, Any],
        on_execute: Callable[[Dict[str, Any]], None],
        show_snapshot_status: bool = True,
    ):
        # 标题 = 图标 + 名称
        risk = action.get("risk", "low")
        icons = {"low": "🟢", "medium": "🟡", "high": "🔴"}
        super().__init__(
            parent,
            title=f"{icons.get(risk, '🟢')}  {action['name']}",
            subtitle=f"{risk_text(risk)}  |  {'可逆' if action.get('reversible') else '不可逆'}  |  {'需提权' if action.get('requires_elevation') else '无需提权'}",
            status=risk.upper() if risk in ("low", "medium", "high") else "",
            collapsible=True,
            default_expanded=False,
            show_border=True,
        )
        self.action = action
        self.on_execute = on_execute
        self.show_snapshot_status = show_snapshot_status
        self._build_content()
        self.result_frame = None
        self._executing = False

    def _build_content(self):
        a = self.action
        c = self.content

        # 描述
        if a.get("description"):
            tk.Label(c, text=a["description"], bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg"],
                     font=FONTS["body"], wraplength=600, justify=tk.LEFT).pack(anchor=tk.W, pady=(0, 8))

        # 安全影响（高风险）
        if a.get("security_impact"):
            warn_frame = tk.Frame(c, bg=SEMANTIC["bg_card"])
            warn_frame.pack(fill=tk.X, pady=(0, 8))
            tk.Label(warn_frame, text="⚠️ 安全影响:", bg=SEMANTIC["bg_card"], fg=SEMANTIC["accent_red"],
                     font=FONTS["small"]).pack(side=tk.LEFT)
            tk.Label(warn_frame, text=a["security_impact"], bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg_muted"],
                     font=FONTS["small"], wraplength=500, justify=tk.LEFT).pack(side=tk.LEFT, padx=(6, 0))

        # 验证命令预览
        if a.get("verify"):
            verify_frame = tk.Frame(c, bg=SEMANTIC["bg_card"])
            verify_frame.pack(fill=tk.X, pady=(0, 8))
            tk.Label(verify_frame, text="验证命令:", bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg_secondary"],
                     font=FONTS["small"]).pack(side=tk.LEFT)
            cmd_text = a["verify"][:80] + ("..." if len(a["verify"]) > 80 else "")
            tk.Label(verify_frame, text=cmd_text, bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg_muted"],
                     font=("Consolas", 8), wraplength=500, justify=tk.LEFT).pack(side=tk.LEFT, padx=(6, 0))

        # 执行按钮行
        btn_row = tk.Frame(c, bg=SEMANTIC["bg_card"])
        btn_row.pack(fill=tk.X, pady=(8, 0))

        btn_style = "Danger.TButton" if a.get("risk") == "high" else "Primary.TButton"
        self.execute_btn = ttk.Button(
            btn_row, text="执行", style=btn_style,
            command=self._on_execute_click
        )
        self.execute_btn.pack(side=tk.LEFT)

        # 高风险二次确认提示
        if a.get("risk") == "high":
            tk.Label(btn_row, text="  (高风险：需二次确认)", bg=SEMANTIC["bg_card"], fg=SEMANTIC["accent_red"],
                     font=FONTS["small"]).pack(side=tk.LEFT, padx=(8, 0))

        # 结果反馈区（初始隐藏）
        self.result_frame = tk.Frame(c, bg=SEMANTIC["bg_card"])
        # 不 pack，执行后显示

    def _on_execute_click(self):
        if self._executing:
            return
        a = self.action
        # 高风险二次确认
        if a.get("risk") == "high":
            if not ConfirmDialog.ask(
                self, "高风险操作确认",
                f"{a['name']}\n\n{a.get('security_impact', a.get('description', ''))}\n\n"
                "此操作会自动创建快照。请输入 CONFIRM 确认执行：",
                require_typed_confirm=True
            ):
                return
        elif not a.get("reversible", True):
            # 不可逆操作也要确认
            if not ConfirmDialog.ask(
                self, "不可逆操作确认",
                f"{a['name']}\n\n{a.get('description', '')}\n\n"
                "⚠️ 此操作不可逆，无法通过快照完全恢复。确认继续？",
                require_typed_confirm=False
            ):
                return

        self._executing = True
        self.execute_btn.config(state=tk.DISABLED, text="执行中...")
        self._show_result("正在提权执行...", "info")

        # 回调执行器（由外部实现线程调度）
        self.on_execute(self.action)

    def _show_result(self, message: str, level: str = "info"):
        """在卡片内显示执行结果"""
        if self.result_frame:
            self.result_frame.pack(fill=tk.X, pady=(8, 0))
            for w in self.result_frame.winfo_children():
                w.destroy()
        else:
            self.result_frame = tk.Frame(self.content, bg=SEMANTIC["bg_card"])
            self.result_frame.pack(fill=tk.X, pady=(8, 0))

        colors = {"info": SEMANTIC["accent"], "success": SEMANTIC["pass"], "warning": SEMANTIC["warn"], "error": SEMANTIC["fail"]}
        icons = {"info": "ℹ️", "success": "✅", "warning": "⚠️", "error": "❌"}

        row = tk.Frame(self.result_frame, bg=SEMANTIC["bg_card"])
        row.pack(fill=tk.X)
        tk.Label(row, text=icons.get(level, "ℹ️"), bg=SEMANTIC["bg_card"], font=FONTS["body"]).pack(side=tk.LEFT)
        tk.Label(row, text=message, bg=SEMANTIC["bg_card"], fg=colors.get(level, SEMANTIC["accent"]),
                 font=FONTS["body"], wraplength=550, justify=tk.LEFT).pack(side=tk.LEFT, padx=(6, 0))

        # 重新启用按钮
        if level in ("success", "error"):
            self._executing = False
            self.execute_btn.config(state=tk.NORMAL, text="执行")

    def on_execution_complete(self, result: Dict[str, Any]):
        """执行器回调：result 来自 run_elevated_action/run_elevated_unc"""
        ok = result.get("ok", False)
        verify = result.get("verify", "")
        snapshot_id = result.get("snapshot_id")
        error = result.get("error", "")

        if ok:
            msg = f"执行成功  {verify}"
            if snapshot_id:
                msg += f"  |  快照: {snapshot_id}"
            self._show_result(msg, "success")
        else:
            msg = f"执行失败: {error or verify}"
            self._show_result(msg, "error")


# ============================================================
# 4. ProgressBar - 阶段式进度条
# ============================================================
class ProgressBar(tk.Frame):
    """
    支持阶段标签的进度条：
    - 总进度条
    - 当前阶段文本
    - 步骤列表（可选）
    """
    def __init__(self, parent, stages: List[str] = None, **kwargs):
        super().__init__(parent, bg=SEMANTIC["bg_card"], **kwargs)
        self.stages = stages or []
        self.current_stage = 0

        # 阶段文本
        self.stage_var = tk.StringVar(value="准备中...")
        tk.Label(self, textvariable=self.stage_var, bg=SEMANTIC["bg_card"], fg=SEMANTIC["accent"],
                 font=FONTS["body"]).pack(anchor=tk.W, pady=(0, 4))

        # 进度条
        self.progress = ttk.Progressbar(self, style="App.Horizontal.TProgressbar", mode="determinate", maximum=100)
        self.progress.pack(fill=tk.X)

        # 步骤列表（可选）
        self.steps_frame = tk.Frame(self, bg=SEMANTIC["bg_card"])
        self.step_labels = []
        if self.stages:
            self.steps_frame.pack(fill=tk.X, pady=(6, 0))
            for i, stage in enumerate(self.stages):
                lbl = tk.Label(self.steps_frame, text=f"  ⏳ {stage}", bg=SEMANTIC["bg_card"],
                               fg=SEMANTIC["fg_muted"], font=FONTS["small"], anchor=tk.W)
                lbl.pack(fill=tk.X)
                self.step_labels.append(lbl)

    def set_progress(self, value: int, stage_text: str = None, stage_index: int = None):
        self.progress["value"] = max(0, min(100, value))
        if stage_text:
            self.stage_var.set(stage_text)
        if stage_index is not None and 0 <= stage_index < len(self.step_labels):
            # 更新步骤状态
            for i, lbl in enumerate(self.step_labels):
                if i < stage_index:
                    lbl.config(text=f"  ✅ {self.stages[i]}", fg=SEMANTIC["pass"])
                elif i == stage_index:
                    lbl.config(text=f"  🔄 {self.stages[i]}", fg=SEMANTIC["accent"])
                else:
                    lbl.config(text=f"  ⏳ {self.stages[i]}", fg=SEMANTIC["fg_muted"])

    def complete(self, message: str = "完成"):
        self.progress["value"] = 100
        self.stage_var.set(message)
        for lbl in self.step_labels:
            lbl.config(fg=SEMANTIC["pass"])


# ============================================================
# 5. StepWizard - 向导步骤条
# ============================================================
class StepWizard(tk.Frame):
    """
    顶部步骤指示器：Step 1 / 3  ▸ Step 2 / 3  ▸ Step 3 / 3
    支持点击跳转（仅已完成步骤）
    """
    def __init__(self, parent, steps: List[str], current: int = 0,
                 on_step_click: Callable[[int], None] = None, **kwargs):
        super().__init__(parent, bg=SEMANTIC["bg_panel"], **kwargs)
        self.steps = steps
        self.current = current
        self.on_step_click = on_step_click
        self.labels = []
        self._build()

    def _build(self):
        for i, step in enumerate(self.steps):
            is_current = (i == self.current)
            is_done = (i < self.current)

            frame = tk.Frame(self, bg=SEMANTIC["bg_panel"], cursor="hand2" if is_done else "arrow")
            frame.pack(side=tk.LEFT, padx=8)

            # 圆圈编号
            canvas = tk.Canvas(frame, width=28, height=28, bg=SEMANTIC["bg_panel"], highlightthickness=0)
            canvas.pack()
            color = SEMANTIC["accent"] if is_current else (SEMANTIC["pass"] if is_done else SEMANTIC["fg_muted"])
            canvas.create_oval(4, 4, 24, 24, outline=color, width=2, fill=SEMANTIC["bg_panel"] if not is_done else color)
            canvas.create_text(14, 14, text=str(i + 1), fill=SEMANTIC["bg"] if is_done else color,
                               font=("Consolas", 10, "bold"))

            # 步骤名
            lbl = tk.Label(frame, text=step, bg=SEMANTIC["bg_panel"],
                           fg=color if is_current else SEMANTIC["fg_muted"],
                           font=FONTS["small"] if not is_current else FONTS["body"])
            lbl.pack(pady=(2, 0))

            if is_done and self.on_step_click:
                frame.bind("<Button-1>", lambda e, idx=i: self.on_step_click(idx))
                lbl.bind("<Button-1>", lambda e, idx=i: self.on_step_click(idx))

            self.labels.append((canvas, lbl, frame))

            # 连接线（非最后一个）
            if i < len(self.steps) - 1:
                line = tk.Frame(self, width=40, height=2, bg=SEMANTIC["border"])
                line.pack(side=tk.LEFT, pady=13)
                self.labels.append(("line", line))

    def set_step(self, index: int):
        self.current = index
        self._rebuild()

    def _rebuild(self):
        for child in self.winfo_children():
            child.destroy()
        self._build()


# ============================================================
# 6. SearchBox - 搜索框
# ============================================================
class SearchBox(tk.Frame):
    """
    带图标、占位符、实时回调的搜索框
    """
    def __init__(self, parent, placeholder: str = "搜索...",
                 on_search: Callable[[str], None] = None,
                 debounce_ms: int = 300, **kwargs):
        super().__init__(parent, bg=SEMANTIC["bg_card"], **kwargs)
        self.on_search = on_search
        self.debounce_ms = debounce_ms
        self._timer = None

        self.var = tk.StringVar()
        self.entry = ttk.Entry(self, textvariable=self.var, style="App.TEntry", width=40)
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4)
        self.entry.bind("<KeyRelease>", self._on_change)
        self.entry.bind("<Return>", lambda e: self._trigger())

        # 占位符
        self.placeholder = placeholder
        self._has_focus = False
        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self._update_placeholder()

        # 清除按钮
        self.clear_btn = ttk.Button(self, text=ICONS["close"], style="Ghost.TButton", width=3,
                                    command=self.clear)
        self.clear_btn.pack(side=tk.LEFT, padx=(4, 0))

    def _update_placeholder(self):
        if not self.var.get() and not self._has_focus:
            self.entry.config(foreground=SEMANTIC["fg_muted"])
            self.var.set(self.placeholder)
        elif self._has_focus and self.var.get() == self.placeholder:
            self.var.set("")
            self.entry.config(foreground=SEMANTIC["fg"])

    def _on_focus_in(self, event):
        self._has_focus = True
        if self.var.get() == self.placeholder:
            self.var.set("")
            self.entry.config(foreground=SEMANTIC["fg"])

    def _on_focus_out(self, event):
        self._has_focus = False
        self._update_placeholder()

    def _on_change(self, event):
        if self._timer:
            self.after_cancel(self._timer)
        self._timer = self.after(self.debounce_ms, self._trigger)

    def _trigger(self):
        if self.on_search:
            val = self.var.get()
            if val != self.placeholder:
                self.on_search(val)

    def clear(self):
        self.var.set("")
        self._update_placeholder()
        if self.on_search:
            self.on_search("")

    def get(self) -> str:
        v = self.var.get()
        return "" if v == self.placeholder else v


# ============================================================
# 7. JsonViewer - JSON 可视化（可折叠、可搜索、可复制）
# ============================================================
class JsonViewer(tk.Frame):
    def __init__(self, parent, data: Any = None, **kwargs):
        super().__init__(parent, bg=SEMANTIC["bg_card"], **kwargs)
        self.data = data
        self._search_var = tk.StringVar()

        # 工具栏
        toolbar = tk.Frame(self, bg=SEMANTIC["bg_card"])
        toolbar.pack(fill=tk.X, pady=(0, 8))

        ttk.Button(toolbar, text="复制全部", style="Ghost.TButton", command=self._copy_all).pack(side=tk.LEFT)
        ttk.Button(toolbar, text="展开所有", style="Ghost.TButton", command=self._expand_all).pack(side=tk.LEFT, padx=4)
        ttk.Button(toolbar, text="折叠所有", style="Ghost.TButton", command=self._collapse_all).pack(side=tk.LEFT)

        # 搜索
        search_frame = tk.Frame(toolbar, bg=SEMANTIC["bg_card"])
        search_frame.pack(side=tk.RIGHT)
        tk.Label(search_frame, text="🔍", bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg_muted"]).pack(side=tk.LEFT)
        search_entry = ttk.Entry(search_frame, textvariable=self._search_var, style="App.TEntry", width=25)
        search_entry.pack(side=tk.LEFT, padx=4)
        search_entry.bind("<KeyRelease>", lambda e: self._highlight_search())
        ttk.Button(search_frame, text="清除", style="Ghost.TButton", width=5,
                   command=lambda: (self._search_var.set(""), self._highlight_search())).pack(side=tk.LEFT)

        # 文本区域
        self.text = scrolledtext.ScrolledText(
            self, bg=SEMANTIC["bg_input"], fg=SEMANTIC["fg"],
            insertbackground=SEMANTIC["accent"], font=FONTS["mono"],
            relief="flat", bd=0, padx=10, pady=10, wrap=tk.WORD
        )
        self.text.pack(fill=tk.BOTH, expand=True)
        self.text.tag_config("key", foreground=SEMANTIC["accent_blue"])
        self.text.tag_config("string", foreground=SEMANTIC["accent_green"])
        self.text.tag_config("number", foreground=SEMANTIC["accent_amber"])
        self.text.tag_config("bool", foreground=SEMANTIC["accent_purple"])
        self.text.tag_config("null", foreground=SEMANTIC["fg_muted"])
        self.text.tag_config("highlight", background=SEMANTIC["accent_amber"], foreground=SEMANTIC["bg"])
        self.text.tag_config("error", foreground=SEMANTIC["fail"])

        if data is not None:
            self.set_data(data)

    def set_data(self, data: Any):
        self.data = data
        self.text.delete(1.0, tk.END)
        try:
            json_str = json.dumps(data, ensure_ascii=False, indent=2, default=str)
            self._insert_json(json_str)
        except Exception as e:
            self.text.insert(tk.END, f"JSON 序列化失败: {e}", "error")

    def _insert_json(self, json_str: str):
        # 简单语法高亮插入
        import re
        self.text.insert(tk.END, json_str)
        # 这里可做更细致的高亮，简化版仅整体插入

    def _copy_all(self):
        self.text.clipboard_clear()
        self.text.clipboard_append(self.text.get(1.0, tk.END))

    def _expand_all(self):
        pass  # 纯文本模式无折叠，保留接口兼容

    def _collapse_all(self):
        pass

    def _highlight_search(self):
        self.text.tag_remove("highlight", 1.0, tk.END)
        query = self._search_var.get().strip()
        if not query:
            return
        start = "1.0"
        while True:
            start = self.text.search(query, start, tk.END, nocase=True)
            if not start:
                break
            end = f"{start}+{len(query)}c"
            self.text.tag_add("highlight", start, end)
            start = end


# ============================================================
# 8. Tooltip - 悬停提示
# ============================================================
class Tooltip:
    """为任意控件添加悬停提示"""
    def __init__(self, widget: tk.Widget, text: str, delay: int = 500):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.tip = None
        self._timer = None
        widget.bind("<Enter>", self._schedule)
        widget.bind("<Leave>", self._hide)
        widget.bind("<ButtonPress>", self._hide)

    def _schedule(self, event):
        self._timer = self.widget.after(self.delay, self._show)

    def _show(self):
        if self.tip:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 8
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        lbl = tk.Label(self.tip, text=self.text, bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg"],
                       font=FONTS["small"], padx=8, pady=4,
                       highlightbackground=SEMANTIC["border_glow"], highlightthickness=1)
        lbl.pack()

    def _hide(self, event=None):
        if self._timer:
            self.widget.after_cancel(self._timer)
            self._timer = None
        if self.tip:
            self.tip.destroy()
            self.tip = None


def add_tooltip(widget: tk.Widget, text: str, delay: int = 500) -> Tooltip:
    return Tooltip(widget, text, delay)


# ============================================================
# 9. ConfirmDialog - 统一确认对话框
# ============================================================
class ConfirmDialog:
    """模态确认对话框，支持：
    - 普通确认/取消
    - 高风险：需输入 CONFIRM 文本
    - 不可逆：额外警告
    """
    @staticmethod
    def ask(parent, title: str, message: str,
            require_typed_confirm: bool = False,
            confirm_text: str = "CONFIRM",
            icon: str = "⚠️") -> bool:
        dialog = tk.Toplevel(parent)
        dialog.title(title)
        dialog.geometry("480x260")
        dialog.configure(bg=SEMANTIC["bg"])
        dialog.transient(parent)
        dialog.grab_set()
        dialog.resizable(False, False)

        # 居中
        dialog.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - 480) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - 260) // 2
        dialog.geometry(f"+{x}+{y}")

        # 图标 + 消息
        tk.Label(dialog, text=icon, bg=SEMANTIC["bg"], fg=SEMANTIC["accent_amber"], font=("Segoe UI", 28)).pack(pady=(20, 8))
        tk.Label(dialog, text=message, bg=SEMANTIC["bg"], fg=SEMANTIC["fg"],
                 font=FONTS["body"], wraplength=420, justify=tk.LEFT).pack(pady=8, padx=24)

        result = {"ok": False}

        if require_typed_confirm:
            # 输入框
            tk.Label(dialog, text=f"请输入 \"{confirm_text}\" 确认：", bg=SEMANTIC["bg"], fg=SEMANTIC["fg_secondary"],
                     font=FONTS["small"]).pack(pady=(8, 4))
            entry_var = tk.StringVar()
            entry = ttk.Entry(dialog, textvariable=entry_var, style="App.TEntry", width=30, font=("Consolas", 12))
            entry.pack(pady=4)
            entry.focus_set()

            def on_ok():
                if entry_var.get().strip() == confirm_text:
                    result["ok"] = True
                    dialog.destroy()
                else:
                    entry.config(style="App.TEntry")  # 可加错误样式
                    entry_var.set("")
            def on_cancel():
                dialog.destroy()

            btn_row = tk.Frame(dialog, bg=SEMANTIC["bg"])
            btn_row.pack(pady=16)
            ttk.Button(btn_row, text="取消", style="Ghost.TButton", command=on_cancel).pack(side=tk.LEFT, padx=8)
            ttk.Button(btn_row, text="确认", style="Danger.TButton", command=on_ok).pack(side=tk.LEFT, padx=8)

            entry.bind("<Return>", lambda e: on_ok())
        else:
            # 普通确认
            def on_ok():
                result["ok"] = True
                dialog.destroy()
            def on_cancel():
                dialog.destroy()

            btn_row = tk.Frame(dialog, bg=SEMANTIC["bg"])
            btn_row.pack(pady=16)
            ttk.Button(btn_row, text="取消", style="Ghost.TButton", command=on_cancel).pack(side=tk.LEFT, padx=8)
            ttk.Button(btn_row, text="确认", style="Primary.TButton", command=on_ok).pack(side=tk.LEFT, padx=8)

        dialog.wait_window()
        return result["ok"]


# ============================================================
# 10. SnapshotCard - 快照列表项
# ============================================================
class SnapshotCard(Card):
    def __init__(self, parent, snapshot: Dict[str, Any],
                 on_restore: Callable[[str], None],
                 on_view: Callable[[str], None]):
        meta = snapshot
        created = meta.get("created_at", "")[:19].replace("T", " ")
        reason = meta.get("reason", "未知")
        sid = meta.get("snapshot_id", "")

        super().__init__(
            parent,
            title=f"📸  {sid}",
            subtitle=f"创建: {created}  |  原因: {reason}",
            status="",
            collapsible=True,
            default_expanded=False,
        )

        self.snapshot = snapshot
        self.on_restore = on_restore
        self.on_view = on_view
        self._build_content()

    def _build_content(self):
        meta = self.snapshot
        c = self.content

        # 服务状态
        svc_state = meta.get("services_state", {})
        if svc_state:
            tk.Label(c, text="服务状态:", bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg_secondary"],
                     font=FONTS["small"]).pack(anchor=tk.W, pady=(0, 4))
            for svc, state_json in svc_state.items():
                try:
                    state = json.loads(state_json) if state_json else {}
                    status = state.get("Status", "Unknown")
                    start = state.get("StartType") or state.get("StartMode", "Unknown")
                    color = SEMANTIC["pass"] if status == "Running" else SEMANTIC["fail"]
                    row = tk.Frame(c, bg=SEMANTIC["bg_card"])
                    row.pack(fill=tk.X, pady=1)
                    tk.Label(row, text=f"  {svc}:", bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg_muted"],
                             font=FONTS["small"], width=18, anchor=tk.W).pack(side=tk.LEFT)
                    tk.Label(row, text=status, bg=SEMANTIC["bg_card"], fg=color,
                             font=("Consolas", 9, "bold")).pack(side=tk.LEFT)
                    tk.Label(row, text=f"({start})", bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg_muted"],
                             font=FONTS["small"]).pack(side=tk.LEFT, padx=(4, 0))
                except Exception:
                    pass

        # 网络配置
        net_raw = meta.get("net_profile", "")
        if net_raw:
            try:
                net = json.loads(net_raw)
                if isinstance(net, list):
                    net = net[0] if net else {}
                cat = net.get("NetworkCategory", "Unknown")
                tk.Label(c, text=f"网络类别: {cat}", bg=SEMANTIC["bg_card"], fg=SEMANTIC["fg_muted"],
                         font=FONTS["small"]).pack(anchor=tk.W, pady=(8, 0))
            except Exception:
                pass

        # 操作按钮
        btn_row = tk.Frame(c, bg=SEMANTIC["bg_card"])
        btn_row.pack(fill=tk.X, pady=(12, 0))
        ttk.Button(btn_row, text="查看详情", style="Ghost.TButton",
                   command=lambda: self.on_view(self.snapshot.get("snapshot_id", ""))).pack(side=tk.LEFT)
        ttk.Button(btn_row, text="还原此快照", style="Primary.TButton",
                   command=lambda: self._confirm_restore()).pack(side=tk.RIGHT)

    def _confirm_restore(self):
        if ConfirmDialog.ask(self, "确认还原",
                             f"将还原快照: {self.snapshot.get('snapshot_id', '')}\n\n"
                             "这将恢复注册表、服务状态、网络配置。\n"
                             "⚠️ 打印队列、驱动、打印机对象、端口、防火墙规则不在还原范围内。\n\n确认还原？"):
            if self.on_restore:
                self.on_restore(self.snapshot.get("snapshot_id", ""))


# ============================================================
# 11. LayerListItem - 诊断层列表项（用于 EvidencePage 左侧）
# ============================================================
class LayerListItem(tk.Frame):
    def __init__(self, parent, layer: Any, index: int,
                 on_select: Callable[[Any], None],
                 selected: bool = False):
        super().__init__(parent, bg=SEMANTIC["bg_card"], cursor="hand2")
        self.layer = layer
        self.index = index
        self.on_select = on_select
        self._selected = selected

        verdict = getattr(layer, "verdict", "") if hasattr(layer, "verdict") else layer.get("verdict", "")
        name = getattr(layer, "name", "") if hasattr(layer, "name") else layer.get("name", "")

        color = status_color(verdict)
        icon = {"PASS": "✅", "WARN": "⚠️", "FAIL": "❌", "UNKNOWN": "❓"}.get(verdict.upper(), "❓")

        # 选中高亮背景
        bg = SEMANTIC["bg_card_hover"] if selected else SEMANTIC["bg_card"]
        self.config(bg=bg)

        # 左侧色标
        tk.Frame(self, width=4, bg=color).pack(side=tk.LEFT, fill=tk.Y)

        # 内容
        content = tk.Frame(self, bg=bg)
        content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=12, pady=10)

        tk.Label(content, text=f"{icon}  {name}", bg=bg, fg=SEMANTIC["fg"],
                 font=FONTS["body"]).pack(anchor=tk.W)
        tk.Label(content, text=verdict.upper(), bg=bg, fg=color,
                 font=FONTS["status"]).pack(anchor=tk.W, pady=(2, 0))

        # 点击事件
        self.bind("<Button-1>", lambda e: on_select(layer))
        for child in self.winfo_children():
            child.bind("<Button-1>", lambda e: on_select(layer))
            for sub in child.winfo_children():
                sub.bind("<Button-1>", lambda e: on_select(layer))

    def set_selected(self, selected: bool):
        self._selected = selected
        bg = SEMANTIC["bg_card_hover"] if selected else SEMANTIC["bg_card"]
        self.config(bg=bg)
        for child in self.winfo_children():
            child.config(bg=bg)
            for sub in child.winfo_children():
                sub.config(bg=bg)


# ============================================================
# 12. StatusBar - 顶部状态栏
# ============================================================
class StatusBar(tk.Frame):
    """
    顶部状态栏，显示：
    [Logo]  计算机名  |  权限  |  角色  |  目标  |  诊断状态  |  AI状态  |  进度条
    """
    def __init__(self, parent, app, **kwargs):
        super().__init__(parent, bg=SEMANTIC["bg"], height=36, **kwargs)
        self.pack_propagate(False)
        self.app = app

        # Logo + 名称
        tk.Label(self, text=f"⬢  打印机排障 Agent", bg=SEMANTIC["bg"], fg=SEMANTIC["accent"],
                 font=FONTS["title"]).pack(side=tk.LEFT, padx=16)

        # 分隔符
        self._sep = lambda: tk.Label(self, text="  |  ", bg=SEMANTIC["bg"], fg=SEMANTIC["fg_muted"])

        # 计算机名
        self.comp_var = tk.StringVar(value=f"💻  {self._get_computer_name()}")
        tk.Label(self, textvariable=self.comp_var, bg=SEMANTIC["bg"], fg=SEMANTIC["fg"],
                 font=FONTS["body"]).pack(side=tk.LEFT)
        self._sep().pack(side=tk.LEFT)

        # 权限
        self.priv_var = tk.StringVar(value="🔓  普通用户")
        tk.Label(self, textvariable=self.priv_var, bg=SEMANTIC["bg"], fg=SEMANTIC["fg"],
                 font=FONTS["body"]).pack(side=tk.LEFT)
        self._sep().pack(side=tk.LEFT)

        # 角色
        self.role_var = tk.StringVar(value="🎭  不确定")
        tk.Label(self, textvariable=self.role_var, bg=SEMANTIC["bg"], fg=SEMANTIC["fg"],
                 font=FONTS["body"]).pack(side=tk.LEFT)
        self._sep().pack(side=tk.LEFT)

        # 目标
        self.target_var = tk.StringVar(value="🎯  未设置")
        tk.Label(self, textvariable=self.target_var, bg=SEMANTIC["bg"], fg=SEMANTIC["fg"],
                 font=FONTS["body"]).pack(side=tk.LEFT)
        self._sep().pack(side=tk.LEFT)

        # 诊断状态
        self.diag_var = tk.StringVar(value="🩺  未诊断")
        tk.Label(self, textvariable=self.diag_var, bg=SEMANTIC["bg"], fg=SEMANTIC["fg"],
                 font=FONTS["body"]).pack(side=tk.LEFT)
        self._sep().pack(side=tk.LEFT)

        # AI 状态
        self.ai_var = tk.StringVar(value="🤖  本地就绪")
        tk.Label(self, textvariable=self.ai_var, bg=SEMANTIC["bg"], fg=SEMANTIC["fg"],
                 font=FONTS["body"]).pack(side=tk.LEFT)

        # 右侧进度条
        self.progress = ttk.Progressbar(self, style="App.Horizontal.TProgressbar", mode="determinate", length=180)
        self.progress.pack(side=tk.RIGHT, padx=16)
        self.progress["value"] = 0

    def _get_computer_name(self) -> str:
        import os
        return os.environ.get("COMPUTERNAME", "Unknown")

    # ---- 公共更新方法 ----
    def set_privilege(self, is_admin: bool):
        self.priv_var.set(f"🔐  管理员" if is_admin else "🔓  普通用户")

    def set_role(self, role: str):
        labels = {"printer_host": "打印主机", "client": "客户机", "local": "本地打印", "unknown": "不确定"}
        self.role_var.set(f"🎭  {labels.get(role, role)}")

    def set_target(self, target: str):
        self.target_var.set(f"🎯  {target}" if target else "🎯  未设置")

    def set_diagnosis_status(self, text: str):
        self.diag_var.set(f"🩺  {text}")

    def set_ai_status(self, mode: str, connected: bool = True):
        if mode == "cloud":
            self.ai_var.set(f"☁️  云端{'已连接' if connected else '未连接'}")
        else:
            self.ai_var.set(f"🤖  本地{'就绪' if connected else '未运行'}")

    def set_progress(self, value: int):
        self.progress["value"] = max(0, min(100, value))

    def reset_progress(self):
        self.progress["value"] = 0


# ============================================================
# 导出
# ============================================================
__all__ = [
    "Card", "StatusBadge", "ActionCard", "ProgressBar", "StepWizard",
    "SearchBox", "JsonViewer", "add_tooltip", "ConfirmDialog",
    "SnapshotCard", "LayerListItem", "StatusBar",
]

# =====================================================================
# 绘制原语：圆角矩形 + 矢量图标（ui/pages、ui/widgets、ui/nav 依赖）
# 说明：全部用 Canvas 原始图元绘制，不引入 PNG / 图标字体，打包零额外资源。
# =====================================================================

def round_rect(canvas, x1, y1, x2, y2, radius, **kwargs):
    """在 Canvas 上画圆角矩形，返回 item id。

    用 12 点 + smooth 曲线的标准近似法；半径自动收敛到短边一半，
    避免控件尺寸过小时出现畸变。
    """
    x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
    if x2 < x1:
        x1, x2 = x2, x1
    if y2 < y1:
        y1, y2 = y2, y1
    r = min(float(radius), (x2 - x1) / 2.0, (y2 - y1) / 2.0)
    if r <= 0.5:
        return canvas.create_rectangle(x1, y1, x2, y2, **kwargs)
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kwargs)


_ICON_PAINTERS = {}


def _icon(*names):
    """注册图标绘制函数：fn(canvas, cx, cy, s, color, w)，s 为半径。"""
    def deco(fn):
        for n in names:
            _ICON_PAINTERS[n] = fn
        return fn
    return deco


def draw_icon(canvas, name, cx, cy, size, color, width=1.5):
    """描线图标。cx/cy 为中心点，size 为图标边长（16px 网格设计）。

    未知图标名回落为空心方块，绝不抛异常——界面不能因为少一个图标崩掉。
    """
    s = max(5.0, float(size) / 2.0)
    fn = _ICON_PAINTERS.get(str(name or "").strip().lower())
    if fn is None:
        canvas.create_rectangle(cx - s * 0.6, cy - s * 0.6, cx + s * 0.6, cy + s * 0.6,
                                outline=color, width=max(1, int(round(width))))
        return
    try:
        fn(canvas, float(cx), float(cy), s, color, max(1, int(round(width))))
    except tk.TclError:
        pass


def _poly(canvas, pts, color, w, smooth=False):
    canvas.create_line(*pts, fill=color, width=w, capstyle="round",
                       joinstyle="round", smooth=smooth)


def _circle(canvas, cx, cy, r, color, w):
    canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline=color, width=w)


def _square(canvas, cx, cy, r, color, w):
    canvas.create_rectangle(cx - r, cy - r, cx + r, cy + r, outline=color, width=w)


# ---------------------------------------------------------------- 导航图标
@_icon("dashboard", "home", "grid")
def _i_dashboard(cv, cx, cy, s, c, w):
    r = s * 0.36
    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        _square(cv, cx + dx * r * 1.55, cy + dy * r * 1.55, r * 0.82, c, w)


@_icon("gauge", "speed")
def _i_gauge(cv, cx, cy, s, c, w):
    cv.create_arc(cx - s * 0.85, cy - s * 0.85, cx + s * 0.85, cy + s * 0.85,
                  start=0, extent=180, style="arc", outline=c, width=w)
    _poly(cv, [cx, cy, cx + s * 0.45, cy - s * 0.5], c, w)


@_icon("pulse", "diagnosis", "wave", "activity")
def _i_pulse(cv, cx, cy, s, c, w):
    k = s * 0.9
    _poly(cv, [cx - k, cy, cx - k * 0.45, cy, cx - k * 0.12, cy - k * 0.75,
               cx + k * 0.2, cy + k * 0.75, cx + k * 0.5, cy, cx + k, cy], c, w)


@_icon("layers", "evidence", "stack")
def _i_layers(cv, cx, cy, s, c, w):
    _poly(cv, [cx, cy - s * 0.85, cx + s * 0.85, cy - s * 0.25,
               cx, cy + s * 0.35, cx - s * 0.85, cy - s * 0.25,
               cx, cy - s * 0.85], c, w)
    _poly(cv, [cx - s * 0.85, cy + s * 0.15, cx, cy + s * 0.75,
               cx + s * 0.85, cy + s * 0.15], c, w)


@_icon("repair", "tool", "wrench")
def _i_repair(cv, cx, cy, s, c, w):
    _poly(cv, [cx - s * 0.8, cy + s * 0.8, cx + s * 0.3, cy - s * 0.3], c, w)
    cv.create_arc(cx + s * 0.05, cy - s * 0.85, cx + s * 0.85, cy - s * 0.05,
                  start=30, extent=240, style="arc", outline=c, width=w)
    _poly(cv, [cx - s * 0.85, cy + s * 0.55, cx - s * 0.55, cy + s * 0.85], c, w)


@_icon("history", "snapshot", "snapshots", "undo")
def _i_history(cv, cx, cy, s, c, w):
    _circle(cv, cx, cy, s * 0.8, c, w)
    _poly(cv, [cx, cy - s * 0.42, cx, cy, cx + s * 0.42, cy], c, w)
    _poly(cv, [cx - s * 0.8, cy - s * 0.25, cx - s * 0.8, cy - s * 0.75,
               cx - s * 0.3, cy - s * 0.75], c, w)


@_icon("clock")
def _i_clock(cv, cx, cy, s, c, w):
    _circle(cv, cx, cy, s * 0.82, c, w)
    _poly(cv, [cx, cy - s * 0.45, cx, cy, cx + s * 0.45, cy], c, w)


@_icon("knowledge", "book")
def _i_book(cv, cx, cy, s, c, w):
    cv.create_rectangle(cx - s * 0.75, cy - s * 0.8, cx + s * 0.75, cy + s * 0.8,
                        outline=c, width=w)
    _poly(cv, [cx - s * 0.15, cy - s * 0.8, cx - s * 0.15, cy + s * 0.8], c, w)


@_icon("decision", "tree", "flow")
def _i_tree(cv, cx, cy, s, c, w):
    _square(cv, cx, cy - s * 0.6, s * 0.28, c, w)
    _poly(cv, [cx, cy - s * 0.32, cx, cy + s * 0.05], c, w)
    _poly(cv, [cx - s * 0.62, cy + s * 0.05, cx + s * 0.62, cy + s * 0.05], c, w)
    _poly(cv, [cx - s * 0.62, cy + s * 0.05, cx - s * 0.62, cy + s * 0.3], c, w)
    _poly(cv, [cx + s * 0.62, cy + s * 0.05, cx + s * 0.62, cy + s * 0.3], c, w)
    _square(cv, cx - s * 0.62, cy + s * 0.58, s * 0.26, c, w)
    _square(cv, cx + s * 0.62, cy + s * 0.58, s * 0.26, c, w)


@_icon("unc", "share", "network")
def _i_share(cv, cx, cy, s, c, w):
    _circle(cv, cx - s * 0.6, cy - s * 0.55, s * 0.26, c, w)
    _circle(cv, cx - s * 0.6, cy + s * 0.55, s * 0.26, c, w)
    _circle(cv, cx + s * 0.62, cy, s * 0.26, c, w)
    _poly(cv, [cx - s * 0.34, cy - s * 0.42, cx + s * 0.36, cy - s * 0.12], c, w)
    _poly(cv, [cx - s * 0.34, cy + s * 0.42, cx + s * 0.36, cy + s * 0.12], c, w)


@_icon("ai", "spark", "magic")
def _i_spark(cv, cx, cy, s, c, w):
    _poly(cv, [cx, cy - s * 0.85, cx, cy + s * 0.85], c, w)
    _poly(cv, [cx - s * 0.85, cy, cx + s * 0.85, cy], c, w)
    _poly(cv, [cx - s * 0.55, cy - s * 0.55, cx + s * 0.55, cy + s * 0.55], c, w)
    _poly(cv, [cx - s * 0.55, cy + s * 0.55, cx + s * 0.55, cy - s * 0.55], c, w)


@_icon("settings", "gear", "cog")
def _i_gear(cv, cx, cy, s, c, w):
    import math
    _circle(cv, cx, cy, s * 0.42, c, w)
    for i in range(8):
        a = math.radians(i * 45)
        _poly(cv, [cx + math.cos(a) * s * 0.55, cy + math.sin(a) * s * 0.55,
                   cx + math.cos(a) * s * 0.92, cy + math.sin(a) * s * 0.92], c, w)


# ---------------------------------------------------------------- 状态图标
@_icon("alert", "warning", "warn")
def _i_alert(cv, cx, cy, s, c, w):
    _poly(cv, [cx, cy - s * 0.8, cx + s * 0.85, cy + s * 0.7,
               cx - s * 0.85, cy + s * 0.7, cx, cy - s * 0.8], c, w)
    _poly(cv, [cx, cy - s * 0.28, cx, cy + s * 0.22], c, w)
    cv.create_oval(cx - w * 0.5, cy + s * 0.42 - w * 0.5, cx + w * 0.5, cy + s * 0.42 + w * 0.5,
                   fill=c, outline=c)


@_icon("check", "pass", "ok")
def _i_check(cv, cx, cy, s, c, w):
    _poly(cv, [cx - s * 0.75, cy + s * 0.05, cx - s * 0.2, cy + s * 0.6,
               cx + s * 0.8, cy - s * 0.6], c, w)


@_icon("fail", "close", "x")
def _i_close(cv, cx, cy, s, c, w):
    _poly(cv, [cx - s * 0.7, cy - s * 0.7, cx + s * 0.7, cy + s * 0.7], c, w)
    _poly(cv, [cx + s * 0.7, cy - s * 0.7, cx - s * 0.7, cy + s * 0.7], c, w)


@_icon("info", "detail")
def _i_info(cv, cx, cy, s, c, w):
    _circle(cv, cx, cy, s * 0.82, c, w)
    _poly(cv, [cx, cy - s * 0.15, cx, cy + s * 0.45], c, w)
    cv.create_oval(cx - w * 0.5, cy - s * 0.48 - w * 0.5,
                   cx + w * 0.5, cy - s * 0.48 + w * 0.5, fill=c, outline=c)


# ---------------------------------------------------------------- 通用动作图标
@_icon("list", "menu")
def _i_list(cv, cx, cy, s, c, w):
    for i in range(3):
        y = cy + (i - 1) * s * 0.55
        cv.create_oval(cx - s * 0.85 - w * 0.5, y - w * 0.5,
                       cx - s * 0.85 + w * 0.5, y + w * 0.5, fill=c, outline=c)
        _poly(cv, [cx - s * 0.5, y, cx + s * 0.85, y], c, w)


@_icon("search", "find")
def _i_search(cv, cx, cy, s, c, w):
    _circle(cv, cx - s * 0.15, cy - s * 0.15, s * 0.58, c, w)
    _poly(cv, [cx + s * 0.3, cy + s * 0.3, cx + s * 0.85, cy + s * 0.85], c, w)


@_icon("refresh", "retry")
def _i_refresh(cv, cx, cy, s, c, w):
    cv.create_arc(cx - s * 0.8, cy - s * 0.8, cx + s * 0.8, cy + s * 0.8,
                  start=45, extent=270, style="arc", outline=c, width=w)
    _poly(cv, [cx + s * 0.05, cy - s * 0.95, cx + s * 0.8, cy - s * 0.75,
               cx + s * 0.35, cy - s * 0.15], c, w)


@_icon("plus", "add")
def _i_plus(cv, cx, cy, s, c, w):
    _poly(cv, [cx, cy - s * 0.8, cx, cy + s * 0.8], c, w)
    _poly(cv, [cx - s * 0.8, cy, cx + s * 0.8, cy], c, w)


@_icon("chevron_right", "arrow_right")
def _i_chevron(cv, cx, cy, s, c, w):
    _poly(cv, [cx - s * 0.35, cy - s * 0.7, cx + s * 0.35, cy,
               cx - s * 0.35, cy + s * 0.7], c, w)


@_icon("printer")
def _i_printer(cv, cx, cy, s, c, w):
    cv.create_rectangle(cx - s * 0.5, cy - s * 0.85, cx + s * 0.5, cy - s * 0.3,
                        outline=c, width=w)
    cv.create_rectangle(cx - s * 0.85, cy - s * 0.3, cx + s * 0.85, cy + s * 0.5,
                        outline=c, width=w)
    cv.create_rectangle(cx - s * 0.5, cy + s * 0.2, cx + s * 0.5, cy + s * 0.85,
                        outline=c, width=w)


@_icon("shield", "security")
def _i_shield(cv, cx, cy, s, c, w):
    _poly(cv, [cx, cy - s * 0.85, cx + s * 0.72, cy - s * 0.5,
               cx + s * 0.72, cy + s * 0.15, cx, cy + s * 0.85,
               cx - s * 0.72, cy + s * 0.15, cx - s * 0.72, cy - s * 0.5,
               cx, cy - s * 0.85], c, w)


@_icon("download", "export")
def _i_download(cv, cx, cy, s, c, w):
    _poly(cv, [cx, cy - s * 0.85, cx, cy + s * 0.35], c, w)
    _poly(cv, [cx - s * 0.45, cy - s * 0.05, cx, cy + s * 0.4,
               cx + s * 0.45, cy - s * 0.05], c, w)
    _poly(cv, [cx - s * 0.7, cy + s * 0.8, cx + s * 0.7, cy + s * 0.8], c, w)


@_icon("trash", "delete")
def _i_trash(cv, cx, cy, s, c, w):
    _poly(cv, [cx - s * 0.75, cy - s * 0.55, cx + s * 0.75, cy - s * 0.55], c, w)
    _poly(cv, [cx - s * 0.25, cy - s * 0.8, cx + s * 0.25, cy - s * 0.8], c, w)
    _poly(cv, [cx - s * 0.55, cy - s * 0.55, cx - s * 0.4, cy + s * 0.8,
               cx + s * 0.4, cy + s * 0.8, cx + s * 0.55, cy - s * 0.55], c, w)


@_icon("file", "doc")
def _i_file(cv, cx, cy, s, c, w):
    _poly(cv, [cx - s * 0.5, cy - s * 0.85, cx + s * 0.15, cy - s * 0.85,
               cx + s * 0.55, cy - s * 0.45, cx + s * 0.55, cy + s * 0.85,
               cx - s * 0.5, cy + s * 0.85, cx - s * 0.5, cy - s * 0.85], c, w)
    _poly(cv, [cx + s * 0.15, cy - s * 0.85, cx + s * 0.15, cy - s * 0.45,
               cx + s * 0.55, cy - s * 0.45], c, w)


@_icon("cpu", "chip")
def _i_cpu(cv, cx, cy, s, c, w):
    _square(cv, cx, cy, s * 0.55, c, w)
    for d in (-1, 0, 1):
        _poly(cv, [cx + d * s * 0.35, cy - s * 0.55, cx + d * s * 0.35, cy - s * 0.9], c, w)
        _poly(cv, [cx + d * s * 0.35, cy + s * 0.55, cx + d * s * 0.35, cy + s * 0.9], c, w)


@_icon("disk", "storage")
def _i_disk(cv, cx, cy, s, c, w):
    cv.create_rectangle(cx - s * 0.8, cy - s * 0.6, cx + s * 0.8, cy + s * 0.6,
                        outline=c, width=w)
    _poly(cv, [cx - s * 0.5, cy + s * 0.2, cx + s * 0.5, cy + s * 0.2], c, w)
    cv.create_oval(cx + s * 0.4 - w, cy - s * 0.3 - w, cx + s * 0.4 + w, cy - s * 0.3 + w,
                   fill=c, outline=c)


@_icon("question", "help")
def _i_question(cv, cx, cy, s, c, w):
    _circle(cv, cx, cy, s * 0.82, c, w)
    cv.create_arc(cx - s * 0.35, cy - s * 0.55, cx + s * 0.35, cy + s * 0.1,
                  start=200, extent=250, style="arc", outline=c, width=w)
    _poly(cv, [cx, cy + s * 0.1, cx, cy + s * 0.35], c, w)
    cv.create_oval(cx - w * 0.5, cy + s * 0.62 - w * 0.5,
                   cx + w * 0.5, cy + s * 0.62 + w * 0.5, fill=c, outline=c)


ICON_NAMES = tuple(sorted(_ICON_PAINTERS))
