# -*- coding: utf-8 -*-
# 生成更新源 manifest.json：对 dist 下两个运行时 exe 算 SHA256 与大小。
#
# 用法：
#   通用托管：  make_release.ps1 -BaseUrl https://HOST/update
#               → exe url = https://HOST/update/<版本>/<exe>
#   Gitee Release：make_release.ps1 -ExeUrlBase https://gitee.com/OWNER/REPO/releases/download/v5.0.0
#               → exe url = .../download/v5.0.0/<exe>（附件扁平，不带版本子目录）
# 产物：release/manifest.json
# 说明：本脚本只生成清单，不负责上传；上传方式由用户自行决定。
param(
    [string]$BaseUrl = '',
    [string]$ExeUrlBase = ''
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

$ExeUrlBase = $ExeUrlBase.TrimEnd('/')
$BaseUrl = $BaseUrl.TrimEnd('/')
if ($ExeUrlBase) {
    $Layout = 'release'
} elseif ($BaseUrl) {
    $Layout = 'nested'
} else {
    $BaseUrl = 'https://HOST/update'
    $Layout = 'nested'
}

$files = @{}
foreach ($n in $Names) {
    $path = Join-Path 'dist' $n
    $hash = (Get-FileHash -Path $path -Algorithm SHA256).Hash.ToLower()
    $size = (Get-Item $path).Length
    $url = if ($Layout -eq 'release') { "$ExeUrlBase/$n" } else { "$BaseUrl/$Version/$n" }
    $files[$n] = @{
        url    = $url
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
if ($Layout -eq 'release') {
    Write-Host "==> Gitee Release 模式。请这样做：" -ForegroundColor Yellow
    Write-Host "    1) 在 Gitee 建公开仓库，创建 Release，标签用 v$Version"
    Write-Host "    2) 把 dist 下两个 exe 作为 Release 附件上传（单文件需 <100MB）"
    Write-Host "    3) 把 release/manifest.json 提交到仓库某个路径，用它的 raw 直链作为更新源"
    Write-Host "       例：https://gitee.com/OWNER/REPO/raw/main/update/manifest.json"
    Write-Host "    程序设置里填上面这个 raw 地址即可。exe 下载地址已写入 manifest：" -ForegroundColor DarkGray
    foreach ($n in $Names) { Write-Host "      $($files[$n].url)" -ForegroundColor DarkGray }
} else {
    Write-Host "==> 请将 dist 下两个 exe 与 manifest.json 按以下结构上传到 BaseUrl：" -ForegroundColor Yellow
    Write-Host "    $BaseUrl/manifest.json"
    Write-Host "    $BaseUrl/$Version/PrinterAgentWeb.exe"
    Write-Host "    $BaseUrl/$Version/PrinterAgentHelper.exe"
}
