# -*- coding: utf-8 -*-
"""故障决策树：15 节点向导（7 问 + 8 结论）+ 基于诊断结果的建议。

树结构与跳转完全读取 core/decision_tree.py，界面不新增任何判断分支。
"""
import tkinter as tk

import ui.adapters as api
from ui.theme import ui_font, mono_font, SP, STATUS_COLORS
from ui.pages.base import Page
from ui.widgets import Button, Chip, divider, empty_state, kv_row
from ui.components import round_rect, draw_icon

# 结论节点 → 关联知识库错误码（只做检索提示，不改变树的判定）
CONCLUSION_CODES = {
    "conclusion_spooler": ["Spooler无法启动", "Spooler反复崩溃"],
    "conclusion_queue": ["队列卡死"],
    "conclusion_driver": ["0x0000007e", "0x8007007e"],
    "conclusion_network": ["0x80070035", "WSD端口离线"],
    "conclusion_local": ["0x00000709", "0x00000006"],
    "conclusion_printer": [],
    "conclusion_power": [],
    "conclusion_paper": [],
}

CONCLUSION_ACTIONS = {
    "conclusion_spooler": ["restart_spooler"],
    "conclusion_queue": ["clear_queue_and_restart", "clear_queue"],
    "conclusion_local": ["clear_ghost_connections", "set_network_private"],
    "conclusion_network": ["enable_discovery", "enable_firewall_rules", "set_network_private"],
    "conclusion_driver": [],
    "conclusion_printer": [],
    "conclusion_power": [],
    "conclusion_paper": [],
}


class DecisionPage(Page):
    key = "decision"
    title = "故障决策树"
    subtitle = "按现象逐步收缩范围；节点与跳转关系来自内核"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.node = api.tree_start()
        self.path = []
        self.tab = "wizard"
        self.add_header_button("重新开始", self.restart, "ghost")

    # ---------------------------------------------------------------- 刷新
    def refresh(self):
        self.clear_body()
        self._tabs()
        if self.tab == "wizard":
            self._wizard()
        else:
            self._recommendations()

    def on_data_changed(self):
        if self.tab == "recommend":
            self.refresh()

    def _tabs(self):
        c = self.c
        bar = tk.Frame(self.body, bg=c["app"])
        bar.pack(fill="x", pady=(0, SP["md"]))
        for key, label, note in [("wizard", "问答排查", "从现象出发"),
                                 ("recommend", "基于诊断结果", "需要先完成诊断")]:
            active = self.tab == key
            cv = tk.Canvas(bar, width=150, height=34, bg=c["app"], highlightthickness=0, cursor="hand2")
            cv.pack(side="left", padx=(0, SP["sm"]))

            def draw(cv=cv, active=active, label=label):
                cv.delete("all")
                round_rect(cv, 1, 1, 149, 33, 8,
                           fill=c["primary_soft"] if active else c["card"],
                           outline=c["primary"] if active else c["border"], width=1)
                cv.create_text(75, 17, text=label, fill=c["primary"] if active else c["text_secondary"],
                               font=ui_font(9, "bold" if active else "normal"))

            draw()
            cv.bind("<Button-1>", lambda _e, k=key: self._switch(k))

    def _switch(self, key):
        self.tab = key
        self.refresh()

    def restart(self):
        self.node = api.tree_start()
        self.path = []
        self.tab = "wizard"
        self.refresh()

    # ---------------------------------------------------------------- 向导
    def _wizard(self):
        c = self.c
        tree = api.tree()
        node = tree.get(self.node)
        if not node:
            self.node = api.tree_start()
            node = tree[self.node]

        total = api.tree_max_depth()
        step = len(self.path)
        is_conclusion = bool(node.get("is_conclusion"))

        # 进度
        prog = tk.Frame(self.body, bg=c["app"])
        prog.pack(fill="x", pady=(0, SP["md"]))
        tk.Label(prog, text=("已完成排查" if is_conclusion else f"第 {step + 1} 步 / 最多 {total} 步"),
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(side="left")
        tk.Label(prog, text=f"路径 {len(self.path)} 个已答节点", bg=c["app"],
                 fg=c["text_muted"], font=mono_font(8)).pack(side="right")

        seg = tk.Frame(self.body, bg=c["input"], height=4)
        seg.pack(fill="x", pady=(0, SP["lg"]))
        ratio = min(1.0, (step / max(1, total)))
        if is_conclusion:
            ratio = 1.0
        fill = tk.Frame(seg, bg=c["primary"] if not is_conclusion else c["pass"], height=4)
        fill.place(relx=0, rely=0, relwidth=max(0.02, ratio), relheight=1)

        # 问题卡
        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["md"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["xl"])

        head = tk.Frame(inner, bg=c["card"])
        head.pack(fill="x")
        badge = tk.Canvas(head, width=34, height=34, bg=c["card"], highlightthickness=0)
        badge.pack(side="left")
        color = c["pass"] if is_conclusion else c["primary"]
        soft = c["pass_soft"] if is_conclusion else c["primary_soft"]
        round_rect(badge, 1, 1, 33, 33, 9, fill=soft, outline=color, width=1)
        draw_icon(badge, "check" if is_conclusion else "branch", 17, 17, 16, color, 1.6)

        title_box = tk.Frame(head, bg=c["card"])
        title_box.pack(side="left", padx=(12, 0), fill="x", expand=True)
        tk.Label(title_box, text=node.get("title", ""), bg=c["card"], fg=c["text"],
                 font=ui_font(13, "bold"), anchor="w").pack(fill="x")
        tk.Label(title_box, text="结论节点" if is_conclusion else f"当前节点 {self.node}",
                 bg=c["card"], fg=c["text_muted"], font=mono_font(8), anchor="w").pack(fill="x")

        tk.Label(inner, text=node.get("question", ""), bg=c["card"], fg=c["text"],
                 font=ui_font(11), anchor="w", justify="left",
                 wraplength=880).pack(fill="x", pady=(SP["lg"], 0))

        if not is_conclusion:
            opts = tk.Frame(inner, bg=c["card"])
            opts.pack(fill="x", pady=(SP["lg"], 0))
            self._option(opts, "是", node.get("yes"), True)
            self._option(opts, "否", node.get("no"), False)
        else:
            self._conclusion_detail(inner, node)

        # 已答路径
        if self.path:
            tk.Label(self.body, text="已答路径", bg=c["app"], fg=c["text"],
                     font=ui_font(10, "bold"), anchor="w").pack(fill="x", pady=(SP["md"], SP["sm"]))
            for i, (q, ans, nid) in enumerate(self.path, 1):
                row = tk.Frame(self.body, bg=c["app"])
                row.pack(fill="x", pady=1)
                tk.Label(row, text=f"{i:02d}", bg=c["app"], fg=c["text_muted"],
                         font=mono_font(8)).pack(side="left")
                tk.Label(row, text=q, bg=c["app"], fg=c["text_secondary"],
                         font=ui_font(9), anchor="w").pack(side="left", padx=(8, 0))
                tk.Label(row, text=ans, bg=c["app"],
                         fg=c["primary"] if ans == "是" else c["warn"],
                         font=ui_font(9, "bold")).pack(side="right")

    def _option(self, parent, label, target, is_yes):
        c = self.c
        if not target:
            return
        node = api.tree().get(target, {})
        next_title = node.get("title", target)
        card = tk.Frame(parent, bg=c["input"], highlightbackground=c["border"],
                        highlightthickness=1, cursor="hand2")
        card.pack(side="left", fill="both", expand=True,
                  padx=(0 if is_yes else SP["sm"], SP["sm"] if is_yes else 0))
        inner = tk.Frame(card, bg=c["input"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])

        top = tk.Frame(inner, bg=c["input"])
        top.pack(fill="x")
        cv = tk.Canvas(top, width=22, height=22, bg=c["input"], highlightthickness=0)
        cv.pack(side="left")
        color = c["pass"] if is_yes else c["warn"]
        round_rect(cv, 1, 1, 21, 21, 6, fill=c["card"], outline=color, width=1)
        cv.create_text(11, 11.5, text="是" if is_yes else "否", fill=color, font=ui_font(8, "bold"))
        tk.Label(top, text=f"→ {next_title}", bg=c["input"], fg=c["text_secondary"],
                 font=ui_font(9), anchor="w").pack(side="left", padx=(8, 0))

        def go(_e=None):
            self.path.append((api.tree()[self.node].get("question", ""), label, target))
            self.node = target
            self.refresh()

        for w in (card, inner, top):
            w.bind("<Button-1>", go)
        for child in top.winfo_children():
            child.bind("<Button-1>", go)

    def _conclusion_detail(self, parent, node):
        c = self.c
        box = tk.Frame(parent, bg=c["pass_soft"], highlightbackground=c["pass"], highlightthickness=1)
        box.pack(fill="x", pady=(SP["lg"], 0))
        inner = tk.Frame(box, bg=c["pass_soft"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])
        tk.Label(inner, text="可能根因 / 推荐排查", bg=c["pass_soft"], fg=c["pass"],
                 font=ui_font(9, "bold"), anchor="w").pack(fill="x")

        codes = CONCLUSION_CODES.get(self.node, [])
        if codes:
            tk.Label(inner, text="关联错误码", bg=c["pass_soft"], fg=c["text_muted"],
                     font=ui_font(8, "bold"), anchor="w").pack(fill="x", pady=(SP["sm"], 2))
            kb = api.knowledge_entries()
            for code in codes:
                hit = next((e for e in kb if e["code"] == code), None)
                if not hit:
                    continue
                row = tk.Frame(inner, bg=c["pass_soft"])
                row.pack(fill="x", pady=1)
                tk.Label(row, text=hit["code"], bg=c["pass_soft"], fg=c["text"],
                         font=mono_font(8, "bold"), width=16, anchor="w").pack(side="left")
                tk.Label(row, text=hit["root_cause"][:64], bg=c["pass_soft"], fg=c["text_secondary"],
                         font=ui_font(8), anchor="w").pack(side="left", fill="x", expand=True)

        aids = CONCLUSION_ACTIONS.get(self.node, [])
        if aids:
            tk.Label(inner, text="可用修复动作（白名单内）", bg=c["pass_soft"], fg=c["text_muted"],
                     font=ui_font(8, "bold"), anchor="w").pack(fill="x", pady=(SP["sm"], 2))
            for aid in aids:
                action = api.action_by_id(aid)
                if not action:
                    continue
                row = tk.Frame(inner, bg=c["pass_soft"])
                row.pack(fill="x", pady=1)
                tk.Label(row, text=action["name"], bg=c["pass_soft"], fg=c["text"],
                         font=ui_font(8), anchor="w").pack(side="left")
                rk = {"low": "pass", "medium": "warn", "high": "fail"}[action["risk"]]
                Chip(row, {"low": "低", "medium": "中", "high": "高"}[action["risk"]],
                     c[rk], c[f"{rk}_soft"], c=c, height=18).pack(side="left", padx=(8, 0))

        foot = tk.Frame(inner, bg=c["pass_soft"])
        foot.pack(fill="x", pady=(SP["md"], 0))
        Button(foot, "重新开始", command=self.restart, variant="secondary", c=c,
               height=30, width=110).pack(side="left")
        if aids:
            Button(foot, "前往修复中心", command=lambda: self.app.navigate("repair"),
                   variant="primary", c=c, height=30, width=126).pack(side="left", padx=(8, 0))
        Button(foot, "查知识库", command=lambda: self.app.navigate("knowledge"),
               variant="ghost", c=c, height=30, width=100).pack(side="left", padx=(8, 0))

    # ---------------------------------------------------------------- 建议
    def _recommendations(self):
        c = self.c
        out = self.app.outcome
        if not out:
            box = tk.Frame(self.body, bg=c["app"], highlightbackground=c["border"], highlightthickness=1)
            box.pack(fill="both", expand=True)
            empty_state(box, c, "还没有诊断结果",
                        "这一栏用最近一次诊断的分层结果生成排查顺序。\n"
                        "请先在「智能诊断」执行一次诊断。", icon="pulse")
            return

        steps = api.recommendations(self.app.role_var.get(), out.layers)
        head = tk.Frame(self.body, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["sm"]))
        tk.Label(head, text="按诊断结果生成的排查顺序", bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")
        tk.Label(head, text=f"{len(steps)} 步 · 依据本次九层结论自动排序",
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        if not steps:
            box = tk.Frame(self.body, bg=c["app"], highlightbackground=c["border"], highlightthickness=1)
            box.pack(fill="x")
            empty_state(box, c, "当前没有需要处理的项",
                        "所有层都是 PASS，建议保持现状；若仍有故障，用「问答排查」继续收敛。",
                        icon="check")
            return

        for i, step in enumerate(steps, 1):
            verdict = step.get("verdict", "INFO")
            ck = {"PASS": "pass", "WARN": "warn", "FAIL": "fail"}.get(verdict, "primary")
            card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
            card.pack(fill="x", pady=(0, SP["sm"]))
            tk.Frame(card, bg=c[ck], width=3).pack(side="left", fill="y")
            inner = tk.Frame(card, bg=c["card"])
            inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])

            top = tk.Frame(inner, bg=c["card"])
            top.pack(fill="x")
            tk.Label(top, text=f"{i:02d}", bg=c["card"], fg=c["text_muted"],
                     font=mono_font(10, "bold")).pack(side="left")
            tk.Label(top, text=step.get("layer", ""), bg=c["card"], fg=c["text"],
                     font=ui_font(9, "bold")).pack(side="left", padx=(8, 0))
            Chip(top, verdict, c[ck], c[f"{ck}_soft"], c=c, height=20).pack(side="right")

            tk.Label(inner, text=step.get("step", ""), bg=c["card"], fg=c["text_secondary"],
                     font=ui_font(9), anchor="w", justify="left",
                     wraplength=880).pack(fill="x", pady=(4, 0))

            if step.get("action_name"):
                foot = tk.Frame(inner, bg=c["card"])
                foot.pack(fill="x", pady=(6, 0))
                tk.Label(foot, text=f"可执行：{step['action_name']}", bg=c["card"],
                         fg=c["text_muted"], font=ui_font(8)).pack(side="left")
                Button(foot, "去修复", command=lambda: self.app.navigate("repair"),
                       variant="ghost", c=c, height=24, font_size=8, padx=10).pack(side="right")
