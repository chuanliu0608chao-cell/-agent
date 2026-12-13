# -*- coding: utf-8 -*-
# Win7/Win10/Win11 通吃版构建脚本（Python 3.8.10）
# 与 build.ps1 的区别：用 C:\Python38，输出到 dist_win7，不动现有 3.12 产物。
$ErrorActionPreference = "Continue"
$Py = "C:\Python38\python.exe"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$DistPath = "dist_win7"
if (Test-Path $DistPath) { Remove-Item -Recurse -Force $DistPath -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Force -Path $DistPath | Out-Null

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

Write-Host "==> [1/2] Helper ..." -ForegroundColor Cyan
& $Py -m PyInstaller --noconfirm --onefile --console --name PrinterAgentHelper `
    --uac-admin --distpath $DistPath --collect-submodules core `
    @ExcludeArgs elevated_helper.py *>&1 | Out-String
if ($LASTEXITCODE -ne 0) { throw "Helper 打包失败: $LASTEXITCODE" }
Write-Host "==> Helper OK" -ForegroundColor Green

Write-Host "==> [2/2] Web 主程序 ..." -ForegroundColor Cyan
& $Py -m PyInstaller --noconfirm --distpath $DistPath app_web.spec *>&1 | Out-String
if ($LASTEXITCODE -ne 0) { throw "Web 打包失败: $LASTEXITCODE" }
Write-Host "==> Web OK" -ForegroundColor Green

Get-ChildItem $DistPath | Select-Object Name, Length, LastWriteTime
