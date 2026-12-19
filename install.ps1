# Cduo Windows 安装 / 升级脚本
# 1. 复制命令行核心到 ~/.cduo/app/cduo
# 2. 在 ~/.local/bin/ 生成 cduo.cmd（PowerShell/CMD）和 cduo（Git Bash / Claude Code）
# 3. 将 ~/.local/bin 加入当前用户 PATH
# 4. 安装 Claude Desktop / Claude Code「切号」skill
# 5. 如已配置账号，安装/更新 Windows 后台计划任务（每 5 分钟检查额度与同步会话）

$ErrorActionPreference = "Stop"
$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
$HomeDir = $env:USERPROFILE
$CoreDir = Join-Path $HomeDir ".cduo\app"
$BinDir = Join-Path $HomeDir ".local\bin"
$LogDir = Join-Path $HomeDir ".cduo\logs"

New-Item -ItemType Directory -Force -Path $CoreDir, $BinDir, $LogDir | Out-Null

# 查找 Python 3.9+
$PyExe = $null
foreach ($cand in @("python", "python3")) {
    $cmd = Get-Command $cand -ErrorAction SilentlyContinue
    if ($cmd) {
        $ver = & $cmd.Source -c "import sys; print(sys.version_info >= (3, 9))" 2>$null
        if ($ver -eq "True") {
            $PyExe = $cmd.Source
            break
        }
    }
}
if (-not $PyExe) {
    $pyLauncher = Get-Command "py" -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        $resolved = & $pyLauncher.Source -3 -c "import sys; print(sys.executable if sys.version_info >= (3, 9) else '')" 2>$null
        if ($resolved) { $PyExe = $resolved.Trim() }
    }
}
if (-not $PyExe) {
    Write-Error "未找到 Python 3.9 及以上版本，请先安装 Python 并加入 PATH。"
    exit 1
}

$CoreDst = Join-Path $CoreDir "cduo"
Copy-Item -Force (Join-Path $Src "cduo") $CoreDst

# 生成 CMD / PowerShell 启动器
$CmdShim = Join-Path $BinDir "cduo.cmd"
$CmdContent = "@echo off`r`n`"$PyExe`" `"%USERPROFILE%\.cduo\app\cduo`" %*`r`n"
[System.IO.File]::WriteAllText($CmdShim, $CmdContent, [System.Text.UTF8Encoding]::new($false))

# 生成 Git Bash / Claude Code 启动器
$BashShim = Join-Path $BinDir "cduo"
$PyPosix = $PyExe -replace '\\', '/'
$BashContent = "#!/usr/bin/env bash`nexec `"$PyPosix`" `"`$HOME/.cduo/app/cduo`" `"`$@`"`n"
[System.IO.File]::WriteAllText($BashShim, $BashContent, [System.Text.UTF8Encoding]::new($false))

# 确保 ~/.local/bin 在当前用户 PATH 中
$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
$Parts = @()
if ($UserPath) {
    $Parts = $UserPath -split ';' | Where-Object { $_ -ne "" }
}
$HasBin = $Parts | Where-Object { $_.TrimEnd('\').ToLower() -eq $BinDir.TrimEnd('\').ToLower() }
if (-not $HasBin) {
    $NewPath = ($Parts + $BinDir) -join ';'
    [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
    if (($env:Path -split ';') -notcontains $BinDir) {
        $env:Path = "$BinDir;$env:Path"
    }
    Write-Host "✓ 已把 $BinDir 加入用户 PATH（新开终端生效）"
}

# 安装 Skill
$SkillDir = Join-Path $HomeDir ".claude\skills\cduo"
New-Item -ItemType Directory -Force -Path $SkillDir | Out-Null
Copy-Item -Force (Join-Path $Src "skill\SKILL.md") (Join-Path $SkillDir "SKILL.md")

$VerStr = & $PyExe $CoreDst --version
Write-Host "✓ 已安装 cduo ($VerStr) 到 $CoreDst"
Write-Host "✓ 已安装 Claude skill 到 $SkillDir"

# 检查是否已配置账号
$CfgPath = Join-Path $HomeDir ".cduo\config.json"
$HasAccounts = $false
if (Test-Path $CfgPath) {
    try {
        $cfg = Get-Content -Raw -Encoding UTF8 $CfgPath | ConvertFrom-Json
        if ($cfg.accounts -and $cfg.accounts.Count -gt 0) {
            $HasAccounts = $true
        }
    } catch {}
}

if ($HasAccounts) {
    & $PyExe $CoreDst agents install
} else {
    Write-Host ""
    Write-Host "下一步："
    Write-Host "  1. 运行 cduo doctor     检查本机 Claude 桌面版与数据路径"
    Write-Host "  2. 运行 cduo setup      按向导添加多个账号并保存桌面版登录快照"
    Write-Host "  3. 运行 cduo sync       同步各账号/组织的桌面版会话列表"
    Write-Host "  4. 运行 cduo switch     一键切换账号并同步会话"
}
