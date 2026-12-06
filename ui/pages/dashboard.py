# -*- coding: utf-8 -*-
"""工作台：总览 + 九层检查卡片。所有数值来自最近一次真实诊断。"""
import tkinter as tk

import ui.adapters as api
from ui.theme import ui_font, mono_font, SP, STATUS_COLORS, RISK_COLORS
from ui.pages.base import Page
from ui.widgets import Button, Chip, Card, section_title, kv_row, divider, empty_state
from ui.components import round_rect, draw_icon


LAYER_META = [
    ("1. Spooler 服务", "打印后台处理程序是否运行", "pulse"),
    ("2. 依赖服务", "RPCSS / RpcEptMapper / DcomLaunch", "branch"),
    ("3. 打印机清单", "本机已安装的打印机对象", "list"),
    ("4. 驱动", "已注册的打印驱动", "layers"),
    ("5. 网络配置", "连接配置文件的公用/专用类别", "share"),
    ("6. 防火墙规则", "文件和打印机共享规则", "check"),
    ("7. 网络发现", "FDResPub / fdPHost / SSDPSRV / upnphost", "search"),
    ("8. 注册表策略", "RPC 认证等级与 PnP 限制", "gear"),
    ("9. 打印队列", "队列中是否存在未完成作业", "list"),
]


class DashboardPage(Page):
    key = "dashboard"
    title = "工作台"
    subtitle = "本机打印环境总览"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.add_header_button("导出报告", self._export, "ghost")
        self.add_header_button("查看证据", lambda: app.navigate("evidence"), "secondary")
        self.add_header_button("智能诊断", lambda: app.navigate("diagnosis"), "primary", icon="pulse")

    # ------------------------------------------------------------ 刷新
    def refresh(self):
        self.clear_body()
        self._hero()
        self._stats()
        self._layers()
        self._footnote()

    def on_data_changed(self):
        self.refresh()

    # ------------------------------------------------------------ 区块
    def _hero(self):
        c = self.c
        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"],
                        highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["lg"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["xl"])

        left = tk.Frame(inner, bg=c["card"])
        left.pack(side="left", fill="both", expand=True)

        out = self.app.outcome
        if out:
            verdict = out.overall()
            headline = {"PASS": "本机打印环境正常",
                        "WARN": "存在需要关注的配置项",
                        "FAIL": "检测到会阻断打印的异常",
                        "UNKNOWN": "部分检测项信息不足"}[verdict]
            sub = f"最近诊断 {out.timestamp} · 角色 {api.role_label(out.role)}"
        else:
            headline = "尚未执行本机诊断"
            sub = "诊断只读取系统状态，不会修改任何设置"

        tk.Label(left, text=headline, bg=c["card"], fg=c["text"],
                 font=ui_font(18, "bold"), anchor="w").pack(fill="x")
        tk.Label(left, text=sub, bg=c["card"], fg=c["text_muted"], font=ui_font(9),
                 anchor="w").pack(fill="x", pady=(4, SP["md"]))

        form = tk.Frame(left, bg=c["card"])
        form.pack(fill="x")

        tk.Label(form, text="本机角色", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9)).pack(side="left")
        self.role_combo = tk.StringVar(master=self, value=api.role_label(self.app.role_var.get()))
        role_map = {"打印主机": "printer_host", "客户机": "client", "本地打印": "local", "未指定": "unknown"}
        self._role_map = role_map
        combo = tk.OptionMenu(form, self.role_combo, *role_map.keys(), command=self._role_changed)
        combo.configure(bg=c["input"], fg=c["text"], activebackground=c["card_hover"],
                        activeforeground=c["text"], highlightthickness=1,
                        highlightbackground=c["border"], bd=0, font=ui_font(9),
                        relief="flat", width=10)
        combo["menu"].configure(bg=c["card"], fg=c["text"], font=ui_font(9),
                                activebackground=c["primary_soft"], activeforeground=c["text"])
        combo.pack(side="left", padx=(6, SP["lg"]))

        tk.Label(form, text="目标共享打印机", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9)).pack(side="left")
        entry = tk.Entry(form, textvariable=self.app.target_var, bg=c["input"], fg=c["text"],
                         insertbackground=c["text"], relief="flat", font=mono_font(9),
                         highlightthickness=1, highlightbackground=c["border"],
                         highlightcolor=c["primary"], width=30)
        entry.pack(side="left", padx=(6, 6), ipady=5)
        tk.Label(form, text=r"\\主机名\打印机名", bg=c["card"], fg=c["text_muted"],
                 font=mono_font(8)).pack(side="left")

        right = tk.Frame(inner, bg=c["card"])
        right.pack(side="right", padx=(SP["xl"], 0))
        if out:
            Button(right, "查看诊断证据", command=lambda: self.app.navigate("evidence"),
                   variant="primary", c=c, height=40, width=150, bold=True).pack()
            Button(right, "重新诊断", command=lambda: self.app.navigate("diagnosis"),
                   variant="ghost", c=c, height=30, width=150).pack(pady=(SP["sm"], 0))
        else:
            Button(right, "开始诊断", command=lambda: self.app.navigate("diagnosis"),
                   variant="primary", c=c, height=40, width=150, icon="pulse", bold=True).pack()

    def _role_changed(self, label):
        role = self._role_map.get(label, "unknown")
        self.app.role_var.set(role)
        cfg = self.app.cfg
        cfg["role"] = role
        try:
            api.save_config(cfg)
        except Exception:
            pass
        self.app._refresh_topbar()

    def _stats(self):
        c = self.c
        out = self.app.outcome
        counts = out.counts() if out else None
        total = len(out.layers) if out else 9

        grid = tk.Frame(self.body, bg=c["app"])
        grid.pack(fill="x", pady=(0, SP["lg"]))
        specs = [
            ("PASS", "正常", "pass"),
            ("WARN", "需要关注", "warn"),
            ("FAIL", "异常", "fail"),
            ("UNKNOWN", "未知", "unknown"),
        ]
        for idx, (verdict, label, color_key) in enumerate(specs):
            card = tk.Frame(grid, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
            card.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else SP["md"], 0))
            grid.columnconfigure(idx, weight=1)
            box = tk.Frame(card, bg=c["card"])
            box.pack(fill="x", padx=SP["lg"], pady=SP["md"])
            top = tk.Frame(box, bg=c["card"])
            top.pack(fill="x")
            tk.Label(top, text=label, bg=c["card"], fg=c["text_secondary"],
                     font=ui_font(9)).pack(side="left")
            dot = tk.Canvas(top, width=8, height=8, bg=c["card"], highlightthickness=0)
            dot.pack(side="right")
            dot.create_oval(1, 1, 7, 7, fill=c[color_key], outline="")
            value = counts.get(verdict, 0) if counts else 0
            tk.Label(box, text=f"{value:02d}" if counts else "—", bg=c["card"],
                     fg=c[color_key] if counts and value else c["text"],
                     font=mono_font(24, "bold"), anchor="w").pack(fill="x", pady=(2, 0))
            tk.Label(box, text=f"共 {total} 层检测" if counts else "等待诊断",
                     bg=c["card"], fg=c["text_muted"], font=ui_font(8), anchor="w").pack(fill="x")

        # 第五格：诊断层级
        card = tk.Frame(grid, bg=c["primary_soft"], highlightbackground=c["border"], highlightthickness=1)
        card.grid(row=0, column=4, sticky="nsew", padx=(SP["md"], 0))
        grid.columnconfigure(4, weight=1)
        box = tk.Frame(card, bg=c["primary_soft"])
        box.pack(fill="x", padx=SP["lg"], pady=SP["md"])
        tk.Label(box, text="诊断层级", bg=c["primary_soft"], fg=c["text_secondary"],
                 font=ui_font(9), anchor="w").pack(fill="x")
        # 未诊断时不显示任何层级数字：8 是内核固定层数，但空态下展示会被误读为"已完成"
        tk.Label(box, text=f"{total:02d}" if out else "—", bg=c["primary_soft"],
                 fg=c["primary"] if out else c["text_muted"],
                 font=mono_font(24, "bold"), anchor="w").pack(fill="x", pady=(2, 0))
        tk.Label(box, text="采集 → 判定 → 证据" if out else "运行诊断后显示",
                 bg=c["primary_soft"], fg=c["text_muted"],
                 font=ui_font(8), anchor="w").pack(fill="x")

    def _layers(self):
        c = self.c
        out = self.app.outcome
        head = tk.Frame(self.body, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["md"]))
        tk.Label(head, text="九层检查", bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")
        tk.Label(head, text="结论由内核判定规则产生，界面只负责呈现",
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))
        if out:
            Button(head, "重新诊断", command=lambda: self.app.navigate("diagnosis"),
                   variant="ghost", c=c, height=28, font_size=9).pack(side="right")

        if not out:
            box = tk.Frame(self.body, bg=c["app"], highlightbackground=c["border"],
                           highlightthickness=1)
            box.pack(fill="both", expand=True)
            empty_state(box, c, "还没有诊断数据",
                        "执行一次诊断后，这里会显示 9 层检查的真实结论。\n"
                        "界面不会在没有数据时填充任何默认值。", icon="pulse")
            return

        layer_map = {l.name: l for l in out.layers}
        grid = tk.Frame(self.body, bg=c["app"])
        grid.pack(fill="x")
        for col in range(2):
            grid.columnconfigure(col, weight=1, uniform="layers")

        for i, (name, hint, icon) in enumerate(LAYER_META):
            layer = layer_map.get(name)
            self._layer_card(grid, i // 2, i % 2, name, hint, icon, layer)

    def _layer_card(self, parent, row, col, name, hint, icon, layer):
        c = self.c
        verdict = layer.verdict if layer else "UNKNOWN"
        color_key, soft_key, label = STATUS_COLORS.get(verdict, STATUS_COLORS["UNKNOWN"])
        card = tk.Frame(parent, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.grid(row=row, column=col, sticky="nsew",
                  padx=(0 if col == 0 else SP["md"], 0), pady=(0, SP["md"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="both", expand=True, padx=SP["lg"], pady=SP["md"])

        top = tk.Frame(inner, bg=c["card"])
        top.pack(fill="x")
        badge = tk.Canvas(top, width=30, height=30, bg=c["card"], highlightthickness=0)
        badge.pack(side="left")
        round_rect(badge, 1, 1, 29, 29, 8, fill=c[soft_key], outline=c[color_key], width=1)
        draw_icon(badge, icon, 15, 15, 15, c[color_key], 1.5)

        txt = tk.Frame(top, bg=c["card"])
        txt.pack(side="left", fill="x", expand=True, padx=(10, 0))
        tk.Label(txt, text=name, bg=c["card"], fg=c["text"],
                 font=ui_font(10, "bold"), anchor="w").pack(fill="x")
        tk.Label(txt, text=hint, bg=c["card"], fg=c["text_muted"],
                 font=ui_font(8), anchor="w").pack(fill="x")

        Chip(top, f"{label} {verdict}" if verdict != "UNKNOWN" else "未知",
             c[color_key], c[soft_key], c=c, height=20).pack(side="right")

        divider(inner, c, pady=(SP["sm"], SP["sm"]))
        detail = layer.detail if layer else "该层未产生结果"
        tk.Label(inner, text=detail, bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9), anchor="w", justify="left", wraplength=390).pack(fill="x")

        if layer and verdict in ("WARN", "FAIL"):
            sug = api.layer_suggestion(layer)
            if sug and sug.get("action_name"):
                foot = tk.Frame(inner, bg=c["card"])
                foot.pack(fill="x", pady=(SP["sm"], 0))
                tk.Label(foot, text=f"内核建议动作：{sug['action_name']}", bg=c["card"],
                         fg=c[color_key], font=ui_font(8)).pack(side="left")
                Button(foot, "去修复", command=lambda a=sug: self.app.navigate("repair"),
                       variant="ghost", c=c, height=24, font_size=8,
                       padx=8).pack(side="right")

    def _footnote(self):
        c = self.c
        note = tk.Frame(self.body, bg=c["app"])
        note.pack(fill="x", pady=(SP["sm"], SP["xl"]))
        tk.Label(note, text="说明：工作台只呈现诊断结论。任何系统修改都需要进入「智能修复」，"
                            "由白名单动作 + Helper 提权执行，AI 无执行权限。",
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8),
                 justify="left", wraplength=1000).pack(anchor="w")

    def _export(self):
        if not self.app.require_diagnosis():
            return
        from tkinter import filedialog, messagebox
        from datetime import datetime
        path = filedialog.asksaveasfilename(
            defaultextension=".html", filetypes=[("HTML", "*.html")],
            initialfile=f"诊断报告_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html")
        if not path:
            return
        try:
            api.export_report(self.app.outcome, path)
        except Exception as exc:
            messagebox.showerror("导出失败", f"{exc}")
            return
        messagebox.showinfo("导出成功", path)
