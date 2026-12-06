# -*- coding: utf-8 -*-
"""快照管理：列表、查看、创建、还原，并明确回滚能力边界。"""
import json
import tkinter as tk
from tkinter import messagebox

import ui.adapters as api
from ui.theme import ui_font, mono_font, SP
from ui.pages.base import Page
from ui.widgets import Button, Chip, divider, empty_state, kv_row
from ui.components import draw_icon


class SnapshotPage(Page):
    key = "snapshots"
    title = "快照管理"
    subtitle = "注册表分支 + 服务状态 + 网络配置的回滚点"

    def __init__(self, parent, app, embedded: bool = False):
        super().__init__(parent, app, embedded)
        self.selected = None
        self.snaps = []
        self.add_header_button("还原所选", self._restore_selected, "secondary")
        self.add_header_button("创建快照", self._create, "primary", icon="layers")

    def refresh(self):
        self.clear_body()
        self._capability()
        try:
            self.snaps = api.snapshots()
        except Exception as exc:
            self.snaps = []
            self._error(str(exc))
        if self.selected and not any(s.get("snapshot_id") == self.selected for s in self.snaps):
            self.selected = None
        self._list()

    def on_data_changed(self):
        pass

    # ---------------------------------------------------------------- 能力边界
    def _capability(self):
        c = self.c
        caps = api.snapshot_capabilities()
        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["lg"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])

        head = tk.Frame(inner, bg=c["card"])
        head.pack(fill="x")
        tk.Label(head, text="回滚能力边界", bg=c["card"], fg=c["text"],
                 font=ui_font(11, "bold")).pack(side="left")
        tk.Label(head, text="以下范围取自 core/snapshot.py 的实际实现",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        cols = tk.Frame(inner, bg=c["card"])
        cols.pack(fill="x", pady=(SP["sm"], 0))
        cols.columnconfigure(0, weight=1)
        cols.columnconfigure(1, weight=1)

        ok = tk.Frame(cols, bg=c["pass_soft"], highlightbackground=c["pass"], highlightthickness=1)
        ok.grid(row=0, column=0, sticky="nsew", padx=(0, SP["sm"]))
        tk.Label(ok, text="会被保存并还原", bg=c["pass_soft"], fg=c["pass"],
                 font=ui_font(9, "bold"), anchor="w").pack(fill="x", padx=10, pady=(8, 2))
        for item in caps["included"]:
            tk.Label(ok, text=f"· {item}", bg=c["pass_soft"], fg=c["text_secondary"],
                     font=ui_font(8), anchor="w", justify="left",
                     wraplength=430).pack(fill="x", padx=10)

        bad = tk.Frame(cols, bg=c["warn_soft"], highlightbackground=c["warn"], highlightthickness=1)
        bad.grid(row=0, column=1, sticky="nsew")
        tk.Label(bad, text="不会被快照覆盖", bg=c["warn_soft"], fg=c["warn"],
                 font=ui_font(9, "bold"), anchor="w").pack(fill="x", padx=10, pady=(8, 2))
        for item in caps["excluded"]:
            tk.Label(bad, text=f"· {item}", bg=c["warn_soft"], fg=c["text_secondary"],
                     font=ui_font(8), anchor="w", justify="left",
                     wraplength=430).pack(fill="x", padx=10)

        tk.Label(inner, text="因此：还原快照能恢复注册表策略与服务启动状态，但不能恢复已删除的打印作业、"
                            "驱动或端口。界面不会宣称快照可以还原全部系统状态。",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8), justify="left",
                 wraplength=940).pack(anchor="w", pady=(SP["sm"], 4))
        tk.Label(inner, text=f"存储位置：{caps['dir']}", bg=c["card"], fg=c["text_muted"],
                 font=mono_font(8), anchor="w", justify="left",
                 wraplength=940).pack(anchor="w")

    def _error(self, msg):
        c = self.c
        box = tk.Frame(self.body, bg=c["fail_soft"], highlightbackground=c["fail"], highlightthickness=1)
        box.pack(fill="x", pady=(0, SP["md"]))
        tk.Label(box, text=f"读取快照失败：{msg}", bg=c["fail_soft"], fg=c["fail"],
                 font=ui_font(9), anchor="w").pack(fill="x", padx=10, pady=8)

    # ---------------------------------------------------------------- 列表
    def _list(self):
        c = self.c
        head = tk.Frame(self.body, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["sm"]))
        tk.Label(head, text="快照列表", bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")
        tk.Label(head, text=f"共 {len(self.snaps)} 个" if self.snaps else "暂无快照",
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        if not self.snaps:
            box = tk.Frame(self.body, bg=c["app"], highlightbackground=c["border"], highlightthickness=1)
            box.pack(fill="x")
            empty_state(box, c, "还没有快照",
                        "中/高风险修复动作会由 Helper 自动创建快照；\n"
                        "也可以在这里手动创建，作为还原点。", icon="layers")
            return

        for snap in self.snaps:
            self._snap_row(snap)

    def _snap_row(self, snap):
        c = self.c
        sid = snap.get("snapshot_id", "")
        active = sid == self.selected
        bg = c["primary_soft"] if active else c["card"]
        card = tk.Frame(self.body, bg=bg, highlightbackground=c["primary"] if active else c["border"],
                        highlightthickness=1, cursor="hand2")
        card.pack(fill="x", pady=(0, SP["sm"]))
        inner = tk.Frame(card, bg=bg)
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])

        top = tk.Frame(inner, bg=bg)
        top.pack(fill="x")
        tk.Label(top, text=sid, bg=bg, fg=c["text"], font=mono_font(10, "bold")).pack(side="left")
        created = str(snap.get("created_at", "")).replace("T", " ")[:19]
        tk.Label(top, text=created, bg=bg, fg=c["text_muted"], font=mono_font(8)).pack(side="left", padx=(12, 0))
        if active:
            Chip(top, "已选中", c["primary"], c["primary_soft"], c=c, height=20).pack(side="right")

        tk.Label(inner, text=snap.get("reason", "（未记录原因）"), bg=bg, fg=c["text_secondary"],
                 font=ui_font(9), anchor="w", justify="left", wraplength=900).pack(fill="x", pady=(4, 0))

        services = snap.get("services_state", {}) or {}
        if services:
            tk.Label(inner, text=f"服务状态记录：{len(services)} 个服务　"
                                f"网络配置：{'已记录' if snap.get('net_profile') else '无'}　"
                                f"注册表文件：见快照目录",
                     bg=bg, fg=c["text_muted"], font=ui_font(8), anchor="w").pack(fill="x", pady=(3, 0))

        if active:
            detail = tk.Frame(inner, bg=bg)
            detail.pack(fill="x", pady=(SP["sm"], 0))
            divider(detail, c, pady=(0, SP["sm"]))
            for svc, state in list(services.items())[:9]:
                try:
                    parsed = json.loads(state) if isinstance(state, str) else state
                    text = f"{parsed.get('Status', '?')} / {parsed.get('StartType', '?')}" if isinstance(parsed, dict) else str(parsed)
                except Exception:
                    text = str(state)
                kv_row(detail, svc, text, c, bg_key="primary_soft", mono=True, wrap=520, pady=1)
            acts = tk.Frame(detail, bg=bg)
            acts.pack(fill="x", pady=(SP["sm"], 0))
            Button(acts, "还原此快照", command=lambda s=sid: self._restore(s),
                   variant="secondary", c=c, height=28, width=120).pack(side="left")
            tk.Label(acts, text="还原会导入注册表并重置服务状态，随后重启 Spooler",
                     bg=bg, fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        def pick(_e=None, s=sid):
            self.selected = s
            self.refresh()

        for w in (card, inner, top):
            w.bind("<Button-1>", pick)
        for child in top.winfo_children():
            child.bind("<Button-1>", pick)

    # ---------------------------------------------------------------- 动作
    def _create(self):
        if not messagebox.askyesno("创建快照",
                                   "将导出 5 个注册表分支、记录 9 个服务状态与网络配置。\n"
                                   "不会包含打印队列、驱动、打印机对象、端口与防火墙规则状态。\n\n"
                                   "现在创建？"):
            return
        self.app.set_subtitle("正在创建快照…")

        def done(result):
            sid, path = result
            self.app.set_subtitle(f"快照已创建：{sid}")
            self.refresh()
            messagebox.showinfo("快照已创建", f"{sid}\n{path}")

        def error(exc):
            messagebox.showerror("创建失败", f"{exc}\n\n请确认 %LOCALAPPDATA%\\PrinterAgent 可写。")

        api.make_snapshot("界面手动创建", done, error, self.app.root)

    def _restore_selected(self):
        if not self.selected:
            messagebox.showinfo("未选择快照", "请先在列表中点击一个快照。")
            return
        self._restore(self.selected)

    def _restore(self, sid):
        if not messagebox.askyesno(
                "还原快照",
                f"将还原 {sid}：\n\n"
                "· 导入快照中的注册表分支\n"
                "· 恢复服务启动类型与运行状态\n"
                "· 恢复网络配置文件类别\n"
                "· 重启 Print Spooler\n\n"
                "不会恢复打印作业、驱动、打印机、端口和防火墙规则。\n\n继续？",
                icon="warning"):
            return
        self.app.set_subtitle(f"正在还原 {sid}…")

        def done(result):
            ok, msg = result
            self.refresh()
            (messagebox.showinfo if ok else messagebox.showerror)("还原结果", msg)
            self.app.set_subtitle(msg)

        def error(exc):
            messagebox.showerror("还原失败", str(exc))

        api.restore(sid, done, error, self.app.root)
