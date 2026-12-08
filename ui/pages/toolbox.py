# -*- coding: utf-8 -*-
"""工具箱（v3.3）—— 图吧工具箱式分类工具架。

布局：
    左：分类栏（概览 / 打印工具 / 网络工具 / 系统优化 / 系统维护 / 硬件检测 / ...）
    右：搜索 + 工具卡片网格；系统优化分类顶部保留「一键计划」。

来源分三类：
- 内置：core.actions / core.toolbox 的白名单动作、系统面板、只读诊断；
- 工具架：%LOCALAPPDATA%\\PrinterAgent\\toolshelf\\<分类>\\ 下用户放的工具；
- 外部源：配置里登记的目录（默认索引 U 盘调试软件目录 + 图吧工具箱）。

安全模型不变：变更类动作一律 Helper 提权 + 回读验证；外部工具只启动不传参。
"""
import json
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
from typing import Any, Dict, List, Optional

import ui.adapters as api
from ui.theme import mono_font, ui_font, SP
from ui.pages.base import Page
from ui.widgets import Button, Chip, ScrollFrame, divider
from ui.components import draw_icon

RISK_META = {
    "low": ("pass", "低风险"),
    "medium": ("warn", "中风险"),
    "high": ("fail", "高风险"),
}

KIND_META = {
    "readonly": ("primary", "只读诊断"),
    "panel": ("unknown", "系统面板"),
    "exe": ("pass", "本机工具"),
    "folder": ("unknown", "打开目录"),
    "archive": ("warn", "压缩包"),
    "dialog": ("primary", "交互工具"),
}


class ToolboxPage(Page):
    key = "toolbox"
    title = "工具箱"
    subtitle = "分类工具架 · 内置白名单动作 + 本机工具 + 系统优化一键计划"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.data: Dict[str, Any] = {}
        self.logs: List[str] = []
        self._busy = False
        self._loading = False
        self._plan_running = False

        self._cat_key = "overview"
        self._cats: List[Dict[str, Any]] = []
        self._root: Optional[tk.Frame] = None
        self._loading_frame: Optional[tk.Frame] = None
        self._content: Optional[tk.Frame] = None
        self._log_box: Optional[tk.Frame] = None
        self._scroll_hidden = False
        self._search_var = tk.StringVar(value="")
        self._repo_cat = ""
        self._repo_data: Optional[Dict[str, Any]] = None
        # 搜索回调只注册一次；_render 会重建输入框，重复注册会叠加回调
        self._search_var.trace_add("write", self._on_search_changed)

        self.add_header_button("刷新", self.reload, "ghost")
        self.add_header_button("导入工具", self._import_tools, "secondary")
        self.add_header_button("设置仓库", self._choose_repo_root, "ghost")
        self.add_header_button("打开工具目录", self._open_shelf_dir, "primary")
        self._hide_page_scroll()

    def _hide_page_scroll(self):
        """工具架/会话页使用自己的滚动区，隐藏页面级滚动条。"""
        if not self._scroll_hidden:
            try:
                self.scroll.pack_forget()
            except Exception:
                pass
            self._scroll_hidden = True

    # ---------------------------------------------------------------- 生命周期
    def on_show(self):
        # 只有首次进入才扫描；切回时保留工具架现场，要用顶栏「刷新」才重扫
        super().on_show()

    def refresh(self):
        self.reload()

    def on_data_changed(self):
        """诊断结果变化不影响工具架，避免重扫打断当前浏览。"""
        pass

    def reload(self):
        if self._loading:
            return
        self._loading = True
        self._hide_page_scroll()
        c = self.c
        if self._root is not None:
            try:
                self._root.destroy()
            except Exception:
                pass
            self._root = None
        if getattr(self, "_loading_frame", None) is not None:
            try:
                self._loading_frame.destroy()
            except Exception:
                pass
        self.clear_body()
        self._loading_frame = tk.Frame(self, bg=c["app"])
        self._loading_frame.pack(fill="both", expand=True, padx=SP["xl"], pady=SP["lg"])
        tk.Label(self._loading_frame, text="正在扫描工具架与本机状态…", bg=c["app"],
                 fg=c["text_muted"], font=ui_font(9)).pack(anchor="w")
        api.load_toolbox(self._on_fast_loaded, self._on_error, self, fast=True)

    def _on_fast_loaded(self, data):
        self._loading = False
        self.data.update(data or {})
        self._render()
        self._loading = True
        api.load_toolbox(self._on_loaded, self._on_fast_error, self)

    def _on_loaded(self, data):
        self._loading = False
        self.data.update(data or {})
        self._render()

    def _on_fast_error(self, exc):
        self._loading = False
        self.logs.append("补充采集失败：{}".format(exc))

    def _on_error(self, exc):
        self._loading = False
        c = self.c
        if getattr(self, "_loading_frame", None) is not None:
            try:
                self._loading_frame.destroy()
            except Exception:
                pass
        self.clear_body()
        tk.Label(self.body, text="采集失败：{}".format(exc), bg=c["app"],
                 fg=c["fail"], font=ui_font(9), justify="left",
                 wraplength=900).pack(anchor="w", pady=SP["lg"])

    # ---------------------------------------------------------------- 主布局
    def _render(self):
        self.clear_body()
        c = self.c
        self._hide_page_scroll()
        if getattr(self, "_loading_frame", None) is not None:
            try:
                self._loading_frame.destroy()
            except Exception:
                pass
            self._loading_frame = None
        if self._root is not None:
            try:
                self._root.destroy()
            except Exception:
                pass

        self._cats = api.toolshelf_categories()

        outer = tk.Frame(self, bg=c["app"])
        outer.pack(fill="both", expand=True, padx=SP["xl"], pady=(0, SP["lg"]))
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(0, weight=1)
        self._root = outer

        # 左：分类栏（固定，不随右侧滚动）
        rail = tk.Frame(outer, bg=c["sidebar"], width=188)
        rail.grid(row=0, column=0, sticky="nsw")
        rail.grid_propagate(False)
        tk.Label(rail, text="分类", bg=c["sidebar"], fg=c["text_muted"],
                 font=ui_font(8, "bold"), anchor="w").pack(fill="x", padx=14, pady=(6, 6))
        for cat in self._cats:
            self._rail_button(rail, cat).pack(fill="x", padx=8, pady=1)
        tk.Frame(rail, bg=c["border"], height=1).pack(fill="x", padx=12, pady=(8, 6))
        tk.Label(rail, text="把 exe 放进工具目录\n或点右上「导入工具」",
                 bg=c["sidebar"], fg=c["text_muted"], font=ui_font(8),
                 justify="left", anchor="w").pack(fill="x", padx=14, pady=(0, 8))

        # 右：搜索 + 独立滚动内容
        right = tk.Frame(outer, bg=c["app"])
        right.grid(row=0, column=1, sticky="nsew", padx=(SP["lg"], 0))

        top = tk.Frame(right, bg=c["app"])
        top.pack(fill="x")
        tk.Label(top, text="搜索", bg=c["app"], fg=c["text_muted"],
                 font=ui_font(9)).pack(side="left")
        entry = tk.Entry(top, textvariable=self._search_var, bg=c["input"], fg=c["text"],
                         insertbackground=c["text"], relief="flat", font=ui_font(9),
                         highlightthickness=1, highlightbackground=c["border"],
                         highlightcolor=c["primary"])
        entry.pack(side="left", fill="x", expand=True, padx=(8, SP["md"]), ipady=4)
        tk.Label(top, text="搜索工具名 / 分类", bg=c["app"], fg=c["text_muted"],
                 font=ui_font(8)).pack(side="left")

        scroller = ScrollFrame(right, bg=c["app"])
        scroller.pack(fill="both", expand=True, pady=(SP["md"], 0))
        self._content = scroller.body
        self._render_content()

    def _on_search_changed(self, *_args):
        if self._content is not None:
            self._render_content()

    def _rail_button(self, parent, cat: Dict[str, Any]):
        c = self.c
        selected = (cat["key"] == self._cat_key)
        bg = c["primary_soft"] if selected else c["sidebar"]
        fg = c["primary"] if selected else c["text_secondary"]

        frame = tk.Frame(parent, bg=bg, cursor="hand2")
        icon = tk.Canvas(frame, width=20, height=20, bg=bg, highlightthickness=0)
        icon.pack(side="left", padx=(8, 6), pady=6)
        draw_icon(icon, cat.get("icon") or "file", 10, 10, 15, fg, 1.4)

        count = len(cat.get("items") or [])
        label_text = cat["name"]
        if cat.get("kind") == "tools" and count:
            label_text = "{}  {}".format(cat["name"], count)
        label = tk.Label(frame, text=label_text, bg=bg, fg=fg,
                         font=ui_font(9, "bold" if selected else "normal"),
                         anchor="w")
        label.pack(side="left", fill="x", expand=True, pady=6)

        def _click(_e=None, key=cat["key"]):
            self._cat_key = key
            self._render()

        for w in (frame, icon, label):
            w.bind("<Button-1>", _click)
        return frame

    # ---------------------------------------------------------------- 内容区
    def _render_content(self):
        if self._content is None:
            return
        for w in self._content.winfo_children():
            w.destroy()
        self._log_box = None

        q = self._search_var.get().strip().lower()
        if q:
            items = []
            for cat in self._cats:
                for it in cat.get("items") or []:
                    blob = "{} {} {}".format(it.get("name", ""), it.get("desc", ""), cat["name"]).lower()
                    if q in blob:
                        items.append(it)
            # 软件仓库也参与搜索
            try:
                for it in api.software_repo_search(q, limit=60):
                    items.append(self._repo_card_item(it))
            except Exception:
                pass
            self._section_title(self._content, "搜索结果",
                                "共 {} 项 · 关键词「{}」".format(len(items), q))
            if items:
                self._tool_grid(self._content, items)
            else:
                self._empty(self._content, "没有匹配的工具", "换个关键词，或点「导入工具」添加。")
            return

        if self._cat_key == "overview":
            self._render_overview(self._content)
            return

        cat = next((x for x in self._cats if x["key"] == self._cat_key), None)
        if cat is None:
            self._empty(self._content, "分类不存在", "点左侧分类切换。")
            return
        if cat.get("kind") == "repo":
            self._render_repo(self._content)
            return
        self._section_title(self._content, cat["name"], cat.get("desc") or "")
        if cat["items"]:
            self._tool_grid(self._content, cat["items"])
        else:
            self._empty(self._content, "这个分类还是空的",
                        "把 exe 放进 %LOCALAPPDATA%\\PrinterAgent\\toolshelf\\{}，"
                        "或点右上「导入工具」。".format(cat["name"]))
        self._render_log(self._content)

    def _section_title(self, parent, title, sub=""):
        c = self.c
        row = tk.Frame(parent, bg=c["app"])
        row.pack(fill="x", pady=(0, SP["md"]))
        tk.Label(row, text=title, bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")
        if sub:
            tk.Label(row, text=sub, bg=c["app"], fg=c["text_muted"],
                     font=ui_font(8)).pack(side="left", padx=(8, 0))

    def _empty(self, parent, title, desc):
        c = self.c
        box = tk.Frame(parent, bg=c["card"], highlightbackground=c["border"],
                       highlightthickness=1)
        box.pack(fill="x", pady=SP["md"])
        tk.Label(box, text=title, bg=c["card"], fg=c["text"],
                 font=ui_font(10, "bold")).pack(anchor="w", padx=SP["lg"], pady=(SP["lg"], 2))
        tk.Label(box, text=desc, bg=c["card"], fg=c["text_muted"], font=ui_font(9),
                 justify="left", wraplength=760).pack(anchor="w", padx=SP["lg"], pady=(0, SP["lg"]))

    # ---------------------------------------------------------------- 概览
    def _render_overview(self, parent):
        c = self.c
        sp = self.data.get("spooler") or {}
        printers = self.data.get("printers") or []
        jobs = self.data.get("jobs") or []
        ips = self.data.get("ip") or []
        ipv4 = ""
        for row in ips:
            if row.get("ipv4"):
                ipv4 = str(row["ipv4"]).split(",")[0]
                break

        self._section_title(parent, "概览", "本机状态与常用入口")

        stats = tk.Frame(parent, bg=c["app"])
        stats.pack(fill="x", pady=(0, SP["md"]))
        for i in range(4):
            stats.columnconfigure(i, weight=1, uniform="stat")

        def _stat(col, label, value, color):
            box = tk.Frame(stats, bg=c["card"], highlightbackground=c["border"],
                           highlightthickness=1)
            box.grid(row=0, column=col, sticky="nsew",
                     padx=(0, SP["md"]) if col < 3 else (0, 0))
            tk.Label(box, text=label, bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8)).pack(anchor="w", padx=SP["md"], pady=(SP["md"], 2))
            tk.Label(box, text=value, bg=c["card"], fg=color,
                     font=ui_font(12, "bold")).pack(anchor="w", padx=SP["md"], pady=(0, SP["md"]))

        status = str(sp.get("status") or "未知")
        _stat(0, "Print Spooler", status,
              c["pass"] if status.lower() == "running" else c["fail"])
        _stat(1, "打印机", "{} 台".format(len(printers)), c["text"])
        _stat(2, "队列作业", "{} 个".format(len(jobs)),
              c["warn"] if jobs else c["text"])
        _stat(3, "本机 IPv4", ipv4 or "—", c["primary"])

        # 快速入口
        quick = tk.Frame(parent, bg=c["app"])
        quick.pack(fill="x", pady=(0, SP["lg"]))
        for text, cmd, variant in (
            ("开始智能诊断", lambda: self.app.navigate("diagnosis"), "primary"),
            ("智能修复", lambda: self.app.navigate("repair"), "secondary"),
            ("快照管理", lambda: self.app.navigate("snapshots"), "secondary"),
            ("一键系统优化", self._run_optim_plan, "success"),
        ):
            Button(quick, text, command=cmd, variant=variant, c=c,
                   height=30, width=132, font_size=9).pack(side="left", padx=(0, SP["sm"]))

        # 常用工具
        self._section_title(parent, "常用工具", "点击卡片执行或打开")
        picks: List[Dict[str, Any]] = []
        wanted = ["restart_spooler", "purge_spool_files", "ping", "scan", "ip",
                  "optim_plan", "bsod_logs", "antivirus_status", "time_status"]
        flat = {it.get("id"): it for cat in self._cats for it in cat.get("items") or []}
        for wid in wanted:
            if wid in flat:
                picks.append(flat[wid])
        if picks:
            self._tool_grid(parent, picks[:6])
        self._render_log(parent)

    # ---------------------------------------------------------------- 软件仓库
    def _render_repo(self, parent):
        c = self.c
        data = api.software_repo_scan()
        self._repo_data = data

        self._section_title(parent, "软件仓库",
                            data.get("root") or api.software_repo_root())

        if not data.get("exists"):
            self._empty(parent, "找不到软件仓库",
                        (data.get("error") or "") +
                        "\n\n默认目录：F:\\05-软件工具\\收藏软件库。"
                        "请在系统设置里修改 software_repo.root，或插好 U 盘后点「刷新」。")
            return

        cats = data.get("categories") or []
        total = data.get("total") or 0
        tk.Label(parent, text="共 {} 个分类 · {} 个条目（只建索引，不复制文件）".format(len(cats), total),
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(anchor="w", pady=(0, SP["sm"]))

        # 分类胶囊：多行网格，避免分类过多时超出右边界
        chips = tk.Frame(parent, bg=c["app"])
        chips.pack(fill="x", pady=(0, SP["md"]))
        chip_cols = 5
        for i in range(chip_cols):
            chips.columnconfigure(i, weight=1, uniform="repo_chip")
        self._repo_chip(chips, "全部", "", len(cats), total, 0, 0)
        for idx, cat in enumerate(cats, start=1):
            r, col = divmod(idx, chip_cols)
            self._repo_chip(chips, cat["name"], cat["name"],
                            len(cat.get("items") or []), None, r, col)

        # 条目
        if self._repo_cat:
            items = []
            for cat in cats:
                if cat["name"] == self._repo_cat:
                    items = list(cat.get("items") or [])
                    break
        else:
            items = []
            for cat in cats:
                items.extend(cat.get("items") or [])

        shown = items[:72]
        cards = [self._repo_card_item(it) for it in shown]
        if cards:
            self._tool_grid(parent, cards)
        else:
            self._empty(parent, "这个分类没有条目", "换个分类，或用右上角搜索。")
        if len(items) > len(shown):
            tk.Label(parent, text="共 {} 项，已显示前 {} 项；点上方分类或搜索可缩小范围。".format(
                len(items), len(shown)), bg=c["app"], fg=c["text_muted"],
                font=ui_font(8)).pack(anchor="w", pady=(SP["sm"], 0))
        self._render_log(parent)

    def _repo_chip(self, parent, text, key, count, total, row=0, col=0):
        c = self.c
        selected = (self._repo_cat == key)
        bg = c["primary_soft"] if selected else c["card"]
        fg = c["primary"] if selected else c["text_secondary"]
        label = text if total is None else "{} ({})".format(text, total)
        lab = tk.Label(parent, text=label, bg=bg, fg=fg, font=ui_font(8, "bold" if selected else "normal"),
                       padx=10, pady=5, cursor="hand2",
                       highlightbackground=c["border"], highlightthickness=1)
        lab.grid(row=row, column=col, sticky="w", padx=(0, 6), pady=2)

        def _click(_e=None, k=key):
            self._repo_cat = k
            self._render_content()

        lab.bind("<Button-1>", _click)

    def _repo_card_item(self, it: Dict[str, Any]) -> Dict[str, Any]:
        kind = it.get("kind")
        mapping = {
            "installer": "repo_install",
            "script": "repo_script",
            "portable": "repo_portable",
            "folder": "repo_folder",
            "archive": "repo_archive",
            "file": "repo_folder",
        }
        parts = [it.get("category") or ""]
        size = int(it.get("size") or 0)
        if size:
            parts.append(self._human_size(size))
        if it.get("desc"):
            parts.append(it["desc"])
        return {
            "kind": mapping.get(kind, "repo_folder"),
            "id": it.get("path"),
            "path": it.get("path"),
            "exe": it.get("exe") or "",
            "name": it.get("name") or "?",
            "desc": " · ".join(p for p in parts if p),
            "risk": None,
            "icon": it.get("icon") or "file",
            "source": "repo",
        }

    @staticmethod
    def _human_size(size: int) -> str:
        n = float(size)
        for unit in ("B", "KB", "MB", "GB"):
            if n < 1024 or unit == "GB":
                return ("%.0f %s" if unit == "B" else "%.1f %s") % (n, unit)
            n /= 1024.0
        return "%.1f GB" % n

    # ---------------------------------------------------------------- 工具网格
    def _tool_grid(self, parent, items: List[Dict[str, Any]], cols: int = 3):
        c = self.c
        grid = tk.Frame(parent, bg=c["app"])
        grid.pack(fill="x")
        for i in range(cols):
            grid.columnconfigure(i, weight=1, uniform="tool")

        for idx, item in enumerate(items):
            r, col = divmod(idx, cols)
            self._tool_card(grid, item, r, col, cols)

    def _tool_card(self, grid, item: Dict[str, Any], row: int, col: int, cols: int):
        c = self.c
        card = tk.Frame(grid, bg=c["card"], cursor="hand2",
                        highlightbackground=c["border"], highlightthickness=1)
        card.grid(row=row, column=col, sticky="nsew",
                  padx=(0, SP["md"]) if col < cols - 1 else (0, 0),
                  pady=(0, SP["md"]))

        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="both", expand=True, padx=SP["md"], pady=SP["md"])
        # 行 1 吃掉多余高度，让徽标始终贴底，同一行卡片观感齐平
        inner.columnconfigure(0, weight=1)
        inner.rowconfigure(1, weight=1)

        head = tk.Frame(inner, bg=c["card"])
        head.grid(row=0, column=0, sticky="ew")
        icon = tk.Canvas(head, width=22, height=22, bg=c["card"], highlightthickness=0)
        icon.pack(side="left", padx=(0, 6))
        draw_icon(icon, item.get("icon") or "tool", 11, 11, 16,
                  c["primary"] if item.get("primary") else c["text_secondary"], 1.4)
        tk.Label(head, text=item.get("name", "?"), bg=c["card"], fg=c["text"],
                 font=ui_font(9, "bold"), anchor="w",
                 wraplength=190, justify="left").pack(side="left", fill="x", expand=True)

        desc = str(item.get("desc") or "")
        if len(desc) > 120:
            desc = desc[:118] + "…"
        tk.Label(inner, text=desc, bg=c["card"], fg=c["text_muted"],
                 font=ui_font(8), anchor="nw", justify="left",
                 wraplength=210).grid(row=1, column=0, sticky="new", pady=(6, 6))

        badges = tk.Frame(inner, bg=c["card"])
        badges.grid(row=2, column=0, sticky="w")
        kind = item.get("kind")
        risk = item.get("risk")
        if risk and risk in RISK_META:
            key, text = RISK_META[risk]
            Chip(badges, text, c[key], soft=c.get(key + "_soft"), c=c,
                 height=20, font_size=8).pack(side="left", padx=(0, 5))
        elif kind in KIND_META:
            key, text = KIND_META[kind]
            Chip(badges, text, c[key], soft=c.get(key + "_soft"), c=c,
                 height=20, font_size=8).pack(side="left", padx=(0, 5))
        if item.get("sensitive"):
            Chip(badges, "敏感工具", c["fail"], soft=c.get("fail_soft"), c=c,
                 height=20, font_size=8).pack(side="left")

        # 点击（含所有子控件）
        def _run(_e=None, it=item):
            self._dispatch(it)

        self._bind_tree(card, _run)
        card.bind("<Enter>", lambda _e: card.configure(highlightbackground=c["primary"]))
        card.bind("<Leave>", lambda _e: card.configure(highlightbackground=c["border"]))

    def _bind_tree(self, widget, fn):
        widget.bind("<Button-1>", fn)
        for child in widget.winfo_children():
            self._bind_tree(child, fn)

    # ---------------------------------------------------------------- 分发
    def _dispatch(self, item: Dict[str, Any]):
        kind = item.get("kind")
        if kind == "action":
            self.run_action(item["id"])
        elif kind == "panel":
            self.open_panel(item["id"])
        elif kind == "readonly":
            self._run_readonly(item["id"])
        elif kind == "dialog":
            self._open_dialog(item["id"])
        elif kind == "plan":
            self._run_optim_plan()
        elif kind == "exe":
            self._launch_exe(item)
        elif kind == "archive":
            messagebox.showinfo("压缩包", "这是压缩包，需要先手动解压：\n{}".format(item.get("path")))
            api.toolshelf_open(item.get("path") or "")
        elif kind == "folder":
            if not api.toolshelf_open(item.get("path") or ""):
                messagebox.showerror("打开失败", "无法打开目录。")
        elif kind in ("repo_install", "repo_script", "repo_portable"):
            self._launch_repo(item)
        elif kind == "repo_archive":
            res = api.software_repo_launch(item.get("path") or "")
            messagebox.showinfo("压缩包", res.get("message") or "已打开所在目录。")
        elif kind == "repo_folder":
            res = api.software_repo_launch(item.get("path") or "")
            if not res.get("ok"):
                messagebox.showerror("打开失败", res.get("message") or "")
        elif kind == "cleanup":
            self._dialog_cleanup(item["id"])

    # ---------------------------------------------------------------- 外部工具
    # ---------------------------------------------------------------- 厂商清理
    def _dialog_cleanup(self, vendor: str):
        c = self.c
        prof = next((p for p in api.cleanup_profiles() if p["id"] == vendor), None)
        name = (prof or {}).get("name", vendor)

        win = tk.Toplevel(self)
        win.title("安全软件残留清理 - {}".format(name))
        win.configure(bg=c["app"])
        win.geometry("760x560")
        win.transient(self.winfo_toplevel())
        win.grab_set()

        tk.Label(win, text="{} 残留清理".format(name), bg=c["app"], fg=c["text"],
                 font=ui_font(11, "bold")).pack(anchor="w", padx=SP["lg"], pady=(SP["lg"], 2))
        tk.Label(win, text="先扫描命中项；清理前会备份启动项并生成删除清单。",
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(anchor="w", padx=SP["lg"])

        frame = tk.Frame(win, bg=c["input"], highlightbackground=c["border"], highlightthickness=1)
        frame.pack(fill="both", expand=True, padx=SP["lg"], pady=SP["sm"])
        text = tk.Text(frame, bg=c["input"], fg=c["text_secondary"], relief="flat",
                       font=mono_font(9), wrap="word", padx=10, pady=8)
        sb = tk.Scrollbar(frame, command=text.yview)
        text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.insert("1.0", "正在扫描残留…")
        text.configure(state="disabled")

        def _set_text(value):
            if not win.winfo_exists():
                return
            text.configure(state="normal")
            text.delete("1.0", "end")
            text.insert("1.0", value or "（无内容）")
            text.configure(state="disabled")

        def _scan_err(exc):
            _set_text("扫描失败：{}".format(exc))

        api.run_async(self, lambda: api.cleanup_scan_text(vendor), _set_text, _scan_err)

        foot = tk.Frame(win, bg=c["app"])
        foot.pack(fill="x", padx=SP["lg"], pady=(0, SP["lg"]))

        def _official():
            path = api.cleanup_official_tool(vendor)
            if not path:
                messagebox.showinfo("未找到", "软件仓库里没有找到该厂商的官方卸载工具。", parent=win)
                return
            if messagebox.askokcancel("运行官方卸载工具", path + "\n\n先运行官方卸载器更安全，继续？",
                                      icon="warning", parent=win):
                api.software_repo_launch(path)

        def _clean():
            if not messagebox.askokcancel(
                    "高风险清理",
                    "将停止相关进程，并删除厂商服务/驱动、目录、启动项、计划任务。\n"
                    "清理前会自动导出启动项备份，并创建系统快照。\n\n确认继续？",
                    icon="warning", parent=win):
                return
            typed = simpledialog.askstring(
                "最后确认", "要执行「{}」清理请输入 CONFIRM：".format(name), parent=win)
            if (typed or "").strip().upper() != "CONFIRM":
                return
            win.destroy()
            api.run_async(self, lambda: api.cleanup_run(vendor),
                          self._on_cleanup_done, self._on_cleanup_error)

        Button(foot, "执行清理（高风险）", command=_clean, variant="danger", c=self.c,
               height=30, width=140, font_size=9).pack(side="right")
        Button(foot, "先跑官方卸载工具", command=_official, variant="secondary", c=self.c,
               height=30, width=150, font_size=9).pack(side="right", padx=(0, SP["sm"]))
        Button(foot, "关闭", command=win.destroy, variant="ghost", c=self.c,
               height=30, width=80, font_size=9).pack(side="right", padx=(0, SP["sm"]))

    def _on_cleanup_done(self, result: Dict[str, Any]):
        lines = ["厂商：{}".format(result.get("vendor_name") or result.get("vendor") or "")]
        if result.get("ok"):
            lines.append("✅ 清理脚本已执行")
        else:
            lines.append("❌ 执行失败：{}".format(result.get("error") or "未知错误"))
        if result.get("result"):
            lines.append("输出：{}".format(result["result"]))
        if result.get("verify"):
            lines.append("验证：{}".format(result["verify"]))
        if result.get("snapshot_id"):
            lines.append("快照：{}".format(result["snapshot_id"]))
        lines.append("")
        lines.append("部分服务/驱动需要重启后才会彻底消失；建议重启一次再复查。")
        self._append_log("厂商清理完成：{}".format(result.get("vendor_name") or result.get("vendor")))
        self._paint_log()
        self._show_text_dialog("清理结果", "\n".join(lines))

    def _on_cleanup_error(self, exc):
        self._show_text_dialog("清理失败", str(exc))

    def _launch_repo(self, item: Dict[str, Any]):
        path = item.get("path") or ""
        is_install = item.get("kind") in ("repo_install", "repo_script")
        body = "{}\n\n{}".format(item.get("name"), path)
        if is_install:
            body += "\n\n将启动安装程序 / 脚本（可能弹 UAC）。"
        title = "运行安装包" if is_install else "启动工具"
        if not messagebox.askokcancel(title, body + "\n\n继续？", icon="warning"):
            return
        res = api.software_repo_launch(path)
        if res.get("ok"):
            self._append_log("已启动：{}".format(item.get("name")))
            self._paint_log()
        else:
            messagebox.showerror("启动失败", res.get("message") or path)

    def _launch_exe(self, item: Dict[str, Any]):
        path = item.get("path") or ""
        body = "{}\n\n{}".format(item.get("name"), path)
        if item.get("sensitive"):
            body = "⚠ 这是敏感工具，请确认来源可靠。\n\n" + body
        if not messagebox.askokcancel("启动工具", body + "\n\n启动这个程序？", icon="warning"):
            return
        if api.toolshelf_launch(path):
            self._append_log("已启动：{}".format(item.get("name")))
            self._paint_log()
        else:
            messagebox.showerror("启动失败", "无法启动：\n{}".format(path))

    def _import_tools(self):
        names = [c["name"] for c in self._cats if c["kind"] == "tools"]
        if not names:
            names = ["我的工具"]
        paths = filedialog.askopenfilenames(
            title="选择要导入的工具",
            filetypes=[("可执行文件", "*.exe *.bat *.cmd *.msc"), ("全部文件", "*.*")])
        if not paths:
            return
        target = self._ask_category(names)
        if not target:
            return
        copied = api.toolshelf_import(list(paths), target)
        if copied:
            messagebox.showinfo("导入完成", "已导入 {} 个工具到「{}」。".format(len(copied), target))
            self.reload()
        else:
            messagebox.showerror("导入失败", "没有文件被复制。")

    def _ask_category(self, names: List[str]) -> Optional[str]:
        c = self.c
        win = tk.Toplevel(self)
        win.title("选择分类")
        win.configure(bg=c["app"])
        win.geometry("320x{}".format(120 + 26 * min(len(names), 8)))
        win.transient(self.winfo_toplevel())
        win.grab_set()

        tk.Label(win, text="导入到哪个分类？", bg=c["app"], fg=c["text"],
                 font=ui_font(10, "bold")).pack(anchor="w", padx=SP["lg"], pady=(SP["lg"], SP["sm"]))
        var = tk.StringVar(value=names[0])
        box = tk.Frame(win, bg=c["app"])
        box.pack(fill="x", padx=SP["lg"])
        om = tk.OptionMenu(box, var, *names)
        om.configure(bg=c["input"], fg=c["text"], activebackground=c["card_hover"],
                     activeforeground=c["text"], highlightthickness=1,
                     highlightbackground=c["border"], relief="flat",
                     font=ui_font(9))
        om["menu"].configure(bg=c["card"], fg=c["text"], font=ui_font(9))
        om.pack(fill="x")

        result = {"value": None}

        def _ok():
            result["value"] = var.get()
            win.destroy()

        foot = tk.Frame(win, bg=c["app"])
        foot.pack(fill="x", padx=SP["lg"], pady=SP["lg"])
        Button(foot, "导入", command=_ok, variant="primary", c=c,
               height=30, width=90, font_size=9).pack(side="right")
        Button(foot, "取消", command=win.destroy, variant="ghost", c=c,
               height=30, width=90, font_size=9).pack(side="right", padx=(0, SP["sm"]))
        win.wait_window()
        return result["value"]

    def _open_shelf_dir(self):
        if not api.toolshelf_open(api.toolshelf_root()):
            messagebox.showerror("打开失败", "无法打开工具目录。")

    def _choose_repo_root(self):
        cur = api.software_repo_root()
        initial = cur if os.path.isdir(cur) else os.path.splitdrive(cur)[0] + "\\"
        path = filedialog.askdirectory(title="选择软件仓库根目录（U 盘软件总目录）",
                                       initialdir=initial)
        if not path:
            return
        api.software_repo_set_root(path)
        messagebox.showinfo("已保存", "软件仓库目录已改为：\n{}\n\n点「刷新」或重新进入本页生效。".format(path))
        self._cat_key = "software_repo"
        self.reload()

    # ---------------------------------------------------------------- 只读诊断
    def _run_readonly(self, key: str):
        title = {
            "bsod_logs": "蓝屏 / 系统错误日志",
            "time_status": "时间同步状态",
            "antivirus_status": "安全软件检测",
            "firewall_status": "防火墙配置",
            "runtime_status": "运行库 / .NET / DirectX",
        }.get(key, "只读诊断")

        def _ok(result):
            t, text = result if isinstance(result, tuple) else (title, str(result))
            self._show_text_dialog(t or title, text)

        def _err(exc):
            self._show_text_dialog(title, "读取失败：{}".format(exc))

        api.run_async(self, lambda: api.toolshelf_readonly(key), _ok, _err)

    def _show_text_dialog(self, title: str, text: str):
        c = self.c
        win = tk.Toplevel(self)
        win.title(title)
        win.configure(bg=c["app"])
        win.geometry("720x520")
        win.transient(self.winfo_toplevel())

        tk.Label(win, text=title, bg=c["app"], fg=c["text"],
                 font=ui_font(11, "bold")).pack(anchor="w", padx=SP["lg"], pady=(SP["lg"], SP["sm"]))
        frame = tk.Frame(win, bg=c["input"], highlightbackground=c["border"], highlightthickness=1)
        frame.pack(fill="both", expand=True, padx=SP["lg"], pady=(0, SP["md"]))
        text_w = tk.Text(frame, bg=c["input"], fg=c["text_secondary"], relief="flat",
                         font=mono_font(9), wrap="word", padx=10, pady=8,
                         insertbackground=c["text"])
        sb = tk.Scrollbar(frame, command=text_w.yview)
        text_w.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        text_w.pack(side="left", fill="both", expand=True)
        text_w.insert("1.0", text or "（无内容）")
        text_w.configure(state="disabled")

        Button(win, "关闭", command=win.destroy, variant="secondary", c=c,
               height=30, width=90, font_size=9).pack(anchor="e", padx=SP["lg"], pady=(0, SP["lg"]))

    # ---------------------------------------------------------------- 交互对话框
    def _open_dialog(self, key: str):
        if key == "ip":
            self._dialog_ip()
        elif key == "ping":
            self._dialog_ping()
        elif key == "scan":
            self._dialog_scan()

    def _dialog_ip(self):
        c = self.c
        adapters = self.data.get("adapters") or []
        names = [a.get("Name") for a in adapters if a.get("Name")]

        win = tk.Toplevel(self)
        win.title("IP 地址设置")
        win.configure(bg=c["app"])
        win.geometry("440x360")
        win.transient(self.winfo_toplevel())
        win.grab_set()

        tk.Label(win, text="IP 地址设置", bg=c["app"], fg=c["text"],
                 font=ui_font(11, "bold")).pack(anchor="w", padx=SP["lg"], pady=(SP["lg"], SP["sm"]))

        form = tk.Frame(win, bg=c["app"])
        form.pack(fill="x", padx=SP["lg"])

        def _field(label, default=""):
            row = tk.Frame(form, bg=c["app"])
            row.pack(fill="x", pady=3)
            tk.Label(row, text=label, bg=c["app"], fg=c["text_muted"], width=8,
                     anchor="w", font=ui_font(9)).pack(side="left")
            var = tk.StringVar(value=default)
            tk.Entry(row, textvariable=var, bg=c["input"], fg=c["text"],
                     insertbackground=c["text"], relief="flat", font=ui_font(9),
                     highlightthickness=1, highlightbackground=c["border"],
                     highlightcolor=c["primary"]).pack(side="left", fill="x", expand=True, ipady=3)
            return var

        adapter_var = tk.StringVar(value=names[0] if names else "")
        row = tk.Frame(form, bg=c["app"])
        row.pack(fill="x", pady=3)
        tk.Label(row, text="网卡", bg=c["app"], fg=c["text_muted"], width=8,
                 anchor="w", font=ui_font(9)).pack(side="left")
        if names:
            om = tk.OptionMenu(row, adapter_var, *names)
            om.configure(bg=c["input"], fg=c["text"], activebackground=c["card_hover"],
                         activeforeground=c["text"], highlightthickness=1,
                         highlightbackground=c["border"], relief="flat",
                         font=ui_font(9), width=30)
            om["menu"].configure(bg=c["card"], fg=c["text"], font=ui_font(9))
            om.pack(side="left", fill="x", expand=True)
        else:
            tk.Label(row, text="（无已连接网卡）", bg=c["app"], fg=c["text_muted"],
                     font=ui_font(9)).pack(side="left")

        ip_var = _field("IP", "")
        mask_var = _field("掩码", "255.255.255.0")
        gw_var = _field("网关", "")
        dns_var = _field("DNS", "")

        hint = tk.Label(win, text="执行期间当前网络会短暂中断。", bg=c["app"],
                        fg=c["text_muted"], font=ui_font(8))
        hint.pack(anchor="w", padx=SP["lg"], pady=(SP["sm"], 0))

        foot = tk.Frame(win, bg=c["app"])
        foot.pack(fill="x", padx=SP["lg"], pady=SP["lg"])

        def _apply():
            try:
                plan = api.build_ip_plan(adapter_var.get(), ip_var.get(), mask_var.get(),
                                         gw_var.get(), dns_var.get())
            except ValueError as exc:
                messagebox.showerror("参数不合法", str(exc), parent=win)
                return
            msg = ("网卡：{}\nIP：{}/{}\n网关：{}\nDNS：{}").format(
                plan["adapter"], plan["ip"], plan["prefix_len"],
                plan["gateway"] or "（不设置）", ", ".join(plan["dns"]) or "（不修改）")
            if not messagebox.askokcancel("确认修改 IP", msg + "\n\n确认执行？",
                                          icon="warning", parent=win):
                return
            win.destroy()
            self._busy = True
            self._append_log("提交 IP 变更：{} → {}".format(plan["adapter"], plan["ip"]))
            api.execute_payload_tool("apply_static_ip", {
                "adapter": plan["adapter"], "ip": plan["ip"], "mask": plan["mask"],
                "gateway": plan["gateway"], "dns": ", ".join(plan["dns"]),
            }, self._on_action_done, self._on_action_error, self)

        def _dhcp():
            adapter = adapter_var.get().strip()
            if not adapter:
                messagebox.showerror("缺少参数", "请先选择网卡。", parent=win)
                return
            if not messagebox.askokcancel("确认恢复 DHCP",
                                          "网卡：{}\n\n将改回自动获取 IP 与 DNS。".format(adapter),
                                          icon="warning", parent=win):
                return
            win.destroy()
            self._busy = True
            self._append_log("提交 DHCP 恢复：{}".format(adapter))
            api.execute_payload_tool("restore_dhcp", {"adapter": adapter},
                                     self._on_action_done, self._on_action_error, self)

        Button(foot, "应用静态 IP", command=_apply, variant="primary", c=c,
               height=30, width=110, font_size=9).pack(side="right")
        Button(foot, "恢复 DHCP", command=_dhcp, variant="secondary", c=c,
               height=30, width=100, font_size=9).pack(side="right", padx=(0, SP["sm"]))
        Button(foot, "取消", command=win.destroy, variant="ghost", c=c,
               height=30, width=80, font_size=9).pack(side="right", padx=(0, SP["sm"]))

    def _dialog_ping(self):
        c = self.c
        win = tk.Toplevel(self)
        win.title("Ping 连通性测试")
        win.configure(bg=c["app"])
        win.geometry("560x420")
        win.transient(self.winfo_toplevel())

        tk.Label(win, text="Ping 连通性测试", bg=c["app"], fg=c["text"],
                 font=ui_font(11, "bold")).pack(anchor="w", padx=SP["lg"], pady=(SP["lg"], SP["sm"]))
        top = tk.Frame(win, bg=c["app"])
        top.pack(fill="x", padx=SP["lg"])
        host_var = tk.StringVar(value="")
        tk.Entry(top, textvariable=host_var, bg=c["input"], fg=c["text"],
                 insertbackground=c["text"], relief="flat", font=ui_font(9),
                 highlightthickness=1, highlightbackground=c["border"],
                 highlightcolor=c["primary"]).pack(side="left", fill="x", expand=True, ipady=4)

        out = tk.Text(win, bg=c["input"], fg=c["text_secondary"], relief="flat",
                      font=mono_font(9), wrap="word", padx=10, pady=8, height=12)
        out.pack(fill="both", expand=True, padx=SP["lg"], pady=SP["sm"])

        def _go():
            host = host_var.get().strip()
            if not host:
                messagebox.showinfo("请填写目标", "请输入主机名或 IP。", parent=win)
                return
            out.delete("1.0", "end")
            out.insert("1.0", "正在 Ping {} …".format(host))

            def _done(text):
                out.delete("1.0", "end")
                out.insert("1.0", (text or "").strip()[:4000] or "（无输出）")

            def _err(exc):
                out.delete("1.0", "end")
                out.insert("1.0", "Ping 失败：{}".format(exc))

            api.ping_host(host, 4, _done, _err, self)

        Button(win, "开始 Ping", command=_go, variant="primary", c=c,
               height=30, width=100, font_size=9).pack(anchor="e", padx=SP["lg"], pady=(0, SP["lg"]))
        Button(top, "Ping", command=_go, variant="secondary", c=c,
               height=28, width=64, font_size=9).pack(side="left", padx=(SP["sm"], 0))

    def _dialog_scan(self):
        c = self.c
        win = tk.Toplevel(self)
        win.title("局域网网段扫描")
        win.configure(bg=c["app"])
        win.geometry("620x460")
        win.transient(self.winfo_toplevel())

        tk.Label(win, text="局域网网段扫描", bg=c["app"], fg=c["text"],
                 font=ui_font(11, "bold")).pack(anchor="w", padx=SP["lg"], pady=(SP["lg"], SP["sm"]))
        top = tk.Frame(win, bg=c["app"])
        top.pack(fill="x", padx=SP["lg"])
        prefix = self.data.get("prefix") or "192.168.1."
        prefix_var = tk.StringVar(value=prefix)
        tk.Entry(top, textvariable=prefix_var, bg=c["input"], fg=c["text"],
                 insertbackground=c["text"], relief="flat", font=ui_font(9),
                 highlightthickness=1, highlightbackground=c["border"],
                 highlightcolor=c["primary"]).pack(side="left", fill="x", expand=True, ipady=4)

        out = tk.Text(win, bg=c["input"], fg=c["text_secondary"], relief="flat",
                      font=mono_font(9), wrap="word", padx=10, pady=8, height=12)
        out.pack(fill="both", expand=True, padx=SP["lg"], pady=SP["sm"])

        def _go():
            p = prefix_var.get().strip()
            out.delete("1.0", "end")
            out.insert("1.0", "正在扫描 {}1-254 …（约 10-40 秒）".format(p))

            def _done(alive):
                out.delete("1.0", "end")
                alive = list(alive or [])
                if not alive:
                    out.insert("1.0", "扫描完成，未发现存活主机。")
                    return
                out.insert("1.0", "存活 {} 台：\n\n".format(len(alive)) + "\n".join(alive))

            def _err(exc):
                out.delete("1.0", "end")
                out.insert("1.0", "扫描失败：{}".format(exc))

            api.scan_lan(p, _done, _err, self)

        Button(win, "开始扫描", command=_go, variant="primary", c=c,
               height=30, width=100, font_size=9).pack(anchor="e", padx=SP["lg"], pady=(0, SP["lg"]))
        Button(top, "扫描", command=_go, variant="secondary", c=c,
               height=28, width=64, font_size=9).pack(side="left", padx=(SP["sm"], 0))

    # ---------------------------------------------------------------- 动作执行
    def run_action(self, action_id: str):
        if self._busy:
            messagebox.showinfo("请稍候", "上一个动作还在执行中。")
            return
        act = api.tool_action_by_id(action_id) or api.action_by_id(action_id)
        if not act:
            messagebox.showerror("未知动作", "动作 {} 不在白名单内。".format(action_id))
            return

        risk = act.get("risk", "medium")
        desc = act.get("description", "")
        note = act.get("note") or act.get("security_impact") or ""

        if risk == "high":
            body = "【高风险 · 不可逆】\n\n{}\n\n{}\n{}".format(
                act.get("name"), desc, ("\n" + note) if note else "")
            if not messagebox.askokcancel("高风险动作确认", body + "\n\n确认继续？", icon="warning"):
                return
            if not messagebox.askokcancel("再次确认",
                                          "最后确认：执行「{}」？\n此操作无法通过快照完全回滚。".format(act.get("name")),
                                          icon="warning"):
                return
        else:
            body = "{}\n\n{}\n{}".format(act.get("name"), desc, ("\n" + note) if note else "")
            if not messagebox.askyesno("确认执行", body + "\n\n确认执行？"):
                return

        self._busy = True
        self._append_log("开始执行：{}（{}）".format(act.get("name"), action_id))
        self._paint_log()
        api.execute_tool(action_id, self._on_action_done, self._on_action_error, self)

    def _on_action_done(self, result):
        self._busy = False
        info = api.interpret_action_result(result)
        self._append_log("{} → {}：{}".format(result.get("name") or result.get("action_id"),
                                             info["title"], info["detail"]))
        self._paint_log()
        if info["state"] == "fail":
            messagebox.showerror("执行失败", info["detail"])
        elif info["state"] == "warn":
            messagebox.showwarning(info["title"], info["detail"])
        else:
            messagebox.showinfo(info["title"], info["detail"])
        self.reload()

    def _on_action_error(self, exc):
        self._busy = False
        self._append_log("执行异常：{}".format(exc))
        self._paint_log()
        messagebox.showerror("执行异常", str(exc))

    # ---------------------------------------------------------------- 一键优化计划
    def _run_optim_plan(self):
        if self._plan_running:
            messagebox.showinfo("请稍候", "优化计划正在执行中。")
            return
        plan = api.toolshelf_plan()
        if not plan:
            messagebox.showinfo("无可执行项", "当前没有低风险优化动作。")
            return

        names = []
        for aid in plan:
            act = api.tool_action_by_id(aid) or api.action_by_id(aid) or {}
            names.append(act.get("name") or aid)
        body = "将依次执行 {} 个低风险优化：\n\n".format(len(names))
        body += "\n".join("· " + n for n in names)
        body += "\n\n确认开始？"
        if not messagebox.askokcancel("一键优化计划", body, icon="info"):
            return

        self._plan_running = True
        q: "queue.Queue" = queue.Queue()

        def _seq():
            for aid, name in zip(plan, names):
                q.put(("log", "优化计划 → 开始：{}".format(name)))
                done = threading.Event()

                def _ok(_res, ev=done):
                    self._busy = False
                    ev.set()

                def _bad(exc, ev=done, n=name):
                    self._busy = False
                    q.put(("log", "优化计划 → 异常（{}）：{}".format(n, exc)))
                    ev.set()

                self._busy = True
                api.execute_tool(aid, _ok, _bad, self)
                done.wait(timeout=180)
                self._busy = False

            q.put(("log", "优化计划 → 全部完成"))
            q.put(("done", None))

        threading.Thread(target=_seq, daemon=True).start()

        # 主线程轮询队列，绝不在子线程里碰 Tk
        def _poll():
            try:
                while True:
                    kind, payload = q.get_nowait()
                    if kind == "log":
                        self._append_log(payload)
                        self._paint_log()
                    elif kind == "done":
                        self._plan_running = False
                        self.reload()
                        return
            except queue.Empty:
                pass
            self.after(200, _poll)

        self.after(200, _poll)

    # ---------------------------------------------------------------- 日志
    def _render_log(self, parent):
        c = self.c
        box = tk.Frame(parent, bg=c["card"], highlightbackground=c["border"],
                       highlightthickness=1)
        box.pack(fill="x", pady=(SP["md"], 0))
        head = tk.Frame(box, bg=c["card"])
        head.pack(fill="x", padx=SP["md"], pady=(SP["sm"], 2))
        tk.Label(head, text="执行记录", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9, "bold")).pack(side="left")
        tk.Label(head, text="（最近 8 条）", bg=c["card"], fg=c["text_muted"],
                 font=ui_font(8)).pack(side="left", padx=(6, 0))
        self._log_box = tk.Frame(box, bg=c["card"])
        self._log_box.pack(fill="x", padx=SP["md"], pady=(0, SP["sm"]))
        self._paint_log()

    def _paint_log(self):
        if self._log_box is None:
            return
        try:
            if not self._log_box.winfo_exists():
                return
        except tk.TclError:
            return
        c = self.c
        for w in self._log_box.winfo_children():
            w.destroy()
        if not self.logs:
            tk.Label(self._log_box, text="（还没有执行过任何动作）", bg=c["card"],
                     fg=c["text_muted"], font=ui_font(8)).pack(anchor="w")
            return
        for line in self.logs[:8]:
            tk.Label(self._log_box, text=line, bg=c["card"], fg=c["text_secondary"],
                     font=mono_font(8), justify="left", anchor="w",
                     wraplength=760).pack(fill="x")

    def _append_log(self, text: str):
        import datetime
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.logs.insert(0, "[{}] {}".format(stamp, text))
        del self.logs[24:]

    # ---------------------------------------------------------------- 面板
    def open_panel(self, key: str):
        if not api.open_system_panel(key):
            messagebox.showerror("打开失败", "无法打开该面板（可能被系统策略限制）。")
