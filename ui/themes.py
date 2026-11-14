# -*- coding: utf-8 -*-
"""
科幻 AI Agent 主题
深空黑 + 霓虹青 + 电蓝 + 状态色
"""

COLORS = {
    # 背景层级
    "bg_deep":        "#05070a",      # 最深层背景
    "bg_panel":       "#0b1118",      # 主面板
    "bg_card":        "#111827",      # 卡片
    "bg_card_hover":  "#1a2332",
    "bg_input":       "#0f172a",

    # 边框与分割线
    "border":         "#1e293b",
    "border_glow":    "#0ea5e9",      # 霓虹青描边
    "border_soft":    "#334155",

    # 文字
    "text_primary":   "#e2e8f0",
    "text_secondary": "#94a3b8",
    "text_muted":     "#64748b",
    "text_accent":    "#38bdf8",      # 电蓝文字

    # 霓虹强调
    "neon_cyan":      "#22d3ee",
    "neon_blue":      "#3b82f6",
    "neon_purple":    "#a78bfa",
    "neon_green":     "#4ade80",
    "neon_amber":     "#fbbf24",
    "neon_red":       "#f87171",

    # 状态
    "pass":           "#22c55e",
    "warn":           "#eab308",
    "fail":           "#ef4444",
    "unknown":        "#64748b",
}


def apply_theme(root, style):
    """把科幻主题应用到 ttk.Style 和 root"""
    c = COLORS

    root.configure(bg=c["bg_deep"])
    style.theme_use("clam")

    # 全局
    style.configure(".", background=c["bg_panel"], foreground=c["text_primary"],
                    font=("Microsoft YaHei UI", 10), borderwidth=0, relief="flat")

    # Frame
    style.configure("TFrame", background=c["bg_panel"])
    style.configure("Deep.TFrame", background=c["bg_deep"])
    style.configure("Card.TFrame", background=c["bg_card"])

    # Label
    style.configure("TLabel", background=c["bg_panel"], foreground=c["text_primary"])
    style.configure("Title.TLabel", font=("Microsoft YaHei UI", 16, "bold"),
                    foreground=c["neon_cyan"], background=c["bg_deep"])
    style.configure("Subtitle.TLabel", font=("Microsoft YaHei UI", 10),
                    foreground=c["text_secondary"], background=c["bg_deep"])
    style.configure("Accent.TLabel", foreground=c["neon_cyan"], background=c["bg_panel"])
    style.configure("Muted.TLabel", foreground=c["text_muted"], background=c["bg_panel"])
    style.configure("Pass.TLabel", foreground=c["pass"], background=c["bg_card"])
    style.configure("Warn.TLabel", foreground=c["warn"], background=c["bg_card"])
    style.configure("Fail.TLabel", foreground=c["fail"], background=c["bg_card"])

    # Button - 霓虹主按钮
    style.configure("Neon.TButton",
                    background=c["bg_card"],
                    foreground=c["neon_cyan"],
                    borderwidth=1,
                    relief="flat",
                    padding=(14, 8),
                    font=("Microsoft YaHei UI", 10, "bold"))
    style.map("Neon.TButton",
              background=[("active", "#0c4a6e"), ("pressed", "#075985")],
              foreground=[("active", "#e0f2fe")])

    # 危险按钮
    style.configure("Danger.TButton",
                    background=c["bg_card"],
                    foreground=c["neon_red"],
                    padding=(12, 6),
                    font=("Microsoft YaHei UI", 9, "bold"))
    style.map("Danger.TButton",
              background=[("active", "#7f1d1d")])

    # 普通按钮
    style.configure("Ghost.TButton",
                    background=c["bg_card"],
                    foreground=c["text_secondary"],
                    padding=(10, 6))
    style.map("Ghost.TButton",
              background=[("active", c["bg_card_hover"])],
              foreground=[("active", c["text_primary"])])

    # Notebook
    style.configure("TNotebook", background=c["bg_deep"], borderwidth=0)
    style.configure("TNotebook.Tab",
                    background=c["bg_card"],
                    foreground=c["text_secondary"],
                    padding=(16, 8),
                    font=("Microsoft YaHei UI", 10))
    style.map("TNotebook.Tab",
              background=[("selected", c["bg_panel"])],
              foreground=[("selected", c["neon_cyan"])])

    # Entry / Combobox
    style.configure("TEntry",
                    fieldbackground=c["bg_input"],
                    foreground=c["text_primary"],
                    insertcolor=c["neon_cyan"],
                    borderwidth=1,
                    relief="flat")
    style.configure("TCombobox",
                    fieldbackground=c["bg_input"],
                    foreground=c["text_primary"],
                    background=c["bg_card"])

    # Progressbar
    style.configure("Neon.Horizontal.TProgressbar",
                    troughcolor=c["bg_input"],
                    background=c["neon_cyan"],
                    thickness=6,
                    borderwidth=0)

    # LabelFrame
    style.configure("Card.TLabelframe",
                    background=c["bg_card"],
                    foreground=c["text_secondary"],
                    borderwidth=1,
                    relief="solid")
    style.configure("Card.TLabelframe.Label",
                    background=c["bg_card"],
                    foreground=c["neon_cyan"],
                    font=("Microsoft YaHei UI", 10, "bold"))

    # Treeview / 列表
    style.configure("Treeview",
                    background=c["bg_card"],
                    foreground=c["text_primary"],
                    fieldbackground=c["bg_card"],
                    borderwidth=0,
                    rowheight=28)
    style.map("Treeview",
              background=[("selected", "#0c4a6e")],
              foreground=[("selected", "#e0f2fe")])
