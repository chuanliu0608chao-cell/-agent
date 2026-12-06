# -*- coding: utf-8 -*-
"""打印机排障 Agent —— 主窗口外壳。

本模块只做外壳的事：侧栏导航、顶栏状态、页面路由、全局状态广播。
- 业务判断全部在 core.*（采集/判定/动作/快照）
- 内核调用统一走 ui.adapters（唯一入口，界面不拼任何 PowerShell 命令）
- 页面（ui/pages/*）通过 self.app 读全局状态并回调本类方法
"""
from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ui import adapters as api
from ui.nav import NavItem
from ui.theme import (
    DEFAULT_THEME, SP, STATUS_COLORS, get_palette, mono_font, ui_font,
)
from ui.widgets import Button

APP_TITLE = "打印机排障 Agent"
APP_VERSION = "3.1.0"

# 主标签：5 个（v3.1 收敛）。顺序即侧栏顺序。
NAV_SPEC = [
    ("diagnose", "pulse", "诊断"),
    ("repair", "repair", "智能修复"),
    ("toolbox", "printer", "工具箱"),
    ("knowledge", "book", "知识库"),
    ("settings", "gear", "设置"),
]

# 主标签 → 宿主页类（内含旧页面作为子页签，定义见 ui/pages/sections.py）
PAGE_CLASSES = {
    "diagnose": ("ui.pages.sections", "DiagnoseSection"),
    "repair": ("ui.pages.sections", "RepairSection"),
    "toolbox": ("ui.pages.sections", "ToolboxSection"),
    "knowledge": ("ui.pages.sections", "KnowledgeSection"),
    "settings": ("ui.pages.sections", "SettingsSection"),
}

# 旧页面键 → (主标签, 子页签)。旧代码与跨页跳转里的 navigate("evidence") 等
# 一律走这张表落到「宿主页 + 对应子页签」，调用方无需改动。
LEGACY_NAV = {
    "dashboard": ("diagnose", "overview"),
    "diagnosis": ("diagnose", "diagnosis"),
    "evidence": ("diagnose", "evidence"),
    "repair": ("repair", "center"),
    "snapshots": ("repair", "snapshots"),
    "toolbox": ("toolbox", "toolbox"),
    "unc": ("toolbox", "unc"),
    "knowledge": ("knowledge", "knowledge"),
    "decision": ("knowledge", "decision"),
    "ai": ("knowledge", "ai"),
    "settings": ("settings", "settings"),
}

ROLE_KEYS = ("printer_host", "client", "local")


class MainWindow:
    """应用外壳。页面层通过 self.app 访问下面这些公开属性与方法。"""

    # ------------------------------------------------------------------ 生命周期
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("{} v{}".format(APP_TITLE, APP_VERSION))
        self.root.geometry("1280x820")
        self.root.minsize(1080, 720)

        # ---- 全局状态（页面只读，改状态一律走下面的方法）----
        try:
            self.cfg = api.load_config()
        except Exception:
            self.cfg = {}
        if not isinstance(self.cfg, dict):
            self.cfg = {}

        ui_cfg = self.cfg.get("ui") if isinstance(self.cfg.get("ui"), dict) else {}
        self.theme_name = str(ui_cfg.get("theme") or DEFAULT_THEME)
        if self.theme_name not in ("midnight", "graphite"):
            self.theme_name = DEFAULT_THEME
        self.palette = get_palette(self.theme_name)

        self.role_var = tk.StringVar(value=str(self.cfg.get("role") or "unknown"))
        self.target_var = tk.StringVar(value=str(self.cfg.get("target") or ""))
        self.outcome = None                       # adapters.DiagnosisOutcome
        self.ai_status = ("idle", "未测试")        # (state, message)
        try:
            self.ai_engine = api.ai_engine()
        except Exception:
            self.ai_engine = None

        self._pages = {}                          # key -> Page 实例（懒加载后填充）
        self._nav_items = {}                      # key -> NavItem
        self._current_key = None
        self._topbar_values = {}                  # 顶栏状态值 Label

        self._build()
        self._dark_title_bar()
        self.navigate("diagnose")

    # ------------------------------------------------------------------ 布局
    def _build(self):
        c = self.palette
        self.root.configure(bg=c["app"])
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_right()

    # -- 侧栏
    def _build_sidebar(self):
        c = self.palette
        side = tk.Frame(self.root, bg=c["sidebar"], width=236)
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        side.pack_propagate(False)

        # 品牌区
        brand = tk.Frame(side, bg=c["sidebar"], height=76)
        brand.pack(fill="x", pady=(SP["lg"], 0))
        brand.pack_propagate(False)
        logo = tk.Canvas(brand, width=34, height=34, bg=c["sidebar"], highlightthickness=0)
        logo.pack(side="left", padx=(SP["lg"], SP["sm"]), pady=(6, 0))
        from ui.components import draw_icon
        draw_icon(logo, "printer", 17, 17, 22, c["primary"], 1.6)
        box = tk.Frame(brand, bg=c["sidebar"])
        box.pack(side="left", anchor="n", pady=(6, 0))
        tk.Label(box, text=APP_TITLE, bg=c["sidebar"], fg=c["text"],
                 font=ui_font(11, "bold"), anchor="w").pack(fill="x")
        tk.Label(box, text="v{} · 诊断修复一体 · 白名单执行".format(APP_VERSION), bg=c["sidebar"],
                 fg=c["text_muted"], font=ui_font(8), anchor="w").pack(fill="x")

        tk.Frame(side, bg=c["border"], height=1).pack(fill="x", padx=SP["lg"], pady=(SP["sm"], SP["sm"]))

        # 导航项
        nav = tk.Frame(side, bg=c["sidebar"])
        nav.pack(fill="x", padx=SP["md"])
        for key, icon, label in NAV_SPEC:
            item = NavItem(nav, key, label, icon, self.navigate, c,
                           width=212, height=38)
            item.pack(fill="x", pady=1)
            self._nav_items[key] = item

        # 底部：版本 / 权限
        foot = tk.Frame(side, bg=c["sidebar"])
        foot.pack(side="bottom", fill="x", padx=SP["lg"], pady=SP["lg"])
        tk.Frame(foot, bg=c["border"], height=1).pack(fill="x", pady=(0, SP["sm"]))
        self.foot_priv = tk.Label(foot, text="", bg=c["sidebar"], fg=c["text_muted"],
                                  font=ui_font(8), anchor="w")
        self.foot_priv.pack(fill="x")
        tk.Label(foot, text="UI 主题：{}".format(self.theme_name), bg=c["sidebar"],
                 fg=c["text_muted"], font=ui_font(8), anchor="w").pack(fill="x", pady=(2, 0))
        self._refresh_footer()

    # -- 右侧：顶栏 + 页面容器
    def _build_right(self):
        c = self.palette
        right = tk.Frame(self.root, bg=c["app"])
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)

        # 顶栏
        top = tk.Frame(right, bg=c["surface"], height=52)
        top.grid(row=0, column=0, sticky="ew")
        top.grid_propagate(False)

        left = tk.Frame(top, bg=c["surface"])
        left.pack(side="left", fill="both", expand=True, padx=(SP["lg"], 0))
        for key, label in (("host", "本机"), ("priv", "权限"), ("role", "角色"),
                           ("target", "目标"), ("last", "最近诊断"), ("ai", "AI 引擎")):
            self._topbar_item(left, key, label)

        actions = tk.Frame(top, bg=c["surface"])
        actions.pack(side="right", padx=(0, SP["lg"]))
        Button(actions, "刷新", command=self.refresh_current_page, variant="ghost",
               c=c, height=28, width=72, icon="refresh", font_size=9).pack(side="left", padx=(0, SP["sm"]))
        Button(actions, "开始诊断", command=self.start_diagnosis, variant="primary",
               c=c, height=28, width=104, icon="pulse", font_size=9, bold=True).pack(side="left")
        tk.Frame(right, bg=c["border"], height=1).grid(row=0, column=0, sticky="sew")

        # 页面容器（所有页面 grid 同一格，切换即前后叠放）
        self.container = tk.Frame(right, bg=c["app"])
        self.container.grid(row=1, column=0, sticky="nsew")
        self.container.rowconfigure(0, weight=1)
        self.container.columnconfigure(0, weight=1)

    def _topbar_item(self, parent, key, label):
        c = self.palette
        box = tk.Frame(parent, bg=c["surface"])
        box.pack(side="left", padx=(0, SP["lg"]), pady=(SP["sm"], 0))
        tk.Label(box, text=label, bg=c["surface"], fg=c["text_muted"],
                 font=ui_font(8), anchor="w").pack(fill="x")
        value = tk.Label(box, text="—", bg=c["surface"], fg=c["text"],
                         font=ui_font(9, "bold"), anchor="w")
        value.pack(fill="x")
        self._topbar_values[key] = value

    # ------------------------------------------------------------------ 顶栏刷新
    def _refresh_topbar(self):
        c = self.palette
        role = self.role_var.get()
        target = self.target_var.get().strip()
        if len(target) > 24:
            target = "…" + target[-23:]

        self._topbar_values["host"].configure(text=api.host_name())
        elevated = api.is_elevated()
        self._topbar_values["priv"].configure(
            text="管理员" if elevated else "普通权限",
            fg=c["pass"] if elevated else c["warn"])
        self._topbar_values["role"].configure(text=api.role_label(role))
        self._topbar_values["target"].configure(text=target or "未填写")

        if self.outcome is None:
            self._topbar_values["last"].configure(text="未诊断", fg=c["text_muted"])
        else:
            verdict = self.outcome.overall()
            color_key, _soft, _zh = STATUS_COLORS.get(
                verdict, ("text_muted", "unknown_soft", "未知"))
            counts = self.outcome.counts()
            fails, warns = counts.get("FAIL", 0), counts.get("WARN", 0)
            detail = "异常 {} 项".format(fails) if fails else (
                "关注 {} 项".format(warns) if warns else "无异常")
            stamp = str(getattr(self.outcome, "timestamp", ""))[-8:]
            self._topbar_values["last"].configure(
                text="{} · {}".format(stamp, detail), fg=c.get(color_key, c["text"]))

        state, msg = self.ai_status
        ai_color = {"ok": c["pass"], "bad": c["fail"]}.get(state, c["text_muted"])
        engine_name = "未加载"
        if self.ai_engine is not None:
            mode = getattr(self.ai_engine, "mode", None) or getattr(
                getattr(self.ai_engine, "config", {}), "get", lambda *_a: None)("mode")
            engine_name = api.ai_mode_label(mode or "") if mode else "已加载"
        self._topbar_values["ai"].configure(text="{} · {}".format(engine_name, msg), fg=ai_color)
        self._refresh_footer()

    def _refresh_footer(self):
        try:
            elevated = api.is_elevated()
        except Exception:
            elevated = False
        if hasattr(self, "foot_priv"):
            self.foot_priv.configure(text="当前权限：{}".format("管理员" if elevated else "普通权限"))

    # ------------------------------------------------------------------ 路由
    def navigate(self, key: str):
        """导航入口。

        旧页面键（含与主标签同名的 repair/toolbox/knowledge/settings）一律经
        LEGACY_NAV 落到「宿主页 + 对应子页签」，返回实际展示的子页签实例；
        仅 diagnose（无同名旧键）直接走主标签。侧栏与历史调用点都走这里。
        """
        if key in LEGACY_NAV:
            main_key, sub_key = LEGACY_NAV[key]
            self.show_page(main_key)
            self._switch_sub(main_key, sub_key)
            return self.legacy_page(key)
        if key in PAGE_CLASSES:
            return self.show_page(key)
        return None

    def _switch_sub(self, main_key: str, sub_key: str):
        section = self._pages.get(main_key)
        if section is not None and hasattr(section, "switch_to"):
            section.switch_to(sub_key)

    def legacy_page(self, key: str):
        """取旧页面键对应的子页签实例（不存在则创建，不切换可见性）。"""
        if key not in LEGACY_NAV:
            return None
        main_key, sub_key = LEGACY_NAV[key]
        section = self._pages.get(main_key)
        if section is None:
            return None
        return getattr(section, "_ensure_sub", lambda _k: None)(sub_key)

    def show_page(self, key: str):
        if key not in PAGE_CLASSES:
            return None

        page = self._ensure_page(key)
        if page is None:
            return None

        if self._current_key and self._current_key in self._pages and self._current_key != key:
            self._pages[self._current_key].grid_remove()

        page.grid(row=0, column=0, sticky="nsew")
        page.on_show()

        for nav_key, item in self._nav_items.items():
            item.set_selected(nav_key == key)
        self._current_key = key
        self._refresh_topbar()
        return page

    def _ensure_page(self, key: str):
        if key in self._pages:
            return self._pages[key]
        module_name, class_name = PAGE_CLASSES[key]
        try:
            module = __import__(module_name, fromlist=[class_name])
            page_cls = getattr(module, class_name)
            page = page_cls(self.container, self)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            messagebox.showerror("页面加载失败",
                                 "页面「{}」加载失败：{}\n\n"
                                 "程序其余功能仍可使用，请把该信息反馈给维护者。".format(key, exc))
            return None
        self._pages[key] = page
        return page

    def page(self, key: str):
        """取已实例化的页面；旧键返回对应子页签实例；未创建返回 None。"""
        if key in self._pages:
            return self._pages[key]
        return self.legacy_page(key)

    def current_page(self):
        return self._pages.get(self._current_key) if self._current_key else None

    def refresh_current_page(self):
        page = self.current_page()
        if page is not None:
            try:
                page.refresh()
            except Exception:
                import traceback
                traceback.print_exc()
        self._refresh_topbar()

    def start_diagnosis(self):
        """顶栏「开始诊断」：切到诊断页签并立即开跑（页面不在则由页面自身处理）。"""
        self.navigate("diagnosis")
        page = self.legacy_page("diagnosis")
        if page is not None and hasattr(page, "start"):
            self.root.after(80, page.start)

    # ------------------------------------------------------------------ 全局状态
    def set_outcome(self, outcome):
        """诊断完成：保存并广播给所有已实例化页面。"""
        self.outcome = outcome
        self._refresh_topbar()
        for page in list(self._pages.values()):
            try:
                page.on_data_changed()
            except Exception:
                import traceback
                traceback.print_exc()

    def set_subtitle(self, text: str):
        page = self.current_page()
        if page is not None and hasattr(page, "set_subtitle"):
            try:
                page.set_subtitle(text)
            except Exception:
                pass

    def set_ai_status(self, state: str, msg: str):
        self.ai_status = (state, msg)
        self._refresh_topbar()

    def ai_engine_reload(self):
        try:
            self.ai_engine = api.ai_engine(api.get_ai_config())
        except Exception:
            self.ai_engine = None
        self.set_ai_status("idle", "已重新加载")

    def require_diagnosis(self) -> bool:
        """需要诊断数据的页面统一调用；未诊断则引导去诊断页。"""
        if self.outcome is not None:
            return True
        messagebox.showinfo("尚未诊断",
                            "这里展示的是诊断结果，需要先执行一次诊断。\n\n"
                            "「智能诊断」页点击「开始诊断」，约需 10–30 秒。")
        self.navigate("diagnosis")
        return False

    def save_role(self, role: str):
        """角色变更后落盘（页内也会调 api.save_config，这里只同步内存与顶栏）。"""
        self.cfg["role"] = role
        self.role_var.set(role)
        self._refresh_topbar()

    # ------------------------------------------------------------------ 外观
    def _dark_title_bar(self):
        """把 Windows 原生标题栏切成深色；失败静默回退，不改任何系统设置。"""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            value = ctypes.c_int(1)
            for attr in (20, 19):
                hr = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
                if hr == 0:
                    break
        except Exception:
            pass


def run_app():
    """程序入口：高 DPI + 主循环。"""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # PER_MONITOR_DPI_AWARE_V2
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    root = tk.Tk()
    app = MainWindow(root)
    try:
        root.update()
        app._refresh_topbar()
    except Exception:
        pass
    root.mainloop()
    return app


if __name__ == "__main__":
    run_app()
