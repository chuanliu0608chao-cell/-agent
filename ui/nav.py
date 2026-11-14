# -*- coding: utf-8 -*-
"""左栏导航项与顶部状态条（表现层）。"""
import tkinter as tk

from ui.theme import ui_font, SP
from ui.components import round_rect, draw_icon


class NavItem(tk.Canvas):
    """圆角选中态的导航项：图标 + 文案 + 可选计数。"""

    def __init__(self, parent, key, label, icon, on_click, c, badge=None, width=212, height=38):
        self.key = key
        self.label = label
        self.icon = icon
        self.c = c
        self._on_click = on_click
        self._badge = badge
        self._selected = False
        self._chover = False
        self._cw, self._ch = width, height
        super().__init__(parent, width=width, height=height, bg=c["sidebar"],
                         highlightthickness=0, bd=0, cursor="hand2")
        self._draw()
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", lambda _e: self._on_click(self.key))
        self.bind("<Return>", lambda _e: self._on_click(self.key))
        self.configure(takefocus=1)

    def _draw(self):
        self.delete("all")
        c = self.c
        if self._selected:
            round_rect(self, 6, 2, self._cw - 6, self._ch - 2, 8,
                       fill=c["primary_soft"], outline="")
            self.create_rectangle(0, 10, 3, self._ch - 10, fill=c["primary"], outline="")
            fg = c["text"]
            icon_fg = c["primary"]
        elif self._chover:
            round_rect(self, 6, 2, self._cw - 6, self._ch - 2, 8,
                       fill=c["card_hover"], outline="")
            fg = c["text"]
            icon_fg = c["text_secondary"]
        else:
            fg = c["text_secondary"]
            icon_fg = c["text_muted"]

        draw_icon(self, self.icon, 26, self._ch / 2, 16, icon_fg, 1.5)
        self.create_text(46, self._ch / 2, text=self.label, anchor="w", fill=fg,
                         font=ui_font(10, "bold" if self._selected else "normal"))
        if self._badge is not None:
            self.create_text(self._cw - 20, self._ch / 2, text=str(self._badge), anchor="e",
                             fill=c["text_muted"], font=ui_font(9))

    def set_selected(self, value):
        self._selected = bool(value)
        self._draw()

    def _enter(self, _e):
        self._chover = True
        self._draw()

    def _leave(self, _e):
        self._chover = False
        self._draw()
