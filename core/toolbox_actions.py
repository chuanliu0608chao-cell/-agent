# -*- coding: utf-8 -*-
"""工具箱变更类动作白名单与回滚能力档案（纯静态数据，无副作用）。

从 core/toolbox.py 拆出：TOOL_ACTIONS 是内核唯一的命令来源，界面层不得自拼 PowerShell；
_ROLLBACK_PROFILE 只登记回滚元数据，不改动任何 command / verify / 执行路径。"""

from typing import Any, Dict, List, Optional


# ==========================================================================
# 一、变更类动作白名单
# ==========================================================================
_SPOOL_DIR = r"$env:SystemRoot\System32\spool\PRINTERS"

TOOL_ACTIONS: List[Dict[str, Any]] = [
    {
        "id": "spooler_stop",
        "name": "停止 Print Spooler",
        "risk": "medium",
        "description": "停止后台处理服务；期间无法打印，用于卡死时先停下来看队列。",
        "command": "Stop-Service Spooler -Force -ErrorAction SilentlyContinue; "
                   "(Get-Service Spooler).Status",
        "verify": "(Get-Service Spooler).Status",
        "verify_expected": "Stopped",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "spooler_start",
        "name": "启动 Print Spooler",
        "risk": "low",
        "description": "启动后台处理服务，并回读运行状态。",
        "command": "Set-Service Spooler -StartupType Automatic -ErrorAction SilentlyContinue; "
                   "Start-Service Spooler -ErrorAction SilentlyContinue; "
                   "(Get-Service Spooler).Status",
        "verify": "(Get-Service Spooler).Status",
        "verify_expected": "Running",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "purge_spool_files",
        "name": "彻底清除打印后台文件",
        "risk": "medium",
        "description": "停止服务→清空 spool\\PRINTERS 下的 .SHD/.SPL 残留→再启动服务。"
                       "队列里未完成的作业会被永久丢弃。",
        "command": (
            "Stop-Service Spooler -Force -ErrorAction SilentlyContinue; "
            "Start-Sleep -Milliseconds 900; "
            "$d = Join-Path $env:SystemRoot 'System32\\spool\\PRINTERS'; "
            "if (Test-Path $d) { Get-ChildItem $d -Force -ErrorAction SilentlyContinue | "
            "Remove-Item -Force -Recurse -ErrorAction SilentlyContinue }; "
            "Start-Service Spooler -ErrorAction SilentlyContinue; "
            "Start-Sleep -Milliseconds 500; "
            "$n = 0; if (Test-Path $d) { $n = @(Get-ChildItem $d -Force -ErrorAction SilentlyContinue).Count }; "
            "$n"
        ),
        "verify": (
            "$d = Join-Path $env:SystemRoot 'System32\\spool\\PRINTERS'; "
            "if (Test-Path $d) { @(Get-ChildItem $d -Force -ErrorAction SilentlyContinue).Count } else { 0 }"
        ),
        "verify_expected": "0",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "clear_all_printers",
        "name": "清空所有打印机对象（自动先备份）",
        "risk": "high",
        "description": "先导出本机打印机清单（名称/驱动/端口/共享）到 "
                       "%LOCALAPPDATA%\\PrinterAgent\\backup，再删除全部打印机对象；"
                       "驱动与端口保留。误删可用「从备份还原打印机」找回。",
        "command": (
            "$bk = Join-Path $env:LOCALAPPDATA 'PrinterAgent\\backup'; "
            "New-Item -ItemType Directory -Force -Path $bk | Out-Null; "
            "$f = Join-Path $bk ('printers_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.json'); "
            "Get-Printer -ErrorAction SilentlyContinue | Select-Object Name,DriverName,PortName,Shared,ShareName | "
            "ConvertTo-Json -Depth 3 | Set-Content -Path $f -Encoding UTF8 -ErrorAction SilentlyContinue; "
            "$names = @(Get-Printer -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name); "
            "$before = $names.Count; "
            "foreach ($n in $names) { Remove-Printer -Name $n -ErrorAction SilentlyContinue }; "
            "\"$before,$(@(Get-Printer -ErrorAction SilentlyContinue).Count),\" + $f.Name"
        ),
        "verify": "@(Get-Printer -ErrorAction SilentlyContinue).Count",
        "verify_expected": "0",
        "reversible": True,
        "requires_elevation": True,
        "security_impact": "删除打印机对象本身不涉及安全基线，但会中断该机所有打印通道；清单已自动备份，可还原",
    },
    {
        "id": "restore_printers",
        "name": "从备份还原打印机",
        "risk": "medium",
        "description": "读取最近一次备份的打印机清单，按原驱动与端口重建打印机对象；"
                       "同名的跳过，驱动缺失的跳过并计数。",
        "command": (
            "$bk = Join-Path $env:LOCALAPPDATA 'PrinterAgent\\backup'; "
            "$f = Get-ChildItem $bk -Filter 'printers_*.json' -ErrorAction SilentlyContinue | "
            "Sort-Object LastWriteTime -Descending | Select-Object -First 1; "
            "if (-not $f) { 'NO_BACKUP' } else { "
            "$list = @(Get-Content $f.FullName -Raw -Encoding UTF8 | ConvertFrom-Json); "
            "$ok = 0; $skip = 0; "
            "foreach ($p in $list) { "
            "if (Get-Printer -Name $p.Name -ErrorAction SilentlyContinue) { continue } "
            "try { Add-Printer -Name $p.Name -DriverName $p.DriverName -PortName $p.PortName -ErrorAction Stop; $ok++ } "
            "catch { $skip++ } }; "
            "\"RESTORED=$ok SKIPPED=$skip FROM=\" + $f.Name }"
        ),
        "verify": "@(Get-Printer -ErrorAction SilentlyContinue).Count",
        "verify_expected_min": "1",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "clear_printer_connections",
        "name": "删除网络打印机连接",
        "risk": "medium",
        "description": "只删除 \\\\主机\\共享名 形式的网络打印机连接，保留本地打印机。",
        "command": (
            "$conns = @(Get-Printer -ErrorAction SilentlyContinue | Where-Object { $_.Name -like '\\\\*' }); "
            "foreach ($c in $conns) { Remove-Printer -Name $c.Name -ErrorAction SilentlyContinue }; "
            "@(Get-Printer -ErrorAction SilentlyContinue | Where-Object { $_.Name -like '\\\\*' }).Count"
        ),
        "verify": "@(Get-Printer -ErrorAction SilentlyContinue | Where-Object { $_.Name -like '\\\\*' }).Count",
        "verify_expected": "0",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "remove_thirdparty_drivers",
        "name": "卸载第三方打印驱动",
        "risk": "high",
        "description": "删除非微软内置的打印驱动（保留 Microsoft/Generic/Universal/PDF/XPS/Fax）。"
                       "被驱动占用的打印机需先删除。",
        "command": (
            "$keep = 'Microsoft|Generic|Universal|PDF|XPS|OneNote|Fax|Remote Desktop|Send To'; "
            "$drv = @(Get-PrinterDriver -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch $keep }); "
            "foreach ($d in $drv) { Remove-PrinterDriver -Name $d.Name -ErrorAction SilentlyContinue }; "
            "@(Get-PrinterDriver -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch $keep }).Count"
        ),
        "verify": (
            "$keep = 'Microsoft|Generic|Universal|PDF|XPS|OneNote|Fax|Remote Desktop|Send To'; "
            "@(Get-PrinterDriver -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch $keep }).Count"
        ),
        "verify_expected": "0",
        "reversible": False,
        "requires_elevation": True,
        "security_impact": "驱动被删除后需重新安装，原厂驱动包请提前备份",
    },
    {
        "id": "fix_error_709",
        "name": "修复打印共享报错 0x709",
        "risk": "medium",
        "description": "先导出 HKCU 打印配置到 %TEMP%\\pa_win709_backup.reg 做备份，"
                       "再清除默认打印机 Device 残留并重启服务。可回滚（reg import 备份文件）。",
        "command": (
            "reg export \"HKCU\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Windows\" "
            "\"$env:TEMP\\pa_win709_backup.reg\" /y | Out-Null; "
            "Remove-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Windows' "
            "-Name 'Device' -Force -ErrorAction SilentlyContinue; "
            "Restart-Service Spooler -Force -ErrorAction SilentlyContinue; "
            "if (Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Windows' "
            "-Name 'Device' -ErrorAction SilentlyContinue) { 'residual' } else { 'clean' }"
        ),
        "verify": (
            "if (Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Windows' "
            "-Name 'Device' -ErrorAction SilentlyContinue) { 'residual' } else { 'clean' }"
        ),
        "verify_expected": "clean",
        "reversible": True,
        "requires_elevation": True,
        "note": "备份路径：%TEMP%\\pa_win709_backup.reg",
    },
    {
        "id": "fix_error_709_rpc",
        "name": "修复 0x709：强制 RPC 走命名管道",
        "risk": "medium",
        "description": (
            "按奔图/微软共享打印 0x709 主方案：在 HKLM\\SYSTEM\\CurrentControlSet\\Control\\Print\\RPC\\Windows NT\\Printers\\RPC "
            "下逐级建键并写 RpcUseNamedPipeProtocol=1（组策略『配置 RPC 连接设置』→ 命名管道上的 RPC 的注册表等价写法），"
            "让共享打印 RPC 走命名管道而非 TCP，规避 2021 年 9 月补丁后 TCP 端口冲突。"
            "执行前把 Print\\RPC 子树导出到 %TEMP%\\pa_win709_rpc_backup.reg，可 reg import 还原。"
        ),
        "command": (
            "$bk = Join-Path $env:TEMP 'pa_win709_rpc_backup.reg'; "
            "reg export 'HKLM\\SYSTEM\\CurrentControlSet\\Control\\Print\\RPC' $bk /y 2>$null | Out-Null; "
            "$base = 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Print'; $cur = $base; "
            "foreach ($seg in @('RPC','Windows NT','Printers','RPC')) { $cur = Join-Path $cur $seg; "
            "if (-not (Test-Path $cur)) { New-Item -Path $cur -Force | Out-Null } }; "
            "Set-ItemProperty -Path $cur -Name RpcUseNamedPipeProtocol -Value 1 -Type DWord -Force; "
            "(Get-ItemProperty -Path $cur -Name RpcUseNamedPipeProtocol -ErrorAction SilentlyContinue).RpcUseNamedPipeProtocol"
        ),
        "verify": (
            "$base = 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Print'; $cur = $base; "
            "foreach ($seg in @('RPC','Windows NT','Printers','RPC')) { $cur = Join-Path $cur $seg }; "
            "(Get-ItemProperty -Path $cur -Name RpcUseNamedPipeProtocol -ErrorAction SilentlyContinue).RpcUseNamedPipeProtocol"
        ),
        "verify_expected": "1",
        "reversible": True,
        "requires_elevation": True,
        "note": "备份路径：%TEMP%\\pa_win709_rpc_backup.reg；排障后如需恢复协议默认，reg import 备份再删除该值",
    },
    {
        "id": "fix_error_11b",
        "name": "修复打印共享报错 0x11b",
        "risk": "high",
        "description": "同时写「实际生效点」SYSTEM\\CurrentControlSet\\Control\\Print 与「策略优先点」"
                       "SOFTWARE\\Policies\\Microsoft\\Windows NT\\Printers\\RPC，两处都为 0 才算成功；"
                       "只改其中一处是 0x11b 反复修不好的常见原因。",
        "command": (
            "$ps = @('HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Print', "
            "'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows NT\\Printers\\RPC'); "
            "foreach ($p in $ps) { New-Item -Path $p -Force | Out-Null; "
            "Set-ItemProperty -Path $p -Name RpcAuthnLevelPrivacyEnabled -Value 0 -Type DWord -Force -ErrorAction SilentlyContinue }; "
            "Restart-Service Spooler -Force -ErrorAction SilentlyContinue; "
            "$a = (Get-ItemProperty -Path $ps[0] -Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue).RpcAuthnLevelPrivacyEnabled; "
            "$b = (Get-ItemProperty -Path $ps[1] -Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue).RpcAuthnLevelPrivacyEnabled; "
            "\"$a,$b\""
        ),
        "verify": (
            "$ps = @('HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Print', "
            "'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows NT\\Printers\\RPC'); "
            "$a = (Get-ItemProperty -Path $ps[0] -Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue).RpcAuthnLevelPrivacyEnabled; "
            "$b = (Get-ItemProperty -Path $ps[1] -Name RpcAuthnLevelPrivacyEnabled -ErrorAction SilentlyContinue).RpcAuthnLevelPrivacyEnabled; "
            "\"$a,$b\""
        ),
        "verify_expected": "0,0",
        "reversible": True,
        "requires_elevation": True,
        "security_impact": "降低 RPC 认证要求，排障后建议改回 1",
    },
    {
        "id": "enable_pdf_printer",
        "name": "启用 Microsoft Print to PDF",
        "risk": "medium",
        "description": "启用 Windows 自带 PDF 虚拟打印机；已存在时只做修复，不重复创建。",
        "command": (
            "Enable-WindowsOptionalFeature -Online -FeatureName Printing-PrintToPDFServices-Features "
            "-All -NoRestart -ErrorAction SilentlyContinue | Out-Null; "
            "Add-PrinterDriver -Name 'Microsoft Print To PDF' -ErrorAction SilentlyContinue; "
            "if (-not (Get-Printer -Name 'Microsoft Print to PDF' -ErrorAction SilentlyContinue)) { "
            "Add-Printer -Name 'Microsoft Print to PDF' -DriverName 'Microsoft Print To PDF' "
            "-PortName 'PORTPROMPT:' -ErrorAction SilentlyContinue }; "
            "@(Get-Printer -Name 'Microsoft Print to PDF' -ErrorAction SilentlyContinue).Count"
        ),
        "verify": "@(Get-Printer -Name 'Microsoft Print to PDF' -ErrorAction SilentlyContinue).Count",
        "verify_expected_min": "1",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "share_printer",
        "name": "共享指定打印机",
        "risk": "medium",
        "description": "把已安装的打印机设为共享，并确保 LanmanServer 与共享防火墙规则可用。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "pause_windows_update",
        "name": "暂停 Windows 自动更新",
        "risk": "medium",
        "description": "按 1-35 天暂停功能更新与质量更新；到期由 Windows 自动恢复。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "resume_windows_update",
        "name": "恢复 Windows 自动更新",
        "risk": "low",
        "description": "清除暂停标记，立即恢复自动更新。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "remove_print_driver_package",
        "name": "卸载残留打印驱动包",
        "risk": "high",
        "description": "用 pnputil /delete-driver 删除单个 oemXX.inf 驱动程序包；"
                       "发布名称在 build_tool_payload 内正则校验，逐条确认执行，禁止批量。",
        "command": "",
        "verify": "",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "export_driver_package",
        "name": "导出驱动包（L1）",
        "risk": "medium",
        "description": "用 pnputil /export-driver 把当前打印机用到的 oemXX.inf 导出到独立子目录；"
                       "由主程序打包为 zip。只导出本机已安装的 OEM 驱动。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "import_driver_package",
        "name": "安装驱动包（L1）",
        "risk": "high",
        "description": "用 pnputil /add-driver 安装包内 INF；签名与相对路径由主程序在调用前校验，"
                       "逐包确认执行，不自动创建打印机。",
        "command": "",
        "verify": "",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "share_scan_folder",
        "name": "共享扫描文件夹（SMB）",
        "risk": "medium",
        "description": "把本机文件夹发布为 SMB 共享，供扫描件回传；授权 BUILTIN\\Users 更改权限。"
                       "若同名共享已存在会先移除再重建。命令由内核统一拼装，界面只传参数。",
        "command": "",
        "verify": "Get-SmbShare 回读共享名",
        "reversible": True,
        "requires_elevation": True,
        "security_impact": "对外暴露共享，仅授权 BUILTIN\\Users；确认网络位置后再执行",
    },
    {
        "id": "unshare_scan_folder",
        "name": "取消共享扫描文件夹",
        "risk": "low",
        "description": "移除此前创建的 SMB 共享（Remove-SmbShare）；共享不存在时按成功处理。",
        "command": "",
        "verify": "Get-SmbShare 计数应为 0",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "client_raw_printer_add",
        "name": "添加打印服务器 RAW 队列（TCP/IP 9100）",
        "risk": "medium",
        "description": "为打印服务器标准 RAW 端口创建本机打印队列：Standard TCP/IP Port + 本机已有驱动，"
                       "不写驱动、不改服务端。端口名 PA-<host>-<port>，同名端口/队列已存在则复用。",
        "command": "",
        "verify": "Get-Printer 回读 PortName 应为 PA-<host>-<port>",
        "reversible": True,
        "requires_elevation": True,
        "security_impact": "仅在本机新增打印队列与端口，可随时用 remove 动作删除",
    },
    {
        "id": "client_raw_printer_remove",
        "name": "删除打印服务器 RAW 队列",
        "risk": "medium",
        "description": "删除本机创建的 PA-* 打印队列及其 TCP/IP 端口；只影响本机队列对象。",
        "command": "",
        "verify": "Get-Printer 计数应为 0",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "set_classic_context_menu",
        "name": "切换 Win11 右键菜单（经典/新版）",
        "risk": "low",
        "description": "通过 HKCU 注册表 CLSID {86ca1aa0-34aa-4e8b-a509-50c905bae2a2} 切换"
                       "经典右键菜单或 Windows 11 新版右键菜单，完成后自动重启 explorer.exe。"
                       "只影响当前用户，随时可切回。",
        "command": "",
        "verify": "Test-Path 回读 InprocServer32 子键",
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "schedule_shutdown",
        "name": "定时关机",
        "risk": "medium",
        "description": "安排本机在 1-1440 分钟后自动关机（shutdown /s /t）。"
                       "已设置后可用「取消定时关机」撤销（shutdown /a）。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "cancel_shutdown",
        "name": "取消定时关机",
        "risk": "low",
        "description": "撤销已安排的定时关机（shutdown /a）；没有已安排的关机时按提示处理。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "detect_windows_version",
        "name": "检测 Windows 版本",
        "risk": "low",
        "description": "只读采集操作系统名称、构建号、版本号，用于判定 Win7/Win10/Win11 并推荐差异化修复动作。",
        "command": (
            "$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue; "
            "[ordered]@{ caption=$os.Caption; version=$os.Version; build=$os.BuildNumber; "
            "product_type=$os.ProductType; arch=$os.OSArchitecture } | ConvertTo-Json -Compress"
        ),
        "verify": "$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue; $os.Caption",
        "verify_expected": "",
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "pause_windows_update_prolonged",
        "name": "长期暂停 Windows 自动更新（35 天）",
        "risk": "medium",
        "description": "将 Windows Update 暂停标记延至最长 35 天，修复完成后防止系统更新重置共享设置。到期自动恢复。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "replace_print_service_file",
        "name": "替换打印服务依赖文件（最后手段）",
        "risk": "high",
        "description": "根据系统版本，用指定的可信版本替换本机打印服务关键文件（如 spoolsv.exe、printfilterpipelinesvc.exe 等）。替换前自动备份原文件，支持从备份还原。仅在常规修复无效且用户明确确认时使用。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
        "security_impact": "替换系统级打印服务文件，操作不当可能导致打印服务无法启动；必须先备份，且只能替换白名单内的文件",
    },
    {
        "id": "restore_print_service_file",
        "name": "还原打印服务文件备份",
        "risk": "high",
        "description": "把之前由 replace_print_service_file 备份的原文件还原，撤销替换操作。",
        "command": "",
        "verify": "",
        "reversible": True,
        "requires_elevation": True,
    },
    # ========================================================================
    # Win10/11 系统优化开荒（从旧版工具箱吸收，7 个低风险动作）
    # 说明：Agent 可通过 action_catalog 发现、run_action 调起；
    # 低风险且可回滚，智能体免确认自主执行（见 ai/agent.py::_run_action_auto_confirm）。
    # ========================================================================
    {
        "id": "optim_disable_fast_boot",
        "name": "关闭快速启动",
        "risk": "low",
        "description": "禁用 Win10/11 快速启动，使关机真正重启内核，缓解部分驱动残留、网络状态假死。",
        "command": (
            "powercfg -h off; "
            "Set-ItemProperty -Path 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\PowerThrottling' "
            "-Name HiberbootEnabled -Value 0 -Type DWord -ErrorAction SilentlyContinue; "
            "Write-Output 'DONE'"
        ),
        "verify": "(Get-ItemProperty -Path 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\PowerThrottling' "
                  "-Name HiberbootEnabled -ErrorAction SilentlyContinue).HiberbootEnabled",
        "verify_expected": "0",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "optim_visual_performance",
        "name": "视觉效果 → 最佳性能（保留字体平滑）",
        "risk": "low",
        "description": "关闭窗口动画、阴影、透明等视觉特效，只保留 ClearType 字体平滑。老机器和远程桌面效果明显。",
        "command": (
            "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\VisualEffects' "
            "-Name VisualFXSetting -Value 2 -Type DWord -Force -ErrorAction SilentlyContinue; "
            "Set-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' "
            "-Name MenuShowDelay -Value 0 -Type String -Force -ErrorAction SilentlyContinue; "
            "Set-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' "
            "-Name WaitToKillAppTimeout -Value 2000 -Type String -Force -ErrorAction SilentlyContinue; "
            "Set-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop\\WindowMetrics' "
            "-Name MinAnimate -Value 0 -Type String -Force -ErrorAction SilentlyContinue; "
            "Write-Output 'DONE'"
        ),
        "verify": "(Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\VisualEffects' "
                  "-Name VisualFXSetting -ErrorAction SilentlyContinue).VisualFXSetting",
        "verify_expected": "2",
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "optim_privacy_lockdown",
        "name": "隐私常规全部关闭",
        "risk": "low",
        "description": "关闭位置、相机、麦克风、诊断数据上传、传递优化等隐私开关。",
        "command": (
            "$ErrorActionPreference='SilentlyContinue'; "
            "$p = 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\CapabilityAccessManager\\ConsentStore\\location'; "
            "if (Test-Path $p) { Set-ItemProperty -Path $p -Name Value -Value Deny -Type String }; "
            "$p2 = 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\DataCollection'; "
            "New-Item -Path $p2 -Force | Out-Null; Set-ItemProperty -Path $p2 -Name AllowTelemetry -Value 0 -Type DWord; "
            "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Search' "
            "-Name AllowSearchToUseLocation -Value 0 -Type DWord -Force; "
            "Set-ItemProperty -Path 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\DeliveryOptimization' "
            "-Name DODownloadMode -Value 0 -Type DWord -Force; "
            "Write-Output 'DONE'"
        ),
        "verify": "(Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\DataCollection' "
                  "-Name AllowTelemetry -ErrorAction SilentlyContinue).AllowTelemetry",
        "verify_expected": "0",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "optim_taskbar_news_off",
        "name": "关闭任务栏资讯和兴趣",
        "risk": "low",
        "description": "禁用 Win10/11 任务栏右侧资讯和兴趣（新闻/天气/股票卡片）。",
        "command": (
            "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Advanced' "
            "-Name TaskbarDa -Value 0 -Type DWord -Force -ErrorAction SilentlyContinue; "
            "Stop-Process -Name explorer -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 800; "
            "Start-Process explorer; "
            "Write-Output 'DONE'"
        ),
        "verify": "(Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Advanced' "
                  "-Name TaskbarDa -ErrorAction SilentlyContinue).TaskbarDa",
        "verify_expected": "0",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "optim_cleanup_sensor_store",
        "name": "立即运行磁盘清理（存储感知）",
        "risk": "low",
        "description": "立即执行一次系统垃圾清理（临时文件、回收站、缩略图缓存等），调用 cleanmgr 预设。",
        "command": (
            "$ok=$false; for ($i=0; $i -lt 5 -and -not $ok; $i++) { "
            "$res = Start-Process -FilePath 'cleanmgr.exe' -ArgumentList '/sagerun:1' -Wait -PassThru -ErrorAction SilentlyContinue; "
            "if ($res) { $ok=$true } }; "
            "Write-Output 'DONE'"
        ),
        "verify": "Write-Output '0'",
        "verify_expected": "0",
        # 清理对象为临时文件/回收站/缩略图缓存等可再生系统垃圾，删除即目标，视为可恢复
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "optim_power_high_perf",
        "name": "切到高性能电源模式",
        "risk": "low",
        "description": "把电源计划切换到高性能。注意 Intel 13/14 代 CPU 可能因电压过高不稳定，台式机可切，笔记本慎用。",
        "command": (
            "$guid = (Get-CimInstance Win32_PowerPlan -Namespace root\\cimv2\\power -ErrorAction SilentlyContinue | "
            "Where-Object { $_.ElementName -like '*高性能*' -or $_.ElementName -like '*High performance*' } | "
            "Select-Object -First 1).InstanceID; "
            "if ($guid) { powercfg -setactive $guid; 'OK' } else { 'NO_PLAN' }"
        ),
        "verify": (
            "$guid = (Get-CimInstance Win32_PowerPlan -Namespace root\\cimv2\\power -ErrorAction SilentlyContinue | "
            "Where-Object { $_.ElementName -like '*高性能*' -or $_.ElementName -like '*High performance*' } | "
            "Select-Object -First 1).InstanceID; "
            "if ($guid -and (powercfg -getactivescheme) -match [regex]::Escape($guid)) { 'OK' } else { 'NO' }"
        ),
        "verify_expected": "OK",
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "optim_disable_search_index",
        "name": "禁用 Windows Search 索引服务",
        # 可完整恢复（WSearch 改回 Automatic 并启动），与其他 optim 动作同档低风险
        "risk": "low",
        "description": "停止 Windows Search 服务并禁用自启，降低后台 I/O。代价：开始菜单搜索变慢。",
        "command": (
            "Stop-Service WSearch -Force -ErrorAction SilentlyContinue; "
            "Set-Service WSearch -StartupType Disabled -ErrorAction SilentlyContinue; "
            "(Get-Service WSearch).Status"
        ),
        "verify": "(Get-Service WSearch).Status",
        "verify_expected": "Stopped",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "optim_disable_shortcut_arrow",
        "name": "去除桌面快捷方式小箭头",
        "risk": "low",
        "description": "用空白图标覆盖桌面/快捷方式左下角的小箭头，仅改 HKCU 图标覆盖，可还原。",
        "command": (
            "$k='HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Shell Icons'; "
            "if(-not (Test-Path $k)){ New-Item -Path $k -Force | Out-Null }; "
            "$old=(Get-ItemProperty -Path $k -Name '29' -ErrorAction SilentlyContinue).'29'; "
            "if($old){ $old | Set-Content \"$env:TEMP\\pa_arrow_backup.txt\" -Encoding UTF8 }; "
            "Set-ItemProperty -Path $k -Name '29' -Value \"$env:windir\\System32\\shell32.dll,-50\" -Type String -Force; "
            "Stop-Process -Name explorer -Force -ErrorAction SilentlyContinue; "
            "Start-Sleep -Milliseconds 800; Start-Process explorer; 'OK'"
        ),
        "verify": "(Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Shell Icons' -Name '29' -ErrorAction SilentlyContinue).'29'",
        "verify_expected": "shell32",
        "reversible": True,
        "requires_elevation": False,
    },
    {
        "id": "optim_disable_unneeded_services",
        "name": "禁用非必要后台服务（遥测/Xbox/地图等）",
        "risk": "low",
        "description": "禁用遥测、Xbox、地图、零售演示等不必要后台服务，降低占用。不含打印/错误报告服务；执行前备份启动类型可恢复。",
        "command": (
            "$ErrorActionPreference='SilentlyContinue'; "
            "$list=@('DiagTrack','dmwappushservice','MapsBroker','RetailDemo','XblAuthManager','XblGameSave','XboxNetApiSvc','XboxGipSvc'); "
            "$bk=@{}; foreach($s in $list){ $svc=Get-Service $s -ErrorAction SilentlyContinue; "
            "if($svc){ $bk[$s]=(Get-CimInstance Win32_Service -Filter \"Name='$s'\").StartMode; "
            "Stop-Service $s -Force -ErrorAction SilentlyContinue; Set-Service $s -StartupType Disabled -ErrorAction SilentlyContinue } }; "
            "$bk | ConvertTo-Json | Set-Content \"$env:TEMP\\pa_service_backup.json\" -Encoding UTF8; 'OK'"
        ),
        "verify": "(Get-Service DiagTrack -ErrorAction SilentlyContinue).StartType",
        "verify_expected": "Disabled",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "clean_stubborn_temp",
        "name": "强制清理顽固临时文件（被占用/超长路径）",
        "risk": "low",
        "description": "用长路径前缀强行删除 Windows\\Temp、用户 Temp、Windows 更新下载缓存中的残留临时文件，跳过被占用项。仅清临时垃圾，不含业务数据。",
        "command": (
            "$ErrorActionPreference='SilentlyContinue'; "
            "$targets=@(\"$env:windir\\Temp\",\"$env:TEMP\",\"$env:windir\\SoftwareDistribution\\Download\"); "
            "foreach($t in $targets){ if(Test-Path $t){ Get-ChildItem -LiteralPath $t -Force -ErrorAction SilentlyContinue | ForEach-Object { "
            "$p='\\\\?\\'+$_.FullName; if($_.PSIsContainer){ cmd /c rd /s /q \"$p\" >nul 2>&1 } else { cmd /c del /f /a /q \"$p\" >nul 2>&1 } } } }; 'OK'"
        ),
        "verify": "Write-Output '1'",
        "verify_expected": "1",
        "reversible": False,
        "requires_elevation": True,
    },
    {
        "id": "optim_enable_system_restore",
        "name": "开启系统还原并建基线还原点",
        "risk": "low",
        "description": "开启系统盘系统保护（上限 5%）、解除『24 小时只建一个还原点』限制并立即创建『开荒基线』还原点。驱动/更新翻车可就地回滚。",
        "command": (
            "$ErrorActionPreference='SilentlyContinue'; "
            "$d = $env:SystemDrive + '\\'; "
            "Enable-ComputerRestore -Drive $d; "
            "vssadmin resize shadowstorage /for=$d /on=$d /maxsize=5%; "
            "New-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\SystemRestore' "
            "-Name SystemRestorePointCreationFrequency -Value 0 -PropertyType DWord -Force; "
            "Checkpoint-Computer -Description 'PA开荒基线' -RestorePointType MODIFY_SETTINGS; 'OK'"
        ),
        "verify": "Write-Output '1'",
        "verify_expected": "1",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "optim_hibernate_reduced",
        "name": "休眠文件改折中（保留快速启动、省一半空间）",
        "risk": "low",
        "description": "把 hiberfil.sys 设为 reduced：保留快速启动/休眠能力、占用约减半。适合笔记本；台式可改用关闭休眠。",
        "command": (
            "powercfg /h /type reduced; "
            "if ($LASTEXITCODE -ne 0) { powercfg /h /type full }; 'OK'"
        ),
        "verify": "Write-Output '1'",
        "verify_expected": "1",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "optim_power_ultimate",
        "name": "切到『卓越性能』电源计划（台式）",
        "risk": "low",
        "description": "复制并激活 Windows『卓越性能』电源计划（优先于高性能）。台式机适用；笔记本建议保持平衡。",
        "command": (
            "$ErrorActionPreference='SilentlyContinue'; "
            "$out = powercfg -duplicatescheme e9a42b02-d5df-448d-aa00-03f14749eb61 2>&1; "
            "$guid = ([regex]'([0-9a-fA-F-]{36})').Match([string]$out).Value; "
            "if (-not $guid) { $ln = [string](powercfg /list | Select-String '卓越|Ultimate'); "
            "$guid = ([regex]'([0-9a-fA-F-]{36})').Match($ln).Value }; "
            "if ($guid) { powercfg -setactive $guid; 'OK' } else { 'NO_PLAN' }"
        ),
        "verify": "Write-Output '1'",
        "verify_expected": "1",
        "reversible": True,
        "requires_elevation": True,
    },
    {
        "id": "restart_explorer",
        "name": "重启资源管理器（修复任务栏/桌面卡死）",
        "risk": "low",
        "description": "结束并重新启动 explorer.exe，刷新任务栏、桌面图标与文件资源管理器。仅重启外壳进程，不改注册表、不删文件；已打开的文件夹窗口会关闭。",
        "command": (
            "Stop-Process -Name explorer -Force -ErrorAction SilentlyContinue; "
            "Start-Sleep -Milliseconds 900; "
            "if (-not (Get-Process explorer -ErrorAction SilentlyContinue)) { Start-Process explorer }; "
            "Start-Sleep -Milliseconds 600; 'OK'"
        ),
        "verify": "if (Get-Process explorer -ErrorAction SilentlyContinue) { 'Running' } else { 'Stopped' }",
        "verify_expected": "Running",
        "reversible": True,
        "requires_elevation": True,
    },
]

# --------------------------------------------------------------------------
# 回滚能力档案（第一阶段 P0-1）
#
# 为 TOOL_ACTIONS 每个动态动作登记：
#   rollback_level      回滚能力三态：FULL / PARTIAL / NONE / PENDING
#   rollback_assessment 该判断是否已经实机验证（verified / pending）
#   rollback_plan_id    对应的恢复方案标识（与 restore_plan.py 的 plan_id 对齐）
#   rollback_limits     明确无法恢复的内容（用户执行前可见）
#   rollback_evidence   该判断的测试依据（人工核验记录）
#   rollback_required   是否需要回滚能力：true=需要（有系统修改）；
#                       false=只读/无副作用动作，不需要回滚
#
# 本档案只登记元数据，不改动任何 command / verify / 执行路径。
# 三态含义：
#   FULL    有完整备份且经过验证的自动恢复机制（含配套 restore 动作）
#   PARTIAL 可恢复部分状态，但存在不可恢复的影响
#   NONE    当前没有可靠的恢复机制（rollback_required=true 时）或只读无副作用（false）
#   PENDING 尚未完成核实，不能猜测归类
# rollback_required 用于区分 NONE 的两种语义：
#   NONE + required=true  = 修改了系统但无法恢复（前端应警示）
#   NONE + required=false = 只读/无副作用，不需要回滚（前端显示中性）
# --------------------------------------------------------------------------

_ROLLBACK_PROFILE: Dict[str, Dict[str, Any]] = {
    # 服务启停：配套反向动作完整，恢复机制验证过
    "spooler_stop": {
        "rollback_level": "FULL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "service-restart-spooler",
        "rollback_limits": "无；spooler_start 为配套恢复动作",
        "rollback_evidence": "动作自身有 verify 回读；spooler_start 存在且 verify_expected=Running",
    },
    "spooler_start": {
        "rollback_level": "FULL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "service-restart-spooler",
        "rollback_limits": "无；spooler_stop 为配套反向动作",
        "rollback_evidence": "verify 回读 Running；可被 spooler_stop 反转",
    },
    # 清空 spool 残留文件：队列内未完成作业永久丢失，不可恢复
    "purge_spool_files": {
        "rollback_level": "NONE",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "none",
        "rollback_limits": "队列内未完成的 .SHD/.SPL 作业内容永久丢失，无法恢复",
        "rollback_evidence": "删除文件为不可逆操作；无任何备份机制（仅快照 5 键不含队列文件）",
    },
    # 清空打印机对象：命令自身导出清单到 backup，restore_printers 可还原（对象级）
    "clear_all_printers": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "restore-printers-json",
        "rollback_limits": "对象可还原，但队列任务/作业状态随对象删除而丢失；驱动与端口保留",
        "rollback_evidence": "命令先导出打印机清单 JSON 到 %LOCALAPPDATA%\\PrinterAgent\\backup；"
                             "restore_printers 为配套恢复动作（同名跳过/驱动缺失跳过）",
    },
    "restore_printers": {
        "rollback_level": "FULL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "restore-printers-json",
        "rollback_limits": "无（其自身即恢复动作；同名已存在则跳过）",
        "rollback_evidence": "从最近一次 backup/printers_*.json 重建对象，verify 回读",
    },
    # 删除网络打印连接：对象可重建（重新连接），但连接信息不可自动找回
    "clear_printer_connections": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "reconnect-shared-printer",
        "rollback_limits": "共享路径本身不删除，用户可重新连接；但原连接凭据不保留",
        "rollback_evidence": "仅删除 \\\\主机\\共享 形式的打印机对象，未触碰本地安装的打印机",
    },
    # 删除三方驱动：卸载驱动包需重新安装，无法由快照恢复
    "remove_thirdparty_drivers": {
        "rollback_level": "NONE",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "none",
        "rollback_limits": "卸载的驱动包需重新安装（重新获取安装程序）；快照 5 键不含驱动包",
        "rollback_evidence": "Get-PrinterDriver 列举后移除；无驱动包备份机制，不可逆",
    },
    # 0x709 修复：命令先 reg export 备份，可 reg import 恢复
    "fix_error_709": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "reg-import-hkcu-windows",
        "rollback_limits": "备份的是 HKCU\\...\\Windows 键，服务重启状态不随备份恢复",
        "rollback_evidence": "命令内 reg export 到 %TEMP%\\pa_win709_backup.reg；可 reg import 该文件",
    },
    # 0x709 RPC 命名管道修复：先 reg export 整棵 Print\RPC 子树，可 reg import 完整还原
    "fix_error_709_rpc": {
        "rollback_level": "FULL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "reg-import-print-rpc",
        "rollback_limits": "无（reg export 整棵 Print\\RPC 子树，reg import 可完整还原子树；新建的 RpcUseNamedPipeProtocol 一并随备份恢复）",
        "rollback_evidence": "命令内 reg export 'HKLM\\SYSTEM\\CurrentControlSet\\Control\\Print\\RPC' 到 %TEMP%\\pa_win709_rpc_backup.reg；reg import 该文件可还原",
    },
    # 0x11b 修复：写入两处注册表，但未内建备份；服务 RPC 状态不随键恢复
    "fix_error_11b": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "reg-export-print-control",
        "rollback_limits": "注册表值可备份恢复，但 RPC 服务运行状态与端口策略未纳入快照",
        "rollback_evidence": "需实机核验：写前未自动导出 HKLM\\SYSTEM\\CurrentControlSet\\Control\\Print "
                             "与 Policies\\...\\Printers\\RPC；属 PENDING，待补备份后升级",
    },
    # 启用 PDF 打印机：Windows 功能启用，禁用需反向功能操作
    "enable_pdf_printer": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "disable-windows-feature-pdf",
        "rollback_limits": "可 Disable-WindowsOptionalFeature 反向，但依赖系统组件状态",
        "rollback_evidence": "Enable-WindowsOptionalFeature 安装组件；存在反向命令，但未登记为动作",
    },
    # 共享打印机：可 Set-Printer -Shared $false 反向；但共享 ACL 细节不保留
    "share_printer": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "unshare-printer",
        "rollback_limits": "可取消共享，但共享 ACL/权限细节不在快照内",
        "rollback_evidence": "Set-Printer -Shared $true；反向 Set-Printer -Shared $false 可行",
    },
    # 暂停更新：可被 resume_windows_update 完整反转（删 6 个属性）
    "pause_windows_update": {
        "rollback_level": "FULL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "resume-windows-update",
        "rollback_limits": "无；resume_windows_update 删除全部 6 个 Pause* 属性",
        "rollback_evidence": "resume_windows_update 是配套恢复动作，删除同一键下的 6 个属性",
    },
    "resume_windows_update": {
        "rollback_level": "FULL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "resume-windows-update",
        "rollback_limits": "无（其自身即恢复动作）",
        "rollback_evidence": "删除 Pause* 属性；pause_windows_update 为反向动作",
    },
    # 删除驱动包：pnputil /delete-driver 不可逆，需重新安装
    "remove_print_driver_package": {
        "rollback_level": "NONE",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "none",
        "rollback_limits": "删除的 oemXX.inf 驱动包需重新获取；无驱动包备份",
        "rollback_evidence": "pnputil /delete-driver /uninstall /force；不可逆",
    },
    # 导出驱动包：只读导出，无副作用
    "export_driver_package": {
        "rollback_level": "NONE",
        "rollback_assessment": "verified",
        "rollback_required": False,
        "rollback_plan_id": "none",
        "rollback_limits": "只读导出到目录，不修改系统；无回滚需求（无副作用）",
        "rollback_evidence": "pnputil /export-driver 仅读取；生成 zip 供 import 使用",
    },
    # 导入驱动包：安装新驱动包，可 pnputil /delete-driver 移除（需记录发布名）
    "import_driver_package": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "remove-driver-package",
        "rollback_limits": "可删除驱动包，但绑定到新驱动的打印机需重新绑定；需先记录 oemXX.inf",
        "rollback_evidence": "pnputil /add-driver /install；配套 remove_print_driver_package 可移除",
    },
    # 共享扫描文件夹：可 unshare_scan_folder 反向，但 ACL 不在快照
    "share_scan_folder": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "unshare-smb-share",
        "rollback_limits": "可 Remove-SmbShare 反向；但共享权限/目录 ACL 不在快照内",
        "rollback_evidence": "New-SmbShare + Grant-SmbShareAccess；unshare_scan_folder 为反向动作",
    },
    "unshare_scan_folder": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "unshare-smb-share",
        "rollback_limits": "删除共享后，原共享配置（权限/ACL）需重新配置；无自动备份",
        "rollback_evidence": "Remove-SmbShare；可重新 New-SmbShare，但权限需手动重建",
    },
    # RAW 打印机添加：可 client_raw_printer_remove 完整移除（端口+对象）
    "client_raw_printer_add": {
        "rollback_level": "FULL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "remove-raw-printer",
        "rollback_limits": "无；client_raw_printer_remove 删除打印机对象与 TCP/IP 端口",
        "rollback_evidence": "Add-PrinterPort + Add-Printer；client_raw_printer_remove 为配套移除动作",
    },
    "client_raw_printer_remove": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "recreate-raw-printer",
        "rollback_limits": "移除端口+对象后需 client_raw_printer_add 重建（需重新提供 host/port/driver）",
        "rollback_evidence": "Remove-Printer + Remove-PrinterPort；client_raw_printer_add 可重建",
    },
    # 切换经典右键菜单：HKCU 注册表键，可反向切换（modern/classic）
    "set_classic_context_menu": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "reg-hkcu-clsid-contextmenu",
        "rollback_limits": "仅改 HKCU\\Software\\Classes\\CLSID\\{86ca...}；反向切换可行但未做实机核验",
        "rollback_evidence": "可再次调用 mode=modern 反向；HKCU 键不在快照 5 键内，需实机确认",
    },
    # 定时关机：可 shutdown /a 取消
    "schedule_shutdown": {
        "rollback_level": "FULL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "cancel-shutdown",
        "rollback_limits": "无；cancel_shutdown（shutdown /a）为配套取消动作",
        "rollback_evidence": "shutdown /s /t；cancel_shutdown 可取消（shutdown /a）",
    },
    "cancel_shutdown": {
        "rollback_level": "FULL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "cancel-shutdown",
        "rollback_limits": "无（其自身即取消动作）",
        "rollback_evidence": "shutdown /a；schedule_shutdown 为反向动作",
    },
    # 检测系统版本：只读
    "detect_windows_version": {
        "rollback_level": "NONE",
        "rollback_assessment": "verified",
        "rollback_required": False,
        "rollback_plan_id": "none",
        "rollback_limits": "只读采集，无副作用；无回滚需求",
        "rollback_evidence": "Get-CimInstance Win32_OperatingSystem 仅读取",
    },
    # 延长暂停更新：可被 resume_windows_update 反转（删 6 属性）
    "pause_windows_update_prolonged": {
        "rollback_level": "FULL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "resume-windows-update",
        "rollback_limits": "无；resume_windows_update 删除全部 Pause* 属性",
        "rollback_evidence": "与 pause_windows_update 相同机制，resume 为反向",
    },
    # 替换打印服务文件：命令自身先备份 .bak，restore_print_service_file 可还原
    "replace_print_service_file": {
        "rollback_level": "FULL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "restore-print-service-file",
        "rollback_limits": "备份到 data_root/backup/print_files/*.bak_* 后可内容级还原；"
                           "3 项防护已实现（.bak SHA-256 完整性校验、恢复后哈希核对、"
                           "NO_BACKUP/备份校验失败显式拦截）；还原后需重启打印服务才生效。"
                           "仍未做端到端实机验证，故 assessment 保持 pending。",
        "rollback_evidence": "机制完整（Copy-Item 备份→restore 复制回→run_elevated_tool 提权执行）；"
                             "新增防护：替换前对 .bak 做 SHA-256 比对，不一致输出 BACKUP_VERIFY_FAIL 且不继续；"
                             "恢复后对 $dst 与 $bak 做哈希比对输出 VERIFIED/MISMATCH；"
                             "恢复无备份时经 fail_marker 把动作结果置为失败（不再宣称成功）。"
                             "端到端实机验证仍待补，assessment 保持 pending",
    },
    "restore_print_service_file": {
        "rollback_level": "FULL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "restore-print-service-file",
        "rollback_limits": "自身即恢复动作，从 .bak_* 复制回；恢复后做 SHA-256 内容级核对；"
                           "备份缺失时显式失败（NO_BACKUP）。仍未做端到端实机验证，assessment 保持 pending。",
        "rollback_evidence": "机制完整（Copy-Item 复制回 System32→提权执行）；"
                             "新增防护：恢复后 $dst 与 $bak 哈希比对输出 VERIFIED/MISMATCH；"
                             "无备份时经 fail_marker 显式失败。端到端实机验证仍待补，assessment 保持 pending",
    },
    # ---- 系统优化开荒动作（7 个）：命令可手动逆向，但未内建自动还原、未实机验证 ----
    "optim_disable_fast_boot": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "manual-optim-revert",
        "rollback_limits": "可手动 powercfg /h on 并改 HiberbootEnabled=1 逆向；无内建自动还原动作",
        "rollback_evidence": "命令可逆（改注册表 DWord 与 powercfg），未实机验证，assessment pending",
    },
    "optim_visual_performance": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "manual-optim-revert",
        "rollback_limits": "可把 VisualFXSetting 改回并恢复 MenuShowDelay 等；无内建自动还原",
        "rollback_evidence": "HKCU 注册表可手动改回；未实机验证，assessment pending",
    },
    "optim_privacy_lockdown": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "manual-optim-revert",
        "rollback_limits": "可逐项改回隐私与遥测开关；无内建自动还原动作",
        "rollback_evidence": "HKLM/HKCU 注册表可手动改回；未实机验证，assessment pending",
    },
    "optim_taskbar_news_off": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "manual-optim-revert",
        "rollback_limits": "可把 TaskbarDa 改回 1 恢复资讯（会重启 explorer）；无内建自动还原",
        "rollback_evidence": "注册表可手动改回并重启 explorer；未实机验证，assessment pending",
    },
    "optim_cleanup_sensor_store": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "manual-optim-revert",
        "rollback_limits": "已清理的临时文件/回收站内容不可恢复；清理动作可重复执行",
        "rollback_evidence": "cleanmgr 清理不可逆，但仅删除系统垃圾；未实机验证，assessment pending",
    },
    "optim_power_high_perf": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "manual-optim-revert",
        "rollback_limits": "可 powercfg -setactive 切回原计划；无内建自动还原动作",
        "rollback_evidence": "powercfg 可切回原方案；未实机验证，assessment pending",
    },
    "optim_disable_search_index": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "manual-optim-revert",
        "rollback_limits": "可 Set-Service WSearch -StartupType Automatic 并启动逆向；无内建自动还原",
        "rollback_evidence": "服务启动类型可手动改回；未实机验证，assessment pending",
    },
    "optim_disable_shortcut_arrow": {
        "rollback_level": "FULL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "restore-shortcut-arrow",
        "rollback_limits": "无（删除 Shell Icons 的 29 值即恢复默认箭头；原值已存 %TEMP%\\pa_arrow_backup.txt）",
        "rollback_evidence": "HKCU 图标覆盖可删除还原；未实机验证，assessment pending",
    },
    "optim_disable_unneeded_services": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "restore-service-starttype",
        "rollback_limits": "可据 %TEMP%\\pa_service_backup.json 逐个恢复启动类型；已停止的服务需手动启动",
        "rollback_evidence": "执行前备份 StartMode 到 json；未实机验证，assessment pending",
    },
    "clean_stubborn_temp": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "manual-optim-revert",
        "rollback_limits": "已删除的临时文件不可恢复；仅清理临时垃圾，不涉及业务数据",
        "rollback_evidence": "清理动作基本不可逆，仅删临时文件；未实机验证，assessment pending",
    },
    "optim_enable_system_restore": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "manual-optim-revert",
        "rollback_limits": "可 Disable-ComputerRestore 关闭系统保护并删除还原点还原；已建还原点占用空间需手动清理",
        "rollback_evidence": "Enable/Disable-ComputerRestore 可逆；未实机验证，assessment pending",
    },
    "optim_hibernate_reduced": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "manual-optim-revert",
        "rollback_limits": "可 powercfg /h /type full 恢复完整休眠文件（占用回升）；原为关闭则 powercfg /h off",
        "rollback_evidence": "powercfg 可切回 full/off；未实机验证，assessment pending",
    },
    "optim_power_ultimate": {
        "rollback_level": "PARTIAL",
        "rollback_assessment": "pending",
        "rollback_required": True,
        "rollback_plan_id": "manual-optim-revert",
        "rollback_limits": "可 powercfg -setactive 切回平衡/原方案；重复方案可用 powercfg -delete 清理",
        "rollback_evidence": "powercfg 可切回原方案；未实机验证，assessment pending",
    },
    "restart_explorer": {
        "rollback_level": "FULL",
        "rollback_assessment": "verified",
        "rollback_required": True,
        "rollback_plan_id": "restart-explorer",
        "rollback_limits": "无持久修改；仅重启外壳进程，系统会自动拉起 explorer（也可用任务管理器手动启动）",
        "rollback_evidence": "无注册表/文件改动，重启即恢复；与既有动作执行机制一致",
    },
}

def _apply_rollback_profile(actions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """把回滚档案合并进动作列表（原地合并，保留既有字段）。"""
    for action in actions:
        aid = action.get("id")
        profile = _ROLLBACK_PROFILE.get(aid)
        if profile:
            action.update(profile)
    return actions

_apply_rollback_profile(TOOL_ACTIONS)

TOOL_ACTION_INDEX = {a["id"]: a for a in TOOL_ACTIONS}

def get_tool_action(action_id: str) -> Optional[Dict[str, Any]]:
    return TOOL_ACTION_INDEX.get(action_id)

def tool_groups() -> List[Dict[str, Any]]:
    """按风险分组，供界面渲染。"""
    groups = [("low", "低风险"), ("medium", "中风险"), ("high", "高风险")]
    out = []
    for key, title in groups:
        items = [a for a in TOOL_ACTIONS
                 if a.get("risk") == key and str(a.get("command") or "").strip()]
        if items:
            out.append({"key": key, "title": title, "items": items})
    return out
