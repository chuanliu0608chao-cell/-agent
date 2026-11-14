# -*- coding: utf-8 -*-
"""系统设置：AI 引擎 + 界面主题。

保持 config.json 既有键名不变：ai.mode / api_key / base_url / model /
ollama_url / ollama_model、ui.theme、role。
"""
import tkinter as tk
from tkinter import messagebox

import ui.adapters as api
from ui.theme import ui_font, mono_font, SP, PALETTES
from ui.pages.base import Page
from ui.widgets import Button, Chip, divider, kv_row
from ui.components import draw_icon, round_rect


class SettingsPage(Page):
    key = "settings"
    title = "系统设置"
    subtitle = "AI 引擎与界面主题；配置保存在本地 config.json"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        ai = api.get_ai_config()
        self.mode = tk.StringVar(master=self, value=ai.get("mode", "offline"))
        self.base_url = tk.StringVar(master=self, value=ai.get("base_url", ""))
        self.api_key = tk.StringVar(master=self, value=ai.get("api_key", ""))
        self.model = tk.StringVar(master=self, value=ai.get("model", ""))
        self.ollama_url = tk.StringVar(master=self, value=ai.get("ollama_url", ""))
        self.ollama_model = tk.StringVar(master=self, value=ai.get("ollama_model", ""))
        self.show_key = tk.BooleanVar(master=self, value=False)
        self.testing = False
        self.add_header_button("保存配置", self.save, "primary", icon="check")

    def refresh(self):
        self.clear_body()
        self._ai_section()
        self._theme_section()
        self._paths()

    def on_data_changed(self):
        pass

    # ---------------------------------------------------------------- AI
    def _ai_section(self):
        c = self.c
        head = tk.Frame(self.body, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["sm"]))
        tk.Label(head, text="AI 引擎", bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")
        tk.Label(head, text="两种模式共用同一套提示词与证据范围",
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["lg"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["lg"])

        tk.Label(inner, text="分析模式", bg=c["card"], fg=c["text_secondary"],
                 font=ui_font(9)).pack(anchor="w")
        row = tk.Frame(inner, bg=c["card"])
        row.pack(fill="x", pady=(6, SP["md"]))
        for value, label, note in [
            ("offline", "本地 Ollama", "请求本机 11434，不出本机网络"),
            ("cloud", "云端 API", "证据摘要会发送到配置的端点"),
        ]:
            self._mode_chip(row, value, label, note)

        grid = tk.Frame(inner, bg=c["card"])
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)

        self._field(grid, 0, "API 地址", self.base_url, "https://apihub.agnes-ai.com/v1", False)
        self._field(grid, 1, "API Key", self.api_key, "sk-…（本地保存，界面遮蔽）", True)
        self._field(grid, 2, "云端模型", self.model, "agnes-2.5-flash", False)
        self._field(grid, 3, "Ollama 地址", self.ollama_url, "http://localhost:11434", False)
        self._field(grid, 4, "Ollama 模型", self.ollama_model, "llama3.2", False)

        note = tk.Frame(inner, bg=c["input"], highlightbackground=c["border"], highlightthickness=1)
        note.pack(fill="x", pady=(SP["md"], 0))
        tk.Label(note, text="关于「本地」与「离线」", bg=c["input"], fg=c["text_secondary"],
                 font=ui_font(8, "bold"), anchor="w").pack(fill="x", padx=12, pady=(8, 2))
        tk.Label(note, text="本地 Ollama 只是把推理放在本机，仍需要本机 Ollama 服务在运行；"
                            "它不等于「禁用网络的离线模式」。需要完全不出网时，请把 Ollama 地址"
                            "指向本机回环地址，并不要切换到云端 API。",
                 bg=c["input"], fg=c["text_muted"], font=ui_font(8), anchor="w",
                 justify="left", wraplength=880).pack(fill="x", padx=12, pady=(0, 8))

        act = tk.Frame(inner, bg=c["card"])
        act.pack(fill="x", pady=(SP["md"], 0))
        self.test_btn = Button(act, "测试连接", command=self.test, variant="secondary",
                               c=c, height=32, width=110)
        self.test_btn.pack(side="left")
        Button(act, "保存配置", command=self.save, variant="primary", c=c,
               height=32, width=110).pack(side="left", padx=(8, 0))
        self.test_result = tk.Label(act, text="", bg=c["card"], fg=c["text_muted"],
                                    font=ui_font(8), anchor="w", justify="left", wraplength=560)
        self.test_result.pack(side="left", padx=(12, 0))

        if self.app.ai_status[0] != "idle":
            state, msg = self.app.ai_status
            color = {"ok": "pass", "bad": "fail"}.get(state, "text_muted")
            self.test_result.configure(text=msg, fg=c[color])

    def _mode_chip(self, parent, value, label, note):
        c = self.c
        active = self.mode.get() == value
        cv = tk.Canvas(parent, width=250, height=52, bg=c["card"], highlightthickness=0, cursor="hand2")
        cv.pack(side="left", padx=(0, SP["sm"]))

        def draw():
            cv.delete("all")
            sel = self.mode.get() == value
            round_rect(cv, 1, 1, 249, 51, 8,
                       fill=c["primary_soft"] if sel else c["input"],
                       outline=c["primary"] if sel else c["border"], width=1)
            cv.create_text(14, 16, text=label, anchor="w",
                           fill=c["text"] if sel else c["text_secondary"],
                           font=ui_font(9, "bold"))
            cv.create_text(14, 34, text=note, anchor="w", fill=c["text_muted"], font=ui_font(8))
            dot = c["primary"] if sel else c["text_muted"]
            cv.create_oval(228, 20, 240, 32, outline=dot, width=1)
            if sel:
                cv.create_oval(231, 23, 237, 29, fill=dot, outline=dot)

        def click(_e=None):
            self.mode.set(value)
            for fn in self._mode_draws:
                fn()

        draw()
        if not hasattr(self, "_mode_draws"):
            self._mode_draws = []
        self._mode_draws.append(draw)
        cv.bind("<Button-1>", click)

    def _field(self, grid, row, label, var, placeholder, secret):
        c = self.c
        tk.Label(grid, text=label, bg=c["card"], fg=c["text_secondary"], font=ui_font(9),
                 anchor="w", width=12).grid(row=row, column=0, sticky="w", pady=4)
        entry = tk.Entry(grid, textvariable=var, bg=c["input"], fg=c["text"],
                         insertbackground=c["text"], relief="flat",
                         font=mono_font(9) if secret else ui_font(9),
                         highlightthickness=1, highlightbackground=c["border"],
                         highlightcolor=c["primary"])
        entry.grid(row=row, column=1, sticky="ew", pady=4, ipady=5)
        if secret:
            entry.configure(show="" if self.show_key.get() else "•")
            holder = tk.Frame(grid, bg=c["card"])
            holder.grid(row=row, column=2, sticky="w", padx=(8, 0))

            def toggle():
                self.show_key.set(not self.show_key.get())
                entry.configure(show="" if self.show_key.get() else "•")
                btn.set_text("隐藏" if self.show_key.get() else "显示")

            btn = Button(holder, "显示" if not self.show_key.get() else "隐藏",
                         command=toggle, variant="ghost", c=c, height=26, font_size=8, padx=10)
            btn.pack()
        else:
            tk.Label(grid, text=placeholder, bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8), anchor="w").grid(row=row, column=2, sticky="w", padx=(10, 0))

    # ---------------------------------------------------------------- 主题
    def _theme_section(self):
        c = self.c
        head = tk.Frame(self.body, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["sm"]))
        tk.Label(head, text="界面主题", bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")
        tk.Label(head, text="仅影响 UI 配色，不影响任何诊断结果",
                 bg=c["app"], fg=c["text_muted"], font=ui_font(8)).pack(side="left", padx=(10, 0))

        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["lg"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["lg"])

        row = tk.Frame(inner, bg=c["card"])
        row.pack(fill="x")
        for key, label, desc in [("midnight", "深蓝灰（默认）", "深蓝底 + 蓝色主操作色"),
                                 ("graphite", "石墨高对比", "中性灰，适合投屏")]:
            self._theme_card(row, key, label, desc)

        tk.Label(inner, text="切换后立即生效，并写入 config.json 的 ui.theme 键。",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8), anchor="w").pack(fill="x", pady=(SP["sm"], 0))

    def _theme_card(self, parent, key, label, desc):
        c = self.c
        palette = PALETTES[key]
        active = self.app.theme_name == key
        cv = tk.Canvas(parent, width=250, height=72, bg=c["card"], highlightthickness=0, cursor="hand2")
        cv.pack(side="left", padx=(0, SP["sm"]))

        def draw():
            cv.delete("all")
            round_rect(cv, 1, 1, 249, 71, 8, fill=palette["card"],
                       outline=c["primary"] if active else c["border"], width=1)
            cv.create_rectangle(1, 1, 10, 71, fill=palette["primary"], outline="")
            cv.create_text(22, 20, text=label, anchor="w", fill=palette["text"], font=ui_font(9, "bold"))
            cv.create_text(22, 40, text=desc, anchor="w", fill=palette["text_secondary"], font=ui_font(8))
            for i, k in enumerate(("pass", "warn", "fail")):
                cv.create_oval(22 + i * 16, 52, 32 + i * 16, 62, fill=palette[k], outline="")
            if active:
                cv.create_text(232, 36, text="✓", fill=palette["primary"], font=ui_font(11, "bold"))

        draw()
        cv.bind("<Button-1>", lambda _e: self._switch_theme(key))

    def _switch_theme(self, key):
        if key == self.app.theme_name:
            return
        cfg = api.load_config()
        cfg.setdefault("ui", {})["theme"] = key
        try:
            api.save_config(cfg)
        except Exception as exc:
            messagebox.showerror("保存主题失败", str(exc))
            return
        messagebox.showinfo("主题已保存",
                            f"已切换为「{key}」。\n\n重启程序后整体应用到全部页面。")
        self.refresh()

    # ---------------------------------------------------------------- 路径
    def _paths(self):
        c = self.c
        head = tk.Frame(self.body, bg=c["app"])
        head.pack(fill="x", pady=(0, SP["sm"]))
        tk.Label(head, text="运行信息", bg=c["app"], fg=c["text"],
                 font=ui_font(12, "bold")).pack(side="left")

        card = tk.Frame(self.body, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, SP["xl"]))
        inner = tk.Frame(card, bg=c["card"])
        inner.pack(fill="x", padx=SP["xl"], pady=SP["lg"])

        caps = api.snapshot_capabilities()
        kv_row(inner, "配置文件", api.config_path(), c, mono=True, wrap=760)
        kv_row(inner, "快照目录", caps["dir"], c, mono=True, wrap=760)
        kv_row(inner, "本机名称", api.host_name(), c)
        kv_row(inner, "当前权限", "管理员" if api.is_elevated() else "普通用户（修复时触发 UAC）", c)
        kv_row(inner, "AI 模式", api.ai_mode_label(self.mode.get()), c)
    # ---------------------------------------------------------------- 动作
    def _collect(self):
        return {
            "mode": self.mode.get(),
            "api_key": self.api_key.get().strip(),
            "base_url": self.base_url.get().strip(),
            "model": self.model.get().strip(),
            "ollama_url": self.ollama_url.get().strip(),
            "ollama_model": self.ollama_model.get().strip(),
        }

    def save(self):
        cfg = api.load_config()
        cfg["ai"] = self._collect()
        try:
            api.save_config(cfg)
        except Exception as exc:
            messagebox.showerror("保存失败", f"{exc}\n\n请确认 %LOCALAPPDATA%\\PrinterAgent 可写。")
            return
        self.app.cfg = cfg
        self.app.ai_engine_reload()
        self.test_result.configure(text=f"已保存到 {api.config_path()}", fg=self.c["pass"])
        self.app.set_subtitle("配置已保存，AI 引擎已重新加载")

    def test(self):
        if self.testing:
            return
        self.testing = True
        self.test_btn.set_enabled(False)
        self.test_btn.set_text("测试中…")
        self.test_result.configure(text="正在测试连接…", fg=self.c["text_muted"])
        engine = api.ai_engine(self._collect())

        def done(result):
            self.testing = False
            self.test_btn.set_enabled(True)
            self.test_btn.set_text("测试连接")
            ok, msg = result
            self.test_result.configure(text=msg, fg=self.c["pass"] if ok else self.c["fail"])
            self.app.set_ai_status("ok" if ok else "bad", msg if ok else "连接失败")

        def error(exc):
            self.testing = False
            self.test_btn.set_enabled(True)
            self.test_btn.set_text("测试连接")
            self.test_result.configure(text=f"测试异常：{exc}", fg=self.c["fail"])
            self.app.set_ai_status("bad", "测试异常")

        api.ai_test(engine, done, error, self.app.root)
