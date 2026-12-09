# -*- coding: utf-8 -*-
# 打印机排障 Agent 打包脚本（PyInstaller）
# 产物：dist/PrinterAgentWeb.exe（Web 主程序，无控制台）
#       dist/PrinterAgentHelper.exe（提权 Helper，可控制台）
# 两个 exe 放同一目录即可运行；修复动作由主程序通过 Start-Process -Verb RunAs 拉起 Helper 弹 UAC。
#
# 说明：旧版 Tkinter 界面（main.py / ui/）已移除，本脚本不再构建 PrinterAgent.exe。
#
# 历史坑：程序正在运行时 dist\PrinterAgentWeb.exe 被占用，旧脚本 Remove-Item 会直接抛错中断。
# 现在改为：删不掉 dist 就自动构建到 staging\，两种产物都能用，不再让构建整体失败。
# 历史坑：Windows PowerShell 5.1 下 $ErrorActionPreference="Stop" + 2>&1 会把 PyInstaller
# 写到 stderr 的首行 INFO 日志当成终止错误，脚本中断而 python 子进程孤立在管道里挂死。
# 因此调用 PyInstaller 前临时放宽 EAP，退出码仍用 $LASTEXITCODE 把关。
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

Write-Host "==> [1/2] 打包 Helper PrinterAgentHelper.exe (--uac-admin) ..." -ForegroundColor Cyan

# Helper 只做提权动作与快照，不需要 pdfplumber/pandas 这类重依赖。
# 不排除的话 PyInstaller 会顺着 core.manual_library -> pdfplumber -> pandas -> scipy
# 把 torch / transformers / sklearn 整条链打进来（实测单文件 2.5 GB）。
$Excludes = @(
    'torch', 'torchvision', 'torchaudio', 'torchtext',
    'transformers', 'sentencepiece', 'sklearn', 'scipy',
    'pandas', 'matplotlib', 'numpy', 'tensorflow', 'keras',
    'onnxruntime', 'soundfile', 'av', 'lightning', 'nltk',
    'pytest', 'IPython', 'jupyter', 'notebook', 'grpc',
    'opentelemetry', 'sqlalchemy', 'cloudpickle', 'fsspec',
    'pdfplumber', 'pdfminer', 'openpyxl', 'win32com',
    'networkx', 'optuna', 'huggingface_hub', 'datasets',
    'narwhals', 'einops', 'sympy', 'jax', 'dask', 'cupy'
)
$ExcludeArgs = @()
foreach ($m in $Excludes) { $ExcludeArgs += @('--exclude-module', $m) }

$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $Py -m PyInstaller --noconfirm --onefile --console --name PrinterAgentHelper `
    --uac-admin `
    --distpath $DistPath `
    --collect-submodules core `
    @ExcludeArgs `
    elevated_helper.py 2>&1 | Out-String
$ErrorActionPreference = $prevEap
if ($LASTEXITCODE -ne 0) { throw "Helper 打包失败: $LASTEXITCODE" }

$WebIndex = Join-Path $Root "frontend\dist\index.html"
if (Test-Path $WebIndex) {
    Write-Host "==> [2/2] 打包 Web 主程序 PrinterAgentWeb.exe ..." -ForegroundColor Cyan
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $Py -m PyInstaller --noconfirm --distpath $DistPath app_web.spec 2>&1 | Out-String
    $ErrorActionPreference = $prevEap
    if ($LASTEXITCODE -ne 0) { throw "Web 主程序打包失败: $LASTEXITCODE" }
}
else {
    Write-Host "==> [2/2] 跳过 Web 主程序：未找到 frontend\dist\index.html" -ForegroundColor Yellow
    Write-Host "    请先执行：cd frontend-react; npm install; npm run build" -ForegroundColor Yellow
}

Write-Host "==> 打包完成，产物：" -ForegroundColor Green
Get-ChildItem $DistPath | Select-Object Name, Length, LastWriteTime

