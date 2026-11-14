# -*- coding: utf-8 -*-
"""智能修复中心：8 个白名单动作卡片 + 一键修复计划 + 执行结果。

安全边界：
- 执行入口只有一个 run_elevated_action(action_id)，UI 不拼任何 PowerShell；
- 风险等级、可逆性、是否需提权全部读自 core/actions.py；
- 中/高风险与不可逆动作必须二次确认；
- 未获授权不执行任何真实变更（仅用户点击并确认后才调用 Helper）。
"""
import tkinter as tk
from tkinter import messagebox

import ui.adapters as api
from ui.theme import ui_font, mono_font, SP, STATUS_COLORS
from ui.pages.base import Page
from ui.widgets import Button, Chip, Card, divider, section_title, kv_row
from ui.components import round_rect, draw_icon

RISK_META = {
    "low": ("pass", "低风险", "影响可控，多数可回滚"),
    "medium": ("warn", "中风险", "会改动用户级配置，需谨慎"),
    "high": ("fail", "高风险", "降低安全基线，仅临时排障"),
}

# 展示用补充说明（只解释影响，不改变内核定义）
ACTION_NOTES = {
    "restart_spooler": ("重启后台处理服务，正在打印的作业会短暂中断后继续。", "可回滚"),
    "clear_queue": ("删除队列中所有作业，作业内容无法恢复。", "不可逆：作业被永久删除"),
    "clear_queue_and_restart": ("先清空作业再重启服务；作业本身不可恢复。", "作业不可逆，服务可重启"),
    "enable_discovery": ("把 4 个发现服务设为手动并启动，用于网络中发现共享主机。", "可回滚"),
    "enable_firewall_rules": ("启用「文件和打印机共享」组内规则，不新建规则。", "可回滚"),
    "set_network_private": ("把当前网络配置文件从公用改为专用，共享打印才不被防火墙阻断。", "可回滚"),
    "clear_ghost_connections": ("删除 HKCU\\Printers\\Connections 下的残留连接，删除后需重新连接共享打印机。", "不可逆：残留记录被删除"),
    "set_rpc_auth_level": ("把 RpcAuthnLevelPrivacyEnabled 置 0，降低 RPC 认证要求以绕过 0x11b。", "安全降级，仅临时使用"),
}


class RepairPage(Page):
    key = "repair"
    title = "智能修复"
    subtitle = "8 个白名单动作；每次执行都会拉起 Helper 并由 UAC 确认"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self._busy = False
        self.results = {}
        self.add_header_button("快照管理", lambda: app.navigate("snapshots"), "ghost")
        self.add_header_button("查看证据", lambda: app.navigate("evidence"), "ghost")

    # ---------------------------------------------------------------- 刷新
    def refresh(self):
        self.clear_body()
        self._boundary()
        self._auto_fix()
        self._groups()
        self._history()

    def on_data_changed(self):
        self.refresh()

    # ---------------------------------------------------------------- 边界说明
    def _boundary(self):
        c = self.c
        box = tk.Frame(self.body, bg=c["primary_soft"], highlightbackground=c["primary"],
                       highlightthickness=1)
        box.pack(fill="x", pady=(0, SP["lg"]))
        inner = tk.Frame(box, bg=c["primary_soft"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])
        row = tk.Frame(inner, bg=c["primary_soft"])
        row.pack(fill="x")
        cv = tk.Canvas(row, width=16, height=16, bg=c["primary_soft"], highlightthickness=0)
        cv.pack(side="left", anchor="n")
        draw_icon(cv, "alert", 8, 8, 14, c["primary"], 1.5)
        txt = tk.Frame(row, bg=c["primary_soft"])
        txt.pack(side="left", fill="x", expand=True, padx=(8, 0))
        tk.Label(txt, text="修复动作只能来自 8 个白名单条目，界面不能添加、拼装或执行任意命令。",
                 bg=c["primary_soft"], fg=c["text"], font=ui_font(9, "bold"),
                 anchor="w", justify="left", wraplength=980).pack(fill="x")
        tk.Label(txt, text="AI 只产出文字建议，没有执行权限；每次真实执行都会触发 UAC，"
                          "并在 medium/high 风险动作前自动创建快照。",
                 bg=c["primary_soft"], fg=c["text_secondary"], font=ui_font(8),
                 anchor="w", justify="left", wraplength=980).pack(fill="x", pady=(2, 0))

    # ---------------------------------------------------------------- 一键修复
    def _auto_fix(self):
        c = self.c
        out = self.app.outcome
        head = tk.Frame(self.body, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["sm"]))
        tk.Label(head, text="一键修复", bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")
        tk.Label(head, text="只挑低风险动作；先出计划，确认后才执行",
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["xl"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])

        if not out:
            tk.Label(inner, text="需要先诊断，才能根据分层结果生成修复计划。",
                     bg=c["card"], fg=c["text_muted"], font=ui_font(9)).pack(anchor="w")
            Button(inner, "去诊断", command=lambda: self.app.navigate("diagnosis"),
                   variant="secondary", c=c, height=28, font_size=9).pack(anchor="w", pady=(8, 0))
            return

        plan = api.plan_auto_fix(out.layers)
        if not plan:
            tk.Label(inner, text="当前诊断结果没有匹配到可自动修复的低风险项。"
                                "请在下方按单条动作判断，或先看证据与知识库。",
                     bg=c["card"], fg=c["text_secondary"], font=ui_font(9),
                     justify="left", wraplength=900).pack(anchor="w")
            return

        tk.Label(inner, text=f"根据本次诊断，建议执行 {len(plan)} 个低风险动作：",
                 bg=c["card"], fg=c["text_secondary"], font=ui_font(9)).pack(anchor="w")
        for a in plan:
            row = tk.Frame(inner, bg=c["card"])
            row.pack(fill="x", pady=2)
            tk.Label(row, text="•", bg=c["card"], fg=c["primary"],
                     font=ui_font(9)).pack(side="left")
            tk.Label(row, text=a["name"], bg=c["card"], fg=c["text"],
                     font=ui_font(9)).pack(side="left", padx=(6, 0))
            tk.Label(row, text=f"（{a['id']}）", bg=c["card"], fg=c["text_muted"],
                     font=mono_font(8)).pack(side="left", padx=(6, 0))

        acts = tk.Frame(inner, bg=c["card"])
        acts.pack(fill="x", pady=(SP["sm"], 0))
        Button(acts, "执行计划（逐个确认）", command=lambda p=plan: self.run_plan(p),
               variant="primary", c=c, height=32, width=200).pack(side="left")
        tk.Label(acts, text="执行前会逐个弹出确认，可随时中止",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

    # ---------------------------------------------------------------- 动作卡片
    def _groups(self):
        c = self.c
        for group in api.action_groups():
            head = tk.Frame(self.body, bg=c["app"])
            head.pack(fill="x", pady=(0, SP["sm"]))
            color_key, title, note = RISK_META[group["key"]]
            tk.Label(head, text=group["title"], bg=c["app"], fg=c[color_key],
                     font=ui_font(12, "bold")).pack(side="left")
            tk.Label(head, text=f"{len(group['items'])} 个动作 · {group['note']}",
                     bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

            for action in group["items"]:
                self._action_card(action)

    def _action_card(self, action):
        c = self.c
        info = api.describe_action(action)
        color_key, risk_title, _ = RISK_META[info["risk"]]
        note, reversibility = ACTION_NOTES.get(info["id"], (info["description"], "—"))
        last = self.results.get(info["id"])
        # 低风险但不可逆的动作（如 clear_queue）不能只靠绿色标签传达严重程度
        irreversible = not info["reversible"]
        accent = "fail" if info["risk"] == "high" else ("warn" if irreversible else color_key)

        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["md"]))
        tk.Frame(card, bg=c[accent], width=3).pack(side="left", fill="y")
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])

        top = tk.Frame(inner, bg=c["card"])
        top.pack(fill="x")
        tk.Label(top, text=info["name"], bg=c["card"], fg=c["text"],
                 font=ui_font(11, "bold")).pack(side="left")
        tk.Label(top, text=info["id"], bg=c["card"], fg=c["text_muted"],
                 font=mono_font(8)).pack(side="left", padx=(8, 0))
        Chip(top, risk_title, c[color_key], c[f"{color_key}_soft"], c=c, height=20).pack(side="right")
        if irreversible:
            Chip(top, "不可逆", c["fail"], c["fail_soft"], c=c, height=20).pack(side="right", padx=(0, 6))

        tk.Label(inner, text=note, bg=c["card"], fg=c["text_secondary"], font=ui_font(9),
                 anchor="w", justify="left", wraplength=900).pack(fill="x", pady=(6, 0))

        meta = tk.Frame(inner, bg=c["card"])
        meta.pack(fill="x", pady=(SP["sm"], 0))
        for label, value, tone in [
            ("可逆性", "可回滚" if info["reversible"] else reversibility,
             "text_secondary" if info["reversible"] else "warn"),
            ("管理员权限", "需要" if info["requires_elevation"] else "不需要", "text_secondary"),
            ("验证项", info["verify_hint"] or "无", "text_muted"),
            ("执行通道", "Helper + UAC" if info["requires_elevation"] else "进程内执行", "text_muted"),
        ]:
            cell = tk.Frame(meta, bg=c["card"])
            cell.pack(side="left", padx=(0, SP["xl"]))
            tk.Label(cell, text=label, bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8)).pack(anchor="w")
            tk.Label(cell, text=value, bg=c["card"], fg=c[tone],
                     font=ui_font(8, "bold")).pack(anchor="w")

        if info["security_impact"]:
            warn = tk.Frame(inner, bg=c["fail_soft"], highlightbackground=c["fail"],
                            highlightthickness=1)
            warn.pack(fill="x", pady=(SP["sm"], 0))
            tk.Label(warn, text=f"安全影响：{info['security_impact']}",
                     bg=c["fail_soft"], fg=c["fail"], font=ui_font(8, "bold"),
                     anchor="w", justify="left", wraplength=880).pack(fill="x", padx=10, pady=6)

        if not info["reversible"] and info["risk"] != "high":
            warn = tk.Frame(inner, bg=c["warn_soft"], highlightbackground=c["warn"],
                            highlightthickness=1)
            warn.pack(fill="x", pady=(SP["sm"], 0))
            tk.Label(warn, text="不可逆：执行后无法通过快照还原该变更，请先确认影响范围。",
                     bg=c["warn_soft"], fg=c["warn"], font=ui_font(8),
                     anchor="w", justify="left", wraplength=880).pack(fill="x", padx=10, pady=6)

        foot = tk.Frame(inner, bg=c["card"])
        foot.pack(fill="x", pady=(SP["md"], 0))
        snap_text = ("执行前快照：由 Helper 自动创建（medium/high 风险）"
                     if info["risk"] in ("medium", "high")
                     else "执行前快照：该动作为低风险，Helper 不会自动建快照")
        snap = tk.Label(foot, text=snap_text, bg=c["card"], fg=c["text_muted"], font=ui_font(8))
        snap.pack(side="left")
        if info["risk"] == "high":
            Button(foot, "高风险执行", command=lambda a=action: self.run_action(a),
                   variant="danger", c=c, height=30, width=130).pack(side="right")
        elif not info["reversible"]:
            Button(foot, "执行（不可逆）", command=lambda a=action: self.run_action(a),
                   variant="caution", c=c, height=30, width=140).pack(side="right")
        else:
            Button(foot, "执行", command=lambda a=action: self.run_action(a),
                   variant="secondary", c=c, height=30, width=90).pack(side="right")

        if last:
            self._result_block(inner, last)

    def _result_block(self, parent, result):
        c = self.c
        state = result.get("state", "warn")
        ck = {"pass": "pass", "warn": "warn", "fail": "fail"}.get(state, "warn")
        box = tk.Frame(parent, bg=c[f"{ck}_soft"], highlightbackground=c[ck], highlightthickness=1)
        box.pack(fill="x", pady=(SP["sm"], 0))
        head = tk.Frame(box, bg=c[f"{ck}_soft"])
        head.pack(fill="x", padx=10, pady=(8, 0))
        tk.Label(head, text=result.get("title", ""), bg=c[f"{ck}_soft"], fg=c[ck],
                 font=ui_font(9, "bold")).pack(side="left")
        if result.get("snapshot_id"):
            tk.Label(head, text=f"快照 {result['snapshot_id']}", bg=c[f"{ck}_soft"],
                     fg=c["text_muted"], font=mono_font(8)).pack(side="right")
        if result.get("detail"):
            tk.Label(box, text=result["detail"], bg=c[f"{ck}_soft"], fg=c["text_secondary"],
                     font=mono_font(8), anchor="w", justify="left",
                     wraplength=860).pack(fill="x", padx=10, pady=(2, 8))

    def _history(self):
        if not self.results:
            return
        c = self.c
        tk.Frame(self.body, bg=c["divider"], height=1).pack(fill="x", pady=SP["lg"])
        tk.Label(self.body, text="本次会话的执行记录", bg=c["app"], fg=c["text"],
                 font=ui_font(11, "bold"), anchor="w").pack(fill="x", pady=(0, SP["sm"]))
        for aid, res in self.results.items():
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

    # ---------------------------------------------------------------- 执行
    def _confirm(self, action) -> bool:
        info = api.describe_action(action)
        note, reversibility = ACTION_NOTES.get(info["id"], (info["description"], ""))
        lines = [
            f"动作：{info['name']}（{info['id']}）",
            f"风险：{RISK_META[info['risk']][1]}",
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
                                   icon="warning" if info["risk"] != "low" or not info["reversible"] else "question")

    def run_action(self, action):
        if self._busy:
            messagebox.showinfo("正在执行", "上一个动作尚未结束，请稍候。")
            return
        if not self._confirm(action):
            return
        self._execute(action, on_finish=None)

    def run_plan(self, plan):
        if not plan:
            return
        messagebox.showinfo(
            "执行一键修复计划",
            "将按顺序执行以下低风险动作，每个动作执行前都会单独弹出确认：\n\n"
            + "\n".join(f"• {a['name']}" for a in plan)
            + "\n\n任一步点「否」即中止，后续动作不会再执行。")
        self._run_plan_step(plan, 0)

    def _run_plan_step(self, plan, index):
        if index >= len(plan):
            self.refresh()
            messagebox.showinfo("计划执行完毕", "所有动作已逐个执行完成，结果见各动作卡片。")
            return
        action = plan[index]
        if not self._confirm(action):
            self.refresh()
            messagebox.showinfo("已中止计划",
                                f"已在第 {index + 1}/{len(plan)} 步中止，其余动作未执行。")
            return
        self._execute(action, on_finish=lambda: self._run_plan_step(plan, index + 1),
                      skip_confirm=True)

    def _execute(self, action, on_finish=None, skip_confirm=False):
        self._busy = True
        aid = action["id"]
        self.app.set_subtitle(f"正在执行：{action['name']}（等待 Helper 返回）")
        self.refresh()

        def done(result):
            self._busy = False
            info = api.interpret_action_result(result)
            info["snapshot_id"] = (result or {}).get("snapshot_id") if isinstance(result, dict) else None
            self.results[aid] = info
            self.refresh()
            self.app.set_subtitle(f"{action['name']} → {info['title']}")
            if info["state"] == "fail":
                messagebox.showerror("执行失败", info["detail"] or "未知原因")
            if on_finish:
                on_finish()

        def error(exc):
            self._busy = False
            self.results[aid] = {"state": "fail", "title": "执行异常", "detail": str(exc)}
            self.refresh()
            messagebox.showerror("执行异常", f"{exc}\n\n下一步建议：确认 Helper 与主程序在同一目录，"
                                            "并检查是否在 UAC 弹窗中点了「否」。")
            if on_finish:
                on_finish()

        api.execute_action(aid, done, error, self.app.root)
