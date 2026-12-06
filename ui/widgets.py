# -*- coding: utf-8 -*-
"""交互控件库（表现层）。所有控件只负责视觉状态与事件转发。"""
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from ui.theme import SP, ui_font, mono_font
from ui.components import round_rect, draw_icon


# ------------------------------------------------------------------ 细滚动条
class ThinScrollbar(tk.Canvas):
    """无箭头细滚动条：只在需要时显示圆角滑块，避免 clam 主题的亮色三角。"""

    def __init__(self, parent, command, bg, thumb, thumb_active, width=9):
        super().__init__(parent, width=width, bg=bg, highlightthickness=0, bd=0)
        self._command = command
        self._first, self._last = 0.0, 1.0
        self._bg = bg
        self._thumb = thumb
        self._active = thumb_active
        self._bw = width
        self._drag = None
        self._hover = False
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", lambda _e: setattr(self, "_drag", None))
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))

    def set(self, first, last):
        self._first, self._last = float(first), float(last)
        self._draw()

    def _set_hover(self, value):
        self._hover = value
        self._draw()

    def _visible(self):
        return (self._last - self._first) < 0.999

    def _draw(self):
        self.delete("all")
        if not self._visible():
            return
        h = self.winfo_height()
        if h <= 4:
            return
        top = max(2, self._first * h)
        bottom = min(h - 2, self._last * h)
        if bottom - top < 18:
            bottom = min(h - 2, top + 18)
        color = self._active if self._hover else self._thumb
        round_rect(self, 2, top, self._bw - 2, bottom, (self._bw - 4) / 2,
                   fill=color, outline="")

    def _press(self, event):
        if not self._visible():
            return
        h = self.winfo_height()
        thumb_top = self._first * h
        thumb_bottom = self._last * h
        if thumb_top <= event.y <= thumb_bottom:
            self._drag = (event.y, self._first)
        else:
            # 点击空白处翻页
            self._command("scroll", -1 if event.y < thumb_top else 1, "pages")

    def _motion(self, event):
        if not self._drag or not self._visible():
            return
        start_y, start_first = self._drag
        h = max(1, self.winfo_height())
        delta = (event.y - start_y) / h
        self._command("moveto", max(0.0, min(1.0 - (self._last - self._first),
                                             start_first + delta)))


# ------------------------------------------------------------------ 滚动容器
class ScrollFrame(tk.Frame):
    """纵向滚动容器：内部宽度始终跟随可视宽度，避免内容被裁切。"""

    def __init__(self, parent, bg, thumb=None, thumb_active=None):
        super().__init__(parent, bg=bg)
        self._bg = bg
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vsb = ThinScrollbar(self, command=self.canvas.yview, bg=bg,
                                 thumb=thumb or "#2B3A54", thumb_active=thumb_active or "#43587A")
        self.body = tk.Frame(self.canvas, bg=bg)

        self._cwin = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vsb.pack(side="right", fill="y", padx=(6, 0))

        self.body.bind("<Configure>", self._on_body)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<Enter>", lambda _e: self._bind_wheel(True))
        self.canvas.bind("<Leave>", lambda _e: self._bind_wheel(False))

    def _on_body(self, _e=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, event):
        self.canvas.itemconfigure(self._cwin, width=event.width)

    def _bind_wheel(self, on):
        if on:
            self.canvas.bind_all("<MouseWheel>", self._wheel)
        else:
            self.canvas.unbind_all("<MouseWheel>")

    def _wheel(self, event):
        if self.canvas.winfo_height() >= self.body.winfo_reqheight():
            return
        self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def scroll_top(self):
        self.canvas.yview_moveto(0.0)

    def clear(self):
        for w in self.body.winfo_children():
            w.destroy()


# ------------------------------------------------------------------ 圆角按钮
class Button(tk.Canvas):
    """圆角按钮。variant: primary / secondary / ghost / danger / subtle。"""

    VARIANTS = {
        "primary": ("primary", "primary_hover", "primary_press", "on_primary"),
        "secondary": ("card", "card_hover", "border_strong", "text"),
        "ghost": (None, "card_hover", "card", "text_secondary"),
        "danger": ("fail_soft", "fail", "fail", "fail"),
        "success": ("pass_soft", "pass", "pass", "pass"),
        "caution": ("warn_soft", "warn", "warn", "warn"),
        "tab": ("primary_soft", "primary_soft", "primary_soft", "primary"),
    }

    def __init__(self, parent, text, command=None, variant="secondary", c=None,
                 width=None, height=34, icon=None, font_size=10, padx=16, bold=False):
        self.c = c or {}
        self.variant = variant if variant in self.VARIANTS else "secondary"
        self.command = command
        self.icon = icon
        self.label = text
        self._enabled = True
        self._chover = False
        self._pressed = False
        self._font = ui_font(font_size, "bold" if bold else "normal")
        self._padx = padx

        w = width or self._measure(text)
        super().__init__(parent, width=w, height=height, bg=self._surface(parent),
                         highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self._ch = height
        self._cw = w
        self._draw()

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Return>", lambda _e: self._fire())
        self.bind("<space>", lambda _e: self._fire())

    # -- 内部
    def _surface(self, parent):
        try:
            return parent.cget("bg")
        except Exception:
            return self.c.get("app", "#0B1220")

    def _measure(self, text):
        f = tkfont.Font(font=self._font)
        tw = f.measure(text or "")
        icon_w = 20 if self.icon else 0
        return int(tw + self._padx * 2 + icon_w)

    def _palette(self):
        fill, hover, press, fg = self.VARIANTS[self.variant]
        bg = self.c.get("card", "#151F32")
        fill = self.c.get(fill, bg) if fill else bg
        if not self._enabled:
            return (self.c.get("surface_alt", bg), self.c.get("text_muted", "#6B7D95"))
        if self._pressed:
            return (self.c.get(press, fill), self.c.get(fg, "#fff"))
        if self._chover:
            return (self.c.get(hover, fill), self.c.get(fg, "#fff"))
        return (fill, self.c.get(fg, "#fff"))

    def _draw(self):
        self.delete("all")
        fill, fg = self._palette()
        h = self._ch
        pad = 1
        outline = ""
        if self.variant == "secondary" and self._enabled:
            outline = self.c.get("border", "#22304A")
        if self.variant == "tab" and self._enabled:
            outline = self.c.get("primary", "#4A9EFF")
        if self.variant == "danger" and self._enabled:
            outline = self.c.get("fail", "#EF4444")
        if self.variant == "success" and self._enabled:
            outline = self.c.get("pass", "#22C55E")
        round_rect(self, pad, pad, self._cw - pad, h - pad, 7,
                   fill=fill, outline=outline, width=1 if outline else 0)
        cx = self._cw / 2
        if self.icon:
            icon_size = 14
            total = icon_size + 6 + self._text_width()
            start = (self._cw - total) / 2
            draw_icon(self, self.icon, start + icon_size / 2, h / 2, icon_size, fg, 1.5)
            tx = start + icon_size + 6
            self.create_text(tx, h / 2, text=self.label, anchor="w", fill=fg, font=self._font)
        else:
            self.create_text(cx, h / 2, text=self.label, fill=fg, font=self._font)

    def _text_width(self):
        return tkfont.Font(font=self._font).measure(self.label or "")

    def _on_enter(self, _e):
        self._chover = True
        self._draw()

    def _on_leave(self, _e):
        self._chover = False
        self._pressed = False
        self._draw()

    def _on_press(self, _e):
        if not self._enabled:
            return
        self._pressed = True
        self._draw()

    def _on_release(self, _e):
        if not self._enabled:
            return
        was = self._pressed
        self._pressed = False
        self._draw()
        if was:
            self._fire()

    def _fire(self):
        if self._enabled and self.command:
            self.command()

    # -- 公开 API
    def set_enabled(self, enabled: bool):
        self._enabled = bool(enabled)
        self.configure(cursor="hand2" if enabled else "arrow")
        self._draw()

    def set_variant(self, variant: str):
        """切换视觉变体（tab 选中态等场景），保持尺寸不变。"""
        if variant in self.VARIANTS:
            self.variant = variant
        self._draw()

    def set_text(self, text: str):
        self.label = text
        self._draw()


# ------------------------------------------------------------------ 状态胶囊
class Chip(tk.Canvas):
    """圆角状态标签：PASS/WARN/FAIL/UNKNOWN、风险等级、自定义文本。"""

    def __init__(self, parent, text, color, soft=None, c=None, height=22, font_size=9, bold=True):
        self.c = c or {}
        self._text = text
        self._color = color
        self._soft = soft or color
        self._ch = height
        self._font = ui_font(font_size, "bold" if bold else "normal")
        w = self._measure() + 20
        super().__init__(parent, width=w, height=height, highlightthickness=0, bd=0,
                         bg=self._surface(parent))
        self._cw = w
        self._draw()

    def _surface(self, parent):
        try:
            return parent.cget("bg")
        except Exception:
            return self.c.get("card", "#151F32")

    def _measure(self):
        return tkfont.Font(font=self._font).measure(self._text)

    def _draw(self):
        self.delete("all")
        round_rect(self, 1, 1, self._cw - 1, self._ch - 1, (self._ch - 2) / 2,
                   fill=self._soft, outline=self._color, width=1)
        self.create_text(self._cw / 2, self._ch / 2, text=self._text,
                         fill=self._color, font=self._font)


# ------------------------------------------------------------------ 卡片
class Card(tk.Frame):
    """1px 描边内容卡片，高度随内容自适应。"""

    def __init__(self, parent, c, bg_key="card", border_key="border", pad=SP["lg"]):
        self.c = c
        super().__init__(parent, bg=c[bg_key], highlightbackground=c[border_key],
                         highlightcolor=c[border_key], highlightthickness=1, bd=0)
        self.inner = tk.Frame(self, bg=c[bg_key])
        self.inner.pack(fill="both", expand=True, padx=pad, pady=pad)
        self._bg = c[bg_key]

    def row(self, pady=(0, 0), fill="x"):
        f = tk.Frame(self.inner, bg=self._bg)
        f.pack(fill=fill, pady=pady)
        return f


def section_title(parent, text, c, sub=None, bg_key="app", pady=(0, SP["md"])):
    """区块标题 + 可选副标题，返回容器。"""
    bg = c[bg_key]
    box = tk.Frame(parent, bg=bg)
    box.pack(fill="x", pady=pady)
    tk.Label(box, text=text, bg=bg, fg=c["text"], font=ui_font(12, "bold"),
             anchor="w").pack(fill="x")
    if sub:
        tk.Label(box, text=sub, bg=bg, fg=c["text_muted"], font=ui_font(9),
                 anchor="w", justify="left", wraplength=980).pack(fill="x", pady=(3, 0))
    return box


def kv_row(parent, key, value, c, bg_key="card", mono=False, value_color=None,
           wrap=520, pady=3):
    """键值行：左侧固定宽度标签，右侧可换行值。"""
    bg = c[bg_key]
    f = tk.Frame(parent, bg=bg)
    f.pack(fill="x", pady=pady)
    tk.Label(f, text=key, bg=bg, fg=c["text_muted"], font=ui_font(9),
             width=14, anchor="nw").pack(side="left", anchor="n")
    tk.Label(f, text=str(value) if value not in (None, "") else "—", bg=bg,
             fg=value_color or c["text"],
             font=mono_font(9) if mono else ui_font(9),
             anchor="w", justify="left", wraplength=wrap).pack(side="left", fill="x", expand=True)
    return f


def divider(parent, c, pady=SP["sm"]):
    tk.Frame(parent, bg=c["divider"], height=1).pack(fill="x", pady=pady)


def empty_state(parent, c, title, desc, icon="list", bg_key="app"):
    """空态提示：不使用任何伪造数据。"""
    bg = c[bg_key]
    box = tk.Frame(parent, bg=bg)
    box.pack(fill="both", expand=True, pady=48)
    cv = tk.Canvas(box, width=44, height=44, bg=bg, highlightthickness=0)
    cv.pack()
    draw_icon(cv, icon, 22, 22, 26, c["text_muted"], 1.4)
    tk.Label(box, text=title, bg=bg, fg=c["text_secondary"], font=ui_font(11, "bold")).pack(pady=(10, 4))
    tk.Label(box, text=desc, bg=bg, fg=c["text_muted"], font=ui_font(9),
             wraplength=520, justify="center").pack()
    return box
