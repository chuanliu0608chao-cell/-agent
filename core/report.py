# -*- coding: utf-8 -*-
"""诊断报告导出（HTML）。

从 ui/report.py 下沉到 core，供新前端桥接层直接调用（不依赖 tkinter）。
"""
from datetime import datetime
from html import escape
from typing import Any


def _verdict_color(verdict: str) -> str:
    v = (verdict or "").upper()
    if v == "PASS":
        return "#22c55e"
    if v == "WARN":
        return "#eab308"
    if v == "FAIL":
        return "#ef4444"
    return "#94a3b8"


def generate_html_report(data: Any, layers: list) -> str:
    if hasattr(data, "to_dict"):
        d = data.to_dict()
    else:
        d = data if isinstance(data, dict) else {}

    system = d.get("system", {})
    timestamp = d.get("timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    role = d.get("role", "unknown")

    layer_rows = ""
    for layer in layers:
        if hasattr(layer, "name"):
            name = layer.name
            verdict = layer.verdict
            detail = layer.detail
        elif isinstance(layer, dict):
            name = layer.get("name", "")
            verdict = layer.get("verdict", "")
            detail = layer.get("detail", "")
        else:
            name = str(layer)
            verdict = ""
            detail = ""
        color = _verdict_color(verdict)
        layer_rows += f"""
        <tr>
            <td style="padding:10px 14px;border-bottom:1px solid #334155;">
                <span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:{color};margin-right:8px;"></span>
                {escape(str(name))}
            </td>
            <td style="padding:10px 14px;border-bottom:1px solid #334155;color:{color};font-weight:600;">{escape(str(verdict))}</td>
            <td style="padding:10px 14px;border-bottom:1px solid #334155;color:#cbd5e1;">{escape(str(detail))}</td>
        </tr>"""

    printers = d.get("printers", [])
    printer_list = "".join(
        f"<li>{escape(str(p.get('Name', p)))}</li>" for p in printers[:20]
    ) or "<li>无</li>"

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>打印机诊断报告 - {escape(timestamp)}</title>
<style>
body {{ font-family: "Microsoft YaHei", "Segoe UI", sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:32px; }}
.card {{ background:#1e293b; border-radius:12px; padding:24px; margin-bottom:20px; box-shadow:0 4px 20px rgba(0,0,0,.3); }}
h1 {{ margin:0 0 8px; font-size:22px; }}
h2 {{ margin:0 0 16px; font-size:16px; color:#94a3b8; font-weight:500; }}
table {{ width:100%; border-collapse:collapse; }}
.meta {{ color:#94a3b8; font-size:13px; }}
.footer {{ margin-top:32px; font-size:12px; color:#64748b; text-align:center; }}
</style>
</head>
<body>
<div class="card">
  <h1>打印机排障 Agent · 诊断报告</h1>
  <p class="meta">诊断时间：{escape(timestamp)}　|　本机角色：{escape(str(role))}　|　系统：{escape(str(system.get("os", "")))}　Build {escape(str(system.get("build", "")))}</p>
</div>

<div class="card">
  <h2>分层诊断结论</h2>
  <table>
    <thead>
      <tr style="color:#94a3b8;text-align:left;">
        <th style="padding:8px 14px;">层级</th>
        <th style="padding:8px 14px;">结论</th>
        <th style="padding:8px 14px;">说明</th>
      </tr>
    </thead>
    <tbody>
      {layer_rows}
    </tbody>
  </table>
</div>

<div class="card">
  <h2>已安装打印机</h2>
  <ul>{printer_list}</ul>
</div>

<div class="footer">
  本报告由「打印机排障 Agent」自动生成，仅供参考。修复动作请在充分了解风险后执行，并优先使用快照回滚。
</div>
</body>
</html>"""
    return html


def export_html_report(data: Any, layers: list, filepath: str) -> None:
    html = generate_html_report(data, layers)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(html)