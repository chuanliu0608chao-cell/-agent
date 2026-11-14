# -*- coding: utf-8 -*-
"""错误码知识库：19 组原样读取；只有命中白名单的条目才出现执行入口。"""
import tkinter as tk

import ui.adapters as api
from ui.theme import ui_font, mono_font, SP
from ui.pages.base import Page
from ui.widgets import Button, Chip, divider, empty_state
from ui.components import round_rect, draw_icon

RISK_RANK = {"low": 0, "medium": 1, "high": 2}


class KnowledgePage(Page):
    key = "knowledge"
    title = "错误码知识库"
    subtitle = "搜索错误码或中文现象，查看根因、必查证据与建议动作"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.query = tk.StringVar(master=self, value="")
        self.scene = "全部"
        self.selected = None
        self.entries = list(api.knowledge_entries())

    def refresh(self):
        self.clear_body()
        self._stats()
        self._searchbar()
        self._results()

    def on_data_changed(self):
        pass

    # ---------------------------------------------------------------- 概览
    def _stats(self):
        c = self.c
        total = len(self.entries)
        executable = sum(1 for e in self.entries if api.knowledge_executable(e))
        advisory = total - executable
        box = tk.Frame(self.body, bg=c["app"])
        box.pack(fill="x", pady=(0, SP["md"]))
        for i, (label, value, tone) in enumerate([
            ("知识库条目", total, "text"),
            ("关联白名单动作", executable, "pass"),
            ("仅文字建议", advisory, "warn"),
        ]):
            cell = tk.Frame(box, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
            cell.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else SP["md"], 0))
            box.columnconfigure(i, weight=1)
            tk.Label(cell, text=label, bg=c["card"], fg=c["text_muted"], font=ui_font(8),
                     anchor="w").pack(fill="x", padx=SP["lg"], pady=(SP["sm"], 0))
            tk.Label(cell, text=f"{value:02d}", bg=c["card"], fg=c[tone],
                     font=mono_font(18, "bold"), anchor="w").pack(fill="x", padx=SP["lg"], pady=(0, SP["sm"]))

    # ---------------------------------------------------------------- 搜索
    def _searchbar(self):
        c = self.c
        box = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        box.pack(fill="x", pady=(0, SP["md"]))
        inner = tk.Frame(box, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])

        row = tk.Frame(inner, bg=c["card"])
        row.pack(fill="x")
        cv = tk.Canvas(row, width=16, height=16, bg=c["card"], highlightthickness=0)
        cv.pack(side="left")
        draw_icon(cv, "search", 8, 8, 14, c["text_muted"], 1.4)
        entry = tk.Entry(row, textvariable=self.query, bg=c["input"], fg=c["text"],
                         insertbackground=c["text"], relief="flat", font=mono_font(10),
                         highlightthickness=1, highlightbackground=c["border"],
                         highlightcolor=c["primary"])
        entry.pack(side="left", fill="x", expand=True, padx=(8, SP["sm"]), ipady=6)
        entry.bind("<Return>", lambda _e: self.refresh())
        Button(row, "搜索", command=self.refresh, variant="primary", c=c, height=30, width=78).pack(side="left")
        if self.query.get():
            Button(row, "清空", command=self._clear, variant="ghost", c=c, height=30).pack(side="left", padx=(6, 0))

        scenes = ["全部"] + sorted({e["scene"] for e in self.entries})
        chips = tk.Frame(inner, bg=c["card"])
        chips.pack(fill="x", pady=(SP["sm"], 0))
        tk.Label(chips, text="场景", bg=c["card"], fg=c["text_muted"],
                 font=ui_font(8)).pack(side="left", padx=(0, 8))
        for scene in scenes:
            self._scene_chip(chips, scene)

        tk.Label(inner, text="支持 0x11b / 0x709 / 80070035 / 卡纸 / SMB签名 等写法；"
                            "支持错误码、别名与中文现象三种检索方式",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8), anchor="w").pack(fill="x", pady=(SP["sm"], 0))

    def _scene_chip(self, parent, scene):
        c = self.c
        active = self.scene == scene
        label = scene if scene != "全部" else "全部"
        cv = tk.Canvas(parent, height=24, width=max(48, 10 * len(label) + 24),
                       bg=c["card"], highlightthickness=0, cursor="hand2")
        cv.pack(side="left", padx=(0, 6))

        def draw():
            cv.delete("all")
            w = int(cv["width"])
            round_rect(cv, 1, 1, w - 1, 23, 6,
                       fill=c["primary_soft"] if active else c["input"],
                       outline=c["primary"] if active else c["border"], width=1)
            cv.create_text(w / 2, 12, text=label,
                           fill=c["primary"] if active else c["text_muted"],
                           font=ui_font(8, "bold" if active else "normal"))

        def click(_e=None):
            self.scene = scene
            self.refresh()

        draw()
        cv.bind("<Button-1>", click)

    def _clear(self):
        self.query.set("")
        self.scene = "全部"
        self.selected = None
        self.refresh()

    # ---------------------------------------------------------------- 结果
    def _filtered(self):
        text = self.query.get().strip()
        items = self.entries
        if text:
            # 检索范围（错误码/别名/场景/根因/检查项/处置建议）统一由 core.knowledge 实现，
            # 此处不再重复做二次匹配，避免两处规则不一致。
            items = api.search_knowledge(text)
        if self.scene != "全部":
            items = [e for e in items if e["scene"] == self.scene]
        return items

    def _results(self):
        c = self.c
        items = self._filtered()
        head = tk.Frame(self.body, bg=c["app"])
        head.pack(fill="x", pady=(SP["sm"], SP["sm"]))
        tk.Label(head, text="检索结果", bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")
        tk.Label(head, text=f"{len(items)} 条" + (f" · 关键词「{self.query.get().strip()}」"
                                                  if self.query.get().strip() else ""),
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        if not items:
            box = tk.Frame(self.body, bg=c["app"], highlightbackground=c["border"], highlightthickness=1)
            box.pack(fill="x")
            empty_state(box, c, "没有匹配的知识库条目",
                        "换一个错误码写法或清空筛选条件。\n"
                        "知识库内容固定为 19 组，界面不会临时生成新条目。", icon="search")
            return

        for entry in items:
            self._entry_card(entry)

    def _entry_card(self, entry):
        c = self.c
        executable = api.knowledge_executable(entry)
        risk = entry.get("risk", "low")
        rk = {"low": "pass", "medium": "warn", "high": "fail"}.get(risk, "unknown")
        expanded = self.selected == entry["code"]

        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["primary"] if expanded else c["border"],
                        highlightthickness=1, cursor="hand2")
        card.pack(fill="x", pady=(0, SP["sm"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])

        top = tk.Frame(inner, bg=c["card"])
        top.pack(fill="x")
        tk.Label(top, text=entry["code"], bg=c["card"], fg=c["text"],
                 font=mono_font(11, "bold")).pack(side="left")
        tk.Label(top, text=entry["scene"], bg=c["card"], fg=c["text_muted"],
                 font=ui_font(8)).pack(side="left", padx=(10, 0))
        Chip(top, {"low": "低风险", "medium": "中风险", "high": "高风险"}[risk],
             c[rk], c[f"{rk}_soft"], c=c, height=20).pack(side="right")
        if entry.get("_hit"):
            Chip(top, f"命中：{entry['_hit']}", c["text_muted"], c["unknown_soft"],
                 c=c, height=20).pack(side="right", padx=(0, 6))
        Chip(top, "可执行" if executable else "仅建议",
             c["primary"] if executable else c["text_muted"],
             c["primary_soft"] if executable else c["unknown_soft"],
             c=c, height=20).pack(side="right", padx=(0, 6))

        tk.Label(inner, text=entry["root_cause"], bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9), anchor="w", justify="left", wraplength=900).pack(fill="x", pady=(6, 0))

        if expanded:
            detail = tk.Frame(inner, bg=c["card"])
            detail.pack(fill="x", pady=(SP["sm"], 0))
            divider(detail, c, pady=(0, SP["sm"]))

            tk.Label(detail, text="必查证据", bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8, "bold"), anchor="w").pack(fill="x")
            for chk in entry["checks"]:
                tk.Label(detail, text=f"· {chk}", bg=c["card"], fg=c["text_secondary"],
                         font=ui_font(9), anchor="w", justify="left",
                         wraplength=880).pack(fill="x", padx=(8, 0))

            tk.Label(detail, text="建议维修动作", bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8, "bold"), anchor="w").pack(fill="x", pady=(SP["sm"], 0))
            tk.Label(detail, text=entry["action"], bg=c["card"], fg=c["text_secondary"],
                     font=ui_font(9), anchor="w", justify="left",
                     wraplength=880).pack(fill="x", padx=(8, 0))

            tk.Label(detail, text="别名", bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8, "bold"), anchor="w").pack(fill="x", pady=(SP["sm"], 0))
            tk.Label(detail, text=" / ".join(entry["aliases"]), bg=c["card"], fg=c["text_muted"],
                     font=mono_font(8), anchor="w", justify="left",
                     wraplength=880).pack(fill="x", padx=(8, 0))

            foot = tk.Frame(detail, bg=c["card"])
            foot.pack(fill="x", pady=(SP["md"], 0))
            if executable:
                action = api.action_by_id(entry["action_id"]) or {}
                tk.Label(foot, text=f"关联白名单动作：{action.get('name', entry['action_id'])}"
                                    f"（{entry['action_id']}）",
                         bg=c["card"], fg=c["text_secondary"], font=ui_font(8)).pack(side="left")
                Button(foot, "前往修复中心", command=lambda a=entry["action_id"]: self._goto_repair(a),
                       variant="secondary", c=c, height=28, width=126).pack(side="right")
            else:
                tk.Label(foot, text=f"未关联白名单动作（{entry.get('action_id')}），"
                                    f"仅提供维修建议，不提供一键执行。",
                         bg=c["card"], fg=c["text_muted"], font=ui_font(8),
                         justify="left", wraplength=640).pack(side="left")

        def toggle(_e=None, code=entry["code"]):
            self.selected = None if expanded else code
            self.refresh()

        for w in (card, inner, top):
            w.bind("<Button-1>", toggle)
        for child in top.winfo_children():
            child.bind("<Button-1>", toggle)

    def _goto_repair(self, action_id):
        self.app.navigate("repair")
        page = self.app.page("repair")
        if page is not None:
            page.app.set_subtitle(f"已从知识库跳转；目标动作 {action_id}")
