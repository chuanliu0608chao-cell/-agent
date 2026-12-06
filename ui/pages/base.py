# -*- coding: utf-8 -*-
"""页面基类：统一标题区、滚动主体、刷新协议。

两种形态：
- 独立页（默认）：自带标题区 + 滚动容器，作为主标签使用；
- 嵌入式（embedded=True）：由 SectionPage 创建，只渲染「动作条 + 内容区」，
  画进宿主标签的滚动区里，避免嵌套滚动条，用于多子页签收敛。
"""
import tkinter as tk

from ui.theme import SP, ui_font
from ui.widgets import ScrollFrame, Button


class Page(tk.Frame):
    """所有页面的基类。

    - header：页面标题 + 副标题 + 右侧动作区（每个页面自己填）
    - body：可滚动内容区（独立页时宽度跟随窗口）
    - refresh()：每次切换到本页时调用，用真实状态重绘
    """

    title = ""
    subtitle = ""

    def __init__(self, parent, app, embedded: bool = False):
        self.app = app
        self.c = app.palette
        self.embedded = embedded
        super().__init__(parent, bg=self.c["app"])
        if embedded:
            # 动作条（右对齐，放本页的 header 按钮）+ 内容区，均画进宿主滚动区，
            # 避免嵌套滚动条；本 Frame 自身由宿主 pack。
            self.header_actions = tk.Frame(self, bg=self.c["app"])
            self.header_actions.pack(fill="x", anchor="e", pady=(0, SP["sm"]))
            self.body = tk.Frame(self, bg=self.c["app"])
            self.body.pack(fill="x")
            self.scroll = None
        else:
            self._build_header()
            self._after_header()
            self.scroll = ScrollFrame(self, bg=self.c["app"])
            self.scroll.pack(fill="both", expand=True, padx=SP["xl"], pady=(0, SP["lg"]))
            self.body = self.scroll.body

    def _after_header(self):
        """独立页形态的扩展点：header 之后、滚动区之前。宿主页在这里插子页签栏。"""

    # ---------------------------------------------------------------- header
    def _build_header(self):
        c = self.c
        bar = tk.Frame(self, bg=c["app"], height=72)
        bar.pack(fill="x", padx=SP["xl"], pady=(SP["lg"], SP["sm"]))
        left = tk.Frame(bar, bg=c["app"])
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=self.title, bg=c["app"], fg=c["text"],
                 font=ui_font(17, "bold"), anchor="w").pack(fill="x")
        self.sub_label = tk.Label(left, text=self.subtitle, bg=c["app"],
                                  fg=c["text_muted"], font=ui_font(9),
                                  anchor="w", justify="left")
        self.sub_label.pack(fill="x", pady=(2, 0))
        self.header_actions = tk.Frame(bar, bg=c["app"])
        self.header_actions.pack(side="right", anchor="n")

    def add_header_button(self, text, command, variant="secondary", icon=None, width=None):
        b = Button(self.header_actions, text, command=command, variant=variant,
                   c=self.c, icon=icon, width=width, height=32)
        b.pack(side="right", padx=(SP["sm"], 0))
        return b

    def set_subtitle(self, text):
        if not self.embedded and hasattr(self, "sub_label"):
            self.sub_label.configure(text=text)

    # ---------------------------------------------------------------- content
    def clear_body(self):
        if self.embedded:
            for w in self.body.winfo_children():
                w.destroy()
        else:
            self.scroll.clear()
            self.scroll.scroll_top()

    def refresh(self):
        """子类实现：用真实状态重绘。默认什么都不做。"""
        pass

    def on_data_changed(self):
        """诊断数据变化时的钩子。默认重绘；不关心数据的页面可覆盖为空实现。"""
        self.refresh()

    def on_show(self):
        self.refresh()


class SectionPage(Page):
    """主标签宿主页：标题 + 子页签栏 + 统一滚动区。

    把 11 个旧页面收敛成 5 个主标签而不丢能力：
    - 子页签 = 原页面类，以 embedded 形态画进本页滚动区（无嵌套滚动条）；
    - 子页签实例常驻（切走 pack_forget、切回 pack），会话状态（表单、结果）不丢；
    - 数据变化（诊断完成）广播给当前可见子页签；
    - 子页签间跳转：navigate 旧 key 由 MainWindow 映射到「宿主页 + 子页签」。
    """

    def __init__(self, parent, app, sections):
        """sections: [(key, 标题, PageClass), ...]，顺序即子页签顺序。"""
        self.sections = sections
        self._section_cls = {k: cls for (k, _l, cls) in sections}
        self._active_sub = sections[0][0]
        self._sub_pages = {}
        self._tab_buttons = {}
        super().__init__(parent, app)

    def _after_header(self):
        c = self.c
        bar = tk.Frame(self, bg=c["app"])
        bar.pack(fill="x", padx=SP["xl"], pady=(0, SP["sm"]))
        for key, label, _cls in self.sections:
            b = Button(bar, label, command=lambda k=key: self.switch_to(k),
                       variant="tab" if key == self._active_sub else "ghost",
                       c=c, height=32, font_size=10,
                       bold=(key == self._active_sub), padx=18)
            b.pack(side="left", padx=(0, 4))
            self._tab_buttons[key] = b

    def _paint_tabs(self):
        for key, b in self._tab_buttons.items():
            active = key == self._active_sub
            b.set_variant("tab" if active else "ghost")
            label = dict((k, l) for (k, l, _c) in self.sections)[key]
            b.set_text(label)
            b._font = ui_font(10, "bold" if active else "normal")
            b._draw()

    # ---------------------------------------------------------------- 切换
    def _ensure_sub(self, key):
        if key in self._sub_pages:
            return self._sub_pages[key]
        cls = self._section_cls[key]
        page = cls(self.body, self.app, embedded=True)
        self._sub_pages[key] = page
        return page

    def switch_to(self, key):
        """切到指定子页签：旧页隐藏、新页创建并显示（首次才触发其 on_show）。"""
        if key not in self._section_cls:
            return
        prev = self._active_sub
        self._active_sub = key
        if key != prev:
            cur = self._sub_pages.get(prev)
            if cur is not None:
                cur.pack_forget()
        nxt = self._ensure_sub(key)
        if not nxt.winfo_ismapped():
            nxt.pack(fill="x")
            try:
                nxt.on_show()
            except Exception:
                import traceback
                traceback.print_exc()
        self._paint_tabs()

    # 当前可见子页签（跨页跳转的目标实例）
    @property
    def active_subpage(self):
        return self._sub_pages.get(self._active_sub)

    # ---------------------------------------------------------------- 协议覆写
    def refresh(self):
        """顶栏「刷新」：只刷新当前子页签内容。"""
        page = self._ensure_sub(self._active_sub)
        if not page.winfo_ismapped():
            page.pack(fill="x")
        try:
            page.refresh()
        except Exception:
            import traceback
            traceback.print_exc()

    def on_data_changed(self):
        page = self._sub_pages.get(self._active_sub)
        if page is not None:
            try:
                page.on_data_changed()
            except Exception:
                import traceback
                traceback.print_exc()

    def on_show(self):
        """宿主被（重新）打开：确保当前子页签已构建并刷新其视图。

        只有当前子页签会动；隐藏子页签保持原状态（会话数据不丢），
        切回时经 switch_to 重建视图。
        """
        page = self._ensure_sub(self._active_sub)
        if not page.winfo_ismapped():
            page.pack(fill="x")
        try:
            page.on_show()
        except Exception:
            import traceback
            traceback.print_exc()
