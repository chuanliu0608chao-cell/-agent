# -*- coding: utf-8 -*-
"""共享打印机 UNC 映射：三步向导。

安全：
- 输入校验直接调用 core.unc._safe_arg，与真正执行时同一套消毒规则；
- 最终执行只调用 run_elevated_unc（内部走 map_unc，提权后才建端口/打印机）；
- 确认页完整展示即将发生的变更与快照范围。
"""
import tkinter as tk
from tkinter import messagebox

import ui.adapters as api
from ui.theme import ui_font, mono_font, SP
from ui.pages.base import Page
from ui.widgets import Button, Chip, divider, kv_row
from ui.components import round_rect, draw_icon

STEPS = ["填写共享路径", "选择本机驱动", "确认并创建"]


class UncPage(Page):
    key = "unc"
    title = "共享打印机映射"
    subtitle = "把 \\\\主机\\共享 映射为本机 Local Port，绕过共享驱动下发失败"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.step = 0
        self.host = tk.StringVar(master=self)
        self.share = tk.StringVar(master=self)
        self.driver = tk.StringVar(master=self)
        self.name = tk.StringVar(master=self)
        self.drivers = []
        self._loaded = False
        self._busy = False
        self.add_header_button("重置", self.reset, "ghost")

    # ---------------------------------------------------------------- 刷新
    def refresh(self):
        self.clear_body()
        self._stepper()
        if self.step == 0:
            self._step_one()
        elif self.step == 1:
            self._step_two()
        else:
            self._step_three()

        if self.step == 0 and not self._loaded:
            self._loaded = True
            self._load_drivers(silent=True)

    def on_data_changed(self):
        pass

    def reset(self):
        self.step = 0
        self.host.set("")
        self.share.set("")
        self.driver.set("")
        self.name.set("")
        self.refresh()

    # ---------------------------------------------------------------- 步骤条
    def _stepper(self):
        c = self.c
        bar = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        bar.pack(fill="x", pady=(0, SP["lg"]))
        inner = tk.Frame(bar, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["md"])

        for i, label in enumerate(STEPS):
            done = i < self.step
            active = i == self.step
            color = c["pass"] if done else (c["primary"] if active else c["text_muted"])
            soft = c["pass_soft"] if done else (c["primary_soft"] if active else c["input"])
            cell = tk.Frame(inner, bg=c["card"])
            cell.pack(side="left", fill="x", expand=True)
            row = tk.Frame(cell, bg=c["card"])
            row.pack(fill="x")
            cv = tk.Canvas(row, width=24, height=24, bg=c["card"], highlightthickness=0)
            cv.pack(side="left")
            round_rect(cv, 1, 1, 23, 23, 7, fill=soft, outline=color, width=1)
            if done:
                draw_icon(cv, "check", 12, 12, 12, color, 1.6)
            else:
                cv.create_text(12, 12.5, text=str(i + 1), fill=color, font=ui_font(8, "bold"))
            tk.Label(row, text=label, bg=c["card"],
                     fg=c["text"] if (done or active) else c["text_muted"],
                     font=ui_font(9, "bold" if active else "normal")).pack(side="left", padx=(8, 0))
            if i < len(STEPS) - 1:
                tk.Frame(cell, bg=c["border"], height=1).pack(fill="x", pady=(10, 0))

    # ---------------------------------------------------------------- 步骤 1
    def _step_one(self):
        c = self.c
        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["md"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["xl"])

        tk.Label(inner, text="填写共享打印机地址", bg=c["card"], fg=c["text"],
                 font=ui_font(12, "bold"), anchor="w").pack(fill="x")
        tk.Label(inner, text=r"例如主机 WS-PRINT01、共享名 HP-M404，最终地址为 \\WS-PRINT01\HP-M404",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8), anchor="w").pack(fill="x", pady=(3, SP["lg"]))

        form = tk.Frame(inner, bg=c["card"])
        form.pack(fill="x")
        self._field(form, "主机名", self.host, "WS-PRINT01", 0)
        self._field(form, "共享名", self.share, "HP-M404", 1)

        preview = tk.Frame(inner, bg=c["input"], highlightbackground=c["border"], highlightthickness=1)
        preview.pack(fill="x", pady=(SP["md"], 0))
        tk.Label(preview, text="将创建的端口", bg=c["input"], fg=c["text_muted"],
                 font=ui_font(8, "bold"), anchor="w").pack(fill="x", padx=12, pady=(8, 0))
        self.preview_label = tk.Label(preview, text=api.unc_path(self.host.get(), self.share.get()) or r"\\",
                                      bg=c["input"], fg=c["primary"], font=mono_font(11, "bold"),
                                      anchor="w")
        self.preview_label.pack(fill="x", padx=12, pady=(2, 8))

        for var in (self.host, self.share):
            var.trace_add("write", lambda *_a: self._update_preview())

        act = tk.Frame(inner, bg=c["card"])
        act.pack(fill="x", pady=(SP["lg"], 0))
        Button(act, "下一步：选择驱动", command=self._to_step_two, variant="primary",
               c=c, height=34, width=170).pack(side="left")
        tk.Label(act, text="输入会在下一步与内核消毒规则一起校验",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

    def _field(self, parent, label, var, hint, row):
        c = self.c
        box = tk.Frame(parent, bg=c["card"])
        box.pack(fill="x", pady=(0, SP["sm"]))
        tk.Label(box, text=label, bg=c["card"], fg=c["text_secondary"], font=ui_font(9),
                 width=10, anchor="w").pack(side="left")
        entry = tk.Entry(box, textvariable=var, bg=c["input"], fg=c["text"],
                         insertbackground=c["text"], relief="flat", font=mono_font(9),
                         highlightthickness=1, highlightbackground=c["border"],
                         highlightcolor=c["primary"], width=38)
        entry.pack(side="left", ipady=5)
        tk.Label(box, text=hint, bg=c["card"], fg=c["text_muted"],
                 font=mono_font(8)).pack(side="left", padx=(10, 0))

    def _update_preview(self):
        try:
            text = api.unc_path(self.host.get(), self.share.get())
            self.preview_label.configure(text=text if text.strip("\\") else r"\\")
        except Exception:
            pass

    def _to_step_two(self):
        err = api.validate_unc(self.host.get() or "x", self.share.get() or "x", "d", "n")
        # 只校验主机/共享两项，驱动与名称在后续步骤校验
        host_err = api.validate_unc(self.host.get(), "tmp", "tmp", "tmp")
        if host_err:
            messagebox.showwarning("主机名不合法", host_err)
            return
        share_err = api.validate_unc("tmp", self.share.get(), "tmp", "tmp")
        if share_err:
            messagebox.showwarning("共享名不合法", share_err)
            return
        self.step = 1
        self.refresh()

    # ---------------------------------------------------------------- 步骤 2
    def _step_two(self):
        c = self.c
        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["md"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["xl"])

        tk.Label(inner, text="选择本机已安装的驱动", bg=c["card"], fg=c["text"],
                 font=ui_font(12, "bold"), anchor="w").pack(fill="x")
        tk.Label(inner, text="驱动列表来自内核 collect_drivers()（Get-PrinterDriver），"
                            "只列出本机已注册的驱动名。",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8), anchor="w").pack(fill="x", pady=(3, SP["md"]))

        row = tk.Frame(inner, bg=c["card"])
        row.pack(fill="x")
        self.driver_box = tk.Listbox(row, height=9, bg=c["input"], fg=c["text"],
                                     selectbackground=c["primary_soft"], selectforeground=c["text"],
                                     relief="flat", font=ui_font(9), highlightthickness=1,
                                     highlightbackground=c["border"], activestyle="none")
        self.driver_box.pack(side="left", fill="both", expand=True)
        sb = tk.Scrollbar(row, orient="vertical", command=self.driver_box.yview,
                          bg=c["card"], troughcolor=c["input"], relief="flat", width=12)
        sb.pack(side="right", fill="y")
        self.driver_box.configure(yscrollcommand=sb.set)
        self.driver_box.bind("<<ListboxSelect>>", self._pick_driver)

        status = tk.Frame(inner, bg=c["card"])
        status.pack(fill="x", pady=(SP["sm"], 0))
        self.driver_status = tk.Label(status, text="尚未加载驱动列表", bg=c["card"],
                                      fg=c["text_muted"], font=ui_font(8), anchor="w")
        self.driver_status.pack(side="left")
        Button(status, "重新加载", command=lambda: self._load_drivers(silent=False),
               variant="ghost", c=c, height=26, font_size=8).pack(side="right")

        name_box = tk.Frame(inner, bg=c["card"])
        name_box.pack(fill="x", pady=(SP["md"], 0))
        tk.Label(name_box, text="新打印机名称", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9), width=12, anchor="w").pack(side="left")
        tk.Entry(name_box, textvariable=self.name, bg=c["input"], fg=c["text"],
                 insertbackground=c["text"], relief="flat", font=ui_font(9),
                 highlightthickness=1, highlightbackground=c["border"],
                 highlightcolor=c["primary"], width=38).pack(side="left", ipady=5)
        # 内核 core.unc._safe_arg 只允许 ASCII：必须提前告知，否则用户会在确认前被拒
        tk.Label(name_box, text="仅允许 ASCII 字母/数字/._- 与空格（不支持中文）", bg=c["card"],
                 fg=c["warn"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        act = tk.Frame(inner, bg=c["card"])
        act.pack(fill="x", pady=(SP["lg"], 0))
        Button(act, "上一步", command=self._back, variant="ghost", c=c, height=34, width=90).pack(side="left")
        Button(act, "下一步：确认", command=self._to_step_three, variant="primary",
               c=c, height=34, width=140).pack(side="left", padx=(8, 0))
        if self.driver.get():
            tk.Label(act, text=f"已选：{self.driver.get()}", bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8)).pack(side="left", padx=(10, 0))

        if self.drivers:
            self._fill_drivers()

    def _load_drivers(self, silent):
        if not silent:
            self.driver_status.configure(text="正在读取本机驱动…")

        def done(names):
            self.drivers = names
            if hasattr(self, "driver_box"):
                self._fill_drivers()
                self.driver_status.configure(
                    text=f"已读取 {len(names)} 个驱动" if names else "本机没有已注册的打印驱动",
                    fg=self.c["text_muted"] if names else self.c["warn"])

        def error(exc):
            if hasattr(self, "driver_status"):
                self.driver_status.configure(text=f"读取失败：{exc}", fg=self.c["fail"])

        api.local_drivers(done, error, self.app.root)

    def _fill_drivers(self):
        if not hasattr(self, "driver_box"):
            return
        self.driver_box.delete(0, "end")
        for name in self.drivers:
            self.driver_box.insert("end", name)
        if self.driver.get() in self.drivers:
            idx = self.drivers.index(self.driver.get())
            self.driver_box.selection_set(idx)
            self.driver_box.see(idx)

    def _pick_driver(self, _e=None):
        sel = self.driver_box.curselection()
        if not sel:
            return
        self.driver.set(self.drivers[sel[0]])
        if not self.name.get():
            self.name.set(self.drivers[sel[0]].split(" ")[0] + "-共享")

    def _back(self):
        self.step = max(0, self.step - 1)
        self.refresh()

    def _to_step_three(self):
        if not self.driver.get():
            messagebox.showwarning("未选择驱动", "请从列表中选择一个本机已安装的打印驱动。")
            return
        if not self.name.get().strip():
            messagebox.showwarning("缺少名称", "请填写新打印机名称。")
            return
        err = api.validate_unc(self.host.get(), self.share.get(), self.driver.get(), self.name.get())
        if err:
            messagebox.showwarning("输入不合法", err)
            return
        self.step = 2
        self.refresh()

    # ---------------------------------------------------------------- 步骤 3
    def _step_three(self):
        c = self.c
        unc = api.unc_path(self.host.get(), self.share.get())
        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["md"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["xl"])

        tk.Label(inner, text="确认变更", bg=c["card"], fg=c["text"],
                 font=ui_font(12, "bold"), anchor="w").pack(fill="x")
        tk.Label(inner, text="以下内容将交给 Helper 提权执行；不会再经过界面修改。",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8), anchor="w").pack(fill="x", pady=(3, SP["md"]))

        kv_row(inner, "UNC 地址", unc, c, mono=True, wrap=760, pady=5)
        kv_row(inner, "选择的驱动", self.driver.get(), c, wrap=760, pady=5)
        kv_row(inner, "新打印机名称", self.name.get(), c, wrap=760, pady=5)
        kv_row(inner, "将创建的端口", unc, c, mono=True, wrap=760, pady=5)

        divider(inner, c, pady=SP["md"])

        tk.Label(inner, text="变更影响", bg=c["card"], fg=c["text"],
                 font=ui_font(9, "bold"), anchor="w").pack(fill="x")
        for line in [
            "· 在本机新增一个 Local Port，指向上面的 UNC 路径",
            "· 用所选驱动在该端口上新建一台打印机对象",
            "· 需要管理员权限，会弹出 UAC；由 Helper 执行 Add-PrinterPort / Add-Printer",
            "· 执行前会自动创建快照；但快照不含端口与打印机对象，无法自动回滚这次新增",
        ]:
            tk.Label(inner, text=line, bg=c["card"], fg=c["text_secondary"], font=ui_font(9),
                     anchor="w", justify="left", wraplength=900).pack(fill="x", pady=1)

        warn = tk.Frame(inner, bg=c["warn_soft"], highlightbackground=c["warn"], highlightthickness=1)
        warn.pack(fill="x", pady=(SP["md"], 0))
        tk.Label(warn, text="快照范围提醒：快照保存注册表分支、服务状态与网络配置，"
                            "不保存打印队列、驱动、打印机对象、端口、防火墙规则状态。",
                 bg=c["warn_soft"], fg=c["warn"], font=ui_font(8), anchor="w",
                 justify="left", wraplength=880).pack(fill="x", padx=10, pady=8)

        act = tk.Frame(inner, bg=c["card"])
        act.pack(fill="x", pady=(SP["lg"], 0))
        Button(act, "上一步", command=self._back, variant="ghost", c=c, height=36, width=90).pack(side="left")
        self.create_btn = Button(act, "创建映射（提权）", command=self._execute,
                                 variant="primary", c=c, height=36, width=170, icon="share")
        self.create_btn.pack(side="left", padx=(8, 0))
        tk.Label(act, text="点击后先弹确认，再触发 UAC", bg=c["card"],
                 fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

    # ---------------------------------------------------------------- 执行
    def _execute(self):
        if self._busy:
            return
        unc = api.unc_path(self.host.get(), self.share.get())
        if not messagebox.askyesno(
                "确认创建映射",
                f"将创建：\n\n端口　{unc}\n打印机　{self.name.get()}\n驱动　{self.driver.get()}\n\n"
                "需要管理员权限，随后会弹出 UAC。继续？", icon="warning"):
            return

        err = api.validate_unc(self.host.get(), self.share.get(), self.driver.get(), self.name.get())
        if err:
            messagebox.showwarning("输入不合法", err)
            return

        self._busy = True
        self.create_btn.set_enabled(False)
        self.create_btn.set_text("执行中…")
        self.app.set_subtitle("UNC 映射执行中，等待 Helper 返回…")

        def done(result):
            self._busy = False
            self.create_btn.set_enabled(True)
            self.create_btn.set_text("创建映射（提权）")
            ok = bool(result.get("ok")) if isinstance(result, dict) else False
            detail = []
            if isinstance(result, dict):
                detail.append(f"端口：{result.get('port', '—')}")
                detail.append(f"打印机：{result.get('printer', '—')}")
                detail.append(f"快照：{result.get('snapshot_id') or '未创建'}")
                detail.append(f"结果：{result.get('message') or result.get('error') or '未知'}")
            text = "\n".join(detail)
            if ok:
                self.app.set_subtitle("UNC 映射完成")
                messagebox.showinfo("映射完成", text)
            else:
                self.app.set_subtitle("UNC 映射未成功")
                messagebox.showerror("映射未成功", text + "\n\n下一步建议：确认共享主机可访问、"
                                                        "驱动与本机架构匹配，或改用「清空残留连接」后重试。")
            self.refresh()

        def error(exc):
            self._busy = False
            self.create_btn.set_enabled(True)
            self.create_btn.set_text("创建映射（提权）")
            messagebox.showerror("执行异常", f"{exc}\n\n请确认 PrinterAgentHelper 与主程序在同一目录，"
                                            "且未在 UAC 弹窗中取消。")

        api.execute_unc(self.host.get(), self.share.get(), self.driver.get(),
                        self.name.get(), done, error, self.app.root)
