param(
    [switch]$Apply,
    [string]$D = 'D:\1oK\打印机排障Agent',
    [string]$H = 'H:\',
    [string]$LogPath = 'D:\1oK\打印机排障Agent\sync_portable.log'
)

$ErrorActionPreference = 'Stop'
$DPD = Join-Path $D 'PortableData'
$HPD = Join-Path $H 'PortableData'
$DD  = Join-Path $D 'dist'

# 版本号从 version.py 读取，避免每次发版都要手改脚本里的 exe 文件名
$verLine = Select-String -Path (Join-Path $D 'version.py') -Pattern '^APP_VERSION\s*=\s*"(.*)"' | Select-Object -First 1
$AppVersion = if ($verLine) { $verLine.Matches[0].Groups[1].Value } else { '' }
$ExeName = if ($AppVersion) { 'PrinterAgent_Portable_v' + $AppVersion + '.exe' } else { 'PrinterAgent_Portable.exe' }
$HelperName = 'PrinterAgentHelper.exe'
$HE  = Join-Path $H $ExeName

$script:lines = New-Object System.Collections.Generic.List[string]
function W($s) {
    $line = '[' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '] ' + $s
    [Console]::WriteLine($line)
    $script:lines.Add($line) | Out-Null
}
function Get-Hash256($p) {
    try { return (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash } catch { return '' }
}
function Get-RelMap($root) {
    $map = @{}
    if (-not (Test-Path -LiteralPath $root)) { return $map }
    Get-ChildItem -LiteralPath $root -Recurse -File -Force | Where-Object {
        $_.FullName -notmatch '\\System Volume Information\\'
    } | ForEach-Object {
        $rel = $_.FullName.Substring($root.Length).TrimStart('\')
        $map[$rel] = $_
    }
    return $map
}
function Copy-One($src, $dst) {
    $dir = Split-Path -Parent $dst
    if (-not (Test-Path -LiteralPath $dir)) {
        if ($Apply) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        W ('MKDIR  ' + $dir)
    }
    if ($Apply) { Copy-Item -LiteralPath $src -Destination $dst -Force }
    W ('COPY   ' + $src + '  ->  ' + $dst)
}
function Backup-One($p, $tag) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $dst = $p + '.conflict-' + $tag + '-' + $stamp + '.bak'
    if ($Apply) { Copy-Item -LiteralPath $p -Destination $dst -Force }
    W ('BACKUP ' + $p + '  ->  ' + $dst)
}
function Is-LockedFile($rel) {
    if ($rel -in @('config.json','hosts.json')) { return $true }
    if ($rel -like '*.bak' -or $rel -like '*.bak-*') { return $true }
    if ($rel -like 'logs\*' -or $rel -like 'logs/*') { return $true }
    return $false
}

W '=== SYNC START (Apply=' + $Apply + ') ==='

if (-not (Test-Path -LiteralPath $HPD)) {
    W 'H drive not ready (PortableData missing). Nothing to do.'
    return
}

$dm = Get-RelMap $DPD
$hm = Get-RelMap $HPD
$all = @($dm.Keys + $hm.Keys) | Sort-Object -Unique
W ('PortableData files: D=' + $dm.Count + ' H=' + $hm.Count)

foreach ($rel in $all) {
    $a = $null; if ($dm.ContainsKey($rel)) { $a = $dm[$rel] }
    $b = $null; if ($hm.ContainsKey($rel)) { $b = $hm[$rel] }
    $pa = if ($null -ne $a) { $a.FullName } else { Join-Path $DPD $rel }
    $pb = if ($null -ne $b) { $b.FullName } else { Join-Path $HPD $rel }

    if ($null -eq $a) { Copy-One $pb $pa; continue }
    if ($null -eq $b) { Copy-One $pa $pb; continue }

    $ha = Get-Hash256 $pa
    $hb = Get-Hash256 $pb
    if ($ha -eq $hb) { continue }

    if (Is-LockedFile $rel) {
        W ('LOCKED both differ, kept as-is: ' + $rel + ' (D=' + $a.Length + 'B ' + $a.LastWriteTime.ToString('yyyy-MM-dd HH:mm') + ' | H=' + $b.Length + 'B ' + $b.LastWriteTime.ToString('yyyy-MM-dd HH:mm') + ')')
        continue
    }

    $ta = $a.LastWriteTimeUtc
    $tb = $b.LastWriteTimeUtc
    if ($ta -gt $tb) {
        Backup-One $pb 'H'
        Copy-One $pa $pb
        W ('WIN-D  ' + $rel)
    } elseif ($tb -gt $ta) {
        Backup-One $pa 'D'
        Copy-One $pb $pa
        W ('WIN-H  ' + $rel)
    } else {
        Backup-One $pa 'D'
        Backup-One $pb 'H'
        W ('CONFLICT both kept: ' + $rel)
    }
}

$srcExe = Join-Path $DD $ExeName
if (Test-Path -LiteralPath $srcExe) {
    if (-not (Test-Path -LiteralPath $HE)) {
        Copy-One $srcExe $HE
        W 'DEPLOY dist exe -> H root (target absent)'
    } else {
        $hs = Get-Hash256 $srcExe
        $hh = Get-Hash256 $HE
        if ($hs -ne $hh) {
            $ts = (Get-Item -LiteralPath $srcExe).LastWriteTimeUtc
            $th = (Get-Item -LiteralPath $HE).LastWriteTimeUtc
            if ($ts -gt $th) {
                $bak = $HE + '.bak-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
                if ($Apply) { Copy-Item -LiteralPath $HE -Destination $bak -Force }
                W ('BACKUP ' + $HE + '  ->  ' + $bak)
                Copy-One $srcExe $HE
                W 'DEPLOY dist exe -> H root (source newer)'
            } else {
                W 'SKIP deploy: H exe is newer or same-age, protected.'
            }
        } else {
            W 'dist exe identical to H exe, skip.'
        }
    }
} else {
    W 'dist exe not found, skip deploy.'
}

# 提权 Helper 必须与主程序同目录：core/elevation.py 的 _launch_helper 按
# sys.executable 同级找 PrinterAgentHelper.exe。早期便携包只拷了主程序，
# 结果所有需要管理员权限的修复动作都报 helper_missing。
$srcHelper = Join-Path $DD $HelperName
$dstHelper = Join-Path $H $HelperName
if (Test-Path -LiteralPath $srcHelper) {
    if (-not (Test-Path -LiteralPath $dstHelper)) {
        Copy-One $srcHelper $dstHelper
        W 'DEPLOY helper -> H root (target absent)'
    } else {
        $hs = Get-Hash256 $srcHelper
        $hh = Get-Hash256 $dstHelper
        if ($hs -ne $hh) {
            $bak = $dstHelper + '.bak-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
            if ($Apply) { Copy-Item -LiteralPath $dstHelper -Destination $bak -Force }
            W ('BACKUP ' + $dstHelper + '  ->  ' + $bak)
            Copy-One $srcHelper $dstHelper
            W 'DEPLOY helper -> H root (content differs)'
        } else {
            W 'helper identical to H copy, skip.'
        }
    }
} else {
    W 'helper not found in dist, skip.'
}

W '=== SYNC END ==='

if ($Apply -and $LogPath -ne '') {
    Add-Content -LiteralPath $LogPath -Value $lines -Encoding UTF8
}
