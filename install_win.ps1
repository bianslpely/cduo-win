<#
.SYNOPSIS
  将精简纯切号版 Cduo 安装到本机指定目录（无需管理员权限）。
.PARAMETER InstallDir
  目标安装目录，默认 $env:LOCALAPPDATA\Programs\Cduo（例如 D:\APP\Cduo）。
.PARAMETER NoBuild
  若 dist\Cduo.exe 已存在则跳过重新打包。
.PARAMETER Launch
  安装完成后自动启动已安装的 Cduo。
#>
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA "Programs\Cduo"),
    [switch]$NoBuild,
    [switch]$Launch
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$CduoSrc = Get-Content (Join-Path $Root "cduo") -Raw -Encoding UTF8
$VerMatch = [regex]::Match($CduoSrc, 'VERSION\s*=\s*"([^"]+)"')
if (-not $VerMatch.Success) { Write-Error "无法从 cduo 中解析 VERSION"; exit 1 }
$Version = $VerMatch.Groups[1].Value

# S07: 拒绝驱动器根目录与公共父目录
$Resolved = [System.IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
$Parent = Split-Path -Parent $Resolved
if ([string]::IsNullOrEmpty($Parent)) {
    Write-Error "禁止直接安装到驱动器根目录：$Resolved"
    exit 1
}
$Forbidden = @($env:USERPROFILE, $env:WINDIR, $env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA, $env:APPDATA, "D:\APP") | Where-Object { $_ } | ForEach-Object { [System.IO.Path]::GetFullPath($_).TrimEnd('\').ToLower() }
if ($Forbidden -contains $Resolved.ToLower()) {
    Write-Error "禁止直接安装到公共目录：$Resolved，请指定专属子目录（例如 $Resolved\Cduo）。"
    exit 1
}
# G4: 对所有非空已存在目录（即使名为 Cduo）均核对应用归属标记
if ((Test-Path -LiteralPath $Resolved) -and ((Get-ChildItem -LiteralPath $Resolved -Force | Measure-Object).Count -gt 0)) {
    $HasMarker = (Test-Path -LiteralPath (Join-Path $Resolved "install_manifest.json")) -or (Test-Path -LiteralPath (Join-Path $Resolved "Cduo.exe"))
    if (-not $HasMarker) {
        Write-Error "所选目录 $Resolved 已包含其他文件且未检测到 Cduo 安装标记，请新建空目录以防冲突。"
        exit 1
    }
}

$DistExe = Join-Path $Root "dist\Cduo.exe"
$InstalledExe = Join-Path $Resolved "Cduo.exe"
$InstalledIco = Join-Path $Resolved "cduo.ico"
$ManifestPath = Join-Path $Resolved "install_manifest.json"
$UninstallPs1 = Join-Path $Resolved "uninstall.ps1"
$StartMenuLnk = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Cduo.lnk"
$DesktopLnk = Join-Path ([Environment]::GetFolderPath('Desktop')) "Cduo.lnk"
$UninstallReg = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Cduo"

if (-not $NoBuild -or -not (Test-Path $DistExe)) {
    Write-Host "[1/5] 构建独立可执行程序 dist\Cduo.exe ..."
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "build_win.ps1")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if (-not (Test-Path $DistExe)) {
    Write-Error "未找到 $DistExe"
    exit 1
}

Write-Host "[2/5] 安全检查切换锁、退出旧版 Cduo 与清理遗留计划任务 ..."
function Test-SwitchLockBusy {
    $lp = Join-Path $env:USERPROFILE ".cduo\.switch.lock"
    if (-not (Test-Path $lp)) { return $false }
    try {
        $fs = [System.IO.File]::Open($lp, 'Open', 'ReadWrite', 'None')
        $fs.Close()
        return $false
    } catch { return $true }
}

if (Test-SwitchLockBusy) {
    Write-Error "检测到 Cduo 正在执行切号操作，请等待完成并退出后再运行安装脚本。"
    exit 1
}
$procs = Get-Process -Name Cduo -ErrorAction SilentlyContinue
if ($procs) {
    $procs | ForEach-Object { $_.CloseMainWindow() | Out-Null }
    $t0 = Get-Date
    while ((Get-Process -Name Cduo -ErrorAction SilentlyContinue) -and ((Get-Date) - $t0).TotalSeconds -lt 5) {
        Start-Sleep -Milliseconds 250
    }
    if (Get-Process -Name Cduo -ErrorAction SilentlyContinue) {
        if (Test-SwitchLockBusy) {
            Write-Error "旧版 Cduo 正在切号中，已中止升级以防损坏登录态。"
            exit 1
        }
        Write-Error "请先在右下角系统托盘右键退出旧版 Cduo 后再运行安装脚本。"
        exit 1
    }
}
# G10: 临时切回 Continue 防止旧计划任务不存在时被 Stop 终止，并明确区分不存在/查询失败/删除结果
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$tq = & schtasks /Query /TN "CduoTick" 2>&1
$qExit = $LASTEXITCODE
if ($qExit -eq 0) {
    $td = & schtasks /Delete /F /TN "CduoTick" 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "  ✓ 已清理旧版后台计划任务 CduoTick"
    } else {
        Write-Warning "旧版计划任务 CduoTick 删除失败：$td"
    }
} else {
    $tqs = ($tq | Out-String)
    if ($tqs -match "cannot find|找不到") {
        Write-Host "  · 未发现遗留计划任务 CduoTick（正常）。"
    } else {
        Write-Warning "查询计划任务 CduoTick 异常：$tqs"
    }
}
$ErrorActionPreference = $prevEap

Write-Host "[3/5] 安装程序与清单到 $Resolved ..."
New-Item -ItemType Directory -Force -Path $Resolved | Out-Null
$Files = @("Cduo.exe")
Copy-Item -Force -LiteralPath $DistExe -Destination $InstalledExe
$SrcIco = Join-Path $Root "assets\cduo.ico"
if (Test-Path -LiteralPath $SrcIco) {
    Copy-Item -Force -LiteralPath $SrcIco -Destination $InstalledIco
    $Files += "cduo.ico"
}
# G4: 仅当启动器内容确属 Cduo 时才清理
foreach ($oldShim in @("cduo.cmd", "cduo")) {
    $op = Join-Path $Resolved $oldShim
    if (Test-Path -LiteralPath $op -PathType Leaf) {
        $head = (Get-Content -LiteralPath $op -TotalCount 20 -ErrorAction SilentlyContinue | Out-String).ToLower()
        if ($head -match "cduo|claude") {
            Remove-Item -Force -LiteralPath $op -ErrorAction SilentlyContinue
        }
    }
}

$InstLit = $Resolved.Replace("'", "''")
$ManLit = $ManifestPath.Replace("'", "''")
$UninstallBody = @"
param([switch]`$PurgeData)
`$ErrorActionPreference = "Continue"
`$Errors = New-Object System.Collections.Generic.List[string]
`$LockPath = Join-Path `$env:USERPROFILE ".cduo\.switch.lock"
if (Test-Path -LiteralPath `$LockPath) {
    try {
        `$fs = [System.IO.File]::Open(`$LockPath, 'Open', 'ReadWrite', 'None')
        `$fs.Close()
    } catch {
        Write-Host "检测到 Cduo 正在执行切号操作，请等待完成后再卸载。"
        exit 1
    }
}
`$running = Get-Process -Name Cduo -ErrorAction SilentlyContinue
if (`$running) {
    `$running | ForEach-Object { `$_.CloseMainWindow() | Out-Null }
    Start-Sleep -Milliseconds 1200
    if (Get-Process -Name Cduo -ErrorAction SilentlyContinue) {
        Write-Host "请先在右下角系统托盘右键退出 Cduo 后再运行卸载。"
        exit 1
    }
}
`$tq = & schtasks /Query /TN "CduoTick" 2>&1
if (`$LASTEXITCODE -eq 0) {
    `$td = & schtasks /Delete /F /TN "CduoTick" 2>&1
    if (`$LASTEXITCODE -ne 0) { `$Errors.Add("清理计划任务 CduoTick 失败：`$td") }
} else {
    `$tqs = (`$tq | Out-String)
    if (`$tqs -notmatch "cannot find|找不到") { `$Errors.Add("查询计划任务 CduoTick 异常：`$tqs") }
}
try { Remove-ItemProperty -LiteralPath "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "Cduo" -ErrorAction Stop } catch [System.Management.Automation.ItemNotFoundException] {} catch [System.Management.Automation.PSArgumentException] {} catch { `$Errors.Add("移除自启动项失败：`$_") }
foreach (`$lnk in @("`$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Cduo.lnk", (Join-Path ([Environment]::GetFolderPath('Desktop')) "Cduo.lnk"))) {
    if (Test-Path -LiteralPath `$lnk) {
        try { Remove-Item -LiteralPath `$lnk -Force -ErrorAction Stop } catch { `$Errors.Add("删除快捷方式失败(`$lnk)：`$_") }
    }
}
if (Test-Path -LiteralPath "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Cduo") {
    try { Remove-Item -LiteralPath "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Cduo" -Recurse -Force -ErrorAction Stop } catch { `$Errors.Add("移除卸载注册表项失败：`$_") }
}
`$InstallDir = [System.IO.Path]::GetFullPath('$InstLit').TrimEnd('\')
`$ManifestPath = [System.IO.Path]::GetFullPath('$ManLit')
`$AllowedFiles = @("Cduo.exe", "cduo.ico", "cduo.cmd", "cduo")
`$ToDelete = @(`$AllowedFiles)
if (Test-Path -LiteralPath `$ManifestPath) {
    try {
        `$parsed = (Get-Content -LiteralPath `$ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json).files
        `$ToDelete = `$parsed | Where-Object { `$_ -and (`$AllowedFiles -contains `$_) }
    } catch {
        `$Errors.Add("读取安装清单失败，已回退白名单：`$(`$_.Exception.Message)")
    }
}
foreach (`$rel in `$ToDelete) {
    `$fp = [System.IO.Path]::GetFullPath((Join-Path `$InstallDir `$rel))
    if (-not `$fp.StartsWith(`$InstallDir + '\', [System.StringComparison]::OrdinalIgnoreCase)) {
        `$Errors.Add("跳过越界路径：`$rel")
        continue
    }
    if (Test-Path -LiteralPath `$fp) {
        try { Remove-Item -LiteralPath `$fp -Force -ErrorAction Stop } catch { `$Errors.Add("删除文件失败(`$rel)：`$_") }
    }
}
if (`$PurgeData) {
    `$DataDir = Join-Path `$env:USERPROFILE ".cduo"
    if (Test-Path -LiteralPath `$DataDir) {
        try { Remove-Item -LiteralPath `$DataDir -Recurse -Force -ErrorAction Stop } catch { `$Errors.Add("清理用户数据失败：`$_") }
    }
}
if (Test-Path -LiteralPath `$ManifestPath) {
    try { Remove-Item -LiteralPath `$ManifestPath -Force -ErrorAction Stop } catch { `$Errors.Add("删除清单失败：`$_") }
}
`$SelfEsc = (Join-Path `$InstallDir "uninstall.ps1").Replace("'", "''")
`$DirEsc = `$InstallDir.Replace("'", "''")
if (`$Errors.Count -gt 0) {
    Write-Host "卸载存在以下问题："
    `$Errors | ForEach-Object { Write-Host "  - `$_" }
    exit 1
}
`$SelfPath = Join-Path `$InstallDir "uninstall.ps1"
`$SelfHash = if (Test-Path -LiteralPath `$SelfPath) { (Get-FileHash -Algorithm SHA256 -LiteralPath `$SelfPath).Hash } else { "" }
`$CleanupCode = "Start-Sleep -Milliseconds 900; if (Test-Path -LiteralPath '`$SelfEsc') { if ('`$SelfHash' -and ((Get-FileHash -Algorithm SHA256 -LiteralPath '`$SelfEsc').Hash -eq '`$SelfHash')) { Remove-Item -LiteralPath '`$SelfEsc' -Force -ErrorAction SilentlyContinue } }; if (Test-Path -LiteralPath '`$DirEsc') { if ((Get-ChildItem -LiteralPath '`$DirEsc' -Force | Measure-Object).Count -eq 0) { Remove-Item -LiteralPath '`$DirEsc' -Force -ErrorAction SilentlyContinue } }"
`$Enc = [Convert]::ToBase64String([System.Text.Encoding]::Unicode.GetBytes(`$CleanupCode))
Start-Process powershell -WindowStyle Hidden -ArgumentList @("-NoProfile", "-EncodedCommand", `$Enc)
Write-Host "✓ Cduo 已安全卸载（仅移除白名单文件）。"
"@
[System.IO.File]::WriteAllText($UninstallPs1, $UninstallBody, [System.Text.UTF8Encoding]::new($true))
$Files += @("uninstall.ps1", "install_manifest.json")
$ManifestJson = @{ app = "Cduo"; version = $Version; files = $Files } | ConvertTo-Json
[System.IO.File]::WriteAllText($ManifestPath, $ManifestJson, [System.Text.UTF8Encoding]::new($false))

Write-Host "[4/5] 创建开始菜单、桌面快捷方式并注册卸载项 ..."
$Wsh = New-Object -ComObject WScript.Shell
foreach ($lnkPath in @($StartMenuLnk, $DesktopLnk)) {
    $sc = $Wsh.CreateShortcut($lnkPath)
    $sc.TargetPath = $InstalledExe
    $sc.WorkingDirectory = $Resolved
    $sc.Description = "Cduo — Claude 桌面版账号切换"
    if (Test-Path $InstalledIco) { $sc.IconLocation = "$InstalledIco,0" }
    $sc.Save()
}

New-Item -Path $UninstallReg -Force | Out-Null
$SizeKB = [int]([math]::Round((Get-Item $InstalledExe).Length / 1KB))
Set-ItemProperty -Path $UninstallReg -Name "DisplayName" -Value "Cduo"
Set-ItemProperty -Path $UninstallReg -Name "DisplayVersion" -Value $Version
Set-ItemProperty -Path $UninstallReg -Name "Publisher" -Value "Cduo (Windows)"
Set-ItemProperty -Path $UninstallReg -Name "InstallLocation" -Value $Resolved
Set-ItemProperty -Path $UninstallReg -Name "DisplayIcon" -Value $InstalledExe
Set-ItemProperty -Path $UninstallReg -Name "EstimatedSize" -Type DWord -Value $SizeKB
Set-ItemProperty -Path $UninstallReg -Name "NoModify" -Type DWord -Value 1
Set-ItemProperty -Path $UninstallReg -Name "NoRepair" -Type DWord -Value 1
Set-ItemProperty -Path $UninstallReg -Name "UninstallString" -Value "powershell -NoProfile -ExecutionPolicy Bypass -File `"$UninstallPs1`""

Write-Host "[5/5] 安装完成：$InstalledExe ($Version)"
if ($Launch) {
    Start-Process -FilePath "explorer.exe" -ArgumentList "`"$InstalledExe`""
}
