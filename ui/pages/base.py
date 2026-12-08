# -*- coding: utf-8 -*-
"""页面基类：统一标题区、滚动主体、刷新协议。"""
import tkinter as tk

from ui.theme import SP, ui_font
from ui.widgets import ScrollFrame, Button


class Page(tk.Frame):
    """所有页面的基类。

    - header：页面标题 + 副标题 + 右侧动作区（每个页面自己填）
    - body：可滚动内容区，宽度跟随窗口
    - refresh()：每次切换到本页时调用，用真实状态重绘
    """

    title = ""
    subtitle = ""

    def __init__(self, parent, app):
        self.app = app
        # 页面记忆：渲染过一次就不再因切换页面而重扫/重建
        self._rendered = False
        self.c = app.palette
        super().__init__(parent, bg=self.c["app"])
        self._build_header()
        self.scroll = ScrollFrame(self, bg=self.c["app"],
                                  thumb=self.c["border_strong"],
                                  thumb_active=self.c["text_muted"])
        self.scroll.pack(fill="both", expand=True, padx=SP["xl"], pady=(0, SP["lg"]))
        self.body = self.scroll.body

    # ---------------------------------------------------------------- header
    def _build_header(self):
        c = self.c
        bar = tk.Frame(self, bg=c["app"], height=72)
        bar.pack(fill="x", padx=SP["xl"], pady=(SP["lg"], SP["sm"]))
        left = tk.Frame(bar, bg=c["app"])
        left.pack(side="left", fill="x", expand=True)
        title_row = tk.Frame(left, bg=c["app"])
        title_row.pack(fill="x")
        tk.Frame(title_row, bg=c["primary"], width=3, height=18).pack(
            side="left", padx=(0, 10))
        tk.Label(title_row, text=self.title, bg=c["app"], fg=c["text"],
                 font=ui_font(17, "bold"), anchor="w").pack(side="left")
        self.sub_label = tk.Label(left, text=self.subtitle, bg=c["app"],
                                  fg=c["text_muted"], font=ui_font(9),
                                  anchor="w", justify="left")
        self.sub_label.pack(fill="x", padx=(13, 0), pady=(2, 0))
        self.header_actions = tk.Frame(bar, bg=c["app"])
        self.header_actions.pack(side="right", anchor="n")

    def add_header_button(self, text, command, variant="secondary", icon=None, width=None):
        b = Button(self.header_actions, text, command=command, variant=variant,
                   c=self.c, icon=icon, width=width, height=32)
        b.pack(side="right", padx=(SP["sm"], 0))
        return b

    def set_subtitle(self, text):
        self.sub_label.configure(text=text)

    # ---------------------------------------------------------------- content
    def clear_body(self):
        self.scroll.clear()
        self.scroll.scroll_top()

    def refresh(self):
        """子类实现：用真实状态重绘。默认什么都不做。"""
        pass

    def invalidate(self):
        """标记内容过期：下次切回本页时才重绘，不在切换动作里扫描。"""
        self._rendered = False

    def on_data_changed(self):
        """诊断数据变化：可见页立即更新；隐藏页只标脏，等切回再更新。"""
        try:
            visible = bool(self.winfo_ismapped())
        except Exception:
            visible = False
        if visible:
            self.refresh()
        else:
            self.invalidate()

    def on_show(self):
        """页面记忆：已渲染过就保留现场，输入、滚动、聊天、扫描结果都不丢。"""
        if not self._rendered:
            self.refresh()
            self._rendered = True
