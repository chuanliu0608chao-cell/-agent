# -*- coding: utf-8 -*-
"""智能诊断：参数配置 → 真实执行 → 分层结果。进度来自真实阶段信号。

诊断结果区内置「一键修复」：
- 计划只由内核 plan_auto_fix() 生成（按 LayerResult 稳定 key 匹配），界面不拼命令；
- 计划条目可勾选（默认全选），每层结果行可单独一键修复；逐个确认，任一步可中止；
- 计划执行完可一键「重新诊断验证」，并展示修复前后分层对比；
- 历史诊断自动落盘（core/history），结果区可对比最近两次结论；
- AI 联动：计划执行前后各调一次 AI 分析（可选、失败不阻断），
  「修复前假设 → 修复后验证」写入 AI 分析页的对话流；
- 执行通道与「智能修复」页完全一致：Helper + UAC，AI 无执行权限。
"""
import tkinter as tk
from tkinter import ttk, messagebox

import ui.adapters as api
from ui.theme import ui_font, mono_font, SP, STATUS_COLORS
from ui.pages.base import Page
from ui.pages.repair import ACTION_NOTES
from ui.widgets import Button, Chip, Card, section_title, divider
from ui.components import round_rect, draw_icon

STAGES = [
    ("collect", "正在采集本机打印相关证据", "只读采集，不改动系统"),
    ("analyze", "正在按 9 层规则判定", "服务 / 队列 / 驱动 / 网络 / 策略逐层核对"),
    ("finish", "诊断完成", "结果已载入工作台"),
]

RISK_LABEL = {"low": "低风险", "medium": "中风险", "high": "高风险"}


class DiagnosisPage(Page):
    key = "diagnosis"
    title = "智能诊断"
    subtitle = "只读采集本机打印环境，结论完全由内核判定"

    def __init__(self, parent, app, embedded: bool = False):
        super().__init__(parent, app, embedded)
        self._stage = None
        self._busy = False
        self._fix_busy = False
        self.fix_results = {}
        self._plan_vars = {}          # action_id -> BooleanVar（计划条目勾选）
        self._pre_fix_outcome = None  # 计划执行前的 outcome（用于复诊对比）
        self._ai_pre_text = ""        # 修复前 AI 分析文本
        self._ai_post_text = ""       # 修复后 AI 分析文本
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
        tk.Label(top, text="角色只影响建议文案，不影响 9 层判定", bg=c["card"],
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

        self._auto_fix_card()
        self._diff_card()

        rows = tk.Frame(self.body, bg=c["app"])
        rows.pack(fill="x", pady=(0, SP["xl"]))
        for layer in out.layers:
            self._result_row(rows, layer)

        self._fix_history()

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
        if sug and sug.get("action_id"):
            action = api.action_by_id(sug["action_id"])
            tk.Label(foot, text=f"内核建议动作：{sug['action_name']}", bg=c["card"],
                     fg=c["text_muted"], font=ui_font(8)).pack(side="left")
            if action:
                Button(foot, "查看修复建议",
                       command=lambda: self.app.navigate("repair"),
                       variant="ghost", c=c, height=24, font_size=8, padx=8).pack(side="right")
                variant = "danger" if action.get("risk") == "high" else (
                    "caution" if not action.get("reversible") else "secondary")
                Button(foot, "一键修复", command=lambda a=action: self.fix_layer(a),
                       variant=variant, c=c, height=24, font_size=8, padx=8).pack(side="right",
                                                                                  padx=(0, SP["sm"]))
        else:
            tk.Label(foot, text="该层无关联白名单动作" if layer.verdict != "PASS" else "无需处理",
                     bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(side="left")

    # ------------------------------------------------------------ 一键修复
    def _auto_fix_card(self):
        c = self.c
        out = self.app.outcome
        plan = api.plan_auto_fix(out.layers)

        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["lg"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["lg"])

        head = tk.Frame(inner, bg=c["card"])
        head.pack(fill="x")
        tk.Label(head, text="一键修复", bg=c["card"], fg=c["text"],
                 font=ui_font(11, "bold")).pack(side="left")
        tk.Label(head, text="按内核稳定 key 匹配；仅白名单动作，逐个确认，任一步可中止",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))
        Button(head, "查看修复中心", command=lambda: self.app.navigate("repair"),
               variant="ghost", c=c, height=24, font_size=8, padx=8).pack(side="right")

        if not plan:
            tk.Label(inner,
                     text="当前诊断没有匹配到可自动修复的白名单项。"
                          "可对下方异常层单独「一键修复」，或到「智能修复 / 错误码知识库」按单条判断。",
                     bg=c["card"], fg=c["text_secondary"], font=ui_font(9),
                     anchor="w", justify="left", wraplength=940).pack(fill="x", pady=(SP["sm"], 0))
            return

        tk.Label(inner, text=f"根据本次诊断，勾选要执行的修复动作（默认全选）：",
                 bg=c["card"], fg=c["text_secondary"], font=ui_font(9)).pack(anchor="w", pady=(SP["sm"], 0))
        for a in plan:
            row = tk.Frame(inner, bg=c["card"])
            row.pack(fill="x", pady=2)
            var = tk.BooleanVar(value=True)
            self._plan_vars[a["id"]] = var
            cb = tk.Checkbutton(row, variable=var, bg=c["card"], activebackground=c["card"],
                                fg=c["text"], activeforeground=c["primary"],
                                highlightthickness=0, bd=0, anchor="w",
                                command=lambda: self._refresh_plan_hint(plan))
            cb.pack(side="left")
            tk.Label(row, text=a["name"], bg=c["card"], fg=c["text"],
                     font=ui_font(9)).pack(side="left", padx=(6, 0))
            tk.Label(row, text=f"（{a['id']}）", bg=c["card"], fg=c["text_muted"],
                     font=mono_font(8)).pack(side="left", padx=(6, 0))
            if not a.get("reversible", True):
                Chip(row, "不可逆", c["warn"], c["warn_soft"], c=c, height=18,
                     font_size=8).pack(side="left", padx=(6, 0))
            last = self.fix_results.get(a["id"])
            if last:
                ck = {"pass": "pass", "warn": "warn", "fail": "fail"}.get(last.get("state"), "warn")
                tk.Label(row, text=f"→ {last.get('title', '')}", bg=c["card"], fg=c[ck],
                         font=ui_font(8)).pack(side="left", padx=(10, 0))

        acts = tk.Frame(inner, bg=c["card"])
        acts.pack(fill="x", pady=(SP["sm"], 0))
        Button(acts, "执行一键修复", command=lambda p=plan: self.run_plan(p),
               variant="primary", c=c, height=32, width=160, bold=True).pack(side="left")
        self._plan_hint = tk.Label(acts, text="", bg=c["card"], fg=c["text_muted"], font=ui_font(8))
        self._plan_hint.pack(side="left", padx=(10, 0))
        self._refresh_plan_hint(plan)

    def _selected_plan(self, plan):
        """只取被勾选的计划条目。"""
        return [a for a in plan if self._plan_vars.get(a["id"], tk.BooleanVar(value=True)).get()]

    def _refresh_plan_hint(self, plan):
        if not hasattr(self, "_plan_hint"):
            return
        sel = self._selected_plan(plan)
        if len(sel) < len(plan):
            self._plan_hint.configure(text=f"将执行 {len(sel)}/{len(plan)} 个动作", fg=self.c["primary"])
        else:
            self._plan_hint.configure(text="执行前逐个弹确认，可随时中止；medium/high 动作执行前自动建快照",
                                      fg=self.c["text_muted"])

    def _fix_history(self):
        if not self.fix_results:
            return
        c = self.c
        tk.Frame(self.body, bg=c["divider"], height=1).pack(fill="x", pady=SP["lg"])
        tk.Label(self.body, text="本次会话的执行记录", bg=c["app"], fg=c["text"],
                 font=ui_font(11, "bold"), anchor="w").pack(fill="x", pady=(0, SP["sm"]))
        for aid, res in self.fix_results.items():
            action = api.action_by_id(aid) or {}
            row = tk.Frame(self.body, bg=c["app"])
            row.pack(fill="x", pady=2)
            ck = {"pass": "pass", "warn": "warn", "fail": "fail"}.get(res.get("state"), "warn")
            tk.Label(row, text="●", bg=c["app"], fg=c[ck], font=ui_font(8)).pack(side="left")
            tk.Label(row, text=action.get("name", aid), bg=c["app"], fg=c["text_secondary"],
                     font=ui_font(9)).pack(side="left", padx=(6, 0))
            tk.Label(row, text=res.get("title", ""), bg=c["app"], fg=c[ck],
                     font=ui_font(8)).pack(side="left", padx=(10, 0))
            if res.get("snapshot_id"):
                tk.Label(row, text=res["snapshot_id"], bg=c["app"], fg=c["text_muted"],
                         font=mono_font(8)).pack(side="right")

    # ------------------------------------------------------------ 修复前后对比（④）
    def _diff_card(self):
        out = self.app.outcome
        if not out:
            return
        c = self.c
        recent = api.history_recent(2)
        if len(recent) < 2:
            return
        prev, cur = recent[1], recent[0]
        diff = api.history_diff(prev.get("layers", []), cur.get("layers", []))
        changed = [d for d in diff if d.get("changed")]
        if not changed:
            return
        box = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        box.pack(fill="x", pady=(0, SP["lg"]))
        inner = tk.Frame(box, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["lg"])
        head = tk.Frame(inner, bg=c["card"])
        head.pack(fill="x")
        tk.Label(head, text="修复前后对比", bg=c["card"], fg=c["text"],
                 font=ui_font(11, "bold")).pack(side="left")
        tk.Label(head, text=f"{prev.get('timestamp','')} → {cur.get('timestamp','')}",
                 bg=c["card"], fg=c["text_muted"], font=mono_font(8)).pack(side="left", padx=(10, 0))
        tk.Label(head, text=f"{len(changed)} 项结论有变化", bg=c["card"], fg=c["primary"],
                 font=ui_font(8)).pack(side="right")
        for d in changed:
            row = tk.Frame(inner, bg=c["card"])
            row.pack(fill="x", pady=2)
            pv, cv = d.get("prev", ""), d.get("cur", "")
            pck = "pass" if pv == "PASS" else ("fail" if pv == "FAIL" else "warn")
            cvk = "pass" if cv == "PASS" else ("fail" if cv == "FAIL" else "warn")
            arrow = "改善" if (pv in ("FAIL", "WARN") and cv == "PASS") else "变化"
            tk.Label(row, text=d.get("name", ""), bg=c["card"], fg=c["text"],
                     font=ui_font(9), width=14, anchor="w").pack(side="left")
            tk.Label(row, text=pv, bg=c["card"], fg=c[pck], font=mono_font(8)).pack(side="left")
            tk.Label(row, text="→", bg=c["card"], fg=c["text_muted"],
                     font=ui_font(9)).pack(side="left", padx=(6, 0))
            tk.Label(row, text=cv, bg=c["card"], fg=c[cvk], font=mono_font(8)).pack(side="left")
            tk.Label(row, text=arrow, bg=c["card"], fg=c["pass"] if cv == "PASS" else c["text_muted"],
                     font=ui_font(8)).pack(side="left", padx=(6, 0))

    # ------------------------------------------------------------ 修复执行 + 复诊 + AI 联动
    def _pre_fix_snapshot(self):
        self._pre_fix_outcome = self.app.outcome
        self._ai_pre_text = ""
        self._ai_post_text = ""

    def fix_layer(self, action):
        """单层结果行的一键修复：先确认，再走 Helper 通道。"""
        self._pre_fix_snapshot()
        if self._fix_confirm(action):
            self._execute_fix(action)

    def run_plan(self, plan):
        sel = self._selected_plan(plan)
        if not sel:
            messagebox.showinfo("无选中动作", "请至少勾选一个要执行的修复动作。")
            return
        self._pre_fix_snapshot()
        self._ai_preflight_async()
        messagebox.showinfo(
            "执行一键修复计划",
            "将按顺序执行以下勾选的白名单动作，每个动作执行前都会单独弹出确认：\n\n"
            + "\n".join(f"• {a['name']}" for a in sel)
            + ("\n\n⚠ 含不可逆动作，快照无法还原被删内容。"
               if any(not a.get("reversible", True) for a in sel) else "")
            + "\n\n任一步点「否」即中止；执行完成后可一键重新诊断验证。")
        self._run_plan_step(sel, 0, total=len(sel))

    def _run_plan_step(self, plan, index, total=0):
        if index >= len(plan):
            self._finish_plan()
            return
        action = plan[index]
        if not self._fix_confirm(action):
            self.refresh()
            messagebox.showinfo("已中止计划",
                                f"已在第 {index + 1}/{total or len(plan)} 步中止，其余动作未执行。")
            return
        self._execute_fix(action, on_finish=lambda: self._run_plan_step(plan, index + 1, total))

    def _finish_plan(self):
        """计划执行完：触发复诊 + 修复后 AI 分析。"""
        self._re_diagnose_and_verify()

    def _re_diagnose_and_verify(self):
        """② 修复后自动复诊 + ⑥ 修复后 AI 分析（可选，失败不阻断）。"""
        self.refresh()
        if not messagebox.askyesno("重新诊断验证",
                                    "修复动作已逐个执行完成。\n\n"
                                    "是否立即重新执行一次诊断，验证结果？\n"
                                    "（诊断只读取系统状态，不会再次改动）"):
            # 用户暂不复诊，仍可手动触发 AI 修复后分析
            if self.app.ai_engine and messagebox.askyesno(
                    "AI 修复后分析",
                    "是否调用 AI 对当前结果做「修复后验证」分析？\n"
                    "（云端模式会外发证据，AI 仍无执行权限）"):
                self._ai_postfire_async(self.app.outcome)
            return

        self._busy = True
        role = self.app.role_var.get()
        target = self.app.target_var.get().strip()

        def on_done(new_outcome):
            self._busy = False
            self._show_verification(new_outcome)
            self._ai_postfire_async(new_outcome)

        def on_error(exc):
            self._busy = False
            self.refresh()
            messagebox.showerror("复诊失败", f"{exc}\n\n可点「重新诊断」手动重试。")

        api.diagnose(role, target,
                    lambda s: self.app.root.after(0, lambda _s=s: self._safe_mark(_s)),
                    on_done, on_error, self.app.root)

    def _show_verification(self, new_outcome):
        prev = self._pre_fix_outcome
        if not prev:
            return
        rows = api.history_diff(prev.layers, new_outcome.layers)
        improved = [r for r in rows if r["prev"] in ("FAIL", "WARN") and r["cur"] == "PASS"]
        worsened = [r for r in rows if r["prev"] == "PASS" and r["cur"] in ("FAIL", "WARN")]
        parts = []
        if improved:
            parts.append("✅ 改善：" + "、".join(r["name"] for r in improved))
        if worsened:
            parts.append("⚠ 恶化：" + "、".join(r["name"] for r in worsened))
        if not parts:
            parts.append("分层结论无明显变化，建议结合证据与知识库进一步判断。")
        new_fail = new_outcome.counts().get("FAIL", 0)
        msg = f"重新诊断完成，整体 {new_outcome.overall()}（FAIL {new_fail} 项）。\n\n" + "\n".join(parts)
        self.app.set_outcome(new_outcome)
        self.refresh()
        messagebox.showinfo("修复验证", msg)

    def _ai_preflight_async(self):
        """⑥ 修复前 AI 分析：把当前诊断的根因假设记为「修复前」。"""
        if not self.app.ai_engine:
            return
        out = self.app.outcome
        if not out:
            return
        def done(text):
            self._ai_pre_text = (text or "").strip()
            if self._ai_pre_text and self._ai_pre_text.startswith(
                    ("API 调用失败", "错误：", "本地 Ollama 未运行", "AI 调用失败")):
                self._ai_pre_text = ""
        def err(_e):
            pass
        api.ai_analyze(self.app.ai_engine, out, "", done, err, self.app.root)

    def _ai_postfire_async(self, outcome):
        """⑥ 修复后 AI 分析：把修复前后两次 AI 分析写入 AI 页对话流。"""
        if not self.app.ai_engine or not outcome:
            self._merge_ai_flow()
            return
        def done(text):
            self._ai_post_text = (text or "").strip()
            if self._ai_post_text and self._ai_post_text.startswith(
                    ("API 调用失败", "错误：", "本地 Ollama 未运行", "AI 调用失败")):
                self._ai_post_text = ""
            self._merge_ai_flow()
        def err(_e):
            self._merge_ai_flow()
        api.ai_analyze(self.app.ai_engine, outcome, "", done, err, self.app.root)

    def _merge_ai_flow(self):
        """把修复前/后两段 AI 分析写入 AI 页的对话流（app 层共享，AI 页展示）。"""
        pre = self._ai_pre_text
        post = self._ai_post_text
        if not pre and not post:
            return
        blocks = []
        if pre:
            blocks.append("【修复前 · AI 根因假设】\n" + pre)
        if post:
            blocks.append("【修复后 · AI 验证】\n" + post)
        flow = "\n\n—— 一键修复前后对比 ——\n\n".join(blocks)
        ai_page = self.app.page("ai")
        if ai_page is not None and hasattr(ai_page, "output"):
            ai_page.output = (ai_page.output + "\n\n" + flow) if ai_page.output else flow
            ai_page.set_subtitle("已记录一键修复前后 AI 分析")

    def _fix_confirm(self, action) -> bool:
        info = api.describe_action(action)
        note, reversibility = ACTION_NOTES.get(info["id"], (info["description"], "—"))
        lines = [
            f"动作：{info['name']}（{info['id']}）",
            f"风险：{RISK_LABEL.get(info['risk'], info['risk'])}",
            f"可逆性：{'可回滚' if info['reversible'] else reversibility}",
            f"权限：{'需要管理员（将弹出 UAC）' if info['requires_elevation'] else '当前用户权限'}",
            "",
            note,
        ]
        if info["security_impact"]:
            lines += ["", f"⚠ {info['security_impact']}"]
        if not info["reversible"]:
            lines += ["", "⚠ 该动作不可逆，快照无法还原此变更。"]
        lines += ["", "确认执行？"]
        return messagebox.askyesno("确认执行修复动作", "\n".join(lines),
                                   icon="warning" if (info["risk"] != "low" or not info["reversible"])
                                   else "question")

    def _execute_fix(self, action, on_finish=None):
        if self._fix_busy:
            messagebox.showinfo("正在执行", "上一个动作尚未结束，请稍候。")
            return
        if self._busy:
            messagebox.showinfo("诊断进行中", "请等当前诊断完成后再执行修复。")
            return
        self._fix_busy = True
        aid = action["id"]
        self.app.set_subtitle(f"正在执行：{action['name']}（等待 Helper 返回）")
        self.refresh()

        def done(result):
            self._fix_busy = False
            info = api.interpret_action_result(result)
            info["snapshot_id"] = (result or {}).get("snapshot_id") if isinstance(result, dict) else None
            self.fix_results[aid] = info
            self.refresh()
            self.app.set_subtitle(f"{action['name']} → {info['title']}")
            if info["state"] == "fail":
                messagebox.showerror("执行失败", info["detail"] or "未知原因")
            if on_finish:
                on_finish()

        def error(exc):
            self._fix_busy = False
            self.fix_results[aid] = {"state": "fail", "title": "执行异常", "detail": str(exc)}
            self.refresh()
            messagebox.showerror("执行异常", f"{exc}\n\n下一步建议：确认 Helper 与主程序在同一目录，"
                                             "并检查是否在 UAC 弹窗中点了「否」。")
            if on_finish:
                on_finish()

        api.execute_action(aid, done, error, self.app.root)

    # ------------------------------------------------------------ 执行诊断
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
