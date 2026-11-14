# -*- coding: utf-8 -*-
# 打印机排障 Agent 打包脚本（PyInstaller）
# 产物：dist/PrinterAgent.exe（普通权限主程序，无控制台）
#       dist/PrinterAgentHelper.exe（提权 Helper，可控制台）
# 两个 exe 放同一目录即可运行；修复动作由主程序通过 Start-Process -Verb RunAs 拉起 Helper 弹 UAC。
#
# 关键：新版 UI 采用「按页面拆分模块 + importlib 懒加载」，PyInstaller 静态分析看不到，
# 所以统一用 --collect-submodules 把 ui/core/ai 整包收进来，新增页面无需再改本脚本
# （历史上 ui.pages.toolbox、core.toolbox 就是这么漏打包导致切页报错的）。
#
# 另一个历史坑：程序正在运行时 dist\PrinterAgent.exe 被占用，旧脚本 Remove-Item 会直接抛错中断。
# 现在改为：删不掉 dist 就自动构建到 staging\，两种产物都能用，不再让构建整体失败。
$ErrorActionPreference = "Stop"
$Py = "C:\Python312\python.exe"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$DistPath = "dist"

# 构建前先把现有 dist 备份到 backup\，避免构建失败后用户手上没有可运行程序
if (Test-Path "dist") {
    $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $bak = Join-Path "backup" "dist_$stamp"
    New-Item -ItemType Directory -Force -Path $bak | Out-Null
    Copy-Item "dist\*" $bak -Recurse -Force
    Write-Host "==> 已备份旧产物到 $bak" -ForegroundColor DarkGray
}
if (Test-Path "build") { Remove-Item -Recurse -Force "build" -ErrorAction SilentlyContinue }

if (Test-Path "dist") {
    try {
        Remove-Item -Recurse -Force "dist" -ErrorAction Stop
    }
    catch {
        $DistPath = "staging"
        Write-Host "==> 旧 dist 正被运行中的程序占用，本次构建输出到 staging\（关闭程序后可再执行一次以覆盖 dist）" -ForegroundColor Yellow
    }
}

Write-Host "==> [1/2] 打包主程序 PrinterAgent.exe (--windowed) ..." -ForegroundColor Cyan
& $Py -m PyInstaller --noconfirm --onefile --windowed --name PrinterAgent `
    --distpath $DistPath `
    --collect-submodules ui `
    --collect-submodules core `
    --collect-submodules ai `
    --hidden-import config `
    main.py
if ($LASTEXITCODE -ne 0) { throw "主程序打包失败: $LASTEXITCODE" }

Write-Host "==> [2/2] 打包 Helper PrinterAgentHelper.exe (--uac-admin) ..." -ForegroundColor Cyan
& $Py -m PyInstaller --noconfirm --onefile --console --name PrinterAgentHelper `
    --uac-admin `
    --distpath $DistPath `
    --collect-submodules core `
    elevated_helper.py
if ($LASTEXITCODE -ne 0) { throw "Helper 打包失败: $LASTEXITCODE" }

Write-Host "==> 打包完成，产物：" -ForegroundColor Green
Get-ChildItem $DistPath | Select-Object Name, Length, LastWriteTime
