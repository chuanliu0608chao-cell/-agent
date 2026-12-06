# -*- coding: utf-8 -*-
"""实用工具箱（v3.1）。

定位：把第三方「打印机共享维护工具.exe」里那些零散小工具（打印任务清除、
清空打印机、卸载驱动、Spooler 控制、IP 修改器、局域网查看、Ping、系统面板入口）
按本项目同一套安全模型重建——命令只在内核里拼，变更类动作一律 Helper 提权 + 回读验证。

本页只做三件事：展示真实采集结果、收集必要参数、把动作交给白名单通道。
"""
import tkinter as tk
from tkinter import messagebox
from typing import Any, Dict, List, Optional

import ui.adapters as api
from ui.theme import mono_font, ui_font, SP
from ui.pages.base import Page
from ui.widgets import Button, divider

RISK_META = {
    "low": ("pass", "低风险"),
    "medium": ("warn", "中风险"),
    "high": ("fail", "高风险"),
}


class ToolboxPage(Page):
    key = "toolbox"
    title = "实用工具箱"
    subtitle = "Spooler 控制 / 队列清理 / 打印机与驱动 / 局域网与 IP —— 全部走白名单与提权 Helper"

    def __init__(self, parent, app, embedded: bool = False):
        super().__init__(parent, app, embedded)
        self.data: Dict[str, Any] = {}
        self.logs: List[str] = []
        self._busy = False
        self._loading = False

        self.prefix_var = tk.StringVar(value="192.168.1.")
        self.ping_var = tk.StringVar(value="")
        self.ping_out = ""
        self.scan_out: List[str] = []
        self.scan_hint = ""

        self.adapter_var = tk.StringVar(value="")
        self.ip_var = tk.StringVar(value="")
        self.mask_var = tk.StringVar(value="255.255.255.0")
        self.gw_var = tk.StringVar(value="")
        self.dns_var = tk.StringVar(value="")

        self.log_box: Optional[tk.Frame] = None
        self.add_header_button("刷新", self.reload, "primary")

    # ---------------------------------------------------------------- 刷新
    def on_show(self):
        self.reload()

    def refresh(self):
        self.reload()

    def reload(self):
        if self._loading:
            return
        self._loading = True
        self.clear_body()
        c = self.c
        tk.Label(self.body, text="正在采集本机打印状态…", bg=c["app"],
                 fg=c["text_muted"], font=ui_font(9)).pack(anchor="w", pady=SP["lg"])
        api.load_toolbox(self._on_fast_loaded, self._on_error, self, fast=True)

    def _on_fast_error(self, exc):
        """第二阶段失败不回滚已渲染内容，只在日志区提示。"""
        self._loading = False
        self.logs.append("补充采集失败：{}".format(exc))

    def _on_error(self, exc):
        self._loading = False
        c = self.c
        self.clear_body()
        tk.Label(self.body, text="采集失败：{}".format(exc), bg=c["app"],
                 fg=c["fail"], font=ui_font(9), justify="left",
                 wraplength=900).pack(anchor="w", pady=SP["lg"])

    def _on_loaded(self, data):
        self._loading = False
        self.data = data or {}
        if not self.prefix_var.get() or self.prefix_var.get() == "192.168.1.":
            self.prefix_var.set(self.data.get("prefix") or "192.168.1.")
        self._render()

    def _on_fast_loaded(self, data):
        """第一阶段：Spooler + 打印机先出，驱动/网络随后补。"""
        self._loading = False
        merged = dict(self.data or {})
        merged.update(data or {})
        self.data = merged
        self._render(fast=True)
        self._loading = True
        api.load_toolbox(self._on_loaded, self._on_fast_error, self)

    # ---------------------------------------------------------------- 结构
    def _card(self, title: str, sub: str = "") -> tk.Frame:
        c = self.c
        head = tk.Frame(self.body, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["sm"]))
        tk.Label(head, text=title, bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")
        if sub:
            tk.Label(head, text=sub, bg=c["app"], fg=c["text_muted"],
                     font=ui_font(8)).pack(side="left", padx=(10, 0))

        card = tk.Frame(self.body, bg=c["card"],
                        highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["xl"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["lg"], pady=SP["md"])
        return inner

    def _table(self, parent, headers: List[str], rows: List[List[Any]], empty_text: str = "（无数据）"):
        c = self.c
        if not rows:
            tk.Label(parent, text=empty_text, bg=c["card"], fg=c["text_muted"],
                     font=ui_font(9)).pack(anchor="w")
            return
        head = tk.Frame(parent, bg=c["card"])
        head.pack(fill="x", pady=(0, 2))
        for h in headers:
            tk.Label(head, text=h, bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8, "bold"), anchor="w").pack(side="left", padx=(0, 18))
        for row in rows:
            line = tk.Frame(parent, bg=c["card"])
            line.pack(fill="x", pady=1)
            for i, cell in enumerate(row):
                tk.Label(line, text=str(cell), bg=c["card"],
                         fg=c["text"] if i == 0 else c["text_secondary"],
                         font=ui_font(9) if i == 0 else mono_font(8),
                         anchor="w").pack(side="left", padx=(0, 18))

    def _render(self, fast: bool = False):
        self.clear_body()
        self._render_spooler()
        self._render_printers()
        if fast:
            c = self.c
            tk.Label(self.body, text="驱动 / 网卡 / IP 配置正在补充采集…", bg=c["app"],
                     fg=c["text_muted"], font=ui_font(9)).pack(anchor="w", pady=(0, SP["lg"]))
            return
        self._render_drivers()
        self._render_network()
        self._render_ip_form()
        self._render_panels()
        self._render_log()

    # ---------------------------------------------------------------- Spooler
    def _render_spooler(self):
        c = self.c
        sp = self.data.get("spooler") or {}
        inner = self._card("Print Spooler 服务", "第三方工具里的「重启 Spooler」按钮，这里做成可验证的动作")

        status = str(sp.get("status") or "未知")
        color = c["pass"] if status.lower() == "running" else c["fail"]
        row = tk.Frame(inner, bg=c["card"])
        row.pack(fill="x")
        tk.Label(row, text=status, bg=c["card"], fg=color,
                 font=ui_font(11, "bold")).pack(side="left")
        tk.Label(row, text="启动类型 {}".format(sp.get("start") or "-"), bg=c["card"],
                 fg=c["text_secondary"], font=ui_font(9)).pack(side="left", padx=(12, 0))
        tk.Label(row, text="PID {}".format(sp.get("pid", "-")), bg=c["card"],
                 fg=c["text_muted"], font=mono_font(9)).pack(side="left", padx=(12, 0))
        files = sp.get("spool_files", 0)
        tk.Label(row, text="后台残留文件 {} 个".format(files), bg=c["card"],
                 fg=c["fail"] if files else c["text_muted"],
                 font=ui_font(9)).pack(side="left", padx=(12, 0))

        acts = tk.Frame(inner, bg=c["card"])
        acts.pack(fill="x", pady=(SP["sm"], 0))
        for text, aid, variant, width in (
            ("启动服务", "spooler_start", "secondary", 96),
            ("停止服务", "spooler_stop", "secondary", 96),
            ("重启服务", "restart_spooler", "secondary", 96),
            ("彻底清除后台文件", "purge_spool_files", "primary", 150),
        ):
            Button(acts, text, command=lambda a=aid: self.run_action(a),
                   variant=variant, c=c, height=30, width=width).pack(side="left", padx=(0, 8))
        tk.Label(inner, text="彻底清除会停止服务、删除 spool\\PRINTERS 下的 .SHD/.SPL 残留、再启动服务；"
                            "队列中未完成的作业会被永久丢弃。",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8),
                 justify="left", wraplength=940).pack(anchor="w", pady=(6, 0))

    # ---------------------------------------------------------------- 打印机
    def _render_printers(self):
        c = self.c
        printers = self.data.get("printers") or []
        jobs = self.data.get("jobs") or []
        inner = self._card("打印机与打印队列",
                           "共 {} 台打印机 · 队列中 {} 个作业".format(len(printers), len(jobs)))

        rows = []
        for p in printers[:12]:
            rows.append([
                p.get("Name", "-"),
                p.get("DriverName", "-"),
                p.get("PortName", "-"),
                "共享:{}".format(p.get("ShareName") or "否") if p.get("Shared") else "本地",
                p.get("PrinterStatus", "-"),
            ])
        self._table(inner, ["打印机", "驱动", "端口", "共享", "状态"], rows, "本机没有登记任何打印机")

        if jobs:
            divider(inner, c)
            tk.Label(inner, text="队列作业", bg=c["card"], fg=c["text_secondary"],
                     font=ui_font(9, "bold")).pack(anchor="w", pady=(0, 4))
            for j in jobs[:8]:
                tk.Label(inner, text="· [{}] {} · {} · {}".format(
                    j.get("Printer", "-"), j.get("DocumentName", "-"),
                    j.get("JobStatus", "-"), j.get("Id", "-")),
                    bg=c["card"], fg=c["text_muted"], font=ui_font(8),
                    anchor="w").pack(fill="x")

        acts = tk.Frame(inner, bg=c["card"])
        acts.pack(fill="x", pady=(SP["sm"], 0))
        for text, aid, variant, width in (
            ("清空打印队列", "clear_queue_and_restart", "secondary", 130),
            ("清空所有打印机", "clear_all_printers", "secondary", 130),
            ("删除网络打印机连接", "clear_printer_connections", "secondary", 160),
        ):
            Button(acts, text, command=lambda a=aid: self.run_action(a),
                   variant=variant, c=c, height=30, width=width).pack(side="left", padx=(0, 8))
        tk.Label(inner, text="「清空所有打印机」会删除本机全部打印机对象（驱动与端口保留），"
                            "删除后需重新添加；「删除网络打印机连接」只清 \\\\主机\\共享名 形式的连接。",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8),
                 justify="left", wraplength=940).pack(anchor="w", pady=(6, 0))

    # ---------------------------------------------------------------- 驱动
    def _render_drivers(self):
        c = self.c
        drivers = self.data.get("drivers") or []
        inner = self._card("打印驱动", "共 {} 个驱动".format(len(drivers)))
        rows = []
        for d in drivers[:15]:
            rows.append([d.get("Name", "-"), d.get("Manufacturer", "-"),
                         d.get("DriverVersion", "-"), d.get("PrinterEnvironment", "-")])
        self._table(inner, ["驱动名称", "厂商", "版本", "环境"], rows, "驱动列表为空")

        acts = tk.Frame(inner, bg=c["card"])
        acts.pack(fill="x", pady=(SP["sm"], 0))
        Button(acts, "卸载第三方驱动", command=lambda: self.run_action("remove_thirdparty_drivers"),
               variant="secondary", c=c, height=30, width=150).pack(side="left")
        tk.Label(inner, text="只删除非微软内置驱动（保留 Microsoft/Generic/Universal/PDF/XPS/Fax），"
                            "被驱动占用的打印机需先删除。",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8),
                 justify="left", wraplength=940).pack(anchor="w", pady=(6, 0))

    # ---------------------------------------------------------------- 网络
    def _render_network(self):
        c = self.c
        ips = self.data.get("ip") or []
        inner = self._card("局域网查看", "第三方工具里的「局域网查看器」，这里做成只读采集 + 主动扫描")

        rows = []
        for r in ips:
            rows.append([r.get("alias", "-"), r.get("ipv4", "-"),
                         r.get("gateway", "-"), r.get("dns", "-")])
        self._table(inner, ["网卡", "IPv4", "网关", "DNS"], rows, "未取到 IPv4 配置")

        divider(inner, c)

        # 网段扫描
        line = tk.Frame(inner, bg=c["card"])
        line.pack(fill="x")
        tk.Label(line, text="网段", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9)).pack(side="left")
        self._entry(line, self.prefix_var, 16).pack(side="left", padx=(8, 8))
        Button(line, "扫描存活主机", command=self.scan, variant="secondary",
               c=c, height=28, width=120).pack(side="left")
        tk.Label(line, text="（形如 192.168.1.，扫描 1-254）", bg=c["card"],
                 fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(8, 0))

        if self.scan_hint:
            tk.Label(inner, text=self.scan_hint, bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8), justify="left", wraplength=940).pack(anchor="w", pady=(6, 0))
        if self.scan_out:
            tk.Label(inner, text="存活 {} 台：{}".format(len(self.scan_out), "  ".join(self.scan_out)),
                     bg=c["card"], fg=c["pass"], font=mono_font(8),
                     justify="left", wraplength=940).pack(anchor="w", pady=(4, 0))

        divider(inner, c)

        # Ping
        pline = tk.Frame(inner, bg=c["card"])
        pline.pack(fill="x")
        tk.Label(pline, text="Ping", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9)).pack(side="left")
        self._entry(pline, self.ping_var, 20).pack(side="left", padx=(8, 8))
        Button(pline, "测试连通性", command=self.do_ping, variant="secondary",
               c=c, height=28, width=110).pack(side="left")
        if self.ping_out:
            tk.Label(inner, text=self.ping_out, bg=c["input"], fg=c["text_secondary"],
                     font=mono_font(8), justify="left", anchor="w",
                     wraplength=940).pack(fill="x", pady=(6, 0), ipady=6)

    # ---------------------------------------------------------------- IP 修改
    def _render_ip_form(self):
        c = self.c
        inner = self._card("IP 地址修改器", "先出变更计划，确认后才提权执行；参数在内核消毒")

        adapters = self.data.get("adapters") or []
        names = [a.get("Name") for a in adapters if a.get("Name")]
        if names and self.adapter_var.get() not in names:
            self.adapter_var.set(names[0])

        r1 = tk.Frame(inner, bg=c["card"])
        r1.pack(fill="x", pady=(0, 6))
        tk.Label(r1, text="网卡", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9), width=8, anchor="w").pack(side="left")
        if names:
            om = tk.OptionMenu(r1, self.adapter_var, *names)
            om.configure(bg=c["input"], fg=c["text"], activebackground=c["card_hover"],
                         activeforeground=c["text"], highlightthickness=1,
                         highlightbackground=c["border"], relief="flat",
                         font=ui_font(9), width=34)
            om["menu"].configure(bg=c["card"], fg=c["text"], font=ui_font(9))
            om.pack(side="left")
        else:
            tk.Label(r1, text="（没有处于连接状态的网卡）", bg=c["card"],
                     fg=c["text_muted"], font=ui_font(9)).pack(side="left")

        def field(label, var, width=18):
            row = tk.Frame(inner, bg=c["card"])
            row.pack(fill="x", pady=2)
            tk.Label(row, text=label, bg=c["card"], fg=c["text_secondary"],
                     font=ui_font(9), width=8, anchor="w").pack(side="left")
            self._entry(row, var, width).pack(side="left")

        field("IP 地址", self.ip_var)
        field("子网掩码", self.mask_var)
        field("默认网关", self.gw_var)
        field("DNS", self.dns_var, 30)
        tk.Label(inner, text="DNS 可多个，用逗号分隔；网关留空表示不设默认网关。",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(anchor="w", pady=(2, 0))

        acts = tk.Frame(inner, bg=c["card"])
        acts.pack(fill="x", pady=(SP["sm"], 0))
        Button(acts, "应用静态 IP", command=self.apply_ip, variant="primary",
               c=c, height=30, width=130).pack(side="left")
        Button(acts, "恢复自动获取(DHCP)", command=self.restore_dhcp, variant="secondary",
               c=c, height=30, width=160).pack(side="left", padx=(8, 0))
        tk.Label(inner, text="执行前会弹出变更计划与 UAC；网卡 IP 变更期间网络会短暂中断。",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8),
                 justify="left", wraplength=940).pack(anchor="w", pady=(6, 0))

    # ---------------------------------------------------------------- 快捷入口
    def _render_panels(self):
        c = self.c
        inner = self._card("系统面板快捷入口", "只打开系统自带界面，不做任何修改")
        row = tk.Frame(inner, bg=c["card"])
        row.pack(fill="x")
        for key, (label, _cmd) in api.system_panels().items():
            Button(row, label, command=lambda k=key: self.open_panel(k),
                   variant="ghost", c=c, height=30, width=150).pack(side="left", padx=(0, 8))

    # ---------------------------------------------------------------- 日志
    def _render_log(self):
        c = self.c
        inner = self._card("执行记录", "最近 20 条，仅本页生命周期内有效")
        self.log_box = tk.Frame(inner, bg=c["card"])
        self.log_box.pack(fill="x")
        self._paint_log()

    def _paint_log(self):
        if self.log_box is None:
            return
        c = self.c
        for w in self.log_box.winfo_children():
            w.destroy()
        if not self.logs:
            tk.Label(self.log_box, text="（还没有执行过任何动作）", bg=c["card"],
                     fg=c["text_muted"], font=ui_font(9)).pack(anchor="w")
            return
        for line in self.logs[:20]:
            tk.Label(self.log_box, text=line, bg=c["card"], fg=c["text_secondary"],
                     font=ui_font(8), justify="left", anchor="w",
                     wraplength=940).pack(fill="x")

    def _append_log(self, text: str):
        import datetime
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.logs.insert(0, "[{}] {}".format(stamp, text))
        del self.logs[20:]

    # ---------------------------------------------------------------- 控件
    def _entry(self, parent, var, width):
        c = self.c
        return tk.Entry(parent, textvariable=var, width=width, bg=c["input"], fg=c["text"],
                        insertbackground=c["text"], relief="flat", font=ui_font(9),
                        highlightthickness=1, highlightbackground=c["border"],
                        highlightcolor=c["primary"])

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

    # ---------------------------------------------------------------- 扫描 / Ping
    def scan(self):
        prefix = self.prefix_var.get().strip()
        self.scan_hint = "正在并发探测 {}1-254，最长约 45 秒…".format(prefix)
        self.scan_out = []
        self._render_network_only()
        api.scan_lan(prefix, self._on_scan_done, self._on_scan_error, self)

    def _on_scan_done(self, alive):
        self.scan_out = list(alive or [])
        self.scan_hint = "扫描完成" if self.scan_out else "扫描完成，未发现存活主机（对方可能禁用了 ICMP）"
        self._render_network_only()

    def _on_scan_error(self, exc):
        self.scan_hint = "扫描失败：{}".format(exc)
        self.scan_out = []
        self._render_network_only()

    def _render_network_only(self):
        """只重绘网络区块，避免整页重建导致表单丢失焦点。"""
        self._render_all_safe()

    def do_ping(self):
        host = self.ping_var.get().strip()
        if not host:
            messagebox.showinfo("请填写目标", "请输入要 Ping 的主机名或 IP。")
            return
        self.ping_out = "正在 Ping {} …".format(host)
        self._render_all_safe()
        api.ping_host(host, 4, self._on_ping_done, self._on_ping_error, self)

    def _on_ping_done(self, text):
        self.ping_out = (text or "").strip()[:1600]
        self._render_all_safe()

    def _on_ping_error(self, exc):
        self.ping_out = "Ping 失败：{}".format(exc)
        self._render_all_safe()

    def _render_all_safe(self):
        if self._loading:
            return
        self._render()

    # ---------------------------------------------------------------- IP 动作
    def apply_ip(self):
        if self._busy:
            messagebox.showinfo("请稍候", "上一个动作还在执行中。")
            return
        try:
            plan = api.build_ip_plan(self.adapter_var.get(), self.ip_var.get(),
                                     self.mask_var.get(), self.gw_var.get(),
                                     self.dns_var.get())
        except ValueError as exc:
            messagebox.showerror("参数不合法", str(exc))
            return

        msg = ("网卡：{}\nIP：{}/{}\n网关：{}\nDNS：{}\n\n"
               "执行时会先删除该网卡的现有 IPv4 地址与默认路由，再写入新配置，"
               "期间当前网络会短暂中断。").format(
            plan["adapter"], plan["ip"], plan["prefix_len"],
            plan["gateway"] or "（不设置）",
            ", ".join(plan["dns"]) or "（不修改）")
        if not messagebox.askokcancel("确认修改 IP", msg + "\n\n确认执行？", icon="warning"):
            return

        self._busy = True
        self._append_log("提交 IP 变更：{} → {}/{}".format(plan["adapter"], plan["ip"], plan["prefix_len"]))
        self._paint_log()
        api.execute_payload_tool("apply_static_ip", {
            "adapter": plan["adapter"], "ip": plan["ip"], "mask": plan["mask"],
            "gateway": plan["gateway"], "dns": ", ".join(plan["dns"]),
        }, self._on_action_done, self._on_action_error, self)

    def restore_dhcp(self):
        if self._busy:
            messagebox.showinfo("请稍候", "上一个动作还在执行中。")
            return
        adapter = self.adapter_var.get().strip()
        if not adapter:
            messagebox.showerror("缺少参数", "请先选择网卡。")
            return
        if not messagebox.askokcancel(
                "确认恢复 DHCP",
                "网卡：{}\n\n将把该网卡改回自动获取 IP，并重置 DNS 为自动。\n确认执行？".format(adapter),
                icon="warning"):
            return
        self._busy = True
        self._append_log("提交 DHCP 恢复：{}".format(adapter))
        self._paint_log()
        api.execute_payload_tool("restore_dhcp", {"adapter": adapter},
                                 self._on_action_done, self._on_action_error, self)

    # ---------------------------------------------------------------- 面板
    def open_panel(self, key: str):
        if not api.open_system_panel(key):
            messagebox.showerror("打开失败", "无法打开该面板（可能被系统策略限制）。")
