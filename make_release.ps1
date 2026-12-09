# -*- coding: utf-8 -*-
# 生成更新源 manifest.json：对 dist 下两个运行时 exe 算 SHA256 与大小。
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File make_release.ps1 -BaseUrl https://HOST/update
# 产物：release/manifest.json（与 BaseUrl/<版本>/<exe> 对应）
# 说明：本脚本只生成清单，不负责上传；上传方式由用户自行决定（公开仓库/Gitee/自建/网盘）。
param(
    [string]$BaseUrl = ''
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# 版本从 version.py 读取，避免多处漂移
$verLine = Select-String -Path 'version.py' -Pattern '^APP_VERSION\s*=\s*"(.*)"' | Select-Object -First 1
if (-not $verLine) { throw "无法从 version.py 读取 APP_VERSION" }
$Version = $verLine.Matches[0].Groups[1].Value

$Names = @('PrinterAgentWeb.exe', 'PrinterAgentHelper.exe')
foreach ($n in $Names) {
    if (-not (Test-Path (Join-Path 'dist' $n))) { throw "缺少 dist\$n，请先运行 build.ps1" }
}

if (-not $BaseUrl) { $BaseUrl = 'https://HOST/update' }
$BaseUrl = $BaseUrl.TrimEnd('/')

$files = @{}
foreach ($n in $Names) {
    $path = Join-Path 'dist' $n
    $hash = (Get-FileHash -Path $path -Algorithm SHA256).Hash.ToLower()
    $size = (Get-Item $path).Length
    $files[$n] = @{
        url    = "$BaseUrl/$Version/$n"
        sha256 = $hash
        size   = $size
    }
}

$manifest = @{
    schema  = 1
    version = $Version
    notes   = ''
    files   = $files
}

$out = Join-Path 'release' 'manifest.json'
New-Item -ItemType Directory -Force -Path 'release' | Out-Null
$manifest | ConvertTo-Json -Depth 6 | Set-Content -Path $out -Encoding UTF8

Write-Host "==> 已生成 $out" -ForegroundColor Green
Write-Host "版本: $Version" -ForegroundColor Cyan
foreach ($n in $Names) {
    Write-Host ("  {0}  {1}  {2} bytes" -f $n, $files[$n].sha256.Substring(0, 16), $files[$n].size) -ForegroundColor DarkGray
}
Write-Host "==> 请将 dist 下两个 exe 与 manifest.json 按以下结构上传到 BaseUrl：" -ForegroundColor Yellow
Write-Host "    $BaseUrl/manifest.json"
Write-Host "    $BaseUrl/$Version/PrinterAgentWeb.exe"
Write-Host "    $BaseUrl/$Version/PrinterAgentHelper.exe"
