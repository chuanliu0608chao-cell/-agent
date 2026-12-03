# -*- coding: utf-8 -*-

from typing import Dict, List, Any, Optional



SAFE_ACTIONS: List[Dict[str, Any]] = [

    {

        "id": "restart_spooler",

        "name": "重启 Print Spooler 服务",

        "risk": "low",

        "description": "停止并重新启动打印后台处理程序服务",

        "command": "Restart-Service Spooler -Force",

        "verify": "(Get-Service Spooler).Status",

        "verify_expected": "Running",

        "reversible": True,

        "requires_elevation": True,

    },

    {

        "id": "clear_queue",

        "name": "清空打印队列",

        "risk": "low",

        "description": "删除所有卡住的打印作业",

        "command": "Get-PrintJob -ErrorAction SilentlyContinue | Remove-PrintJob -ErrorAction SilentlyContinue",

        "verify": "@(Get-PrintJob -ErrorAction SilentlyContinue).Count",

        "verify_expected": "0",

        "reversible": False,

        "requires_elevation": True,

    },

    {

        "id": "clear_queue_and_restart",

        "name": "清队列 + 重启 Spooler",

        "risk": "low",

        "description": "先清空作业再重启 Spooler",

        "command": "Get-PrintJob -ErrorAction SilentlyContinue | Remove-PrintJob -ErrorAction SilentlyContinue; Restart-Service Spooler -Force",

        "verify": "(Get-Service Spooler).Status",

        "verify_expected": "Running",

        "reversible": True,

        "requires_elevation": True,

    },

    {

        "id": "enable_discovery",

        "name": "启动网络发现服务",

        "risk": "low",

        "description": "启动发现相关服务",

        "command": "Set-Service FDResPub,fdPHost,SSDPSRV,upnphost -StartupType Manual -ErrorAction SilentlyContinue; Start-Service FDResPub,fdPHost,SSDPSRV,upnphost -ErrorAction SilentlyContinue",

        "verify": "@(Get-Service FDResPub,fdPHost,SSDPSRV,upnphost | Where-Object {$_.Status -eq 'Running'}).Count",

        "verify_expected": "4",

        "reversible": True,

        "requires_elevation": True,

    },

    {

        "id": "disable_insecure_guest",

        "name": "恢复：禁止不安全的来宾登录",

        "risk": "low",

        "description": "把客户端来宾登录改回关闭（AllowInsecureGuestAuth=0），恢复默认安全基线。",

        "command": (

            "Set-SmbClientConfiguration -EnableInsecureGuestLogons $false -Force -ErrorAction SilentlyContinue; "

            "$p = 'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\LanmanWorkstation\\Parameters'; "

            "New-Item -Path $p -Force | Out-Null; "

            "Set-ItemProperty -Path $p -Name AllowInsecureGuestAuth -Value 0 -Type DWord -Force; "

            "Restart-Service LanmanWorkstation -Force -ErrorAction SilentlyContinue; "

            "(Get-ItemProperty -Path $p -Name AllowInsecureGuestAuth -ErrorAction SilentlyContinue).AllowInsecureGuestAuth"

        ),

        "verify": ("(Get-ItemProperty -Path "

                   "'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\LanmanWorkstation\\Parameters' "

                   "-Name AllowInsecureGuestAuth -ErrorAction SilentlyContinue).AllowInsecureGuestAuth"),

        "verify_expected": "0",

        "reversible": True,

        "requires_elevation": True,

    },

    {

        "id": "enable_firewall_rules",

        "name": "启用文件和打印机共享防火墙规则",

        "risk": "low",

        "description": "启用共享组内规则；同时匹配中文与英文组名，兼容不同语言系统",

        "command": (

            "$groups = @('文件和打印机共享','File and Printer Sharing'); "

            "foreach ($g in $groups) { Get-NetFirewallRule -DisplayGroup $g -ErrorAction SilentlyContinue | "

            "Enable-NetFirewallRule -ErrorAction SilentlyContinue }"

        ),

        "verify": (

            "$groups = @('文件和打印机共享','File and Printer Sharing'); "

            "$n = 0; foreach ($g in $groups) { $n += @(Get-NetFirewallRule -DisplayGroup $g "

            "-ErrorAction SilentlyContinue | Where-Object {$_.Enabled -eq 'True'}).Count }; $n"

        ),

        "verify_expected_min": "1",

        "reversible": True,

        "requires_elevation": True,

    },

    {

        "id": "set_network_private",

        "name": "网络改为专用",

        "risk": "low",

        "description": "网络配置改为 Private",

        "command": "Get-NetConnectionProfile -ErrorAction SilentlyContinue | Set-NetConnectionProfile -NetworkCategory Private -ErrorAction SilentlyContinue",

        "verify": (

            "$c = (Get-NetConnectionProfile -ErrorAction SilentlyContinue | Select-Object -First 1).NetworkCategory; "

            "if ($c -eq 'Private' -or $c -eq 1 -or $c -eq '专用') { 'Private' } else { [string]$c }"

        ),

        "verify_expected": "Private",

        "reversible": True,

        "requires_elevation": True,

    },

    {

        "id": "sync_time",

        "name": "同步系统时间（NTP）",

        "risk": "low",

        "description": "启动 Windows Time 服务并强制向时间源同步；用于修复时间偏差导致的证书/共享/更新异常",

        "command": (

            "Set-Service W32Time -StartupType Automatic -ErrorAction SilentlyContinue; "

            "Start-Service W32Time -ErrorAction SilentlyContinue; "

            "w32tm /resync /force 2>&1 | Out-Null; "

            "(Get-Service W32Time -ErrorAction SilentlyContinue).Status"

        ),

        "verify": "(Get-Service W32Time -ErrorAction SilentlyContinue).Status",

        "verify_expected": "Running",

        "reversible": True,

        "requires_elevation": True,

    },

    {

        "id": "restart_time_service",

        "name": "重启 Windows Time 服务",

        "risk": "low",

        "description": "重启 W32Time 服务并设为自动启动，恢复时间同步基础服务",

        "command": (

            "Set-Service W32Time -StartupType Automatic -ErrorAction SilentlyContinue; "

            "Restart-Service W32Time -Force -ErrorAction SilentlyContinue; "

            "(Get-Service W32Time -ErrorAction SilentlyContinue).Status"

        ),

        "verify": "(Get-Service W32Time -ErrorAction SilentlyContinue).Status",

        "verify_expected": "Running",

        "reversible": True,

        "requires_elevation": True,

    },

    {

        "id": "restart_network_base_services",

        "name": "重启网络基础服务（DHCP/DNS/NLA）",

        "risk": "low",

        "description": "重启 Dhcp、Dnscache、NlaSvc；可能短暂影响网络解析与位置识别",

        "command": (

            "$svcs = @('Dhcp','Dnscache','NlaSvc'); "

            "foreach ($s in $svcs) { Set-Service $s -StartupType Automatic -ErrorAction SilentlyContinue }; "

            "foreach ($s in $svcs) { Restart-Service $s -Force -ErrorAction SilentlyContinue }; "

            "@(Get-Service $svcs -ErrorAction SilentlyContinue | Where-Object {$_.Status -eq 'Running'}).Count"

        ),

        "verify": "@(Get-Service Dhcp,Dnscache,NlaSvc -ErrorAction SilentlyContinue | Where-Object {$_.Status -eq 'Running'}).Count",

        "verify_expected_min": "1",

        "reversible": True,

        "requires_elevation": True,

    },

]



MEDIUM_ACTIONS: List[Dict[str, Any]] = [

    {

        "id": "clear_ghost_connections",

        "name": "清除 HKCU 残留打印机连接",

        "risk": "medium",

        "description": "删除 HKCU\\Printers\\Connections 残留",

        "command": "Remove-Item 'HKCU:\\Printers\\Connections\\*' -Recurse -Force -ErrorAction SilentlyContinue",

        "verify": "@(Get-ChildItem 'HKCU:\\Printers\\Connections' -ErrorAction SilentlyContinue).Count",

        "verify_expected": "0",

        "reversible": False,

        "requires_elevation": False,

    },

    {

        "id": "lan_share_full_fix",

        "name": "局域网共享一键修复",

        "risk": "medium",

        "description": (

            "一次性把共享链路拉通：LanmanServer/LanmanWorkstation 设为自动并启动，"

            "网络发现相关服务启动，当前网络改为专用，启用「网络发现」「文件和打印机共享」防火墙规则。"

        ),

        "command": (

            "Set-Service LanmanServer,LanmanWorkstation -StartupType Automatic -ErrorAction SilentlyContinue; "

            "Start-Service LanmanServer,LanmanWorkstation -ErrorAction SilentlyContinue; "

            "Set-Service FDResPub,fdPHost,SSDPSRV,upnphost -StartupType Manual -ErrorAction SilentlyContinue; "

            "Start-Service FDResPub,fdPHost,SSDPSRV,upnphost -ErrorAction SilentlyContinue; "

            "Get-NetConnectionProfile -ErrorAction SilentlyContinue | Set-NetConnectionProfile -NetworkCategory Private -ErrorAction SilentlyContinue; "

            "foreach ($g in @('文件和打印机共享','File and Printer Sharing')) { "

            "Get-NetFirewallRule -DisplayGroup $g -ErrorAction SilentlyContinue | Enable-NetFirewallRule -ErrorAction SilentlyContinue }; "

            "foreach ($g in @('网络发现','Network Discovery')) { "

            "Get-NetFirewallRule -DisplayGroup $g -ErrorAction SilentlyContinue | Enable-NetFirewallRule -ErrorAction SilentlyContinue }"

        ),

        "verify": "@(Get-Service LanmanServer,LanmanWorkstation | Where-Object {$_.Status -eq 'Running'}).Count",

        "verify_expected_min": "1",

        "reversible": True,

        "requires_elevation": True,

    },

    {

        "id": "allow_insecure_guest",

        "name": "允许不安全的来宾登录（仅客户端）",

        "risk": "medium",

        "description": (

            "用于对方共享是无密码/来宾模式、报 0x800704f8 且无法在主机端加账号的情况。"

            "会同时设置 SMB 客户端来宾登录与 AllowInsecureGuestAuth，并重启工作站服务。"

        ),

        "command": (

            "Set-SmbClientConfiguration -EnableInsecureGuestLogons $true -Force -ErrorAction SilentlyContinue; "

            "$p = 'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\LanmanWorkstation\\Parameters'; "

            "New-Item -Path $p -Force | Out-Null; "

            "Set-ItemProperty -Path $p -Name AllowInsecureGuestAuth -Value 1 -Type DWord -Force; "

            "Restart-Service LanmanWorkstation -Force -ErrorAction SilentlyContinue; "

            "(Get-ItemProperty -Path $p -Name AllowInsecureGuestAuth -ErrorAction SilentlyContinue).AllowInsecureGuestAuth"

        ),

        "verify": ("(Get-ItemProperty -Path "

                   "'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\LanmanWorkstation\\Parameters' "

                   "-Name AllowInsecureGuestAuth -ErrorAction SilentlyContinue).AllowInsecureGuestAuth"),

        "verify_expected": "1",

        "reversible": True,

        "requires_elevation": True,

        "security_impact": "允许连接无密码共享，会降低对伪造共享/中间人攻击的防护；仅在可信内网、确认设备无法提供账号时临时使用，事后可执行恢复动作",

    },

    {

        "id": "restart_update_services",

        "name": "重启 Windows 更新相关服务",

        "risk": "medium",

        "description": "重启 wuauserv、BITS、CryptSvc、msiserver；会中断正在进行的更新/安装任务，执行前自动快照",

        "command": (

            "$svcs = @('wuauserv','BITS','CryptSvc','msiserver'); "

            "foreach ($s in $svcs) { Set-Service $s -StartupType Manual -ErrorAction SilentlyContinue }; "

            "foreach ($s in $svcs) { Restart-Service $s -Force -ErrorAction SilentlyContinue }; "

            "@(Get-Service $svcs -ErrorAction SilentlyContinue | Where-Object {$_.Status -eq 'Running'}).Count"

        ),

        "verify": "@(Get-Service wuauserv,BITS,CryptSvc,msiserver -ErrorAction SilentlyContinue | Where-Object {$_.Status -eq 'Running'}).Count",

        "verify_expected_min": "2",

        "reversible": True,

        "requires_elevation": True,

        "security_impact": "会中断当前更新/安装流程；通常可恢复，但建议在空闲时执行",

    },

    {

        "id": "reset_windows_update_components",

        "name": "重置 Windows 更新组件缓存",

        "risk": "medium",

        "description": "停止更新相关服务，重命名 SoftwareDistribution 与 Catroot2 后重启服务；用于修复更新卡住/组件损坏。执行前自动快照。",

        "command": (

            "$svcs = @('wuauserv','BITS','CryptSvc','msiserver'); "

            "foreach ($s in $svcs) { Stop-Service $s -Force -ErrorAction SilentlyContinue }; "

            "Start-Sleep -Milliseconds 800; "

            "$sd = Join-Path $env:SystemRoot 'SoftwareDistribution'; "

            "$cr = Join-Path $env:SystemRoot 'System32\\catroot2'; "

            "$ts = Get-Date -Format 'yyyyMMdd_HHmmss'; "

            "if (Test-Path $sd) { Rename-Item $sd ($sd + '.bak_' + $ts) -Force -ErrorAction SilentlyContinue }; "

            "if (Test-Path $cr) { Rename-Item $cr ($cr + '.bak_' + $ts) -Force -ErrorAction SilentlyContinue }; "

            "foreach ($s in $svcs) { Start-Service $s -ErrorAction SilentlyContinue }; "

            "$ok = 0; if (-not (Test-Path $sd)) { $ok++ }; if (-not (Test-Path $cr)) { $ok++ }; $ok"

        ),

        "verify": (

            "$sd = Join-Path $env:SystemRoot 'SoftwareDistribution'; "

            "$cr = Join-Path $env:SystemRoot 'System32\\catroot2'; "

            "$ok = 0; if (Test-Path $sd) { $ok++ }; if (Test-Path $cr) { $ok++ }; $ok"

        ),

        "verify_expected_min": "1",

        "reversible": False,

        "requires_elevation": True,

"security_impact": "会清空更新下载缓存与签名目录，Windows 将重建；历史更新记录可能变化，首次检查更新可能较慢",

        "reversible": False,

        "requires_elevation": True,

    },

    {

        "id": "restore_lan_auth_default",

        "name": "还原主机端共享安全基线",

        "risk": "medium",

        "description": (
            "读取最近一次 lan_auth_*.json 快照，把 restrictanonymous / limitblankpassworduse / forceguest "
            "逐项写回原值（原本不存在的值直接删除），按快照恢复 Guest 启用状态，"
            "并删除 enable_lan_guest_access 创建的 PA-SMB-* 入站规则。"
        ),

        "command": (
            "$bk = Join-Path $env:LOCALAPPDATA 'PrinterAgent\\backup'; "
            "$f = Get-ChildItem $bk -Filter 'lan_auth_*.json' -ErrorAction SilentlyContinue | "
            "Sort-Object LastWriteTime -Descending | Select-Object -First 1; "
            "if (-not $f) { 'NO_BACKUP' } else { "
            "$s = Get-Content $f.FullName -Raw -Encoding UTF8 | ConvertFrom-Json; "
            "$lsa = 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Lsa'; "
            "foreach ($k in @('restrictanonymous', 'limitblankpassworduse', 'forceguest')) { "
            "$want = $s.$k; "
            "if ($null -eq $want) { Remove-ItemProperty -Path $lsa -Name $k -ErrorAction SilentlyContinue } "
            "else { Set-ItemProperty -Path $lsa -Name $k -Value ([int]$want) -Type DWord -Force } }; "
            "if ($s.guest_disabled -eq $true) { net user Guest /active:no | Out-Null } "
            "elseif ($s.guest_disabled -eq $false) { net user Guest /active:yes | Out-Null }; "
            "Get-NetFirewallRule -DisplayName 'PA-SMB-*' -ErrorAction SilentlyContinue | "
            "Remove-NetFirewallRule -ErrorAction SilentlyContinue; "
            "'RESTORED_FROM=' + $f.Name }"
        ),

        "verify": (
            "$bk = Join-Path $env:LOCALAPPDATA 'PrinterAgent\\backup'; "
            "$f = Get-ChildItem $bk -Filter 'lan_auth_*.json' -ErrorAction SilentlyContinue | "
            "Sort-Object LastWriteTime -Descending | Select-Object -First 1; "
            "$ok = 0; "
            "if ($f) { "
            "$s = Get-Content $f.FullName -Raw -Encoding UTF8 | ConvertFrom-Json; "
            "$lsa = 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Lsa'; "
            "foreach ($k in @('restrictanonymous', 'limitblankpassworduse', 'forceguest')) { "
            "$cur = (Get-ItemProperty -Path $lsa -Name $k -ErrorAction SilentlyContinue).$k; "
            "$want = $s.$k; "
            "if ($null -eq $want) { if ($null -eq $cur) { $ok++ } } "
            "elseif ($null -ne $cur -and [int]$cur -eq [int]$want) { $ok++ } } }; "
            "if (@(Get-NetFirewallRule -DisplayName 'PA-SMB-*' -ErrorAction SilentlyContinue).Count -eq 0) { $ok++ }; "
            "$ok"
        ),

        "verify_expected_min": "4",

        "reversible": True,

        "requires_elevation": True,

        "security_impact": "恢复注册表原值并删除临时放行的入站规则，把主机安全基线拉回排障前状态",

        "note": "快照不存在时返回 NO_BACKUP，不做任何假设性还原",

    },

]



HIGH_ACTIONS: List[Dict[str, Any]] = [

    {

        "id": "set_rpc_auth_level",

        "name": "调整 RPC 认证等级（修复 0x11b）",

        "risk": "high",

        "description": (
            "同时写「实际生效点」SYSTEM\\CurrentControlSet\\Control\\Print 与「策略优先点」"
            "SOFTWARE\\Policies\\Microsoft\\Windows NT\\Printers\\RPC，两处都为 0 才算成功。"
        ),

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

        "security_impact": "降低 RPC 认证要求，仅建议临时使用",

        "reversible": True,

        "requires_elevation": True,

    },

    {

        "id": "fix_point_and_print_policy",

        "name": "放宽 Point-and-Print 驱动安装限制",

        "risk": "high",

        "description": (
            "一次写入 Point-and-Print 四个策略值：RestrictDriverInstallationToAdministrators=0、"
            "NoWarningNoElevationOnInstall=1、NoWarningNoElevationOnUpdate=1、TrustedServers 清空，"
            "处理 0x00000006 / 0x00000bc4 / 0x00000709 等 PnP 提权拦截；"
            "写入前先把该策略键导出到 %TEMP%\\pa_pointandprint_backup.reg。"
        ),

        "command": (
            "$p = 'HKLM:\\Software\\Policies\\Microsoft\\Windows NT\\Printers\\PointAndPrint'; "
            "New-Item -Path $p -Force | Out-Null; "
            "reg export \"HKLM\\Software\\Policies\\Microsoft\\Windows NT\\Printers\\PointAndPrint\" "
            "\"$env:TEMP\\pa_pointandprint_backup.reg\" /y | Out-Null; "
            "Set-ItemProperty -Path $p -Name RestrictDriverInstallationToAdministrators -Value 0 -Type DWord -Force; "
            "Set-ItemProperty -Path $p -Name NoWarningNoElevationOnInstall -Value 1 -Type DWord -Force; "
            "Set-ItemProperty -Path $p -Name NoWarningNoElevationOnUpdate -Value 1 -Type DWord -Force; "
            "Set-ItemProperty -Path $p -Name TrustedServers -Value '' -Type String -Force; "
            "$ok = 0; "
            "if ((Get-ItemProperty -Path $p -Name RestrictDriverInstallationToAdministrators -ErrorAction SilentlyContinue).RestrictDriverInstallationToAdministrators -eq 0) { $ok++ }; "
            "if ((Get-ItemProperty -Path $p -Name NoWarningNoElevationOnInstall -ErrorAction SilentlyContinue).NoWarningNoElevationOnInstall -eq 1) { $ok++ }; "
            "if ((Get-ItemProperty -Path $p -Name NoWarningNoElevationOnUpdate -ErrorAction SilentlyContinue).NoWarningNoElevationOnUpdate -eq 1) { $ok++ }; "
            "if ($null -ne (Get-ItemProperty -Path $p -Name TrustedServers -ErrorAction SilentlyContinue).TrustedServers) { $ok++ }; "
            "$ok"
        ),

        "verify": (
            "$p = 'HKLM:\\Software\\Policies\\Microsoft\\Windows NT\\Printers\\PointAndPrint'; $ok = 0; "
            "if ((Get-ItemProperty -Path $p -Name RestrictDriverInstallationToAdministrators -ErrorAction SilentlyContinue).RestrictDriverInstallationToAdministrators -eq 0) { $ok++ }; "
            "if ((Get-ItemProperty -Path $p -Name NoWarningNoElevationOnInstall -ErrorAction SilentlyContinue).NoWarningNoElevationOnInstall -eq 1) { $ok++ }; "
            "if ((Get-ItemProperty -Path $p -Name NoWarningNoElevationOnUpdate -ErrorAction SilentlyContinue).NoWarningNoElevationOnUpdate -eq 1) { $ok++ }; "
            "if ($null -ne (Get-ItemProperty -Path $p -Name TrustedServers -ErrorAction SilentlyContinue).TrustedServers) { $ok++ }; "
            "$ok"
        ),

        "verify_expected_min": "4",

        "reversible": True,

        "requires_elevation": True,

        "security_impact": (
            "放宽 Point-and-Print 驱动安装提权限制，任何用户可触发驱动安装，扩大 PrintNightmare 类攻击面；"
            "仅临时排障使用，恢复：reg import %TEMP%\\pa_pointandprint_backup.reg"
        ),

        "note": "备份路径：%TEMP%\\pa_pointandprint_backup.reg",

    },

    {

        "id": "recreate_spooler_service",

        "name": "重建 Print Spooler 服务项",

        "risk": "high",

        "description": (
            "Spooler 服务被优化/清理软件删除（Get-Service 查不到）时，按系统自带 spoolsv.exe 重建服务项，"
            "设置依赖 RPCSS 并启动；服务已存在时只做启动与自启修复。"
        ),

        "command": (
            "$svc = Get-Service Spooler -ErrorAction SilentlyContinue; "
            "$bin = Join-Path $env:SystemRoot 'System32\\spoolsv.exe'; "
            "if ($svc) { "
            "Set-Service Spooler -StartupType Automatic -ErrorAction SilentlyContinue; "
            "Start-Service Spooler -ErrorAction SilentlyContinue "
            "} elseif (Test-Path $bin) { "
            "New-Service -Name Spooler -BinaryPathName $bin -DisplayName 'Print Spooler' "
            "-StartupType Automatic -ErrorAction SilentlyContinue | Out-Null; "
            "if (-not (Get-Service Spooler -ErrorAction SilentlyContinue)) { "
            "sc.exe create Spooler binPath= \"$env:SystemRoot\\System32\\spoolsv.exe\" "
            "start= auto DisplayName= \"Print Spooler\" | Out-Null }; "
            "sc.exe config Spooler depend= RPCSS | Out-Null; "
            "Start-Service Spooler -ErrorAction SilentlyContinue "
            "} else { 'BINARY_MISSING' }; "
            "(Get-Service Spooler -ErrorAction SilentlyContinue).Status"
        ),

        "verify": "(Get-Service Spooler -ErrorAction SilentlyContinue).Status",

        "verify_expected": "Running",

        "reversible": True,

        "requires_elevation": True,

        "security_impact": (
            "重建服务注册项，binPath 固定指向系统 spoolsv.exe 并回读状态；"
            "撤销需 sc.exe delete Spooler（撤销后无法打印）"
        ),

        "note": "仅在服务项确实缺失时执行；spoolsv.exe 缺失时返回 BINARY_MISSING，需先修复系统文件",

    },

    {

        "id": "enable_lan_guest_access",

        "name": "主机端开放来宾共享（降低安全基线）",

        "risk": "high",

        "description": (
            "按「仅来宾-本地用户以来宾身份验证」模式放开本机共享：restrictanonymous=0、"
            "limitblankpassworduse=0、forceguest=1、启用 Guest，并新增 4 条仅放行本地子网的"
            "SMB 入站规则（PA-SMB-445/139/137/138）。执行前把四个原值导出到 "
            "%LOCALAPPDATA%\\PrinterAgent\\backup\\lan_auth_*.json，供 restore_lan_auth_default 逐项写回。"
        ),

        "command": (
            "$bk = Join-Path $env:LOCALAPPDATA 'PrinterAgent\\backup'; "
            "New-Item -ItemType Directory -Force -Path $bk | Out-Null; "
            "$lsa = 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Lsa'; "
            "$g = Get-CimInstance Win32_UserAccount -Filter \"Name='Guest' AND LocalAccount=True\" "
            "-ErrorAction SilentlyContinue; "
            "$disabled = $null; if ($g) { $disabled = [bool]$g.Disabled }; "
            "$snap = [ordered]@{ "
            "restrictanonymous = (Get-ItemProperty -Path $lsa -Name restrictanonymous -ErrorAction SilentlyContinue).restrictanonymous; "
            "limitblankpassworduse = (Get-ItemProperty -Path $lsa -Name limitblankpassworduse -ErrorAction SilentlyContinue).limitblankpassworduse; "
            "forceguest = (Get-ItemProperty -Path $lsa -Name forceguest -ErrorAction SilentlyContinue).forceguest; "
            "guest_disabled = $disabled }; "
            "$f = Join-Path $bk ('lan_auth_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.json'); "
            "$snap | ConvertTo-Json -Compress | Set-Content -Path $f -Encoding UTF8; "
            "Set-ItemProperty -Path $lsa -Name restrictanonymous -Value 0 -Type DWord -Force; "
            "Set-ItemProperty -Path $lsa -Name limitblankpassworduse -Value 0 -Type DWord -Force; "
            "Set-ItemProperty -Path $lsa -Name forceguest -Value 1 -Type DWord -Force; "
            "if ($disabled -eq $true) { net user Guest /active:yes | Out-Null }; "
            "$rules = @(@{ n = 'PA-SMB-445'; p = 445; proto = 'TCP' }, "
            "@{ n = 'PA-SMB-139'; p = 139; proto = 'TCP' }, "
            "@{ n = 'PA-SMB-137'; p = 137; proto = 'UDP' }, "
            "@{ n = 'PA-SMB-138'; p = 138; proto = 'UDP' }); "
            "foreach ($r in $rules) { "
            "if (-not (Get-NetFirewallRule -DisplayName $r.n -ErrorAction SilentlyContinue)) { "
            "New-NetFirewallRule -DisplayName $r.n -DisplayGroup 'PA Share Compatibility' "
            "-Direction Inbound -Action Allow -Protocol $r.proto -LocalPort $r.p "
            "-RemoteAddress LocalSubNet -Profile Domain,Private -ErrorAction SilentlyContinue | Out-Null } }; "
            "'BACKUP=' + $f"
        ),

        "verify": (
            "$lsa = 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Lsa'; $ok = 0; "
            "$v = (Get-ItemProperty -Path $lsa -Name restrictanonymous -ErrorAction SilentlyContinue).restrictanonymous; "
            "if ($v -eq 0) { $ok++ }; "
            "$v = (Get-ItemProperty -Path $lsa -Name limitblankpassworduse -ErrorAction SilentlyContinue).limitblankpassworduse; "
            "if ($v -eq 0) { $ok++ }; "
            "$v = (Get-ItemProperty -Path $lsa -Name forceguest -ErrorAction SilentlyContinue).forceguest; "
            "if ($v -eq 1) { $ok++ }; "
            "if (@(Get-NetFirewallRule -DisplayName 'PA-SMB-*' -ErrorAction SilentlyContinue).Count -ge 4) { $ok++ }; "
            "$ok"
        ),

        "verify_expected_min": "4",

        "reversible": True,

        "requires_elevation": True,

        "security_impact": (
            "允许匿名枚举账户、空密码远程登录与来宾访问共享，显著扩大 SMB 攻击面；"
            "仅限可信内网临时使用，排障后必须执行 restore_lan_auth_default 逐项还原"
        ),

        "note": "备份目录：%LOCALAPPDATA%\\PrinterAgent\\backup（lan_auth_*.json）",

    },

]





def _tool_actions() -> List[Dict[str, Any]]:

    """工具箱动作（core/toolbox.py）延迟导入，避免与 collectors 形成导入环。"""

    try:

        from core.toolbox import TOOL_ACTIONS

        return TOOL_ACTIONS

    except Exception:

        return []






def list_rea_actions() -> List[Dict[str, Any]]:
    """返回 REA 逆向借鉴的打印机动作清单（不带 command，走独立执行入口）。"""
    try:
        from core.rea_print_actions import list_rea_actions as _rea_list
        return _rea_list()
    except Exception:
        return []


def run_rea_action(action_id: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """执行 REA 逆向借鉴动作（支持参数）。"""
    try:
        from core.rea_print_actions import run_rea_action as _rea_run
        return _rea_run(action_id, params or {})
    except Exception as exc:
        return {"ok": False, "error": "REA 动作执行失败：{}".format(exc)}


def get_action_by_id(action_id: str) -> Optional[Dict[str, Any]]:

    for group in (SAFE_ACTIONS, MEDIUM_ACTIONS, HIGH_ACTIONS, _tool_actions()):

        for a in group:

            if a["id"] == action_id:

                return a

    return None





def list_all_actions() -> List[Dict[str, Any]]:

    """全部动作（安全 + 中等 + 高危 + 工具箱），供 UI 渲染与白名单校验使用。"""

    return list(SAFE_ACTIONS) + list(MEDIUM_ACTIONS) + list(HIGH_ACTIONS) + list(_tool_actions())



