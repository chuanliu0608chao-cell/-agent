# -*- coding: utf-8 -*-
"""智能体对话页（v3.3 · Antumi 式布局）。

单列会话流：
    顶部：智能体名片 + 引擎状态 + 模式切换 + 新对话
    中部：消息流（欢迎卡 / 用户气泡 / 智能体气泡 / 工具轨迹）
    底部：输入器（Enter 发送，Shift+Enter 换行）+ 发送 / 停止

安全：Agent 只在已注册工具范围内行动；变更类工具调用前必须用户确认，
高风险还要输入 CONFIRM。
"""
import datetime
import json
import queue
import re
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog
from typing import Any, Dict, List, Optional

import ui.adapters as api
from ui.theme import mono_font, ui_font, SP
from ui.pages.base import Page
from ui.widgets import Button, Chip
from ui.components import draw_icon

SUGGESTIONS = [
    "打印不了，队列一直卡住不动",
    "0x11b 错误怎么修",
    "帮我重启打印服务",
    "电脑很卡，做一次系统优化",
]


def _pretty(text: str) -> str:
    """轻量 Markdown 清理：终端 Label 不支持 Markdown，去掉记号保持可读。"""
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^\s*[-*+]\s+", "• ", text, flags=re.M)
    text = re.sub(r"^\s*-{3,}\s*$", "─" * 20, text, flags=re.M)
    text = text.replace("**", "").replace("__", "")
    text = re.sub(r"`([^`]*)`", r"\1", text)
    return text.strip()


class ChatMessage:
    """一条渲染事件。"""

    def __init__(self, kind: str, text: str, extra: Dict[str, Any] = None):
        self.kind = kind   # welcome / user / assistant / tool_call / tool_result / thinking / error / done
        self.text = text
        self.extra = extra or {}
        self.stamp = datetime.datetime.now().strftime("%H:%M")


class AgentPage(Page):
    key = "agent"
    title = "智能体"
    subtitle = "对话式桌面运维 —— 能看、能调、能修，每一步都走白名单 + 提权 Helper"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.messages: List[ChatMessage] = []
        self._agent = None
        self._busy = False
        self._allow_mutating = True
        self._event_q: "queue.Queue[ChatMessage]" = queue.Queue()
        self._confirm_q: "queue.Queue" = queue.Queue()
        self._polling = False

        self._chat_root: Optional[tk.Frame] = None
        self._canvas: Optional[tk.Canvas] = None
        self._history: Optional[tk.Frame] = None
        self._input: Optional[tk.Text] = None
        self._send_btn: Optional[Button] = None
        self._stop_btn: Optional[Button] = None
        self._mode_chip: Optional[tk.Label] = None
        self._scroll_hidden = False

        self.add_header_button("新对话", self._clear_chat, "ghost", width=84)
        self._mode_btn = self.add_header_button(
            "执行模式", self._toggle_mode, "secondary", width=96)
        self.add_header_button("只读顾问", self._set_readonly, "ghost", width=92)

    # ---------------------------------------------------------------- 生命周期
    def on_show(self):
        if self._agent is None:
            self._init_agent()
        # 基类按「已渲染」标记决定是否重绘，切页不打断对话/输入
        super().on_show()

    def refresh(self):
        self._render_layout()
        self._render_history()
        self._poll_events()

    def on_data_changed(self):
        """诊断结果变化不影响对话，避免无谓重建打断输入。"""
        pass

    def _init_agent(self):
        from ai.agent import Agent, AgentUIProtocol, ConfirmRequest

        class _Bridge(AgentUIProtocol):
            def __init__(self, outer):
                self._outer = outer

            def confirm_tool_call(self, req: ConfirmRequest) -> bool:
                # 子线程不直接碰 Tk：投递确认请求，主线程轮询时弹窗
                import threading as _th
                box = {"value": False}
                done = _th.Event()
                self._outer._confirm_q.put((req, done, box))
                if done.wait(timeout=120):
                    return bool(box["value"])
                return False

            def emit_event(self, event: Dict[str, Any]) -> None:
                kind = event.get("type", "unknown")
                # Agent 用 type=message + role 区分说话人；UI 渲染用 assistant。
                # 用户消息已经由 _send/_quick_send 在本地渲染，这里跳过避免重复。
                if kind == "message":
                    if event.get("role") == "user":
                        return
                    kind = "assistant"
                # 文本取人类可读字段，不要把整个事件 JSON 塞进气泡
                if kind == "tool_call":
                    text = str(event.get("tool") or "")
                elif kind == "tool_result":
                    text = str(event.get("result") or "")
                elif kind == "done":
                    text = ""
                else:
                    text = str(event.get("content") or "")
                self._outer._event_q.put(ChatMessage(
                    kind=kind, text=text,
                    extra={k: v for k, v in event.items() if k != "type"}))

        self._agent = Agent(self.app.ai_engine, _Bridge(self))

    # ---------------------------------------------------------------- 布局
    def _render_layout(self):
        c = self.c
        self.clear_body()
        # 会话页不使用页面级滚动，改成固定高度 + 内部滚动
        if not self._scroll_hidden:
            try:
                self.scroll.pack_forget()
            except Exception:
                pass
            self._scroll_hidden = True

        if self._chat_root is not None:
            try:
                self._chat_root.destroy()
            except Exception:
                pass

        root = tk.Frame(self, bg=c["app"])
        root.pack(fill="both", expand=True, padx=SP["xl"], pady=(0, SP["lg"]))
        self._chat_root = root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)

        # ---- 顶部名片
        card = tk.Frame(root, bg=c["card"], highlightbackground=c["border"],
                        highlightthickness=1)
        card.grid(row=0, column=0, sticky="ew", pady=(0, SP["sm"]))
        head = tk.Frame(card, bg=c["card"])
        head.pack(fill="x", padx=SP["md"], pady=SP["sm"])

        avatar = tk.Canvas(head, width=38, height=38, bg=c["card"], highlightthickness=0)
        avatar.pack(side="left", padx=(0, SP["sm"]))
        avatar.create_oval(2, 2, 36, 36, fill=c["primary_soft"], outline=c["primary"], width=1)
        draw_icon(avatar, "spark", 19, 19, 18, c["primary"], 1.6)

        info = tk.Frame(head, bg=c["card"])
        info.pack(side="left", fill="x", expand=True)
        tk.Label(info, text="桌面运维智能体", bg=c["card"], fg=c["text"],
                 font=ui_font(11, "bold"), anchor="w").pack(fill="x")
        engine = self._engine_label()
        tk.Label(info, text=engine, bg=c["card"], fg=c["text_muted"],
                 font=ui_font(8), anchor="w").pack(fill="x")

        right = tk.Frame(head, bg=c["card"])
        right.pack(side="right")
        self._mode_chip = tk.Label(
            right,
            text="执行模式" if self._allow_mutating else "只读模式",
            bg=c["primary_soft"] if self._allow_mutating else c["unknown_soft"],
            fg=c["primary"] if self._allow_mutating else c["text_muted"],
            font=ui_font(8, "bold"), padx=10, pady=3)
        self._mode_chip.pack(side="right")

        # ---- 消息流
        hist_outer = tk.Frame(root, bg=c["card"], highlightbackground=c["border"],
                              highlightthickness=1)
        hist_outer.grid(row=1, column=0, sticky="nsew")
        self._canvas = tk.Canvas(hist_outer, bg=c["card"], highlightthickness=0, bd=0)
        vsb = tk.Scrollbar(hist_outer, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)

        self._history = tk.Frame(self._canvas, bg=c["card"])
        self._cwin = self._canvas.create_window((0, 0), window=self._history, anchor="nw")
        self._history.bind("<Configure>",
                           lambda _e: self._canvas.configure(
                               scrollregion=self._canvas.bbox("all")))
        self._canvas.bind("<Configure>",
                          lambda e: self._canvas.itemconfigure(self._cwin, width=e.width))
        self._canvas.bind("<Enter>", lambda _e: self._canvas.bind_all(
            "<MouseWheel>", self._on_wheel))
        self._canvas.bind("<Leave>", lambda _e: self._canvas.unbind_all("<MouseWheel>"))

        # ---- 输入器
        composer = tk.Frame(root, bg=c["card"], highlightbackground=c["border"],
                             highlightthickness=1)
        composer.grid(row=2, column=0, sticky="ew", pady=(SP["sm"], 0))

        self._input = tk.Text(composer, height=3, bg=c["input"], fg=c["text"],
                              insertbackground=c["text"], relief="flat",
                              font=ui_font(10), wrap="word", padx=12, pady=10,
                              highlightthickness=0)
        self._input.pack(fill="x", padx=SP["md"], pady=(SP["sm"], SP["xs"]))
        self._input.bind("<Return>", self._on_return)
        self._input.bind("<Shift-Return>", lambda _e: None)

        foot = tk.Frame(composer, bg=c["card"])
        foot.pack(fill="x", padx=SP["md"], pady=(0, SP["md"]))
        tk.Label(foot, text="Enter 发送 · Shift+Enter 换行 · 变更动作会先向你确认",
                 bg=c["card"], fg=c["text_muted"], font=ui_font(8)).pack(side="left")

        self._send_btn = Button(foot, "发送", command=self._send, variant="primary",
                                c=c, height=30, width=92, font_size=9, bold=True,
                                icon="chevron_right")
        self._send_btn.pack(side="right")
        self._stop_btn = Button(foot, "停止", command=self._stop, variant="danger",
                                c=c, height=30, width=72, font_size=9)
        self._stop_btn.pack(side="right", padx=(0, SP["sm"]))
        self._stop_btn.set_enabled(False)
        self._update_buttons()

        self._input.focus_set()

    def _engine_label(self) -> str:
        eng = self.app.ai_engine
        if eng is None:
            return "引擎未加载 · 请到系统设置配置 Ollama 或云端 API"
        mode = ""
        try:
            cfg = getattr(eng, "config", None)
            if isinstance(cfg, dict):
                mode = cfg.get("mode") or ""
            elif cfg is not None:
                mode = getattr(cfg, "mode", "") or ""
            if not mode:
                mode = getattr(eng, "mode", "") or ""
        except Exception:
            mode = ""
        label = api.ai_mode_label(mode) if mode else "已加载"
        return "{} · 已就绪，直接说问题即可".format(label)

    # ---------------------------------------------------------------- 消息流
    def _on_wheel(self, event):
        self._canvas.yview_scroll(int(-event.delta / 120), "units")

    def _on_return(self, event):
        if not (event.state & 0x1):
            self._send()
            return "break"

    def _render_history(self):
        if self._history is None:
            return
        c = self.c
        for w in self._history.winfo_children():
            w.destroy()

        if not self.messages:
            self._render_welcome(self._history)
        else:
            for msg in self.messages:
                self._render_message(self._history, msg)

        try:
            self._canvas.update_idletasks()
            self._canvas.yview_moveto(1.0)
        except Exception:
            pass

    def _render_welcome(self, parent):
        c = self.c
        box = tk.Frame(parent, bg=c["card"])
        box.pack(fill="x", padx=SP["xl"], pady=(SP["xl"], SP["md"]))

        tk.Label(box, text="你好，我是桌面运维智能体", bg=c["card"], fg=c["text"],
                 font=ui_font(15, "bold"), anchor="w").pack(fill="x")
        tk.Label(box,
                 text="打印机、网络、服务、驱动、系统优化都能处理。\n"
                      "我会先收集信息、分析根因，再提出修复方案；改系统前一定先问你。",
                 bg=c["card"], fg=c["text_secondary"], font=ui_font(9),
                 justify="left", anchor="w").pack(fill="x", pady=(SP["sm"], SP["lg"]))

        tk.Label(box, text="可以这样问我", bg=c["card"], fg=c["text_muted"],
                 font=ui_font(8, "bold"), anchor="w").pack(fill="x", pady=(0, SP["sm"]))
        grid = tk.Frame(box, bg=c["card"])
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1, uniform="sug")
        grid.columnconfigure(1, weight=1, uniform="sug")
        for idx, text in enumerate(SUGGESTIONS):
            r, col = divmod(idx, 2)
            btn = tk.Frame(grid, bg=c["surface_alt"], cursor="hand2",
                           highlightbackground=c["border"], highlightthickness=1)
            btn.grid(row=r, column=col, sticky="ew",
                     padx=(0, SP["sm"]) if col == 0 else (0, 0),
                     pady=(0, SP["sm"]))
            lbl = tk.Label(btn, text=text, bg=c["surface_alt"], fg=c["text_secondary"],
                           font=ui_font(9), anchor="w", padx=12, pady=9)
            lbl.pack(fill="x")

            def _enter(_e, f=btn, l=lbl):
                f.configure(bg=c["card_hover"])
                l.configure(bg=c["card_hover"], fg=c["text"])

            def _leave(_e, f=btn, l=lbl):
                f.configure(bg=c["surface_alt"])
                l.configure(bg=c["surface_alt"], fg=c["text_secondary"])

            for w in (btn, lbl):
                w.bind("<Enter>", _enter)
                w.bind("<Leave>", _leave)
            self._bind_click(btn, lambda t=text: self._quick_send(t))

    def _bind_click(self, widget, fn):
        widget.bind("<Button-1>", lambda _e: fn())
        for ch in widget.winfo_children():
            self._bind_click(ch, fn)

    def _quick_send(self, text: str):
        if self._busy:
            return
        if self._input is not None:
            self._input.delete("1.0", "end")
        self.messages.append(ChatMessage(kind="user", text=text))
        self._render_history()
        self._busy = True
        self._update_buttons()
        threading.Thread(target=self._run_chat, args=(text,), daemon=True).start()
        self._poll_events()

    def _render_message(self, parent, msg: ChatMessage):
        c = self.c
        wrap = 600

        if msg.kind == "user":
            row = tk.Frame(parent, bg=c["card"])
            row.pack(fill="x", pady=(SP["md"], 0), padx=SP["lg"])
            bubble = tk.Frame(row, bg=c["primary"])
            bubble.pack(side="right")
            tk.Label(bubble, text=msg.text, bg=c["primary"], fg=c["on_primary"],
                     font=ui_font(10), justify="left", wraplength=520,
                     padx=14, pady=9).pack()
            tk.Label(row, text=msg.stamp, bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8)).pack(side="right", padx=(0, SP["sm"]))
            return

        if msg.kind in ("assistant", "system"):
            row = tk.Frame(parent, bg=c["card"])
            row.pack(fill="x", pady=(SP["md"], 0), padx=SP["lg"])
            col = tk.Frame(row, bg=c["card"])
            col.pack(side="left", fill="x", expand=True)

            head = tk.Frame(col, bg=c["card"])
            head.pack(fill="x")
            avatar = tk.Canvas(head, width=24, height=24, bg=c["card"], highlightthickness=0)
            avatar.pack(side="left", padx=(0, 6))
            avatar.create_oval(1, 1, 23, 23, fill=c["primary_soft"], outline="")
            draw_icon(avatar, "spark", 12, 12, 13, c["primary"], 1.4)
            tk.Label(head, text="智能体", bg=c["card"], fg=c["text"],
                     font=ui_font(9, "bold")).pack(side="left")
            tk.Label(head, text=msg.stamp, bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8)).pack(side="left", padx=(8, 0))

            bubble = tk.Frame(col, bg=c["surface_alt"])
            bubble.pack(fill="x", padx=(30, 0), pady=(SP["xs"], 0))
            tk.Label(bubble, text=_pretty(msg.text), bg=c["surface_alt"], fg=c["text"],
                     font=ui_font(10), justify="left", wraplength=wrap, anchor="w",
                     padx=14, pady=10).pack(fill="x")
            return

        if msg.kind == "thinking":
            row = tk.Frame(parent, bg=c["card"])
            row.pack(fill="x", pady=(2, 0), padx=SP["lg"])
            tk.Label(row, text="⋯ " + msg.text, bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8, "italic"), anchor="w").pack(fill="x")
            return

        if msg.kind == "tool_call":
            extra = msg.extra or {}
            tool = extra.get("tool", "")
            risk = extra.get("risk", "low")
            readonly = extra.get("readonly", True)
            risk_colors = {"low": c["pass"], "medium": c["warn"], "high": c["fail"]}

            row = tk.Frame(parent, bg=c["card"])
            row.pack(fill="x", pady=(2, 0), padx=SP["lg"])
            tag = "只读" if readonly else "变更"
            risk_key = {"low": "pass", "medium": "warn", "high": "fail"}.get(risk, "primary")
            color_key = "primary" if readonly else risk_key
            color = c.get(color_key, c["text_muted"])
            Chip(row, tool, color, soft=c.get(color_key + "_soft"), c=c,
                 height=20, font_size=8).pack(side="left")
            tk.Label(row, text=tag, bg=c["card"], fg=c["text_muted"],
                     font=ui_font(8)).pack(side="left", padx=(6, 0))
            args = extra.get("args") or {}
            if args:
                tk.Label(row, text=json.dumps(args, ensure_ascii=False)[:100],
                         bg=c["card"], fg=c["text_muted"], font=mono_font(8),
                         anchor="w").pack(side="left", padx=(8, 0))
            return

        if msg.kind == "tool_result":
            extra = msg.extra or {}
            tool = extra.get("tool", "")
            result = str(extra.get("result", "") or "")
            row = tk.Frame(parent, bg=c["card"])
            row.pack(fill="x", pady=(1, 0), padx=(SP["lg"] + 28, SP["lg"]))
            preview = result.replace("\n", "  ")[:180]
            tk.Label(row, text="↳ {}".format(preview or "（无返回）"), bg=c["card"],
                     fg=c["text_muted"], font=mono_font(8), anchor="w",
                     justify="left", wraplength=wrap).pack(fill="x")
            return

        if msg.kind == "error":
            row = tk.Frame(parent, bg=c["card"])
            row.pack(fill="x", pady=(SP["sm"], 0), padx=SP["lg"])
            box = tk.Frame(row, bg=c["fail_soft"])
            box.pack(fill="x")
            tk.Label(box, text="❌  " + msg.text, bg=c["fail_soft"], fg=c["fail"],
                     font=ui_font(9), anchor="w", justify="left",
                     wraplength=wrap, padx=12, pady=8).pack(fill="x")
            return

        if msg.kind == "done":
            row = tk.Frame(parent, bg=c["card"])
            row.pack(fill="x", pady=(SP["sm"], SP["sm"]), padx=SP["lg"])
            steps = (msg.extra or {}).get("steps", "?")
            tk.Frame(row, bg=c["border"], height=1).pack(fill="x")
            tk.Label(row, text="完成 · 共 {} 步".format(steps), bg=c["card"],
                     fg=c["text_muted"], font=ui_font(8)).pack(pady=(4, 0))
            return

    # ---------------------------------------------------------------- 发送 / 停止
    def _send(self):
        if self._busy or self._input is None:
            return
        text = self._input.get("1.0", "end").strip()
        if not text:
            return
        self._input.delete("1.0", "end")
        self.messages.append(ChatMessage(kind="user", text=text))
        self._render_history()
        self._busy = True
        self._update_buttons()
        threading.Thread(target=self._run_chat, args=(text,), daemon=True).start()
        self._poll_events()

    def _run_chat(self, user_text: str):
        try:
            self._agent.chat(user_text, allow_mutating=self._allow_mutating)
        except Exception as exc:
            self._event_q.put(ChatMessage(kind="error", text="执行失败：{}".format(exc)))
        finally:
            # 子线程只改标志位，按钮状态由主线程轮询更新
            self._busy = False

    def _stop(self):
        if self._agent is not None:
            self._agent.abort()

    def _poll_events(self):
        # 先处理待确认的变更工具（主线程弹窗）
        while True:
            try:
                req, done, box = self._confirm_q.get_nowait()
            except queue.Empty:
                break
            try:
                box["value"] = self._do_confirm_dialog(req)
            finally:
                done.set()

        try:
            while True:
                msg = self._event_q.get_nowait()
                self.messages.append(msg)
                self._render_history()
        except queue.Empty:
            pass
        self._update_buttons()

        # 常驻轮询：不再依赖 _busy，避免“工作线程刚好结束时事件还没到”导致回复丢失
        if not self._polling:
            self._polling = True
            try:
                self.app.root.after(150, self._poll_tick)
            except Exception:
                self._polling = False

    def _poll_tick(self):
        self._polling = False
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        self._poll_events()

    def _update_buttons(self):
        if self._send_btn is not None:
            self._send_btn.set_enabled(not self._busy)
        if self._stop_btn is not None:
            self._stop_btn.set_enabled(self._busy)

    # ---------------------------------------------------------------- 模式
    def _toggle_mode(self):
        self._allow_mutating = not self._allow_mutating
        self._apply_mode()

    def _set_readonly(self):
        self._allow_mutating = False
        self._apply_mode()

    def _apply_mode(self):
        if self._mode_btn is not None:
            self._mode_btn.set_text("执行模式" if self._allow_mutating else "只读模式")
        if self._mode_chip is not None:
            c = self.c
            self._mode_chip.configure(
                text="执行模式" if self._allow_mutating else "只读模式",
                bg=c["primary_soft"] if self._allow_mutating else c["unknown_soft"],
                fg=c["primary"] if self._allow_mutating else c["text_muted"])

    # ---------------------------------------------------------------- 清空
    def _clear_chat(self):
        self.messages = []
        if self._agent:
            self._agent.clear_history()
        self.refresh()

    # ---------------------------------------------------------------- 用户确认
    def _do_confirm_dialog(self, req):
        risk_label = {"low": "低风险", "medium": "中风险", "high": "高风险"}.get(req.risk, req.risk)
        tool_display = req.tool_name.replace("action__", "").replace("__", " ")

        # 给软件仓库 / 厂商清理一个更好读的名字
        try:
            if req.tool_name == "vendor_cleanup":
                from core.cleanup import get_profile
                prof = get_profile(str(req.args.get("vendor") or ""))
                tool_display = "清理 {} 残留".format(prof["name"] if prof else req.args.get("vendor"))
            elif req.tool_name == "software_install":
                tool_display = "安装 {}".format(
                    req.args.get("name") or req.args.get("path") or "软件")
        except Exception:
            pass

        body = "【{} · 变更工具】\n\n{}\n\n{}\n".format(risk_label, tool_display, req.tool_desc)
        if req.args:
            body += "\n参数：{}\n".format(json.dumps(req.args, ensure_ascii=False))

        if req.requires_typed_confirm:
            if not messagebox.askokcancel(
                    "{}动作确认".format(risk_label),
                    body + "\n确认继续？（此操作会修改系统）", icon="warning"):
                return False
            typed = simpledialog.askstring(
                "最后确认", "要执行「{}」请输入 CONFIRM：".format(tool_display))
            return (typed or "").strip().upper() == "CONFIRM"

        return messagebox.askyesno(
            "{}动作确认".format(risk_label), body + "\n确认执行？", icon="warning")
