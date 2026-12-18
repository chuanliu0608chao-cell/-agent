# -*- coding: utf-8 -*-
"""收藏软件库能力目录。

离线软件库的扫描只知道文件名，用户不知道「哪个软件能干这事、怎么打开」。
这里补上：能干什么、什么时候用、怎么打开、要注意什么。

约束：
- 只读，不启动、不修改任何文件；
- 具体路径以 core.software_shelf 的实时扫描为准，本模块不硬编码绝对路径；
- 激活/授权修复、抢票绕过类工具：不打开、不讲解用法。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

# 不打开、也不讲解用法
_BLOCK_PARTS = ("激活与授权修复", "抢票工具")

CATEGORIES: List[Dict[str, str]] = [
    {"id": "01-系统安装", "ability": "PE 镜像、微PE/FirPE/优启通、Ventoy、Win7/10/11 镜像、EasyRC 装机、运行库。做启动盘、重装、补运行库时用。"},
    {"id": "02-打印扫描", "ability": "各品牌打印驱动、云打印、扫描工具、维修手册和固件。打印机装不上、共享、扫描、查维修资料时用。"},
    {"id": "03-电脑运维", "ability": "清理优化、卸载、安全软件、硬件检测、磁盘、网络修复、解压、错误码、驱动工具。日常电脑排障的主工具箱。"},
    {"id": "04-办公软件", "ability": "WPS/Office、PDF、输入法、浏览器、QQ/微信/钉钉/飞书、笔记和文件投递。办公和找文件时用。"},
    {"id": "05-远程协助", "ability": "ToDesk、向日葵。远程帮别人看电脑时打开对应客户端。"},
    {"id": "06-行业软件", "ability": "财务税控、医保 HIS、考勤、电商打单、管家婆、CAD、价格标签。对上具体业务再打开，不随便装。"},
    {"id": "07-国产系统", "ability": "统信 UOS、麒麟、龙芯的文档、打印驱动和运维工具。国产系统装打印机或查手册时用。"},
    {"id": "08-手机平板", "ability": "投屏、手机连接、安卓小工具。手机连电脑、投屏时用。"},
    {"id": "09-影音图像", "ability": "播放、剪辑、看图、录屏、修图、音频。处理图片、视频、录音时用。"},
    {"id": "10-下载云盘", "ability": "下载器和百度/阿里网盘。下文件、取网盘文件时用。"},
    {"id": "11-AI工具", "ability": "各家 AI 客户端、命令行、Ollama 和本地模型。要开某个 AI 或本地模型时用。"},
    {"id": "12-玩机工具", "ability": "开发环境、同步、路由器/刷机资料、鼠标助手。开发或同步文件时用。抢票工具不打开。"},
    {"id": "13-优质软件", "ability": "优先推荐的图形工具：MangoDisk（磁盘清理与空间分析）、轻羽归档 LeafTidy（文件和照片整理）、OnePrinter（共享/批量/远程打印）。"},
    {"id": "80-业务资料", "ability": "合同、报价、客户设备和证照，不是可运行软件。只能打开所在文件夹让用户自己看。"},
    {"id": "90-敏感工具", "ability": "密码库、代理客户端、微信多开。用户明确点名才打开。激活破解和绕过授权不打开、不讲解。"},
]

# match：用来对上磁盘上的文件；keywords：用户口语里出现就选它
TOOLS: List[Dict[str, Any]] = [
    {
        "match": ["mangodisk"],
        "title": "MangoDisk",
        "preferred": True,
        "keywords": ["磁盘满", "c盘满", "空间不够", "深度清理", "磁盘健康", "smart", "坏道", "大文件", "重复文件", "隐私清理", "芒果盘"],
        "ability": "磁盘清理与空间分析。先扫描，按分类看大小，确认后才清理；被占用的项会跳过。适合深度缓存、大文件、重复文件和隐私痕迹。也能看容量和磁盘健康。",
        "invoke": "用户明确说打开时，software_search 查 MangoDisk，再 software_launch。不要因为磁盘满就自动打开。日常临时文件走 system_cleanup_scan。",
        "steps": "打开后先扫描。扫描不改磁盘。勾选要清的分类，再确认清理。被占用的文件会跳过。读不到健康数据时，不要说硬盘坏了。",
        "caution": "对话里不删微信、钉钉、网盘缓存，不删大文件和重复文件。格式化、调整分区、整盘克隆不由智能体执行。打开后提醒先看清是哪块盘。",
    },
    {
        "match": ["glary", "glaryutilities", "全面系统优化清理"],
        "title": "全面系统优化清理",
        "keywords": ["清理垃圾", "系统垃圾", "临时文件", "缓存太大", "一键清理", "glary", "全面清理", "系统优化清理"],
        "ability": "日常垃圾（用户临时文件、Windows 临时文件、缩略图、Edge/Chrome 缓存、传递优化缓存）由智能体扫描后按确认删除。",
        "invoke": "不要打开这个程序。先调用 system_cleanup_scan，用户同意后再 system_cleanup_apply。",
        "steps": "先看扫描结果里的文件数和大小，再清理。",
        "caution": "不清理注册表，不清回收站，不粉碎文件，不恢复已删文件，不整理磁盘碎片，不关启动项。",
    },
    {
        "match": ["leaf-tidy", "leaftidy", "轻羽"],
        "title": "轻羽归档 LeafTidy",
        "preferred": True,
        "keywords": ["文件太乱", "整理文件", "整理照片", "照片整理", "批量改名", "批量重命名", "重复文件", "照片脱敏", "按地点", "地理位置", "thumbs.db", "归档"],
        "ability": "按类型/日期/大小自动归类；批量重命名；MD5 查重复；照片去掉 EXIF GPS/机型并按离线地名库分类；清理 Thumbs.db、.DS_Store、desktop.ini；有日志，可一键撤回；可整理 NAS SMB 共享。纯离线。",
        "invoke": "software_search 查 轻羽归档 或 leaf-tidy 拿到路径，再 software_launch 打开。同目录 geodata 必须一起保留，没有命令行。",
        "steps": "添加文件夹 → 选归类/改名/查重/照片工具 → 看预览 → 执行。不满意在软件里撤回。",
        "caution": "会移动、改名或删重复文件。只打开并说明步骤，不代替点执行。",
    },
    {
        "match": ["oneprinter", "one-printer"],
        "title": "OnePrinter（打印共享）",
        "preferred": True,
        "keywords": ["共享打印", "批量打印", "远程打印", "隔空打印", "自助打印", "扫码打印", "打印店", "多台电脑共享打印机", "模板打印", "静默打印", "接口打印"],
        "ability": "企业级打印共享与批量/远程打印：一台电脑接打印机，其他电脑或手机通过客户端/小程序打印；支持批量、静默、模板、标签、自助打印，并提供本地 HTTP 接口 POST 127.0.0.1:10081/print（传文件 url 或 base64）。",
        "invoke": "software_search 查 OnePrinter 拿到路径后，只把路径和步骤告诉用户，不调用 software_launch 启动；用户明确要求打开时再打开。服务端需右键「以管理员身份运行」，首次按提示装虚拟打印机。",
        "steps": "1) 在接打印机的那台电脑装服务端并启动；2) 其他电脑装 OnePrinterClient（管理员运行，装虚拟打印机）；3) 服务端里勾选要共享的打印机；4) 批量/远程打印走客户端或小程序；5) 需要接口打印时 POST 到 http://127.0.0.1:10081/print。",
        "caution": "会开放打印接口与共享端口（10081/10082）；共享到外网或开放接口前确认权限和网络边界。首次装虚拟打印机需要管理员。只给路径和步骤，不替用户点安装/共享。",
    },
    {
        "match": ["pecofence"],
        "title": "PecoFence 桌面围栏",
        "preferred": True,
        "keywords": ["桌面乱", "桌面图标太乱", "整理桌面", "桌面整理", "图标分组", "桌面分区", "桌面围栏"],
        "ability": "把桌面图标按分组框成一个个「围栏/分区」，拖拽归类，保持桌面整洁。",
        "invoke": "software_search 查 PecoFence 拿到路径，再 software_launch 打开。图形程序，没有命令行。",
        "steps": "打开后新建围栏/分组，把桌面图标拖进对应区域；可调整区域大小和名称。",
        "caution": "只整理桌面图标的位置与分组，不删任何文件；归类拖动由用户自己操作。",
    },
    {
        "match": ["hydra"],
        "title": "Hydra Download Manager",
        "keywords": ["下载", "下载器", "下载管理", "多线程下载", "批量下载"],
        "ability": "多任务/多线程下载管理器，集中管理下载任务与下载速度。",
        "invoke": "software_search 查 Hydra 拿到路径，再 software_launch 打开。图形程序。",
        "steps": "把下载链接粘进任务列表，选保存目录后开始下载。",
        "caution": "只下载用户提供的合法链接；注意保存目录所在磁盘空间。",
    },
    {
        "match": ["ghost-downloader", "ghostdownloader", "ghost downloader"],
        "title": "Ghost Downloader",
        "keywords": ["下载", "下载器", "多线程下载", "磁力", "种子", "bt下载", "bt"],
        "ability": "开源的现代多线程下载器（Ghost Downloader 3），界面清爽，支持多线程加速与常见下载协议。",
        "invoke": "software_search 查 Ghost Downloader 拿到路径，再 software_launch 打开。图形程序。",
        "steps": "新建任务粘贴链接（或种子/磁力），选目录后开始下载。",
        "caution": "只下载合法内容；注意版权与保存目录空间。",
    },
    {
        "match": ["asrtools", "asr-tools"],
        "title": "AsrTools 语音识别",
        "preferred": True,
        "keywords": ["语音转文字", "音频转文字", "视频转文字", "识别语音", "字幕", "听写", "会议记录转文字", "asr"],
        "ability": "把音频/视频离线转成文字（ASR，本地识别引擎），用于字幕、会议记录、听写。",
        "invoke": "software_search 查 AsrTools 拿到路径，再 software_launch 打开。图形程序，纯本地识别。",
        "steps": "导入音频/视频文件，选模型/语言，点开始识别，最后导出文本或字幕。",
        "caution": "首次可能需要下载识别模型；长音频耗时，识别结果需人工校对。",
    },
    {
        "match": ["filee"],
        "title": "Filee 文件工具",
        "keywords": ["批量改名", "批量重命名", "文件重命名", "文件整理", "文件转换", "文件批量处理"],
        "ability": "桌面文件批量重命名/整理/转换类的办公文件工具（Filee）。",
        "invoke": "software_search 查 Filee 拿到路径；若库内是安装包（Setup.exe）则提示先安装，若是便携目录则 software_launch 打开。",
        "steps": "按界面选择要处理的文件，设置重命名规则或转换参数，预览后执行。",
        "caution": "批量改名/转换前先备份或小范围试；不替用户点执行。",
    },
    {
        "match": ["hdtune"],
        "title": "HDTunePro",
        "keywords": ["坏道", "硬盘检测", "磁盘测速"],
        "ability": "硬盘坏道扫描和传输速度。",
        "invoke": "software_search 查 HDTunePro 拿到路径，再 software_launch 打开。",
        "steps": "选中磁盘后开始扫描，不要对正在使用的系统盘做写入测试。",
        "caution": "只检测，不修复分区。",
    },
    {
        "match": ["crystaldisk"],
        "title": "CrystalDiskInfo",
        "keywords": ["smart", "水晶磁盘", "硬盘健康"],
        "ability": "读硬盘 SMART 健康状态。",
        "invoke": "software_search 查 CrystalDiskInfo 拿到路径，再 software_launch 打开。",
        "steps": "打开即可看健康度，不要改固件。",
        "caution": "",
    },
    {
        "match": ["cpu-z", "cpuz"],
        "title": "CPU-Z",
        "keywords": ["cpu型号", "内存条", "主板型号"],
        "ability": "查看 CPU、主板、内存规格。",
        "invoke": "software_search 查 CPU-Z 拿到路径，再 software_launch 打开。",
        "steps": "打开后切到 CPU / Mainboard / Memory 页。",
        "caution": "",
    },
    {
        "match": ["displayx"],
        "title": "DisplayX",
        "keywords": ["显示器", "分辨率检测", "屏幕参数"],
        "ability": "查看显示器和显卡输出信息。",
        "invoke": "software_search 查 DisplayX 拿到路径，再 software_launch 打开。",
        "steps": "打开后直接看当前屏幕参数。",
        "caution": "",
    },
    {
        "match": ["diskgenius"],
        "title": "DiskGenius",
        "keywords": ["diskgenius", "磁盘天才", "分区表", "误删恢复"],
        "ability": "分区、恢复误删文件、磁盘克隆。",
        "invoke": "software_search 查 DiskGenius 拿到路径，再 software_launch 打开。",
        "steps": "先只看分区信息。恢复和分区让用户在界面里确认。",
        "caution": "写分区高风险。不代替点格式化或重建分区表。",
    },
    {
        "match": ["alldup"],
        "title": "AllDup",
        "keywords": ["alldup", "重复文件清理"],
        "ability": "扫描并清理重复文件。",
        "invoke": "software_search 查 AllDup 拿到路径，再 software_launch 打开。照片和文档归类优先用轻羽归档。",
        "steps": "选目录扫描，先预览再删除。",
        "caution": "删除前确认不是唯一副本。",
    },
    {
        "match": ["everything"],
        "title": "Everything",
        "keywords": ["找文件", "搜索文件", "文件在哪", "everything"],
        "ability": "按文件名瞬间搜索全盘。",
        "invoke": "software_search 查 Everything 拿到路径，再 software_launch 打开。",
        "steps": "打开后在搜索框输入文件名。",
        "caution": "",
    },
    {
        "match": ["7z", "7-zip"],
        "title": "7-Zip",
        "keywords": ["解压", "压缩包打不开", "7zip", "7-zip"],
        "ability": "解压和压缩 zip/7z/rar 等。",
        "invoke": "software_search 查 7-Zip 拿到路径，再 software_launch 打开。若条目是安装包，让用户自己点完安装。",
        "steps": "安装后右键压缩包解压。",
        "caution": "",
    },
    {
        "match": ["winrar"],
        "title": "WinRAR",
        "keywords": ["winrar", "rar打不开"],
        "ability": "解压 RAR。已有 7-Zip 时优先 7-Zip。",
        "invoke": "software_search 查 WinRAR 拿到路径，再 software_launch 打开。",
        "steps": "打开后把压缩包拖进去。",
        "caution": "",
    },
    {
        "match": ["错误代码", "welt"],
        "title": "Windows 错误代码查询",
        "keywords": ["错误代码", "错误码", "0x800", "错误是什么意思"],
        "ability": "把 Windows 错误码翻译成含义。",
        "invoke": "software_search 查错误代码 拿到路径，再 software_launch 打开。排障结论仍以本机诊断为准。",
        "steps": "把错误码粘进查询框。",
        "caution": "",
    },
    {
        "match": ["更新暂停"],
        "title": "Windows 更新暂停器",
        "keywords": ["暂停更新", "windows更新"],
        "ability": "暂停 Windows 更新。",
        "invoke": "software_search 查更新暂停 拿到路径，再 software_launch 打开。",
        "steps": "打开后选择暂停，不要永久关闭安全更新。",
        "caution": "",
    },
    {
        "match": ["轻松设置"],
        "title": "Windows11 轻松设置",
        "keywords": ["关掉广告", "windows11设置", "右键菜单改回"],
        "ability": "集中开关 Windows 11 的常见系统选项。",
        "invoke": "software_search 查轻松设置 拿到路径，再 software_launch 打开。",
        "steps": "只改用户点名的那一项。",
        "caution": "不要一次关掉安全和更新。",
    },
    {
        "match": ["geek"],
        "title": "Geek Uninstaller",
        "keywords": ["卸载不干净", "强制卸载", "geek"],
        "ability": "卸载软件并尝试清残留。",
        "invoke": "software_search 查 Geek 拿到路径，再 software_launch 打开。",
        "steps": "选中软件再卸载。安全软件残留优先走自带清理动作。",
        "caution": "",
    },
    {
        "match": ["todesk"],
        "title": "ToDesk",
        "keywords": ["todesk", "远程协助", "远程控制"],
        "ability": "远程控制这台或别人的电脑。",
        "invoke": "software_search 查 ToDesk 拿到路径，再 software_launch 打开。",
        "steps": "打开后看本机识别码，或输入对方识别码。",
        "caution": "不要把识别码发到聊天记录以外的地方。",
    },
    {
        "match": ["awesun", "向日葵"],
        "title": "向日葵",
        "keywords": ["向日葵", "awesun"],
        "ability": "远程控制客户端。",
        "invoke": "software_search 查 向日葵 拿到路径，再 software_launch 打开。",
        "steps": "打开后使用识别码连接。",
        "caution": "",
    },
    {
        "match": ["wps"],
        "title": "WPS",
        "keywords": ["wps", "word打不开", "表格打不开", "演示文稿"],
        "ability": "打开和编辑文字、表格、演示。",
        "invoke": "software_search 查 WPS 拿到路径，再 software_launch 打开。",
        "steps": "已安装就直接打开；条目是安装包就让用户点完向导。",
        "caution": "",
    },
    {
        "match": ["pdf24", "pdfgear"],
        "title": "PDF 工具",
        "keywords": ["pdf合并", "pdf拆分", "pdf转"],
        "ability": "PDF 查看、合并、拆分、转换。",
        "invoke": "software_search 查 PDF24 或 PDFgear 拿到路径，再 software_launch 打开。",
        "steps": "打开后把文件拖进对应功能。",
        "caution": "",
    },
    {
        "match": ["chrome"],
        "title": "Chrome",
        "keywords": ["chrome", "谷歌浏览器"],
        "ability": "浏览器。",
        "invoke": "software_search 查 Chrome 拿到路径，再 software_launch 打开。",
        "steps": "打开后访问用户要看的地址。",
        "caution": "",
    },
    {
        "match": ["qq"],
        "title": "QQ",
        "keywords": ["打开qq", "qq登不上"],
        "ability": "QQ 聊天。",
        "invoke": "software_search 查 QQ 拿到路径，再 software_launch 打开。",
        "steps": "打开后由用户登录。",
        "caution": "",
    },
    {
        "match": ["微信多开", "wechat", "聊天记录恢复"],
        "title": "微信工具",
        "keywords": ["打开微信", "微信文件", "微信多开", "微信聊天记录"],
        "ability": "微信客户端与聊天记录工具。90-敏感工具 下有微信多开、聊天记录恢复。",
        "invoke": "software_search 查「微信多开」或「聊天记录恢复」拿到路径，再 software_launch 打开。用户明确点名才打开。",
        "steps": "打开后由用户登录；多开和聊天记录恢复涉及隐私，先说明再操作。",
        "caution": "聊天数据属于用户隐私，不读取、不上传、不代操作。文件名带「微信公众号」字样的别的软件不是这里指的。",
    },
    {
        "match": ["钉钉"],
        "title": "钉钉",
        "keywords": ["钉钉", "政务钉钉"],
        "ability": "钉钉或政务钉钉。",
        "invoke": "software_search 查 钉钉 拿到路径，再 software_launch 打开。",
        "steps": "打开后由用户登录。",
        "caution": "",
    },
    {
        "match": ["飞书"],
        "title": "飞书",
        "keywords": ["飞书"],
        "ability": "飞书协作。",
        "invoke": "software_search 查 飞书 拿到路径，再 software_launch 打开。",
        "steps": "打开后由用户登录。",
        "caution": "",
    },
    {
        "match": ["obsidian"],
        "title": "Obsidian",
        "keywords": ["obsidian", "知识库笔记"],
        "ability": "本地 Markdown 笔记。",
        "invoke": "software_search 查 Obsidian 拿到路径，再 software_launch 打开。",
        "steps": "打开后选择用户已有的库。",
        "caution": "",
    },
    {
        "match": ["putty"],
        "title": "PuTTY",
        "keywords": ["putty", "ssh登录"],
        "ability": "SSH 终端。",
        "invoke": "software_search 查 PuTTY 拿到路径，再 software_launch 打开。",
        "steps": "用户提供主机后填地址再连接，不保存密码到仓库。",
        "caution": "",
    },
    {
        "match": ["ollama"],
        "title": "Ollama",
        "keywords": ["ollama", "本地模型"],
        "ability": "在本机跑大模型。",
        "invoke": "software_search 查 Ollama 拿到路径，再 software_launch 打开。",
        "steps": "打开或安装后，模型管理仍由用户确认。",
        "caution": "",
    },
    {
        "match": ["snipaste"],
        "title": "Snipaste",
        "keywords": ["截图", "贴图", "snipaste"],
        "ability": "截图和贴图。",
        "invoke": "software_search 查 Snipaste 拿到路径，再 software_launch 打开。",
        "steps": "打开后用默认截图热键。",
        "caution": "",
    },
    {
        "match": ["obs"],
        "title": "OBS",
        "keywords": ["录屏", "obs"],
        "ability": "录屏和直播推流。",
        "invoke": "software_search 查 OBS 拿到路径，再 software_launch 打开。",
        "steps": "打开后选显示器来源再开始录制。",
        "caution": "",
    },
    {
        "match": ["potplayer", "视频播放器"],
        "title": "视频播放器",
        "keywords": ["视频打不开", "播放器"],
        "ability": "播放本地视频。",
        "invoke": "software_search 查「视频播放器」拿到唯一播放器路径，再 software_launch 打开。",
        "steps": "把视频拖进播放器。",
        "caution": "",
    },
    {
        "match": ["photoshop"],
        "title": "Photoshop",
        "keywords": ["photoshop", "ps修图"],
        "ability": "图像编辑。",
        "invoke": "software_search 查 Photoshop 拿到路径，再 software_launch 打开。",
        "steps": "打开后由用户编辑，不代替导出。",
        "caution": "",
    },
    {
        "match": ["剪映"],
        "title": "剪映",
        "keywords": ["剪映", "剪视频"],
        "ability": "视频剪辑。",
        "invoke": "software_search 查 剪映 拿到路径，再 software_launch 打开。",
        "steps": "打开后导入素材。",
        "caution": "",
    },
    {
        "match": ["keepass"],
        "title": "KeePassXC",
        "keywords": ["密码库", "keepass"],
        "ability": "本地密码库。",
        "invoke": "只有用户明确说打开密码库时，software_search 查 KeePassXC 再 software_launch 打开。",
        "steps": "打开后由用户输入主密码。",
        "caution": "不读取、不记录密码库内容。",
    },
    {
        "match": ["ventoy"],
        "title": "Ventoy",
        "keywords": ["ventoy", "启动盘", "u盘装系统"],
        "ability": "把 U 盘做成可放多个系统镜像的启动盘。",
        "invoke": "software_search 查 Ventoy 拿到路径，再 software_launch 打开。多半是压缩包，会打开所在目录。",
        "steps": "先确认目标是 U 盘再写入。",
        "caution": "写错磁盘会清空那个盘。不代替点写入。",
    },
    {
        "match": ["驱动总裁", "驱动精灵"],
        "title": "驱动工具",
        "keywords": ["装驱动", "驱动总裁", "驱动精灵"],
        "ability": "检测并安装硬件驱动。打印机驱动优先用 02-打印扫描里的对应品牌包。",
        "invoke": "software_search 查用户点名的驱动工具拿到路径，再 software_launch 打开。",
        "steps": "打开后只安装用户确认的那一项。",
        "caution": "不要一键升级全部驱动。",
    },
    {
        "match": ["打印机驱动"],
        "title": "打印机驱动包",
        "keywords": ["打印机驱动", "装打印机", "驱动装不上", "添加打印机"],
        "ability": "02-打印扫描 下有各品牌打印机驱动：激光/喷墨/针式/条码/复合机，按品牌分目录（惠普/佳能/兄弟/奔图/爱普生/柯美等）。",
        "invoke": "software_search 查「02-打印扫描」里对应品牌驱动，压缩包会打开所在目录让用户解压安装；不要乱装通用驱动。",
        "steps": "先确认打印机品牌型号，再在对应目录里找驱动包。",
        "caution": "",
    },
    {
        "match": ["医保读卡", "医保客户端", "德卡"],
        "title": "医保读卡组件",
        "keywords": ["读卡器", "医保卡", "医保", "社保卡", "读卡"],
        "ability": "06-行业软件\\医疗HIS 下有医保读卡组件、德卡、医保客户端、动态库升级包。医院内网装机或读卡器不识别时用。",
        "invoke": "software_search 查「医保读卡」或「德卡」拿到路径，再 software_launch 打开所在目录，让用户在窗口里确认安装。",
        "steps": "先确认读卡器品牌，再装对应组件。",
        "caution": "内网装机别乱升级系统，只装用户点名的组件。",
    },
    {
        "match": ["umi-ocr", "umi_ocr", "umioocr"],
        "title": "Umi-OCR",
        "preferred": True,
        "keywords": ["识别文字", "扫描件", "ocr", "图片转文字", "票据识别"],
        "ability": "离线识别图片和扫描件里的文字。",
        "invoke": "software_search 查 Umi-OCR 拿到路径，再 software_launch 打开。",
        "steps": "把扫描件或截图拖进去，复制识别结果。",
        "caution": "不要改用来路不清的 OCR 包。",
    },
    {
        "match": ["chipgenius"],
        "title": "ChipGenius",
        "keywords": ["u盘芯片", "认不出u盘", "主控芯片", "u盘量产"],
        "ability": "查看 U 盘主控芯片型号。",
        "invoke": "software_search 查 ChipGenius 拿到路径，再 software_launch 打开。",
        "steps": "插上 U 盘后看芯片和 VID/PID。",
        "caution": "只读取信息。不要在对话里做量产或写盘。",
    },
    {
        "match": ["usbtreeview", "usbtree"],
        "title": "UsbTreeView",
        "keywords": ["usb设备树", "usb不识别", "设备树"],
        "ability": "查看 USB 设备连接层级和描述符。",
        "invoke": "software_search 查 UsbTreeView 拿到路径，再 software_launch 打开。",
        "steps": "打开后刷新设备树，看哪一级没有识别。",
        "caution": "只查看，不改驱动。",
    },
    {
        "match": ["爱普生l130", "l365_reset", "l365清零"],
        "title": "爱普生废墨清零",
        "keywords": ["废墨", "爱普生清零"],
        "ability": "爱普生 L130 到 L365 这一组的废墨计数工具，放在维修资料里。",
        "invoke": "software_search 查到路径后只把路径告诉用户，不调用 software_launch。用户确认型号后再打开。",
        "steps": "核对机身型号和工具名称一致再打开。",
        "caution": "清零不更换废墨垫。型号不一致就停。",
    },
    {
        "match": ["中控", "浩顺", "考勤"],
        "title": "考勤软件",
        "keywords": ["考勤机", "打卡机", "考勤", "指纹机"],
        "ability": "06-行业软件\\考勤软件 下有中控、浩顺、数据库等考勤管理软件。",
        "invoke": "software_search 查「考勤」或「中控」/「浩顺」拿到路径，再 software_launch 打开。",
        "steps": "打开后在窗口里操作，导出/调整由用户确认。",
        "caution": "",
    },
]


def launch_block_reason(path: str) -> str:
    """命中敏感条目时返回拒绝理由；否则返回空串。"""
    text = str(path or "")
    lowered = text.lower()
    blocked = ("激活与授权修复", "microsoft-activation-scripts", "office激活", "windows激活", "系统激活")
    if any(part.lower() in lowered for part in blocked) or "\\pmas" in lowered or "pmas_" in lowered:
        return "这个条目属于激活/授权修复。我不会打开它，也不会说明绕过系统授权的步骤。"
    if "抢票工具" in text:
        return "这个条目是抢票或绕过类工具。我不会打开它，也不会协助使用。"
    return ""


def _blob(item: Dict[str, Any]) -> str:
    """条目的「身份字段」：文件名、所在文件夹、分类。

    故意不拼完整相对路径/绝对路径——祖先目录名会让条目套上错的档案
    （例如某个 .txt 因为放在 7-Zip 目录里就被标成 7-Zip）。
    """
    return " ".join([
        str(item.get("name") or ""),
        str(item.get("file") or item.get("filename") or ""),
        str(item.get("subcategory") or ""),
        str(item.get("folder") or ""),
        str(item.get("category") or ""),
    ]).lower()


def profile_for_item(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """给条目挑对应的能力档案。

    压缩包/文档条目不参与工具匹配：.7z/.zip 是「被打包的东西」，不是那个工具本身，
    否则会有一堆 .7z 驱动包被标成 7-Zip 的能力，误导智能体。
    """
    if str(item.get("kind") or "") in ("archive", "doc"):
        return None
    blob = _blob(item)
    for tool in TOOLS:
        if any(str(key).lower() in blob for key in tool.get("match") or []):
            return tool
    return None


# 这些小工具做的事，智能体已经能直接做。软件管家默认不再把它们当必装软件。
ABSORBED_BY_TITLE = {
    "Windows 错误代码查询": "error_code_lookup",
    "Windows 更新暂停器": "pause_windows_update",
    "全面系统优化清理": "system_cleanup_scan",
    "Geek Uninstaller": "installed_apps",
}


def annotate(item: Dict[str, Any]) -> Dict[str, Any]:
    """给软件库条目补上能力说明（不改原条目）。"""
    tool = profile_for_item(item)
    if not tool:
        return item
    out = dict(item)
    title = str(tool.get("title") or "")
    native = ABSORBED_BY_TITLE.get(title, "")
    out["ability"] = tool.get("ability") or ""
    out["invoke"] = tool.get("invoke") or ""
    out["steps"] = tool.get("steps") or ""
    out["caution"] = tool.get("caution") or ""
    out["preferred"] = bool(tool.get("preferred"))
    out["tool_title"] = title
    out["absorbed"] = bool(native)
    out["native_tool"] = native
    if native:
        out["invoke"] = "已收进智能体，调用 {}，不必再打开这个程序。".format(native)
    return out


def matching_tools(query: str) -> List[Dict[str, Any]]:
    """按用户口语诉求匹配能力档案。"""
    q = (query or "").strip().lower()
    if len(q) < 2:
        return []
    # 只取中文连续二字词做口语切块（避免英文子串误伤）
    cjk_chars = [c for c in q if "一" <= c <= "鿿"]
    q_chunks = {a + b for a, b in zip(cjk_chars, cjk_chars[1:])}

    scored: List[tuple] = []
    for tool in TOOLS:
        keys = list(tool.get("keywords") or []) + list(tool.get("match") or [])
        keys.append(str(tool.get("title") or ""))
        score = 0
        for key in keys:
            k = str(key).lower()
            if len(k) < 2:
                continue
            if k in q or q in k:
                score += 100
            elif q_chunks:
                score += 20 * sum(1 for c in q_chunks if c in k)
        if score >= 40:
            scored.append((score, tool))
    scored.sort(key=lambda x: -x[0])
    return [t for _s, t in scored]


def guide_text(query: str = "",
               items: Optional[List[Dict[str, Any]]] = None,
               limit: int = 12) -> str:
    """给智能体的能力说明。items 是软件库实时扫描结果，用来附上真实路径。"""
    q = (query or "").strip()
    tools = matching_tools(q) if q else list(TOOLS)

    lines = ["收藏软件库能力目录。打开程序用 software_search 取路径 + software_launch 启动；路径以扫描结果为准。", ""]
    if not q:
        lines.append("分类：")
        for cat in CATEGORIES:
            lines.append("· {}：{}".format(cat["id"], cat["ability"]))
        lines.append("")
        lines.append("优先工具：")
        tools = [t for t in TOOLS if t.get("preferred")] or TOOLS[:8]

    if q and not tools:
        lines.append("没有写进口语目录的专门能力。请改用 software_search 按软件名或分类名找，找到后再 software_launch 打开。")
        return "\n".join(lines)

    pool = items or []
    for tool in tools[:limit]:
        title = str(tool.get("title") or "")
        native = ABSORBED_BY_TITLE.get(title, "")
        lines.append("· {}".format(title))
        lines.append("  能力：{}".format(tool.get("ability")))
        if native:
            lines.append("  打开：不要 software_launch。直接调用 {}。".format(native))
        else:
            lines.append("  打开：{}".format(tool.get("invoke")))
        if tool.get("steps"):
            lines.append("  步骤：{}".format(tool.get("steps")))
        if tool.get("caution"):
            lines.append("  注意：{}".format(tool.get("caution")))
        paths = []
        for item in pool:
            if any(str(key).lower() in _blob(item) for key in tool.get("match") or []):
                paths.append(str(item.get("path") or ""))
        for path in paths[:3]:
            lines.append("  路径：{}".format(path))
        if pool and not paths:
            lines.append("  路径：库里当前没扫到，先 software_search。")
        lines.append("")
    lines.append("打开后只引导用户在窗口里操作，不要声称清理、整理、安装或格式化已经完成。")
    return "\n".join(lines).rstrip()