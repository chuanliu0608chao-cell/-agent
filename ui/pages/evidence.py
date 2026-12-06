# -*- coding: utf-8 -*-
"""诊断证据：左列表 + 右详情。原始 JSON 只读、可复制。"""
import json
import tkinter as tk
from tkinter import scrolledtext

import ui.adapters as api
from ui.theme import ui_font, mono_font, SP, STATUS_COLORS
from ui.pages.base import Page
from ui.widgets import Button, Chip, Card, divider, kv_row, empty_state
from ui.components import round_rect, draw_icon

# 每层对应的关键字段路径：把内核采集到的原始值映射到该层，供维修人员核对
LAYER_FIELDS = {
    "1. Spooler 服务": ["spooler.status", "spooler.start_mode", "spooler.path"],
    "2. 依赖服务": ["spooler.dependencies"],
    "3. 打印机清单": ["printers"],
    "4. 驱动": ["drivers"],
    "5. 网络配置": ["network"],
    "6. 防火墙规则": ["firewall"],
    "7. 网络发现": ["discovery"],
    "8. 注册表策略": ["registry"],
    "9. 打印队列": ["jobs"],
}


def _dig(data, path):
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


class EvidencePage(Page):
    key = "evidence"
    title = "诊断证据"
    subtitle = "左：分层结论　右：该层采集到的原始值与判定依据"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.selected = 0
        self.show_raw = tk.BooleanVar(master=self, value=False)
        self.add_header_button("复制原始 JSON", self._copy_raw, "ghost")
        self.add_header_button("导出 HTML 报告", self._export, "secondary")

    def refresh(self):
        self.clear_body()
        out = self.app.outcome
        if not out:
            box = tk.Frame(self.body, bg=self.c["app"], highlightbackground=self.c["border"],
                           highlightthickness=1)
            box.pack(fill="both", expand=True)
            empty_state(box, self.c, "还没有可查看的证据",
                        "诊断数据是唯一证据来源。请先在「智能诊断」执行一次本机诊断。\n"
                        "这里不会展示任何示例或推测数据。", icon="list")
            return

        wrap = tk.Frame(self.body, bg=self.c["app"])
        wrap.pack(fill="both", expand=True)
        wrap.columnconfigure(1, weight=1)
        wrap.rowconfigure(0, weight=1)

        self._left(wrap)
        self._right(wrap)

    # ---------------------------------------------------------------- 左栏
    def _left(self, parent):
        c = self.c
        panel = tk.Frame(parent, bg=c["card"], highlightbackground=c["border"], highlightthickness=1,
                         width=340)
        panel.grid(row=0, column=0, sticky="nsew", padx=(0, SP["lg"]))
        panel.grid_propagate(False)
        head = tk.Frame(panel, bg=c["card"])
        head.pack(fill="x", padx=SP["lg"], pady=(SP["md"], SP["sm"]))
        tk.Label(head, text="分层结论", bg=c["card"], fg=c["text"],
                 font=ui_font(10, "bold")).pack(side="left")
        out = self.app.outcome
        tk.Label(head, text=f"{out.timestamp[5:16]}", bg=c["card"], fg=c["text_muted"],
                 font=mono_font(8)).pack(side="right")
        divider(panel, c, pady=(0, SP["sm"]))

        for i, layer in enumerate(out.layers):
            self._layer_item(panel, i, layer)

        foot = tk.Frame(panel, bg=c["card"])
        foot.pack(side="bottom", fill="x", padx=SP["lg"], pady=SP["md"])
        divider(foot, c, pady=(0, SP["sm"]))
        tk.Label(foot, text="判定逻辑来自 core/analyzers.py\n界面只做呈现，不改写结论",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8),
                 justify="left").pack(anchor="w")

    def _layer_item(self, parent, index, layer):
        c = self.c
        ck, sk, label = STATUS_COLORS.get(layer.verdict, STATUS_COLORS["UNKNOWN"])
        active = index == self.selected
        bg = c["primary_soft"] if active else c["card"]
        row = tk.Frame(parent, bg=bg, cursor="hand2")
        row.pack(fill="x", padx=SP["sm"], pady=1)
        bar = tk.Frame(row, bg=c[ck] if active else c["card"], width=3)
        bar.pack(side="left", fill="y")
        inner = tk.Frame(row, bg=bg)
        inner.pack(fill="x", padx=(10, 8), pady=7)

        top = tk.Frame(inner, bg=bg)
        top.pack(fill="x")
        tk.Label(top, text=layer.name, bg=bg,
                 fg=c["text"] if active else c["text_secondary"],
                 font=ui_font(9, "bold" if active else "normal"), anchor="w").pack(side="left")
        tk.Label(top, text=layer.verdict, bg=bg, fg=c[ck],
                 font=mono_font(8, "bold")).pack(side="right")
        tk.Label(inner, text=layer.detail[:34] + ("…" if len(layer.detail) > 34 else ""),
                 bg=bg, fg=c["text_muted"], font=ui_font(8), anchor="w").pack(fill="x", pady=(2, 0))

        def pick(_e=None, i=index):
            self.selected = i
            self.refresh()

        for w in (row, inner, top):
            w.bind("<Button-1>", pick)
        for child in top.winfo_children() + inner.winfo_children():
            child.bind("<Button-1>", pick)

    # ---------------------------------------------------------------- 右栏
    def _right(self, parent):
        c = self.c
        out = self.app.outcome
        layer = out.layers[self.selected] if out.layers else None
        panel = tk.Frame(parent, bg=c["app"])
        panel.grid(row=0, column=1, sticky="nsew")

        if layer is None:
            return
        data = out.to_dict()
        ck, sk, label = STATUS_COLORS.get(layer.verdict, STATUS_COLORS["UNKNOWN"])

        head = tk.Frame(panel, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["md"]))
        tk.Label(head, text=layer.name, bg=c["app"], fg=c["text"],
                 font=ui_font(13, "bold")).pack(side="left")
        Chip(head, f"{label} · {layer.verdict}", c[ck], c[sk], c=c, height=22).pack(side="left", padx=(10, 0))

        # 判定结论
        card = tk.Frame(panel, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["md"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])
        tk.Label(inner, text="判定结论", bg=c["card"], fg=c["text_muted"],
                 font=ui_font(8, "bold")).pack(anchor="w")
        tk.Label(inner, text=layer.detail, bg=c["card"], fg=c["text"],
                 font=ui_font(10), anchor="w", justify="left", wraplength=620).pack(fill="x", pady=(4, 0))

        # 采集到的原始值
        self._raw_values(panel, data, layer)

        # 关联规则
        self._rule_card(panel, layer)

        # 修复建议
        self._suggestion(panel, layer)

        # 原始 JSON
        self._raw_json(panel, out)

    def _raw_values(self, parent, data, layer):
        c = self.c
        card = tk.Frame(parent, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["md"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])
        tk.Label(inner, text="采集到的实际值", bg=c["card"], fg=c["text"],
                 font=ui_font(10, "bold")).pack(anchor="w")
        tk.Label(inner, text="以下值直接取自本次采集结果，未经改写",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(anchor="w", pady=(2, SP["sm"]))

        paths = LAYER_FIELDS.get(layer.name, [])
        shown = False
        for path in paths:
            value = _dig(data, path)
            if value in (None, "", {}, []):
                continue
            shown = True
            label = {"spooler.status": "服务状态", "spooler.start_mode": "启动类型",
                     "spooler.path": "可执行路径", "printers": "打印机清单",
                     "drivers": "驱动清单", "network": "网络配置", "firewall": "防火墙",
                     "discovery": "发现服务", "registry": "注册表值",
                     "spooler.dependencies": "依赖服务", "jobs": "打印队列作业"}.get(path, path)
            text = self._pretty(value)
            kv_row(inner, label, text, c,
                   mono=isinstance(value, (dict, str)), wrap=600)
        if not shown:
            tk.Label(inner, text="本层没有可展示的字段（内核未返回该字段或返回为空）",
                     bg=c["card"], fg=c["text_muted"], font=ui_font(9)).pack(anchor="w")

    def _pretty(self, value):
        if isinstance(value, list):
            if not value:
                return "（空）"
            parts = []
            for item in value[:6]:
                if isinstance(item, dict):
                    name = item.get("Name") or item.get("PrinterName") or item.get("DocumentName")
                    if name:
                        extra = item.get("DriverName") or item.get("JobStatus") or ""
                        parts.append(f"{name}" + (f" · {extra}" if extra else ""))
                    else:
                        parts.append(json.dumps(item, ensure_ascii=False)[:60])
                else:
                    parts.append(str(item))
            more = f"\n… 共 {len(value)} 项" if len(value) > 6 else ""
            return "\n".join(parts) + more
        if isinstance(value, dict):
            lines = []
            for k, v in list(value.items())[:8]:
                if isinstance(v, dict):
                    v = ", ".join(f"{ik}={iv}" for ik, iv in v.items())
                lines.append(f"{k}: {v}")
            return "\n".join(lines)
        return str(value)

    def _rule_card(self, parent, layer):
        c = self.c
        card = tk.Frame(parent, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["md"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])
        tk.Label(inner, text="触发条件与关联对象", bg=c["card"], fg=c["text"],
                 font=ui_font(10, "bold")).pack(anchor="w")

        rules = {
            "1. Spooler 服务": ("status == Running → PASS；Stopped → FAIL；其它 → UNKNOWN",
                              "Windows 服务：Spooler"),
            "2. 依赖服务": ("RPCSS / RpcEptMapper / DcomLaunch 任一 Stopped → FAIL",
                        "Windows 服务：RPCSS、RpcEptMapper、DcomLaunch"),
            "3. 打印机清单": ("printers 为空 → WARN；否则 PASS（报告数量）", "Get-Printer"),
            "4. 驱动": ("drivers 为空 → WARN；否则 PASS（报告数量）", "Get-PrinterDriver"),
            "5. 网络配置": ("NetworkCategory 为 0/Public/公用 → FAIL；1/2/Private/专用/域 → PASS",
                        "Get-NetConnectionProfile"),
            "6. 防火墙规则": ("enabled_count == 0 → FAIL；否则 PASS", "组：文件和打印机共享"),
            "7. 网络发现": ("FDResPub / fdPHost / SSDPSRV / upnphost 任一 Stopped → FAIL",
                        "Windows 服务：4 个发现服务"),
            "8. 注册表策略": ("RpcAuthnLevelPrivacyEnabled=1 或 RestrictDriverInstallation…=1 → WARN",
                         r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Print"),
            "9. 打印队列": ("存在非 Ready 状态作业 → FAIL；队列为空或全部就绪 → PASS",
                         "Get-PrintJob · 作业状态非 0/Ready 即视为未完成"),
        }
        cond, obj = rules.get(layer.name, ("—", "—"))
        kv_row(inner, "判定条件", cond, c, wrap=600, pady=4)
        kv_row(inner, "关联对象", obj, c, mono=True, wrap=600, pady=4)
        tk.Label(inner, text="判定实现：core/analyzers.py · 界面只读取 results，不重算",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(anchor="w", pady=(6, 0))

    def _suggestion(self, parent, layer):
        c = self.c
        sug = api.layer_suggestion(layer)
        card = tk.Frame(parent, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["md"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])
        tk.Label(inner, text="对应的修复建议", bg=c["card"], fg=c["text"],
                 font=ui_font(10, "bold")).pack(anchor="w")

        if sug and sug.get("action_name"):
            action = api.action_by_id(sug["action_id"]) or {}
            row = tk.Frame(inner, bg=c["card"])
            row.pack(fill="x", pady=(6, 0))
            tk.Label(row, text=sug["action_name"], bg=c["card"], fg=c["text"],
                     font=ui_font(9, "bold")).pack(side="left")
            risk = action.get("risk", "low")
            rk = {"low": "pass", "medium": "warn", "high": "fail"}[risk]
            Chip(row, {"low": "低风险", "medium": "中风险", "high": "高风险"}[risk],
                 c[rk], c[f"{rk}_soft"], c=c, height=20).pack(side="left", padx=(8, 0))
            if not action.get("reversible", True):
                Chip(row, "不可逆", c["warn"], c["warn_soft"], c=c, height=20).pack(side="left", padx=(6, 0))
            Button(row, "前往修复中心", command=lambda: self.app.navigate("repair"),
                   variant="secondary", c=c, height=26, font_size=8, padx=10).pack(side="right")
        else:
            tk.Label(inner, text="该层没有关联到白名单动作。请结合错误码知识库或 AI 分析进一步判断，"
                                "不要自行拼命令。",
                     bg=c["card"], fg=c["text_muted"], font=ui_font(9),
                     justify="left", wraplength=600).pack(anchor="w", pady=(4, 0))

    def _raw_json(self, parent, out):
        c = self.c
        head = tk.Frame(parent, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["sm"]))
        tk.Label(head, text="原始证据 JSON", bg=c["app"], fg=c["text"],
                 font=ui_font(10, "bold")).pack(side="left")
        tk.Label(head, text="完整、只读；可复制后交给二线工程师",
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))
        Button(head, "复制", command=self._copy_raw, variant="ghost", c=c,
               height=26, font_size=8, padx=10).pack(side="right")

        text = tk.Text(parent, height=16, bg=c["input"], fg=c["text_secondary"],
                       insertbackground=c["text"], relief="flat", font=mono_font(8),
                       wrap="none", padx=12, pady=10, highlightthickness=1,
                       highlightbackground=c["border"])
        text.pack(fill="both", expand=True)
        text.insert("1.0", out.raw_json())
        text.configure(state="disabled")

    # ---------------------------------------------------------------- 动作
    def _copy_raw(self):
        out = self.app.outcome
        if not out:
            return
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(out.raw_json())
        self.app.set_subtitle("原始 JSON 已复制到剪贴板")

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
            messagebox.showinfo("导出成功", path)
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc))
