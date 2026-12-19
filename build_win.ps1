# 构建精简纯切号版 Cduo.exe 及图形化安装向导 Cduo-Setup-<version>.exe
param(
    [switch]$WithSetup
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# 从核心 cduo 单一来源读取版本号
$CduoSrc = Get-Content (Join-Path $Root "cduo") -Raw -Encoding UTF8
$VerMatch = [regex]::Match($CduoSrc, 'VERSION\s*=\s*"([^"]+)"')
if (-not $VerMatch.Success) {
    Write-Error "无法从 cduo 中解析 VERSION"
    exit 1
}
$FullVersion = $VerMatch.Groups[1].Value
$SetupVersion = ($FullVersion -replace '-win$', '')

$PyExe = "D:\APP\anaconda\python.exe"
if (-not (Test-Path $PyExe)) {
    $cmd = Get-Command python -ErrorAction Stop
    $PyExe = $cmd.Source
}

# S08: 删除或替换任何旧产物之前，先验证构建依赖全部可用
Write-Host "[1/5] 预检构建依赖 (PyInstaller / PyQt5 / cryptography) ..."
& $PyExe -m PyInstaller --version | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Error "当前 Python ($PyExe) 未安装或无法运行 PyInstaller，已中止构建（未改动旧产物）。"
    exit 1
}
& $PyExe -c "import PyQt5.QtWidgets, PyQt5.QtNetwork, cryptography.hazmat.primitives.ciphers.aead"
if ($LASTEXITCODE -ne 0) {
    Write-Error "当前 Python ($PyExe) 缺少 PyQt5 或 cryptography，已中止构建（未改动旧产物）。"
    exit 1
}

Write-Host "[2/5] 生成应用图标 assets\cduo.ico (版本 $FullVersion) ..."
& $PyExe make_win_icon.py
if ($LASTEXITCODE -ne 0) {
    Write-Error "生成图标失败，退出码 $LASTEXITCODE"
    exit $LASTEXITCODE
}

$DistDir = Join-Path $Root "dist"
$StageDir = Join-Path $Root "dist_staging"
if (Test-Path $StageDir) { Remove-Item -Recurse -Force $StageDir }
New-Item -ItemType Directory -Force -Path $StageDir | Out-Null

$StageExe = Join-Path $StageDir "Cduo.exe"
$SetupName = "Cduo-Setup-$SetupVersion"
$StageSetup = Join-Path $StageDir "$SetupName.exe"

Write-Host "[3/5] 打包单文件 Cduo.exe 至临时目录 ..."
$HiddenImports = @(
    "argparse",
    "base64",
    "copy",
    "cryptography",
    "cryptography.hazmat.primitives.ciphers.aead",
    "sqlite3",
    "plistlib",
    "winreg",
    "msvcrt",
    "ctypes.wintypes",
    "getpass",
    "glob",
    "hashlib",
    "secrets",
    "shlex",
    "threading",
    "urllib.error",
    "urllib.request",
    "uuid",
    "PyQt5.QtNetwork"
)
$Excludes = @(
    "numpy", "pandas", "scipy", "matplotlib", "PIL", "IPython",
    "jupyter", "notebook", "pytest", "tkinter", "torch", "cv2", "sklearn",
    "PyQt5.QtWebEngine", "PyQt5.QtWebEngineWidgets", "PyQt5.QtMultimedia",
    "PyQt5.QtQml", "PyQt5.QtQuick", "PyQt5.QtSql", "PyQt5.QtTest",
    "PyQt5.QtBluetooth", "PyQt5.QtPositioning", "PyQt5.QtSensors",
    "PyQt5.QtSerialPort", "PyQt5.QtDesigner", "PyQt5.QtHelp"
)

$ArgsList = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--onefile",
    "--windowed",
    "--distpath", $StageDir,
    "--name", "Cduo",
    "--icon", "assets\cduo.ico",
    "--add-data", "cduo;.",
    "--add-data", "assets\cduo.ico;assets"
)
foreach ($h in $HiddenImports) { $ArgsList += @("--hidden-import", $h) }
foreach ($e in $Excludes) { $ArgsList += @("--exclude-module", $e) }
$ArgsList += "cduo_win_app.py"

& $PyExe @ArgsList
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $StageExe)) {
    Write-Error "PyInstaller 打包 Cduo.exe 失败（旧 dist 产物保持不变）。"
    exit 1
}

if ($WithSetup) {
    # G01: 统一写入 version.txt，与 cduo_setup_win.py payload/version.txt 完全一致
    $VerFile = Join-Path $Root "version.txt"
    [System.IO.File]::WriteAllText($VerFile, $FullVersion, [System.Text.UTF8Encoding]::new($false))
    try {
        Write-Host "[4/5] 打包图形化安装向导 $SetupName.exe 至临时目录 ..."
        $SetupArgs = @(
            "-m", "PyInstaller",
            "--noconfirm",
            "--clean",
            "--onefile",
            "--windowed",
            "--distpath", $StageDir,
            "--name", $SetupName,
            "--icon", "assets\cduo.ico",
            "--add-data", "$StageExe;payload",
            "--add-data", "assets\cduo.ico;payload",
            "--add-data", "$VerFile;payload",
            "--hidden-import", "winreg",
            "--hidden-import", "msvcrt",
            "--hidden-import", "PyQt5.QtNetwork"
        )
        foreach ($e in $Excludes) { $SetupArgs += @("--exclude-module", $e) }
        $SetupArgs += "cduo_setup_win.py"
        & $PyExe @SetupArgs
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $StageSetup)) {
            Write-Error "PyInstaller 打包安装向导失败（旧 dist 产物保持不变）。"
            exit 1
        }
    } finally {
        if (Test-Path $VerFile) { Remove-Item -Force $VerFile }
    }
}

Write-Host "[5/5] 校验完整性，带回滚保护替换 dist\ 正式产物 ..."
if (-not (Test-Path -LiteralPath $StageExe) -or ((Get-Item -LiteralPath $StageExe).Length -le 0)) {
    Write-Error "临时产物 Cduo.exe 缺失或为空，中止替换。"
    exit 1
}
if ($WithSetup -and (-not (Test-Path -LiteralPath $StageSetup) -or ((Get-Item -LiteralPath $StageSetup).Length -le 0))) {
    Write-Error "临时产物 $SetupName.exe 缺失或为空，中止替换。"
    exit 1
}
New-Item -ItemType Directory -Force -Path $DistDir | Out-Null
$BackupDir = Join-Path $StageDir "prev_backup"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$Targets = @(@{ Src = $StageExe; Dst = (Join-Path $DistDir "Cduo.exe"); Name = "Cduo.exe" })
if ($WithSetup) {
    $Targets += @{ Src = $StageSetup; Dst = (Join-Path $DistDir "$SetupName.exe"); Name = "$SetupName.exe" }
}
$BackedUp = @()
$CreatedNew = @()
$Replaced = @()
try {
    foreach ($t in $Targets) {
        if (Test-Path -LiteralPath $t.Dst) {
            $bak = Join-Path $BackupDir $t.Name
            Copy-Item -Force -LiteralPath $t.Dst -Destination $bak
            $BackedUp += @{ Bak = $bak; Dst = $t.Dst; Name = $t.Name }
        } else {
            $CreatedNew += $t.Dst
        }
    }
    foreach ($t in $Targets) {
        $srcHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $t.Src).Hash
        Copy-Item -Force -LiteralPath $t.Src -Destination $t.Dst
        $dstHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $t.Dst).Hash
        if ($dstHash -ne $srcHash) {
            throw "产物校验不一致：$($t.Name)"
        }
        $Replaced += $t
        $SizeMB = [math]::Round((Get-Item -LiteralPath $t.Dst).Length / 1MB, 1)
        Write-Host "  ✓ dist\$($t.Name) ($SizeMB MB, $FullVersion, SHA256=$($dstHash.Substring(0, 12)))"
    }
} catch {
    Write-Warning "替换正式产物失败，正在回滚上一套产物：$_"
    foreach ($np in $CreatedNew) {
        if (Test-Path -LiteralPath $np) {
            try { Remove-Item -Force -LiteralPath $np -ErrorAction Stop } catch { Write-Warning "清理新增残留失败($np)：$_" }
        }
    }
    foreach ($b in $BackedUp) {
        try { Copy-Item -Force -LiteralPath $b.Bak -Destination $b.Dst -ErrorAction Stop } catch { Write-Warning "回滚旧产物失败($($b.Name))：$_" }
    }
    exit 1
}
Remove-Item -Recurse -Force -LiteralPath $StageDir
