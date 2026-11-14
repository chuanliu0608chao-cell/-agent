# -*- coding: utf-8 -*-
"""智能诊断：参数配置 → 真实执行 → 分层结果。进度来自真实阶段信号。"""
import tkinter as tk
from tkinter import ttk

import ui.adapters as api
from ui.theme import ui_font, mono_font, SP, STATUS_COLORS
from ui.pages.base import Page
from ui.widgets import Button, Chip, Card, section_title, divider
from ui.components import round_rect, draw_icon

STAGES = [
    ("collect", "正在采集本机打印相关证据", "只读采集，不改动系统"),
    ("analyze", "正在按 8 层规则判定", "服务 / 驱动 / 网络 / 策略逐层核对"),
    ("finish", "诊断完成", "结果已载入工作台"),
]


class DiagnosisPage(Page):
    key = "diagnosis"
    title = "智能诊断"
    subtitle = "只读采集本机打印环境，结论完全由内核判定"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self._stage = None
        self._busy = False
        self.add_header_button("查看证据", lambda: app.navigate("evidence"), "ghost")

    # ------------------------------------------------------------ 刷新
    def refresh(self):
        self.clear_body()
        self._form()
        self._progress()
        self._result()

    def on_data_changed(self):
        self.refresh()

    # ------------------------------------------------------------ 参数区
    def _form(self):
        c = self.c
        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["lg"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["lg"])

        top = tk.Frame(inner, bg=c["card"])
        top.pack(fill="x")
        tk.Label(top, text="诊断参数", bg=c["card"], fg=c["text"],
                 font=ui_font(11, "bold")).pack(side="left")
        tk.Label(top, text="角色只影响建议文案，不影响 8 层判定", bg=c["card"],
                 fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        row = tk.Frame(inner, bg=c["card"])
        row.pack(fill="x", pady=(SP["md"], 0))

        tk.Label(row, text="本机角色", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9), width=10, anchor="w").pack(side="left")
        self.role_buttons = {}
        for value, label in [("printer_host", "打印主机"), ("client", "客户机"),
                             ("local", "本地打印"), ("unknown", "不确定")]:
            b = self._role_chip(row, value, label)
            b.pack(side="left", padx=(0, SP["sm"]))

        row2 = tk.Frame(inner, bg=c["card"])
        row2.pack(fill="x", pady=(SP["md"], 0))
        tk.Label(row2, text="目标打印机", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9), width=10, anchor="w").pack(side="left")
        self.target_entry = tk.Entry(row2, textvariable=self.app.target_var, bg=c["input"],
                                     fg=c["text"], insertbackground=c["text"], relief="flat",
                                     font=mono_font(9), highlightthickness=1,
                                     highlightbackground=c["border"], highlightcolor=c["primary"],
                                     width=42)
        self.target_entry.pack(side="left", ipady=5)
        tk.Label(row2, text=r"格式 \\主机名\打印机名；留空则只做本机检查", bg=c["card"],
                 fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        act = tk.Frame(inner, bg=c["card"])
        act.pack(fill="x", pady=(SP["lg"], 0))
        self.start_btn = Button(act, "开始诊断", command=self.start, variant="primary",
                                c=c, height=38, width=150, icon="pulse", bold=True)
        self.start_btn.pack(side="left")
        self.cancel_hint = tk.Label(act, text="", bg=c["card"], fg=c["text_muted"],
                                    font=ui_font(8))
        self.cancel_hint.pack(side="left", padx=(SP["md"], 0))

        if self.app.outcome:
            tk.Label(act, text=f"上次诊断：{self.app.outcome.timestamp}",
                     bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(side="right")

    def _role_chip(self, parent, value, label):
        c = self.c
        selected = self.app.role_var.get() == value
        cv = tk.Canvas(parent, width=84, height=30, bg=c["card"], highlightthickness=0,
                       cursor="hand2")
        state = {"sel": selected}

        def draw():
            cv.delete("all")
            fg = c["primary"] if state["sel"] else c["text_secondary"]
            fill = c["primary_soft"] if state["sel"] else c["input"]
            outline = c["primary"] if state["sel"] else c["border"]
            round_rect(cv, 1, 1, 83, 29, 7, fill=fill, outline=outline, width=1)
            cv.create_text(42, 15, text=label, fill=fg,
                           font=ui_font(9, "bold" if state["sel"] else "normal"))

        def click(_e=None):
            self.app.role_var.set(value)
            self.app.cfg["role"] = value
            try:
                api.save_config(self.app.cfg)
            except Exception:
                pass
            for v, other in self.role_buttons.items():
                other["state"]["sel"] = (v == value)
                other["draw"]()
            self.app._refresh_topbar()

        draw()
        cv.bind("<Button-1>", click)
        self.role_buttons[value] = {"state": state, "draw": draw}
        return cv

    # ------------------------------------------------------------ 进度区
    def _progress(self):
        c = self.c
        self.progress_card = tk.Frame(self.body, bg=c["card"],
                                      highlightbackground=c["border"], highlightthickness=1)
        self.progress_card.pack(fill="x", pady=(0, SP["lg"]))
        inner = tk.Frame(self.progress_card, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["lg"])

        head = tk.Frame(inner, bg=c["card"])
        head.pack(fill="x")
        self.progress_title = tk.Label(head, text="等待开始", bg=c["card"], fg=c["text"],
                                       font=ui_font(10, "bold"), anchor="w")
        self.progress_title.pack(side="left")
        self.progress_note = tk.Label(head, text="点击「开始诊断」后显示真实执行阶段",
                                      bg=c["card"], fg=c["text_muted"], font=ui_font(8))
        self.progress_note.pack(side="right")

        self.bar = ttk.Progressbar(inner, mode="determinate", maximum=3)
        self.bar.pack(fill="x", pady=(SP["md"], SP["sm"]))
        self.bar["value"] = 0

        self.stage_box = tk.Frame(inner, bg=c["card"])
        self.stage_box.pack(fill="x")
        self._stage_labels = {}
        for key, title, note in STAGES:
            row = tk.Frame(self.stage_box, bg=c["card"])
            row.pack(fill="x", pady=2)
            dot = tk.Canvas(row, width=12, height=12, bg=c["card"], highlightthickness=0)
            dot.pack(side="left")
            dot.create_oval(2, 2, 10, 10, outline=c["text_muted"], width=1, tags="dot")
            lbl = tk.Label(row, text=title, bg=c["card"], fg=c["text_muted"],
                           font=ui_font(9), anchor="w")
            lbl.pack(side="left", padx=(8, 0))
            note_lbl = tk.Label(row, text=note, bg=c["card"], fg=c["text_muted"],
                                font=mono_font(8))
            note_lbl.pack(side="right")
            self._stage_labels[key] = (dot, lbl, note_lbl)

        if not self._busy:
            self.progress_card.pack_forget()

    def _mark_stage(self, key):
        c = self.c
        order = [s[0] for s in STAGES]
        idx = order.index(key)
        self.bar["value"] = idx + 1
        for i, (k, _t, _n) in enumerate(STAGES):
            dot, lbl, note = self._stage_labels[k]
            done = i < idx
            active = i == idx
            color = c["pass"] if done else (c["primary"] if active else c["text_muted"])
            dot.delete("dot")
            if done or active:
                dot.create_oval(2, 2, 10, 10, fill=color, outline=color)
            else:
                dot.create_oval(2, 2, 10, 10, outline=c["text_muted"], width=1, tags="dot")
            lbl.configure(fg=c["text"] if (done or active) else c["text_muted"],
                          font=ui_font(9, "bold" if active else "normal"))
            note.configure(fg=color if active else c["text_muted"])

        title = dict((s[0], s[1]) for s in STAGES)[key]
        self.progress_title.configure(text=title)
        self.progress_note.configure(text="正在执行" if key != "finish" else "已完成")

    # ------------------------------------------------------------ 结果区
    def _result(self):
        c = self.c
        out = self.app.outcome
        head = tk.Frame(self.body, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["md"]))
        tk.Label(head, text="分层结果", bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")
        if out:
            verdict = out.overall()
            ck, sk, label = STATUS_COLORS[verdict]
            Chip(head, f"{label} · {verdict}", c[ck], c[sk], c=c, height=22).pack(side="left", padx=(10, 0))
            tk.Label(head, text=f"{out.timestamp} · 共 {len(out.layers)} 层",
                     bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        if not out:
            box = tk.Frame(self.body, bg=c["app"], highlightbackground=c["border"], highlightthickness=1)
            box.pack(fill="x")
            inner = tk.Frame(box, bg=c["app"])
            inner.pack(pady=32)
            tk.Label(inner, text="尚未执行诊断", bg=c["app"], fg=c["text_secondary"],
                     font=ui_font(10)).pack()
            tk.Label(inner, text="诊断只读取系统状态；不会修改服务、注册表、网络或防火墙。",
                     bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(pady=(4, 0))
            return

        rows = tk.Frame(self.body, bg=c["app"])
        rows.pack(fill="x", pady=(0, SP["xl"]))
        for layer in out.layers:
            self._result_row(rows, layer)

    def _result_row(self, parent, layer):
        c = self.c
        ck, sk, label = STATUS_COLORS.get(layer.verdict, STATUS_COLORS["UNKNOWN"])
        row = tk.Frame(parent, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        row.pack(fill="x", pady=(0, SP["sm"]))
        tk.Frame(row, bg=c[ck], width=3).pack(side="left", fill="y")
        inner = tk.Frame(row, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])

        top = tk.Frame(inner, bg=c["card"])
        top.pack(fill="x")
        tk.Label(top, text=layer.name, bg=c["card"], fg=c["text"],
                 font=ui_font(10, "bold")).pack(side="left")
        Chip(top, layer.verdict, c[ck], c[sk], c=c, height=20).pack(side="left", padx=(10, 0))
        tk.Label(inner, text=layer.detail, bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9), anchor="w", justify="left", wraplength=940).pack(fill="x", pady=(4, 0))

        foot = tk.Frame(inner, bg=c["card"])
        foot.pack(fill="x", pady=(SP["sm"], 0))
        sug = api.layer_suggestion(layer)
        if sug and sug.get("action_name"):
            tk.Label(foot, text=f"内核建议动作：{sug['action_name']}", bg=c["card"],
                     fg=c["text_muted"], font=ui_font(8)).pack(side="left")
            Button(foot, "查看修复建议", command=lambda: self.app.navigate("repair"),
                   variant="ghost", c=c, height=24, font_size=8, padx=8).pack(side="right")
        else:
            tk.Label(foot, text="该层无关联白名单动作" if layer.verdict != "PASS" else "无需处理",
                     bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(side="left")

    # ------------------------------------------------------------ 执行
    def start(self):
        if self._busy:
            return
        self._busy = True
        self.refresh()
        self.progress_card.pack(fill="x", pady=(0, SP["lg"]))
        self.start_btn.set_enabled(False)
        self.start_btn.set_text("诊断中…")
        self.cancel_hint.configure(text="采集期间界面保持可交互，请勿重复点击")

        role = self.app.role_var.get()
        target = self.app.target_var.get().strip()

        def on_stage(stage):
            self.app.root.after(0, lambda s=stage: self._safe_mark(s))

        def on_done(outcome):
            self._busy = False
            self.app.set_outcome(outcome)
            self.refresh()
            self.progress_card.pack(fill="x", pady=(0, SP["lg"]))
            for key in ("collect", "analyze", "finish"):
                self._mark_stage(key)
            self.start_btn.set_enabled(True)
            self.start_btn.set_text("重新诊断")
            self.cancel_hint.configure(text="")
            fails = outcome.counts().get("FAIL", 0)
            self.app.set_subtitle(f"上次诊断 {outcome.timestamp} · 异常 {fails} 项")

        def on_error(exc):
            self._busy = False
            self.refresh()
            self.progress_card.pack(fill="x", pady=(0, SP["lg"]))
            self.progress_title.configure(text="诊断失败", fg=self.c["fail"])
            self.progress_note.configure(text="可重试；若持续失败请检查 PowerShell 是否可用")
            self.start_btn.set_enabled(True)
            self.start_btn.set_text("重试诊断")
            self.cancel_hint.configure(text="")
            from tkinter import messagebox
            messagebox.showerror("诊断失败",
                                 f"{exc}\n\n下一步建议：\n"
                                 "1) 确认 PowerShell 未被策略禁用；\n"
                                 "2) 在「系统设置」确认程序目录可写；\n"
                                 "3) 重试诊断。")

        api.diagnose(role, target, on_stage, on_done, on_error, self.app.root)

    def _safe_mark(self, stage):
        try:
            self._mark_stage(stage)
        except Exception:
            pass
