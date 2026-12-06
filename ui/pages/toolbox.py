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

        # USB 打印机一键添加 (v3.2)
        self.usb_loading = False
        self.usb_data: Dict[str, Any] = {}
        self.usb_name_var = tk.StringVar(value="")
        self.usb_driver_var = tk.StringVar(value="")
        self.usb_share_var = tk.BooleanVar(value=False)
        self.usb_share_name_var = tk.StringVar(value="")
        self.usb_msg = ""
        self.usb_msg_ok = False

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
        # USB 检测独立于主采集，尽早触发，让"一键添加"区块尽快显示状态
        self.usb_reload()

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
        self._render_usb()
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

    # ---------------------------------------------------------------- USB 打印机一键添加
    def _render_usb(self):
        c = self.c
        inner = self._card("USB 打印机一键添加",
                           "插上 USB 打印机 → 自动装驱动 → 添加打印机 → 可选配置共享")

        # 检测区
        detect_row = tk.Frame(inner, bg=c["card"])
        detect_row.pack(fill="x")
        tk.Label(detect_row, text="状态", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9), width=8, anchor="w").pack(side="left")

        devices = self.usb_data.get("usb_devices") or []
        if self.usb_loading:
            state_txt = "正在检测 USB 打印机…"
            state_color = c["text_muted"]
        elif devices:
            names = [d.get("FriendlyName") or d.get("InstanceId") or "未知设备" for d in devices]
            state_txt = "检测到 {} 台：{}".format(len(devices), "、".join(names[:3]))
            state_color = c["pass"]
        else:
            state_txt = "未检测到 USB 打印设备（请确认已插好并开机）"
            state_color = c["warn"]
        tk.Label(detect_row, text=state_txt, bg=c["card"], fg=state_color,
                 font=ui_font(9), anchor="w").pack(side="left")

        Button(detect_row, "重新检测", command=self.usb_reload, variant="ghost",
               c=c, height=26, width=90, font_size=8).pack(side="right")

        if self.usb_msg:
            msg_color = c["pass"] if self.usb_msg_ok else c["fail"]
            tk.Label(inner, text=self.usb_msg, bg=c["card"], fg=msg_color,
                     font=ui_font(8), justify="left", anchor="w",
                     wraplength=940).pack(fill="x", pady=(6, 0))

        divider(inner, c)

        # 配置区
        def row(label, var, width=28):
            r = tk.Frame(inner, bg=c["card"])
            r.pack(fill="x", pady=2)
            tk.Label(r, text=label, bg=c["card"], fg=c["text_secondary"],
                     font=ui_font(9), width=8, anchor="w").pack(side="left")
            self._entry(r, var, width).pack(side="left", fill="x", expand=True)
            return r

        row("打印机名", self.usb_name_var)
        if not self.usb_name_var.get():
            self.usb_name_var.set("USB Printer")

        # 驱动选择
        drv_row = tk.Frame(inner, bg=c["card"])
        drv_row.pack(fill="x", pady=2)
        tk.Label(drv_row, text="驱动", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9), width=8, anchor="w").pack(side="left")
        drivers = self.usb_data.get("drivers") or []
        driver_names = [d.get("Name") for d in drivers if d.get("Name")]
        if driver_names:
            om = tk.OptionMenu(drv_row, self.usb_driver_var, *["（自动匹配）"] + driver_names)
            om.configure(bg=c["input"], fg=c["text"], activebackground=c["card_hover"],
                         activeforeground=c["text"], highlightthickness=1,
                         highlightbackground=c["border"], relief="flat",
                         font=ui_font(9), width=30)
            om["menu"].configure(bg=c["card"], fg=c["text"], font=ui_font(9))
            om.pack(side="left", fill="x", expand=True)
            tk.Label(drv_row, text="留空=自动，从驱动商店匹配", bg=c["card"],
                     fg=c["text_muted"], font=ui_font(8)).pack(side="right", padx=(6, 0))
        else:
            tk.Label(drv_row, text="（本机驱动商店为空，添加时将尝试自动匹配）",
                     bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(side="left")

        # 共享选项
        share_row = tk.Frame(inner, bg=c["card"])
        share_row.pack(fill="x", pady=2)
        tk.Checkbutton(share_row, text="同时配置为共享打印机", variable=self.usb_share_var,
                       command=self._usb_toggle_share, bg=c["card"], fg=c["text_secondary"],
                       selectcolor=c["input"], activebackground=c["card"],
                       activeforeground=c["text"], highlightthickness=0,
                       font=ui_font(9)).pack(side="left")
        self.usb_share_row = row("共享名", self.usb_share_name_var)
        if not self.usb_share_name_var.get():
            self.usb_share_name_var.set("USB_Printer")
        self._usb_toggle_share(initial=True)

        acts = tk.Frame(inner, bg=c["card"])
        acts.pack(fill="x", pady=(SP["sm"], 0))
        Button(acts, "一键添加打印机", command=self.usb_add, variant="primary",
               c=c, height=32, width=180).pack(side="left")
        tk.Label(acts, text="执行前会弹出变更计划 + UAC；添加成功后可立即打印测试页",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        tk.Label(inner, text="说明：驱动商店已有匹配驱动时自动安装；若系统无匹配驱动，"
                            "请先在「打印驱动」区确认或到设备管理器手动安装。",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8),
                 justify="left", wraplength=940).pack(anchor="w", pady=(6, 0))

    def _usb_toggle_share(self, initial: bool = False):
        """显隐共享名输入行。"""
        if not hasattr(self, "usb_share_row"):
            return
        if self.usb_share_var.get():
            self.usb_share_row.pack(fill="x", pady=2)
        else:
            self.usb_share_row.pack_forget()

    def usb_reload(self):
        if self.usb_loading:
            return
        self.usb_loading = True
        self.usb_msg = ""
        api.usb_detect(self._usb_on_done, self._usb_on_error, self)

    def _usb_on_done(self, data):
        self.usb_loading = False
        self.usb_data = data or {}
        self._render_all_safe()

    def _usb_on_error(self, exc):
        self.usb_loading = False
        self.usb_msg = "检测失败：{}".format(exc)
        self.usb_msg_ok = False
        self._render_all_safe()

    def usb_add(self):
        if self._busy:
            messagebox.showinfo("请稍候", "上一个动作还在执行中。")
            return
        if not self.usb_data.get("usb_devices"):
            messagebox.showwarning("未检测到 USB 打印机",
                                   "请先确认打印机已通过 USB 连接并开机，然后点「重新检测」。")
            return
        name = self.usb_name_var.get().strip()
        share = self.usb_share_name_var.get().strip() if self.usb_share_var.get() else ""
        driver = self.usb_driver_var.get().strip()
        if driver == "（自动匹配）":
            driver = ""
        try:
            plan = api.usb_build_plan(name, share, self.usb_share_var.get(), driver or None)
        except ValueError as exc:
            messagebox.showerror("参数不合法", str(exc))
            return

        lines = [
            "即将一键添加 USB 打印机：",
            "",
            "  打印机名：{}".format(plan["printer_name"]),
            "  端口：自动分配（USB001…）",
            "  驱动：{}".format(plan["driver_name"] or "自动匹配（从驱动商店）"),
        ]
        if plan["make_shared"]:
            lines += [
                "  共享名：{}".format(plan["share_name"]),
                "  共享：是（\\\\主机名\\{} 局域网可访问）".format(plan["share_name"]),
            ]
        else:
            lines += ["  共享：否（仅本机使用）"]
        lines += [
            "",
            "执行时会弹出 UAC；完成后自动验证打印机存在与端口绑定。",
            "快照可还原注册表/服务/网络，但打印机对象与驱动不在快照范围，请知悉。",
        ]
        if not messagebox.askokcancel("确认 USB 一键添加", "\n".join(lines), icon="warning"):
            return

        self._busy = True
        self.usb_msg = "正在执行一键添加（可能弹出 UAC，请稍候）…"
        self.usb_msg_ok = False
        self._render_all_safe()
        api.usb_execute(plan, self._usb_add_done, self._usb_add_error, self)

    def _usb_add_done(self, result):
        self._busy = False
        if isinstance(result, dict) and result.get("ok"):
            verify = str(result.get("verify") or "")
            if "验证通过" in verify:
                self.usb_msg = "✅ 一键添加成功：{}（端口 {}）".format(
                    result.get("printer_name", ""), result.get("port", ""))
                self.usb_msg_ok = True
                messagebox.showinfo("添加成功",
                                    "打印机「{}」已添加并验证通过。\n\n"
                                    "可到「系统和打印机」打印测试页确认。".format(
                                        result.get("printer_name", "")))
            else:
                self.usb_msg = "⚠️ 已执行，但验证结果：{}".format(verify)
                self.usb_msg_ok = False
                messagebox.showwarning("需人工确认", verify)
        else:
            err = (result or {}).get("error") if isinstance(result, dict) else str(result)
            self.usb_msg = "添加失败：{}".format(err or "未知错误")
            self.usb_msg_ok = False
            messagebox.showerror("添加失败", err or str(result))
        self.usb_reload()

    def _usb_add_error(self, exc):
        self._busy = False
        self.usb_msg = "执行异常：{}".format(exc)
        self.usb_msg_ok = False
        self._render_all_safe()
        messagebox.showerror("执行异常", str(exc))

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
