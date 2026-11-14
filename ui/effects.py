# -*- coding: utf-8 -*-
"""
科幻特效引擎：Boot Sequence / 状态灯 / 扫描线 / 窗口淡入
纯 Tkinter 实现，无额外依赖
"""
import tkinter as tk
import math
from typing import Callable, List, Optional, Tuple


def _lerp_color(c1: str, c2: str, t: float) -> str:
    """在两个 #RRGGBB 颜色之间插值，t ∈ [0,1]"""
    def hex_to_rgb(h: str) -> Tuple[int, int, int]:
        h = h.lstrip("#")
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    r = int(r1 + (r2 - r1) * t)
    g = int(g1 + (g2 - g1) * t)
    b = int(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


class BootSequence:
    """
    居中浮层启动动画 + 结束后逐级变暗淡出。
    主界面保持可见。
    """

    LINES = [
        "PRINTER AGENT  v1.0",
        "INITIALIZING CORE MODULES...",
        "LOADING COLLECTORS........... OK",
        "LOADING ANALYZERS............ OK",
        "LOADING ACTION WHITELIST..... OK",
        "LOADING SNAPSHOT ENGINE...... OK",
        "LOADING AI INTERFACE......... OK",
        "ELEVATION HELPER............. STANDBY",
        "SECURITY MODEL............... NORMAL PRIVILEGE",
        "SYSTEM ONLINE.",
        "",
        ">> AWAITING COMMAND",
    ]

    def __init__(
        self,
        parent: tk.Widget,
        on_complete: Optional[Callable] = None,
        bg: str = "#0b1118",
        fg: str = "#22d3ee",
        border: str = "#0ea5e9",
        dim_bg: str = "#05070a",
        font=("Consolas", 11),
        width: int = 520,
        height: int = 320,
        fade_steps: int = 12,
        fade_interval_ms: int = 30,
    ):
        self.parent = parent
        self.on_complete = on_complete
        self.bg = bg
        self.fg = fg
        self.border = border
        self.dim_bg = dim_bg
        self.font = font
        self.fade_steps = max(4, fade_steps)
        self.fade_interval_ms = fade_interval_ms

        self._running = True
        self._line_idx = 0
        self._char_idx = 0
        self._current = ""
        self._fade_step = 0

        # 遮罩（主界面仍隐约可见）
        self.dim = tk.Frame(parent, bg=dim_bg)
        self.dim.place(relx=0, rely=0, relwidth=1, relheight=1)

        # 居中面板
        self.panel = tk.Frame(
            parent,
            bg=bg,
            highlightbackground=border,
            highlightthickness=1,
            width=width,
            height=height,
        )
        self.panel.place(relx=0.5, rely=0.5, anchor="center")
        self.panel.pack_propagate(False)

        self.title_lbl = tk.Label(
            self.panel,
            text="◈  SYSTEM BOOT",
            bg=bg,
            fg=fg,
            font=("Consolas", 12, "bold"),
        )
        self.title_lbl.pack(pady=(16, 4))

        self.text = tk.Text(
            self.panel,
            bg=bg,
            fg=fg,
            insertbackground=fg,
            font=font,
            relief="flat",
            bd=0,
            padx=20,
            pady=10,
            wrap=tk.WORD,
            state="disabled",
            cursor="arrow",
            height=14,
        )
        self.text.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 12))

        self.dim.lift()
        self.panel.lift()

    def start(self):
        self._type_next()

    def _type_next(self):
        if not self._running:
            return
        if self._line_idx >= len(self.LINES):
            self.parent.after(400, self._start_fade)
            return

        line = self.LINES[self._line_idx]
        if self._char_idx < len(line):
            self._current += line[self._char_idx]
            self._char_idx += 1
            self._update_text()
            delay = 10 if line.startswith(">>") else 6
            self.parent.after(delay, self._type_next)
        else:
            self._current += "\n"
            self._line_idx += 1
            self._char_idx = 0
            self._update_text()
            self.parent.after(70, self._type_next)

    def _update_text(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", tk.END)
        self.text.insert(tk.END, self._current)
        if self._line_idx < len(self.LINES):
            self.text.insert(tk.END, "█")
        self.text.configure(state="disabled")
        self.text.see(tk.END)

    def _start_fade(self):
        """开始逐级变暗"""
        self._running = False
        self._fade_step = 0
        self._fade_tick()

    def _fade_tick(self):
        if self._fade_step > self.fade_steps:
            self._destroy()
            return

        t = self._fade_step / self.fade_steps

        # 面板背景：从原 bg 过渡到纯黑
        panel_bg = _lerp_color(self.bg, "#000000", t)
        # 文字：从霓虹青过渡到很暗
        text_fg = _lerp_color(self.fg, "#0a0f14", t)
        # 边框同步变暗
        border_c = _lerp_color(self.border, "#000000", t)
        # 遮罩略微再压暗一点
        dim_c = _lerp_color(self.dim_bg, "#000000", min(1.0, t * 1.2))

        try:
            self.panel.configure(bg=panel_bg, highlightbackground=border_c)
            self.title_lbl.configure(bg=panel_bg, fg=text_fg)
            self.text.configure(bg=panel_bg, fg=text_fg, insertbackground=text_fg)
            self.dim.configure(bg=dim_c)
        except tk.TclError:
            return

        self._fade_step += 1
        self.parent.after(self.fade_interval_ms, self._fade_tick)

    def _destroy(self):
        try:
            self.panel.destroy()
        except Exception:
            pass
        try:
            self.dim.destroy()
        except Exception:
            pass
        if self.on_complete:
            self.on_complete()


class WindowFade:
    """
    主窗口透明度淡入 / 淡出
    Windows 下使用 attributes('-alpha')
    """

    def __init__(
        self,
        root: tk.Tk,
        steps: int = 16,
        interval_ms: int = 25,
        start: float = 0.0,
        end: float = 1.0,
        on_complete: Optional[Callable] = None,
        on_progress: Optional[Callable[[float], None]] = None,
    ):
        self.root = root
        self.steps = max(4, steps)
        self.interval_ms = interval_ms
        self.start = start
        self.end = end
        self.on_complete = on_complete
        self.on_progress = on_progress
        self._step = 0
        self._running = False

    def fade_in(self):
        self.start, self.end = 0.0, 1.0
        self._step = 0
        self._running = True
        try:
            self.root.attributes("-alpha", self.start)
        except tk.TclError:
            if self.on_complete:
                self.on_complete()
            return
        self._tick()

    def fade_out(self, on_complete: Optional[Callable] = None):
        self.start, self.end = 1.0, 0.0
        self._step = 0
        self._running = True
        if on_complete:
            self.on_complete = on_complete
        self._tick()

    def _tick(self):
        if not self._running:
            return
        if self._step > self.steps:
            self._running = False
            try:
                self.root.attributes("-alpha", self.end)
            except tk.TclError:
                pass
            if self.on_complete:
                self.on_complete()
            return

        t = self._step / self.steps
        alpha = self.start + (self.end - self.start) * t
        try:
            self.root.attributes("-alpha", max(0.0, min(1.0, alpha)))
        except tk.TclError:
            self._running = False
            if self.on_complete:
                self.on_complete()
            return

        if self.on_progress:
            self.on_progress(alpha)

        self._step += 1
        self.root.after(self.interval_ms, self._tick)


class StatusLights:
    """
    顶部状态灯
    - idle: 正弦慢呼吸
    - active: 常亮
    - alert: 快闪
    - off: 熄灭
    """

    def __init__(self, parent: tk.Widget, colors: dict):
        self.parent = parent
        self.colors = colors
        self.frame = tk.Frame(parent, bg=colors["bg_deep"])

        self._specs = [
            ("SYS",  colors["neon_cyan"]),
            ("SPLR", colors["neon_green"]),
            ("NET",  colors["neon_blue"]),
            ("AI",   colors["neon_purple"]),
        ]

        self.leds: List[tk.Canvas] = []
        self.labels: List[tk.Label] = []
        self._modes: List[str] = ["idle"] * len(self._specs)
        self._phase = 0
        self._running = True
        self._job = None

        for name, color in self._specs:
            cell = tk.Frame(self.frame, bg=colors["bg_deep"])
            cell.pack(side=tk.LEFT, padx=10)

            led = tk.Canvas(
                cell, width=16, height=16,
                bg=colors["bg_deep"], highlightthickness=0, bd=0
            )
            led.pack()
            led.create_oval(3, 3, 11, 11, fill=color, outline="", tags="dot")

            lbl = tk.Label(
                cell, text=name,
                bg=colors["bg_deep"],
                fg=colors["text_muted"],
                font=("Consolas", 8)
            )
            lbl.pack()

            self.leds.append(led)
            self.labels.append(lbl)

        self._animate()

    def set_mode(self, index: int, mode: str):
        """设置单灯模式: idle | active | alert | off"""
        if 0 <= index < len(self._modes) and mode in ("idle", "active", "alert", "off"):
            self._modes[index] = mode
            self._paint_one(index, force_full=True)

    def set_all(self, mode: str):
        for i in range(len(self._modes)):
            self.set_mode(i, mode)

    def set_state(self, index: int, active: bool):
        """兼容旧接口：True → active，False → idle"""
        self.set_mode(index, "active" if active else "idle")

    def pulse_once(self, index: int):
        """业务触发时短亮一下"""
        if not (0 <= index < len(self._modes)):
            return
        prev = self._modes[index]
        self.set_mode(index, "active")
        self.parent.after(400, lambda: self.set_mode(index, prev if prev != "active" else "idle"))

    def stop(self):
        self._running = False
        if self._job is not None:
            try:
                self.parent.after_cancel(self._job)
            except Exception:
                pass
            self._job = None

    def _breath_intensity(self, phase: int, index: int) -> float:
        """正弦呼吸强度 ∈ [0, 1] + smoothstep"""
        period = 120
        shift = index * 23
        t = ((phase + shift) % period) / period
        s = 0.5 - 0.5 * math.cos(2 * math.pi * t)
        return s * s * (3.0 - 2.0 * s)

    def _mix_color(self, hex_color: str, factor: float, toward: str = "#0b1118") -> str:
        """颜色按 factor 向 toward 混合"""
        def parse(h):
            h = h.lstrip("#")
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

        r1, g1, b1 = parse(hex_color)
        r2, g2, b2 = parse(toward)
        r = int(r2 + (r1 - r2) * factor)
        g = int(g2 + (g1 - g2) * factor)
        b = int(b2 + (b1 - b2) * factor)
        return f"#{r:02x}{g:02x}{b:02x}"

    def _animate(self):
        if not self._running:
            return
        self._phase = (self._phase + 1) % 120
        for i in range(len(self.leds)):
            self._paint_one(i)
        has_alert = any(m == "alert" for m in self._modes)
        delay = 40 if has_alert else 55
        self._job = self.parent.after(delay, self._animate)

    def _paint_one(self, i: int, force_full: bool = False):
        mode = self._modes[i]
        base = self._specs[i][1]
        led = self.leds[i]
        lbl = self.labels[i]
        dim_bg = self.colors["bg_deep"]

        if mode == "off":
            color = self.colors["border"]
            radius = 3.0
            lbl_fg = self.colors["text_muted"]

        elif mode == "active":
            color = base
            radius = 5.5
            lbl_fg = base

        elif mode == "alert":
            on = ((self._phase // 5) % 2) == 0
            color = base if on else self.colors["border"]
            radius = 5.5 if on else 3.0
            lbl_fg = base if on else self.colors["text_muted"]

        else:
            # idle：正弦 + smoothstep 呼吸
            intensity = self._breath_intensity(self._phase, i)
            radius = 3.2 + 2.4 * intensity
            factor = 0.35 + 0.65 * intensity
            color = self._mix_color(base, factor, toward=dim_bg)
            lbl_fg = self.colors["text_muted"]

        led.delete("dot")
        r = radius
        # 轻微外圈光晕
        if mode in ("idle", "active") and radius >= 4.5:
            glow_r = r + 1.8
            glow = self._mix_color(base, 0.25, toward=dim_bg)
            led.create_oval(8 - glow_r, 8 - glow_r, 8 + glow_r, 8 + glow_r,
                            fill=glow, outline="", tags="dot")
        led.create_oval(8 - r, 8 - r, 8 + r, 8 + r, fill=color, outline="", tags="dot")

        if force_full or mode != "idle":
            lbl.configure(fg=lbl_fg)


class ScanlineOverlay:
    """全窗口扫描线：不抢焦点、不绑鼠标，尽量不挡操作"""

    def __init__(self, parent: tk.Widget, color: str = "#22d3ee"):
        self.parent = parent
        self.color = color
        self.canvas = tk.Canvas(
            parent,
            highlightthickness=0,
            bd=0,
            bg=parent.cget("bg") if hasattr(parent, "cget") else "#05070a",
        )
        self.canvas.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.canvas.configure(takefocus=0)
        try:
            self.canvas.lower()
        except Exception:
            pass

        self._y = 0
        self._running = True
        self._job = None
        self.parent.bind("<Configure>", self._on_resize, add="+")
        self._draw()
        self._animate()

    def _on_resize(self, event=None):
        pass

    def _draw(self):
        try:
            self.canvas.delete("all")
            w = max(self.parent.winfo_width(), 100)
            h = max(self.parent.winfo_height(), 100)
            self.canvas.configure(width=w, height=h)
            self.canvas.create_line(0, self._y, w, self._y, fill=self.color, width=1)
            self.canvas.create_line(0, self._y + 2, w, self._y + 2, fill="#0ea5e9", width=1)
        except tk.TclError:
            pass

    def _animate(self):
        if not self._running:
            return
        try:
            h = max(self.parent.winfo_height(), 100)
            self._y = (self._y + 3) % (h + 20)
            self._draw()
            self._job = self.parent.after(40, self._animate)
        except tk.TclError:
            self._running = False

    def stop(self):
        self._running = False
        if self._job is not None:
            try:
                self.parent.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        try:
            self.canvas.destroy()
        except Exception:
            pass
