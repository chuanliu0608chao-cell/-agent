# -*- coding: utf-8 -*-
"""工具目录：92 项桌面工具的清单、分类与「本机能不能真跑」的判定。

清单来源：ToolKnit Desktop v3.4 官方 CLI/桌面能力表（92 个桌面工具 ID，
逐一核对，未增删）。分类沿用官方 12 类；中文名与一句话说明按打印运维
现场的说法重写，便于客户看懂。

三档可用性（前端据此决定卡片颜色与点击行为）：
- native  ：本程序自己实现，Win7/10/11 与离线环境均可用
- external：由外挂 ToolKnit 提供（它要求 Win10 1803+ 与现代 WebView2）
- blocked ：外挂只支持 Win10，Win7 上明确置灰，不假装能用

注意：本模块只放静态数据与纯判定，不 import 任何重依赖，方便测试。
"""
from __future__ import annotations

import platform
from typing import Any, Dict, List, Optional

# --------------------------------------------------------------------------
# 12 个分类
# --------------------------------------------------------------------------

CATEGORIES: List[Dict[str, str]] = [
    {"id": "pdf", "name": "PDF", "desc": "拆分、合并、转图、压缩与页面管理",
     "icon": "FileText", "accent": "text-rose-500"},
    {"id": "office", "name": "演示与表格", "desc": "PPT / Excel 转 PDF 与素材提取",
     "icon": "Presentation", "accent": "text-orange-500"},
    {"id": "image", "name": "图片", "desc": "裁剪、压缩、转格式与抠图",
     "icon": "Image", "accent": "text-amber-500"},
    {"id": "audio", "name": "音频", "desc": "转码、剪辑、提取与节拍检测",
     "icon": "AudioLines", "accent": "text-violet-500"},
    {"id": "video", "name": "视频", "desc": "转码、截帧与 GIF",
     "icon": "Video", "accent": "text-purple-500"},
    {"id": "text", "name": "文字", "desc": "OCR、转写、对比与 Markdown",
     "icon": "Type", "accent": "text-sky-500"},
    {"id": "calc", "name": "计算", "desc": "时间戳、贷款利率与颜色换算",
     "icon": "Calculator", "accent": "text-cyan-500"},
    {"id": "creative", "name": "创意", "desc": "截图标注、配色与取色",
     "icon": "Palette", "accent": "text-pink-500"},
    {"id": "cleanup", "name": "清理与搜索", "desc": "找文件、清重复、腾空间",
     "icon": "Search", "accent": "text-emerald-500"},
    {"id": "ai", "name": "AI 工作区", "desc": "润色、翻译与文档表格生成",
     "icon": "Sparkles", "accent": "text-indigo-500"},
    {"id": "hardware", "name": "硬件与系统", "desc": "整机信息、剪贴板与系统项",
     "icon": "Cpu", "accent": "text-slate-500"},
    {"id": "dev", "name": "开发者", "desc": "JSON、编码、哈希与 UUID",
     "icon": "Braces", "accent": "text-teal-500"},
]

# --------------------------------------------------------------------------
# 92 项工具
#   native_action：本机实现的动作 ID（有值即为原生可用）
# --------------------------------------------------------------------------

TOOLS: List[Dict[str, Any]] = [
    # ---------------- PDF（21）----------------
    {"id": "pdf-split", "name": "PDF 拆分", "cat": "pdf", "native_action": "pdf_split",
     "desc": "按页码区间拆成多个文件，打印前只挑需要的页"},
    {"id": "pdf-merge", "name": "PDF 合并", "cat": "pdf", "native_action": "pdf_merge",
     "desc": "多个 PDF 按顺序合成一份，适合合同与附件"},
    {"id": "pdf-to-image", "name": "PDF 转图片", "cat": "pdf", "native_action": "pdf_to_image",
     "desc": "逐页导出 PNG/JPG，先看效果再送印"},
    {"id": "pdf-compress", "name": "PDF 压缩", "cat": "pdf", "native_action": "pdf_compress",
     "desc": "瘦身扫描件，方便发微信或邮件"},
    {"id": "image-to-pdf", "name": "图片转 PDF", "cat": "pdf", "native_action": "image_to_pdf",
     "desc": "多张图片合成 A4 PDF，证件与样品图常用"},
    {"id": "pdf-rotate", "name": "页面旋转", "cat": "pdf", "native_action": "pdf_rotate",
     "desc": "整份或指定页转 90/180/270 度，纠正横竖颠倒"},
    {"id": "word-to-pdf", "name": "Word 转 PDF", "cat": "pdf", "native_action": "word_to_pdf",
     "desc": "DOC/DOCX 本机转 PDF，排版不变（需装 Office）"},
    {"id": "excel-to-pdf", "name": "Excel 转 PDF", "cat": "pdf", "native_action": "excel_to_pdf",
     "desc": "表格按打印区域导出 PDF（需装 Office）"},
    {"id": "pdf-to-word", "name": "PDF 转 Word", "cat": "pdf",
     "desc": "按原版面导出可编辑 DOCX，复杂图形保留为图片"},
    {"id": "pdf-text-markdown", "name": "文本提取", "cat": "pdf",
     "desc": "抽取可选中文字并还原 Markdown 阅读顺序"},
    {"id": "pdf-ai-markdown", "name": "PDF 转 Markdown", "cat": "pdf",
     "desc": "用 AI 辅助整理版面，输出结构化 Markdown"},
    {"id": "pdf-to-scan", "name": "转扫描件", "cat": "pdf",
     "desc": "输出图片型 PDF，模拟扫描观感"},
    {"id": "pdf-page-number", "name": "加页码", "cat": "pdf",
     "desc": "批量加页码，可选位置与字体"},
    {"id": "pdf-crop", "name": "页面裁剪", "cat": "pdf",
     "desc": "裁掉白边或多余区域（不是安全脱敏）"},
    {"id": "pdf-encrypt", "name": "PDF 加密", "cat": "pdf",
     "desc": "AES-256 打开密码与打印/复制权限"},
    {"id": "pdf-decrypt", "name": "PDF 解密", "cat": "pdf",
     "desc": "移除已知密码的保护，支持批量"},
    {"id": "pdf-enhance", "name": "文字增强", "cat": "pdf",
     "desc": "提升扫描件文字清晰度"},
    {"id": "pdf-editor", "name": "PDF 编辑器", "cat": "pdf",
     "desc": "新建空白页、加文字图片形状，选页导出"},
    {"id": "pdf-redact", "name": "PDF 脱敏", "cat": "pdf",
     "desc": "按页框选遮盖敏感内容并校验"},
    {"id": "pdf-object-remove", "name": "对象移除", "cat": "pdf",
     "desc": "去掉水印、印章等指定对象，带前后对照"},
    {"id": "pdf-to-ppt", "name": "PDF 转 PPT", "cat": "pdf",
     "desc": "按页导出图片型 PPTX，保留页面外观"},

    # ---------------- 演示与表格（7）----------------
    {"id": "ppt-to-pdf", "name": "PPT 转 PDF", "cat": "office",
     "desc": "演示文稿转 PDF，字体不乱"},
    {"id": "ppt-to-image", "name": "PPT 转图片", "cat": "office",
     "desc": "每页导出一张图，便于预览"},
    {"id": "ppt-images", "name": "素材提取", "cat": "office",
     "desc": "抽出 PPT 里的图片与文字"},
    {"id": "ppt-text", "name": "AI 文本提取", "cat": "office",
     "desc": "识别图片型 PPT 的文字内容"},
    {"id": "ppt-compress", "name": "PPT 压缩", "cat": "office",
     "desc": "压缩图片体积，便于发送"},
    {"id": "ppt-outline", "name": "AI 大纲", "cat": "office",
     "desc": "根据主题生成演示大纲"},
    {"id": "ppt-draft", "name": "AI 草稿", "cat": "office",
     "desc": "生成可编辑的 PPTX 初稿"},

    # ---------------- 图片（7）----------------
    {"id": "image-convert", "name": "格式转换", "cat": "image",
     "desc": "PNG/JPG/WebP/BMP 互转，保持尺寸"},
    {"id": "image-compress", "name": "图片压缩", "cat": "image",
     "desc": "批量降体积，肉眼几乎无损"},
    {"id": "image-crop", "name": "图片裁剪", "cat": "image",
     "desc": "按比例裁切，适配证件与打印排版"},
    {"id": "bg-removal", "name": "背景移除", "cat": "image",
     "desc": "本地模型抠图，输出透明 PNG"},
    {"id": "image-stitch", "name": "长图拼接", "cat": "image",
     "desc": "多图纵向拼接成一张长图"},
    {"id": "icon-gen", "name": "图标生成", "cat": "image", "native_action": "icon_pack",
     "desc": "一次生成多尺寸 ico/png 图标包"},
    {"id": "image-color-replace", "name": "颜色替换", "cat": "image",
     "desc": "指定颜色智能替换，保留明暗层次"},

    # ---------------- 音频（4）----------------
    {"id": "convert", "name": "音频转码", "cat": "audio",
     "desc": "MP3/WAV/AAC 等格式互转"},
    {"id": "audio-clip", "name": "音频剪辑", "cat": "audio",
     "desc": "截取片段、淡入淡出"},
    {"id": "audio-extract", "name": "音轨提取", "cat": "audio",
     "desc": "从视频里取出音轨存成音频"},
    {"id": "bpm-detect", "name": "BPM 测速", "cat": "audio",
     "desc": "检测每分钟节拍数"},

    # ---------------- 视频（3）----------------
    {"id": "video-convert", "name": "视频转码", "cat": "video",
     "desc": "MP4/MKV/AVI 等互转"},
    {"id": "video-frame", "name": "高清单帧", "cat": "video",
     "desc": "按时间点导出一帧原图"},
    {"id": "video-gif", "name": "截取 GIF", "cat": "video",
     "desc": "截一段做成动图，做操作指引"},

    # ---------------- 文字（10）----------------
    {"id": "ocr-editor", "name": "截图提字（OCR）", "cat": "text",
     "desc": "本地识别截图与扫描件文字，可改字"},
    {"id": "table-scan", "name": "扫描表格", "cat": "text",
     "desc": "把扫描件里的表格识别出来"},
    {"id": "transcription", "name": "音视频转文字", "cat": "text",
     "desc": "本地 Whisper 转写，带时间戳"},
    {"id": "meeting-notes", "name": "会议录音纪要", "cat": "text",
     "desc": "录音、转写并生成带引用的纪要"},
    {"id": "document-compare", "name": "文档对比", "cat": "text",
     "desc": "两份文档逐段比对差异"},
    {"id": "subtitle-workbench", "name": "字幕工作台", "cat": "text",
     "desc": "编辑字幕并导出 SRT/VTT"},
    {"id": "text-format", "name": "文本格式化", "cat": "text",
     "desc": "去空行、转全半角、批量替换"},
    {"id": "text-stats", "name": "文本统计", "cat": "text",
     "desc": "字数、行数与词频统计"},
    {"id": "markdown-editor", "name": "Markdown 编辑器", "cat": "text",
     "desc": "GFM + Mermaid + 公式实时预览"},
    {"id": "teleprompter", "name": "提词器", "cat": "text",
     "desc": "滚动提词，录视频用"},

    # ---------------- 计算（6）----------------
    {"id": "timestamp-calc", "name": "时间戳换算", "cat": "calc",
     "desc": "Unix 时间戳与日期互转"},
    {"id": "color-space-compare", "name": "颜色空间对比", "cat": "calc",
     "desc": "RGB/HSL/CMYK/Lab 互相换算"},
    {"id": "bmi-calc", "name": "体脂率", "cat": "calc",
     "desc": "按身高体重腰围估算"},
    {"id": "mortgage-calc", "name": "房贷计算", "cat": "calc",
     "desc": "等额本息/本金还款计划"},
    {"id": "interest-calc", "name": "利息计算", "cat": "calc",
     "desc": "单利、复利与定投收益"},
    {"id": "password-gen", "name": "密码生成", "cat": "calc",
     "desc": "生成高强度随机密码"},

    # ---------------- 创意（3）----------------
    {"id": "quick-screenshot", "name": "截图标注", "cat": "creative",
     "desc": "框选截图并加箭头、马赛克、文字"},
    {"id": "color-extractor", "name": "配色提取", "cat": "creative",
     "desc": "从图片里提取主色板"},
    {"id": "typing-test", "name": "打字测试", "cat": "creative",
     "desc": "测打字速度与准确率"},

    # ---------------- 清理与搜索（10）----------------
    {"id": "file-search", "name": "文件快速搜索", "cat": "cleanup",
     "desc": "建文件名索引，毫秒级定位驱动与日志"},
    {"id": "content-search", "name": "文档内容搜索", "cat": "cleanup",
     "desc": "搜文件正文，本机建索引"},
    {"id": "disk-space", "name": "磁盘空间分析", "cat": "cleanup",
     "desc": "目录占用透视，找空间去哪了"},
    {"id": "large-file-cleanup", "name": "大文件清理", "cat": "cleanup",
     "desc": "列出大文件并按风险分组"},
    {"id": "duplicate-file-cleanup", "name": "重复文件清理", "cat": "cleanup",
     "desc": "按内容比对，每组至少留一份"},
    {"id": "c-drive-cleanup", "name": "C 盘清理", "cat": "cleanup",
     "desc": "缓存与残留按风险分级清理"},
    {"id": "batch-rename", "name": "批量重命名", "cat": "cleanup",
     "desc": "序号/日期/正则批量改名，可撤销"},
    {"id": "folder-automation", "name": "文件夹自动处理", "cat": "cleanup",
     "desc": "按规则监视文件夹并自动整理"},
    {"id": "task-center", "name": "任务中心", "cat": "cleanup",
     "desc": "批量任务的进度、取消与重试"},
    {"id": "tool-workflows", "name": "工具串联", "cat": "cleanup",
     "desc": "把多个处理步骤串成一条流水线"},

    # ---------------- AI 工作区（4）----------------
    {"id": "ai-polish", "name": "文字润色", "cat": "ai",
     "desc": "改写、扩写、精简，用你自己的模型"},
    {"id": "ai-translate", "name": "智能翻译", "cat": "ai",
     "desc": "中英互译，可整篇处理"},
    {"id": "ai-doc", "name": "文档生成", "cat": "ai",
     "desc": "按要点生成可编辑文档"},
    {"id": "ai-table", "name": "表格生成", "cat": "ai",
     "desc": "按描述生成表格数据"},

    # ---------------- 硬件与系统（10）----------------
    {"id": "hardware-overview", "name": "整机概览", "cat": "hardware",
     "desc": "一眼看清这台机器的配置"},
    {"id": "hardware-cpu-memory", "name": "CPU 与内存", "cat": "hardware",
     "desc": "占用率、核心数与内存条信息"},
    {"id": "hardware-gpu-display", "name": "显卡与显示器", "cat": "hardware",
     "desc": "显卡型号与显示输出情况"},
    {"id": "hardware-mainboard", "name": "主板与固件", "cat": "hardware",
     "desc": "主板型号与 BIOS 版本"},
    {"id": "hardware-storage", "name": "磁盘与健康", "cat": "hardware",
     "desc": "硬盘 SMART 与分区状态"},
    {"id": "hardware-network-devices", "name": "网络与设备", "cat": "hardware",
     "desc": "网卡、IP 与已连接设备"},
    {"id": "hardware-power-sensors", "name": "电源与传感器", "cat": "hardware",
     "desc": "温度、电池与电源状态"},
    {"id": "clipboard-history", "name": "剪贴板历史", "cat": "hardware",
     "desc": "找回刚才复制的文字、图片与路径"},
    {"id": "taskbar-appearance", "name": "任务栏外观", "cat": "hardware",
     "desc": "调整任务栏与显示相关设置"},
    {"id": "quick-launcher", "name": "快捷启动器", "cat": "hardware",
     "desc": "全局热键唤起，快速开工具"},

    # ---------------- 开发者（7）----------------
    {"id": "json-tools", "name": "JSON 格式化", "cat": "dev",
     "desc": "美化、压缩与校验 JSON"},
    {"id": "base64", "name": "Base64", "cat": "dev",
     "desc": "文本与 Base64 互转"},
    {"id": "url-codec", "name": "URL 编解码", "cat": "dev",
     "desc": "URL 组件编码与还原"},
    {"id": "uuid", "name": "UUID 生成", "cat": "dev",
     "desc": "批量生成 UUID v4"},
    {"id": "jwt", "name": "JWT 查看", "cat": "dev",
     "desc": "解开头部与载荷（不验签）"},
    {"id": "hash-crypto", "name": "哈希校验", "cat": "dev",
     "desc": "MD5/SHA 校验文件完整性"},
    {"id": "xml-tools", "name": "XML 工具", "cat": "dev",
     "desc": "格式化与报错定位"},
]

# 原生实现的工具额外说明（前端在卡片上显示"本机可用"）
NATIVE_HINT = "本程序自带，离线可用，Win7/10/11 都能跑"
EXTERNAL_HINT = "由外挂 ToolKnit 提供（需 Win10 1803+ 与现代 WebView2）"
BLOCKED_HINT = "外挂 ToolKnit 仅支持 Win10 1803+，本机系统无法运行"


def _is_legacy_windows() -> bool:
    """Win7 / Win8.1：ToolKnit 外挂在这里跑不起来。"""
    try:
        if platform.system() != "Windows":
            return False
        return platform.release() in ("7", "8", "8.1", "Vista", "XP")
    except Exception:
        return False


def _availability(tool: Dict[str, Any], legacy: bool) -> str:
    if tool.get("native_action"):
        return "native"
    return "blocked" if legacy else "external"


def directory(has_plugin: bool = False, legacy: Optional[bool] = None) -> Dict[str, Any]:
    """返回完整工具目录。

    has_plugin：本机是否已放好 ToolKnit（前端据此显示"打开外挂"还是"去下载"）
    legacy：显式指定是否旧系统（测试用），默认自动判定
    """
    legacy_flag = _is_legacy_windows() if legacy is None else bool(legacy)
    tools: List[Dict[str, Any]] = []
    for raw in TOOLS:
        availability = _availability(raw, legacy_flag)
        if availability == "external" and not has_plugin:
            hint = "本机未放置 ToolKnit，可先在「软件库」里放一份"
        elif availability == "external":
            hint = EXTERNAL_HINT
        elif availability == "blocked":
            hint = BLOCKED_HINT
        else:
            hint = NATIVE_HINT
        tools.append({
            "id": raw["id"],
            "name": raw["name"],
            "cat": raw["cat"],
            "desc": raw.get("desc", ""),
            "native_action": raw.get("native_action") or "",
            "availability": availability,
            "hint": hint,
        })

    counts = {
        "total": len(tools),
        "native": sum(1 for t in tools if t["availability"] == "native"),
        "external": sum(1 for t in tools if t["availability"] == "external"),
        "blocked": sum(1 for t in tools if t["availability"] == "blocked"),
    }
    per_cat: List[Dict[str, Any]] = []
    for cat in CATEGORIES:
        items = [t for t in tools if t["cat"] == cat["id"]]
        per_cat.append({
            "id": cat["id"],
            "name": cat["name"],
            "desc": cat["desc"],
            "icon": cat["icon"],
            "accent": cat["accent"],
            "count": len(items),
            "native": sum(1 for t in items if t["availability"] == "native"),
        })

    return {
        "ok": True,
        "source": "ToolKnit Desktop v3.4 官方能力表（92 项，逐条核对）",
        "platform": "win7" if legacy_flag else "modern",
        "has_plugin": bool(has_plugin),
        "categories": per_cat,
        "tools": tools,
        "counts": counts,
    }


def tool_by_id(tool_id: str) -> Optional[Dict[str, Any]]:
    tid = str(tool_id or "").strip()
    for raw in TOOLS:
        if raw["id"] == tid:
            return raw
    return None


def native_actions() -> List[str]:
    """所有本机可执行的动作 ID（用于和动作注册表对账）。"""
    return [t["native_action"] for t in TOOLS if t.get("native_action")]