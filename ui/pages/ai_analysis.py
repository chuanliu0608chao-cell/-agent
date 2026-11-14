# -*- coding: utf-8 -*-
"""AI 智能分析：左证据摘要 + 右 AI 建议。

边界：
- 保留现有 AIEngine，本地 Ollama / 云端 API 两种模式；
- 云端模式先展示将发送的证据范围并要求确认；
- AI 输出只是文字建议，没有任何执行入口。
"""
import tkinter as tk
from tkinter import messagebox, scrolledtext

import ui.adapters as api
from ui.theme import ui_font, mono_font, SP, STATUS_COLORS
from ui.pages.base import Page
from ui.widgets import Button, Chip, divider, kv_row, empty_state
from ui.components import draw_icon


class AiPage(Page):
    key = "ai"
    title = "AI 分析"
    subtitle = "AI 是维修顾问：输出根因假设与建议，不触碰系统"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.output = ""
        self.busy = False
        self.error_code = tk.StringVar(master=self)
        self.add_header_button("AI 设置", lambda: app.navigate("settings"), "ghost")
        self.add_header_button("执行分析", self.run_analysis, "primary", icon="spark")

    def refresh(self):
        self.clear_body()
        wrap = tk.Frame(self.body, bg=self.c["app"])
        wrap.pack(fill="both", expand=True)
        wrap.columnconfigure(0, weight=4, uniform="ai")
        wrap.columnconfigure(1, weight=5, uniform="ai")
        wrap.rowconfigure(0, weight=1)
        self._left(wrap)
        self._right(wrap)

    def on_data_changed(self):
        self.refresh()

    # ---------------------------------------------------------------- 左：证据
    def _left(self, parent):
        c = self.c
        panel = tk.Frame(parent, bg=c["app"])
        panel.grid(row=0, column=0, sticky="nsew", padx=(0, SP["lg"]))

        head = tk.Frame(panel, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["sm"]))
        tk.Label(head, text="诊断证据摘要", bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")

        out = self.app.outcome
        card = tk.Frame(panel, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["md"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])

        if not out:
            tk.Label(inner, text="没有诊断数据可用。", bg=c["card"], fg=c["text_secondary"],
                     font=ui_font(9)).pack(anchor="w")
            tk.Label(inner, text="AI 分析必须基于真实诊断证据；请先执行诊断。",
                     bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(anchor="w", pady=(3, 8))
            Button(inner, "去诊断", command=lambda: self.app.navigate("diagnosis"),
                   variant="secondary", c=c, height=28, font_size=9).pack(anchor="w")
        else:
            verdict = out.overall()
            ck, sk, label = STATUS_COLORS[verdict]
            top = tk.Frame(inner, bg=c["card"])
            top.pack(fill="x")
            Chip(top, f"{label} · {verdict}", c[ck], c[sk], c=c, height=20).pack(side="left")
            tk.Label(top, text=f"{out.timestamp} · {len(out.layers)} 层", bg=c["card"],
                     fg=c["text_muted"], font=mono_font(8)).pack(side="right")
            divider(inner, c, pady=(SP["sm"], SP["sm"]))

            abnormal = [l for l in out.layers if l.verdict != "PASS"]
            if abnormal:
                for layer in abnormal:
                    lk, _ls, _ll = STATUS_COLORS[layer.verdict]
                    row = tk.Frame(inner, bg=c["card"])
                    row.pack(fill="x", pady=2)
                    tk.Label(row, text=layer.verdict, bg=c["card"], fg=c[lk],
                             font=mono_font(8, "bold"), width=8, anchor="w").pack(side="left")
                    tk.Label(row, text=layer.name, bg=c["card"], fg=c["text"],
                             font=ui_font(9), anchor="w").pack(side="left")
                    tk.Label(row, text=layer.detail, bg=c["card"], fg=c["text_muted"],
                             font=ui_font(8), anchor="w", justify="left",
                             wraplength=300).pack(side="left", padx=(8, 0), fill="x", expand=True)
            else:
                tk.Label(inner, text="所有层均为 PASS，没有异常项可供分析。", bg=c["card"],
                         fg=c["pass"], font=ui_font(9)).pack(anchor="w")

        # 错误码输入
        ec_card = tk.Frame(panel, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        ec_card.pack(fill="x", pady=(0, SP["md"]))
        ec_inner = tk.Frame(ec_card, bg=c["card"])
        ec_inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])
        tk.Label(ec_inner, text="用户报告的错误码（可选）", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9)).pack(anchor="w")
        row = tk.Frame(ec_inner, bg=c["card"])
        row.pack(fill="x", pady=(6, 0))
        tk.Entry(row, textvariable=self.error_code, bg=c["input"], fg=c["text"],
                 insertbackground=c["text"], relief="flat", font=mono_font(9),
                 highlightthickness=1, highlightbackground=c["border"],
                 highlightcolor=c["primary"], width=24).pack(side="left", ipady=5)
        tk.Label(row, text="例如 0x0000011b", bg=c["card"], fg=c["text_muted"],
                 font=ui_font(8)).pack(side="left", padx=(8, 0))

        # 模式说明
        mode_card = tk.Frame(panel, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        mode_card.pack(fill="x")
        mi = tk.Frame(mode_card, bg=c["card"])
        mi.pack(fill="x", padx=SP["lg"], pady=SP["md"])
        cfg = self.app.ai_engine.config
        mode = cfg.get("mode", "offline")
        tk.Label(mi, text="当前 AI 引擎", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9)).pack(anchor="w")
        row = tk.Frame(mi, bg=c["card"])
        row.pack(fill="x", pady=(4, 0))
        tk.Label(row, text=api.ai_mode_label(mode), bg=c["card"], fg=c["primary"],
                 font=ui_font(10, "bold")).pack(side="left")
        state, note = self.app.ai_status
        color = {"ok": "pass", "bad": "fail", "idle": "text_muted"}.get(state, "text_muted")
        tk.Label(row, text=f"· {note}", bg=c["card"], fg=c[color],
                 font=ui_font(8)).pack(side="left", padx=(6, 0))
        if mode == "cloud":
            tk.Label(mi, text=f"端点 {cfg.get('base_url', '')}　模型 {cfg.get('model', '')}",
                     bg=c["card"], fg=c["text_muted"], font=mono_font(8), anchor="w",
                     justify="left", wraplength=380).pack(anchor="w", pady=(4, 0))
        else:
            tk.Label(mi, text=f"地址 {cfg.get('ollama_url', '')}　模型 {cfg.get('ollama_model', '')}",
                     bg=c["card"], fg=c["text_muted"], font=mono_font(8), anchor="w",
                     justify="left", wraplength=380).pack(anchor="w", pady=(4, 0))
        tk.Label(mi, text="本地 Ollama ≠ 离线保证：它仍需访问本机 11434 端口。",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8), anchor="w",
                 justify="left", wraplength=380).pack(anchor="w", pady=(4, 0))

    # ---------------------------------------------------------------- 右：输出
    def _right(self, parent):
        c = self.c
        panel = tk.Frame(parent, bg=c["app"])
        panel.grid(row=0, column=1, sticky="nsew")

        head = tk.Frame(panel, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["sm"]))
        tk.Label(head, text="AI 根因分析与维修建议", bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")
        tk.Label(head, text="仅供人工判断", bg=c["app"], fg=c["text_muted"],
                 font=ui_font(8)).pack(side="left", padx=(10, 0))

        card = tk.Frame(panel, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="both", expand=True)
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="both", expand=True, padx=SP["md"], pady=SP["md"])

        self.out_text = scrolledtext.ScrolledText(
            inner, bg=c["input"], fg=c["text"], insertbackground=c["text"],
            relief="flat", font=ui_font(9), wrap="word", padx=14, pady=12,
            highlightthickness=1, highlightbackground=c["border"], height=20)
        self.out_text.pack(fill="both", expand=True)

        initial = self.output or (
            "点击右上角「执行分析」开始。\n\n"
            "AI 会读取本次诊断的证据摘要（系统信息、Spooler、网络、防火墙、注册表、SMB、八层结论），"
            "给出根因假设与建议步骤。\n\n"
            "AI 不会执行任何命令；所有系统修改都必须回到「智能修复」走白名单 + Helper。")
        self.out_text.insert("1.0", initial)
        self.out_text.configure(state="disabled")

        foot = tk.Frame(panel, bg=c["app"])
        foot.pack(fill="x", pady=(SP["sm"], 0))
        self.status_label = tk.Label(foot, text="", bg=c["app"], fg=c["text_muted"],
                                     font=ui_font(8))
        self.status_label.pack(side="left")
        if self.output:
            Button(foot, "复制结果", command=self._copy, variant="ghost", c=c,
                   height=26, font_size=8).pack(side="right")
            Button(foot, "清空", command=self._clear, variant="ghost", c=c,
                   height=26, font_size=8).pack(side="right", padx=(0, 6))

        tk.Label(panel, text="AI 不提供 PowerShell 执行能力；高风险建议（RPC 降级、SMB 签名放宽等）"
                            "必须由你在修复中心逐条确认。",
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8), anchor="w",
                 justify="left", wraplength=560).pack(fill="x", pady=(SP["sm"], 0))

    # ---------------------------------------------------------------- 执行
    def run_analysis(self):
        if self.busy:
            return
        if not self.app.require_diagnosis():
            return

        cfg = self.app.ai_engine.config
        mode = cfg.get("mode", "offline")
        if mode == "cloud":
            if not cfg.get("api_key"):
                messagebox.showwarning("未配置 API Key",
                                       "云端模式需要 API Key。\n\n请到「系统设置 → AI 引擎」填写并测试连接。")
                return
            # 发送范围用真实证据生成，避免写死一份可能与实际不符的清单
            preview = api.ai_evidence_preview(self.app.outcome)
            lines = []
            for label, value in preview:
                if isinstance(value, (dict, list)):
                    brief = f"{len(value)} 项" if value else "（空）"
                else:
                    brief = str(value)
                lines.append(f"· {label}：{brief}")
            if not messagebox.askyesno(
                    "云端分析确认",
                    "本次分析会把以下诊断证据发送到配置的 API 端点：\n\n"
                    + "\n".join(lines)
                    + f"\n\n端点：{cfg.get('base_url', '')}\n模型：{cfg.get('model', '')}\n\n"
                    "不含 API Key，也不含打印作业内容（仅作业数量与状态摘要）。\n"
                    "如不希望外发，请切换到「本地 Ollama」。是否继续？",
                    icon="warning"):
                return

        self.busy = True
        self.output = ""
        self._set_text("正在分析，请稍候…\n\n模式：" + api.ai_mode_label(mode))
        self.status_label.configure(text=f"调用 {api.ai_mode_label(mode)}…", fg=self.c["text_muted"])

        def done(text):
            self.busy = False
            self.output = text or "（模型未返回内容）"
            self._set_text(self.output)
            ok = not text.startswith(("API 调用失败", "错误：", "本地 Ollama 未运行"))
            if ok:
                self.app.set_ai_status("ok", "分析成功")
                self.status_label.configure(text="分析完成", fg=self.c["pass"])
            else:
                self.app.set_ai_status("bad", "调用失败")
                self.status_label.configure(text="调用失败，详见左侧输出", fg=self.c["fail"])

        def error(exc):
            self.busy = False
            self._set_text(f"AI 调用异常：{exc}")
            self.app.set_ai_status("bad", "调用异常")
            self.status_label.configure(text=str(exc), fg=self.c["fail"])

        api.ai_analyze(self.app.ai_engine, self.app.outcome, self.error_code.get().strip(),
                       done, error, self.app.root)

    def _set_text(self, text):
        self.out_text.configure(state="normal")
        self.out_text.delete("1.0", "end")
        self.out_text.insert("1.0", text)
        self.out_text.configure(state="disabled")

    def _copy(self):
        if not self.output:
            return
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(self.output)
        self.status_label.configure(text="已复制到剪贴板", fg=self.c["pass"])

    def _clear(self):
        self.output = ""
        self.refresh()
