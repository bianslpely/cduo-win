"""Cduo Windows 图形化安装向导（精简纯桌面切号版）。

特点：
- 从 payload/version.txt 或仓库 cduo 单一来源读取版本号
- 升级前通过单实例通道请求正常退出，并检测 ~/.cduo/.switch.lock（切号中拒绝强杀）
- 升级/安装时自动清理遗留的旧版 CduoTick 后台计划任务
- 完整保留 ~/.cduo 用户账号数据与快照
- 支持 --silent --dir <路径> [--launch] 与 --screenshot <png> [--page N]
"""
from __future__ import annotations

import contextlib
import ctypes
import msvcrt
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import winreg

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from PyQt5.QtCore import QByteArray, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PyQt5.QtNetwork import QLocalSocket
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

APP_NAME = "Cduo"
SINGLE_INSTANCE_KEY = "cduo-win-app-single-v1"
UNINSTALL_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Cduo"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def resource_root() -> pathlib.Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return pathlib.Path(sys._MEIPASS)
    return pathlib.Path(__file__).resolve().parent


def payload_paths() -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    root = resource_root()
    p_dir = root / "payload"
    if p_dir.is_dir():
        return p_dir / "Cduo.exe", p_dir / "cduo.ico", p_dir / "version.txt"
    return root / "dist" / "Cduo.exe", root / "assets" / "cduo.ico", root / "cduo"


def read_app_version() -> str:
    _, _, ver_src = payload_paths()
    if ver_src.exists():
        txt = ver_src.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r'VERSION\s*=\s*"([^"]+)"', txt)
        if m:
            return m.group(1)
        s = txt.strip()
        if s and len(s) < 32:
            return s
    if getattr(sys, "frozen", False):
        raise RuntimeError(f"安装包内缺少版本资源文件：{ver_src}")
    return "0.7.1-win"


APP_VERSION = read_app_version()


def default_install_dir() -> str:
    with contextlib.suppress(OSError):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_PATH) as k:
            val, _ = winreg.QueryValueEx(k, "InstallLocation")
            if val and isinstance(val, str):
                return val
    local = os.environ.get("LOCALAPPDATA") or str(pathlib.Path.home() / "AppData" / "Local")
    return str(pathlib.Path(local) / "Programs" / "Cduo")


def build_brand_pixmap(size: int = 56) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    m = size * 0.04
    grad = QLinearGradient(0, m, size, size - m)
    grad.setColorAt(0.0, QColor("#E07E5A"))
    grad.setColorAt(1.0, QColor("#B44E32"))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(m, m, size - 2 * m, size - 2 * m), size * 0.26, size * 0.26)
    stroke = max(1.8, size * 0.075)
    r = size * 0.195
    off = size * 0.13
    cy = size / 2.0
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 250), stroke))
    p.drawEllipse(QRectF(size / 2.0 - off - r, cy - r, 2 * r, 2 * r))
    p.setPen(QPen(QColor(255, 255, 255, 192), stroke))
    p.drawEllipse(QRectF(size / 2.0 + off - r, cy - r, 2 * r, 2 * r))
    p.end()
    return pm


def apply_win11_titlebar(widget: QWidget) -> None:
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        dark_val = ctypes.c_int(0)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark_val), ctypes.sizeof(dark_val))
        c = QColor("#F7F6F2")
        cref = ctypes.c_int((c.blue() << 16) | (c.green() << 8) | c.red())
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cref), ctypes.sizeof(cref))
    except Exception:
        pass


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _cduo_running() -> bool:
    r = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq Cduo.exe", "/NH"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=_no_window_flags(),
    )
    return "cduo.exe" in (r.stdout or "").lower()


def _switch_lock_busy() -> bool:
    lock_p = pathlib.Path(os.environ.get("CDUO_HOME", str(pathlib.Path.home() / ".cduo"))) / ".switch.lock"
    if not lock_p.exists():
        return False
    try:
        fh = open(lock_p, "r+b")
    except OSError:
        return True
    try:
        fh.seek(0)
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return True
        with contextlib.suppress(OSError):
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        return False
    finally:
        fh.close()


def validate_install_dir(raw_dir: str) -> pathlib.Path:
    """拒绝驱动器根目录和公共父目录，防止卸载误删无关文件（S07）。"""
    if not raw_dir or not raw_dir.strip():
        raise RuntimeError("请指定有效的安装目录。")
    p = pathlib.Path(raw_dir.strip()).expanduser().resolve()
    if p == p.parent:
        raise RuntimeError(f"禁止直接安装到驱动器根目录：{p}，请选择专属子目录（例如 {p}\\Cduo）。")
    forbidden_exact = {
        pathlib.Path.home().resolve(),
        pathlib.Path(os.environ.get("WINDIR", r"C:\Windows")).resolve(),
        pathlib.Path(os.environ.get("ProgramFiles", r"C:\Program Files")).resolve(),
        pathlib.Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")).resolve(),
        pathlib.Path(os.environ.get("LOCALAPPDATA", str(pathlib.Path.home() / "AppData/Local"))).resolve(),
        pathlib.Path(os.environ.get("APPDATA", str(pathlib.Path.home() / "AppData/Roaming"))).resolve(),
        pathlib.Path(r"D:\APP").resolve(),
    }
    if p in forbidden_exact:
        raise RuntimeError(f"禁止直接安装到公共目录：{p}，请选择专属子目录（例如 {p / 'Cduo'}）。")
    # G4: 对所有非空已存在目录（即使名为 Cduo）都必须确认应用归属，防止误装/误删无关文件
    if p.exists() and any(p.iterdir()):
        has_marker = (p / "install_manifest.json").exists() or (p / "Cduo.exe").exists()
        if not has_marker:
            raise RuntimeError(f"所选目录 {p} 已包含其他文件且未检测到 Cduo 安装标记，请新建空目录以防冲突。")
    return p


def _remove_legacy_shim_if_cduo(install_dir: pathlib.Path, rel_name: str) -> None:
    """仅在目录属于 Cduo 且启动器内容确为 Cduo 时才清理旧启动器（G4）。"""
    lp = install_dir / rel_name
    if not lp.exists() or not lp.is_file():
        return
    try:
        head = lp.read_text(encoding="utf-8", errors="ignore")[:512].lower()
    except OSError:
        return
    if "cduo" in head or "claude" in head:
        with contextlib.suppress(OSError):
            lp.unlink()


def _stop_cduo_safely(log_cb) -> None:
    if not _cduo_running():
        return
    if _switch_lock_busy():
        raise RuntimeError("检测到 Cduo 正在执行账号切换或保存操作，请等待完成并退出后再安装。")
    log_cb("正在请求运行中的旧版 Cduo 安全退出…")
    ipc_reply = ""
    with contextlib.suppress(Exception):
        sock = QLocalSocket()
        sock.connectToServer(SINGLE_INSTANCE_KEY)
        if sock.waitForConnected(500):
            sock.write(QByteArray(b"QUIT\n"))
            sock.flush()
            sock.waitForBytesWritten(500)
            if sock.waitForReadyRead(1500):
                chunks = bytearray(bytes(sock.readAll()))
                t_read = time.time()
                while b"\n" not in chunks and time.time() - t_read < 1.0:
                    if sock.waitForReadyRead(200):
                        chunks.extend(bytes(sock.readAll()))
                    else:
                        break
                ipc_reply = chunks.decode("utf-8", errors="ignore").strip().upper()
            sock.disconnectFromServer()
    if ipc_reply == "BUSY":
        raise RuntimeError("运行中的 Cduo 报告当前正忙（正在切换或保存账号），请等待完成后再安装。")
    t0 = time.time()
    while _cduo_running() and time.time() - t0 < 6.0:
        time.sleep(0.25)
    if _cduo_running() and ipc_reply != "OK":
        # 兼容不返回 QUIT ACK 的旧版本（如 0.6.0-win）：尝试发送正常 WM_CLOSE 后再次严检锁
        subprocess.run(["taskkill", "/IM", "Cduo.exe"], capture_output=True, creationflags=_no_window_flags())
        t1 = time.time()
        while _cduo_running() and time.time() - t1 < 3.0:
            time.sleep(0.25)
    if _cduo_running():
        if _switch_lock_busy():
            raise RuntimeError("检测到 Cduo 仍持有切换锁，已取消安装以防损坏登录态。")
        raise RuntimeError("无法确认旧版 Cduo 已安全退出，请先在右下角托盘右键退出 Cduo 后重试安装。")


def _create_shortcut(lnk_path: pathlib.Path, target: pathlib.Path, workdir: pathlib.Path, ico: pathlib.Path) -> None:
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    esc = lambda s: str(s).replace("'", "''")
    ico_line = f"$sc.IconLocation = '{esc(ico)},0';" if ico.exists() else ""
    ps = (
        "$w = New-Object -ComObject WScript.Shell;"
        f"$sc = $w.CreateShortcut('{esc(lnk_path)}');"
        f"$sc.TargetPath = '{esc(target)}';"
        f"$sc.WorkingDirectory = '{esc(workdir)}';"
        "$sc.Description = 'Cduo — Claude 桌面版账号切换';"
        f"{ico_line}"
        "$sc.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        capture_output=True, creationflags=_no_window_flags(), check=True,
    )


def _write_uninstall_script(install_dir: pathlib.Path, manifest_path: pathlib.Path) -> pathlib.Path:
    """生成严格安全卸载脚本：白名单 + LiteralPath + 单引号转义 + 错误报告（G5/G10）。"""
    ps1 = install_dir / "uninstall.ps1"
    esc = lambda s: str(s).replace("'", "''")
    inst_lit = esc(install_dir.resolve())
    man_lit = esc(manifest_path.resolve())
    body = f'''param([switch]$PurgeData)
$ErrorActionPreference = "Continue"
$Errors = New-Object System.Collections.Generic.List[string]
$LockPath = Join-Path $env:USERPROFILE ".cduo\\.switch.lock"
if (Test-Path -LiteralPath $LockPath) {{
    try {{
        $fs = [System.IO.File]::Open($LockPath, 'Open', 'ReadWrite', 'None')
        $fs.Close()
    }} catch {{
        Write-Host "检测到 Cduo 正在执行切换操作，请等待完成后再卸载。"
        exit 1
    }}
}}
$running = Get-Process -Name Cduo -ErrorAction SilentlyContinue
if ($running) {{
    $running | ForEach-Object {{ $_.CloseMainWindow() | Out-Null }}
    Start-Sleep -Milliseconds 1200
    if (Get-Process -Name Cduo -ErrorAction SilentlyContinue) {{
        Write-Host "请先在右下角系统托盘右键退出 Cduo 后再运行卸载。"
        exit 1
    }}
}}
$tq = & schtasks /Query /TN "CduoTick" 2>&1
if ($LASTEXITCODE -eq 0) {{
    $td = & schtasks /Delete /F /TN "CduoTick" 2>&1
    if ($LASTEXITCODE -ne 0) {{
        $Errors.Add("清理计划任务 CduoTick 失败：$td")
    }}
}} else {{
    $tqs = ($tq | Out-String)
    if ($tqs -notmatch "cannot find|找不到") {{
        $Errors.Add("查询计划任务 CduoTick 异常：$tqs")
    }}
}}
try {{ Remove-ItemProperty -LiteralPath "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" -Name "Cduo" -ErrorAction Stop }} catch [System.Management.Automation.ItemNotFoundException] {{}} catch [System.Management.Automation.PSArgumentException] {{}} catch {{ $Errors.Add("移除自启动项失败：$_") }}
foreach ($lnk in @("$env:APPDATA\\Microsoft\\Windows\\Start Menu\\Programs\\Cduo.lnk", (Join-Path ([Environment]::GetFolderPath('Desktop')) "Cduo.lnk"))) {{
    if (Test-Path -LiteralPath $lnk) {{
        try {{ Remove-Item -LiteralPath $lnk -Force -ErrorAction Stop }} catch {{ $Errors.Add("删除快捷方式失败($lnk)：$_") }}
    }}
}}
if (Test-Path -LiteralPath "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Cduo") {{
    try {{ Remove-Item -LiteralPath "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Cduo" -Recurse -Force -ErrorAction Stop }} catch {{ $Errors.Add("移除卸载注册表项失败：$_") }}
}}
$InstallDir = [System.IO.Path]::GetFullPath('{inst_lit}').TrimEnd('\\')
$ManifestPath = [System.IO.Path]::GetFullPath('{man_lit}')
$AllowedFiles = @("Cduo.exe", "cduo.ico", "cduo.cmd", "cduo")
$ToDelete = @($AllowedFiles)
if (Test-Path -LiteralPath $ManifestPath) {{
    try {{
        $parsed = (Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json).files
        $ToDelete = $parsed | Where-Object {{ $_ -and ($AllowedFiles -contains $_) }}
    }} catch {{
        $Errors.Add("读取安装清单失败，已回退到白名单：$($_.Exception.Message)")
    }}
}}
foreach ($rel in $ToDelete) {{
    $fp = [System.IO.Path]::GetFullPath((Join-Path $InstallDir $rel))
    if (-not $fp.StartsWith($InstallDir + '\\', [System.StringComparison]::OrdinalIgnoreCase)) {{
        $Errors.Add("跳过越界路径：$rel")
        continue
    }}
    if (Test-Path -LiteralPath $fp) {{
        try {{ Remove-Item -LiteralPath $fp -Force -ErrorAction Stop }} catch {{ $Errors.Add("删除文件失败($rel)：$_") }}
    }}
}}
if ($PurgeData) {{
    $DataDir = Join-Path $env:USERPROFILE ".cduo"
    if (Test-Path -LiteralPath $DataDir) {{
        try {{ Remove-Item -LiteralPath $DataDir -Recurse -Force -ErrorAction Stop }} catch {{ $Errors.Add("清理用户数据失败：$_") }}
    }}
}}
if (Test-Path -LiteralPath $ManifestPath) {{
    try {{ Remove-Item -LiteralPath $ManifestPath -Force -ErrorAction Stop }} catch {{ $Errors.Add("删除清单失败：$_") }}
}}
$SelfEsc = (Join-Path $InstallDir "uninstall.ps1").Replace("'", "''")
$DirEsc = $InstallDir.Replace("'", "''")
if ($Errors.Count -gt 0) {{
    Write-Host "卸载存在以下问题："
    $Errors | ForEach-Object {{ Write-Host "  - $_" }}
    exit 1
}}
# 仅在安装目录彻底清空且 uninstall.ps1 哈希仍匹配本次脚本时才清理，防止同目录快速重装误删新版（G4/G5/S07）
$SelfPath = Join-Path $InstallDir "uninstall.ps1"
$SelfHash = if (Test-Path -LiteralPath $SelfPath) {{ (Get-FileHash -Algorithm SHA256 -LiteralPath $SelfPath).Hash }} else {{ "" }}
$CleanupCode = "Start-Sleep -Milliseconds 900; if (Test-Path -LiteralPath '$SelfEsc') {{ if ('$SelfHash' -and ((Get-FileHash -Algorithm SHA256 -LiteralPath '$SelfEsc').Hash -eq '$SelfHash')) {{ Remove-Item -LiteralPath '$SelfEsc' -Force -ErrorAction SilentlyContinue }} }}; if (Test-Path -LiteralPath '$DirEsc') {{ if ((Get-ChildItem -LiteralPath '$DirEsc' -Force | Measure-Object).Count -eq 0) {{ Remove-Item -LiteralPath '$DirEsc' -Force -ErrorAction SilentlyContinue }} }}"
$Enc = [Convert]::ToBase64String([System.Text.Encoding]::Unicode.GetBytes($CleanupCode))
Start-Process powershell -WindowStyle Hidden -ArgumentList @("-NoProfile", "-EncodedCommand", $Enc)
Write-Host "✓ Cduo 已安全卸载（仅移除白名单文件）。"
'''
    # Windows PowerShell 5.1 读取无 BOM UTF-8 会按 GBK 解析中文，导致引号错乱；必须写 UTF-8 BOM（T44）
    ps1.write_text(body, encoding="utf-8-sig")
    return ps1


def perform_install(opts: dict, log_cb=None, prog_cb=None) -> pathlib.Path:
    emit_log = log_cb or (lambda _m: None)
    emit_prog = prog_cb or (lambda _v: None)

    src_exe, src_ico, _ = payload_paths()
    if not src_exe.exists():
        raise RuntimeError(f"安装包内缺少主程序文件：{src_exe}")

    install_dir = validate_install_dir(opts["install_dir"])
    dst_exe = install_dir / "Cduo.exe"
    dst_ico = install_dir / "cduo.ico"

    emit_prog(12)
    _stop_cduo_safely(emit_log)

    # 清理旧版本遗留的后台计划任务 CduoTick，并明确报告结果（G11）
    emit_prog(24)
    q_task = subprocess.run(
        ["schtasks", "/Query", "/TN", "CduoTick"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=_no_window_flags(),
    )
    if q_task.returncode == 0:
        d_task = subprocess.run(
            ["schtasks", "/Delete", "/F", "/TN", "CduoTick"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            creationflags=_no_window_flags(),
        )
        if d_task.returncode == 0:
            emit_log("已清理旧版后台计划任务 CduoTick")
        else:
            emit_log(f"⚠ 警告：旧版计划任务 CduoTick 删除失败（{(d_task.stderr or d_task.stdout).strip()[:120]}）")
    else:
        q_out = f"{q_task.stdout or ''} {q_task.stderr or ''}".strip()
        if "cannot find" in q_out.lower() or "找不到" in q_out:
            emit_log("未发现遗留计划任务 CduoTick（正常）。")
        else:
            emit_log(f"⚠ 提示：查询计划任务 CduoTick 返回异常（{q_out[:120]}）")

    emit_prog(36)
    emit_log(f"创建安装目录：{install_dir}")
    install_dir.mkdir(parents=True, exist_ok=True)

    installed_files = ["Cduo.exe"]
    emit_log("复制主程序 Cduo.exe …")
    shutil.copy2(src_exe, dst_exe)
    if src_ico.exists():
        shutil.copy2(src_ico, dst_ico)
        installed_files.append("cduo.ico")
    for legacy_shim in ("cduo.cmd", "cduo"):
        _remove_legacy_shim_if_cduo(install_dir, legacy_shim)

    manifest_path = install_dir / "install_manifest.json"
    uninstall_ps1 = _write_uninstall_script(install_dir, manifest_path)
    installed_files.extend(["uninstall.ps1", "install_manifest.json"])
    import json
    manifest_path.write_text(
        json.dumps({"app": APP_NAME, "version": APP_VERSION, "files": installed_files}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    emit_prog(64)

    if opts.get("shortcut_desktop", True):
        desk = pathlib.Path(os.path.join(os.path.expanduser("~"), "Desktop"))
        with contextlib.suppress(Exception):
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                capture_output=True, text=True, creationflags=_no_window_flags(),
            ).stdout.strip()
            if out:
                desk = pathlib.Path(out)
        _create_shortcut(desk / "Cduo.lnk", dst_exe, install_dir, dst_ico)
        emit_log(f"已创建桌面快捷方式：{desk / 'Cduo.lnk'}")

    if opts.get("shortcut_start", True):
        appdata = os.environ.get("APPDATA") or str(pathlib.Path.home() / "AppData" / "Roaming")
        sm = pathlib.Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Cduo.lnk"
        _create_shortcut(sm, dst_exe, install_dir, dst_ico)
        emit_log(f"已创建开始菜单快捷方式：{sm}")

    emit_prog(84)
    if opts.get("autostart", False):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH) as k:
            winreg.SetValueEx(k, "Cduo", 0, winreg.REG_SZ, f'"{dst_exe}" --minimized')
        emit_log("已开启开机自动启动（最小化到托盘）")

    size_kb = max(1, int(round(dst_exe.stat().st_size / 1024)))
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_PATH) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, "Cduo (Windows)")
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, str(dst_exe))
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, size_kb)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(
            k, "UninstallString", 0, winreg.REG_SZ,
            f'powershell -NoProfile -ExecutionPolicy Bypass -File "{uninstall_ps1}"',
        )
    emit_log("已注册 Windows「已安装的应用」卸载项")
    emit_prog(100)
    emit_log("✓ 安装全部完成（已有 ~/.cduo 账号数据已完整保留）！")
    return dst_exe


class InstallWorker(QThread):
    log_sig = pyqtSignal(str)
    prog_sig = pyqtSignal(int)
    done_sig = pyqtSignal(bool, str)

    def __init__(self, opts: dict):
        super().__init__()
        self._opts = opts

    def run(self):
        try:
            exe = perform_install(self._opts, log_cb=self.log_sig.emit, prog_cb=self.prog_sig.emit)
            self.done_sig.emit(True, str(exe))
        except Exception as e:
            self.done_sig.emit(False, str(e))


class SetupWizardWindow(QWidget):
    def __init__(self, initial_dir: str | None = None):
        super().__init__()
        self._installed_exe: str = ""
        self._worker: InstallWorker | None = None
        self.setWindowTitle(f"安装 {APP_NAME} {APP_VERSION}")
        self.setFixedSize(590, 420)

        _, ico_path, _ = payload_paths()
        self.setWindowIcon(QIcon(str(ico_path)) if ico_path.exists() else QIcon(build_brand_pixmap(64)))

        self.setStyleSheet(
            "QWidget { background-color: #F7F6F2; color: #18181B; font-family: 'Microsoft YaHei UI'; }"
            "QFrame#SideBar { background-color: #EFECE6; border-right: 1px solid #E2DED5; }"
            "QFrame#ContentCard { background-color: #FFFFFF; border: 1px solid #E6E3DC; border-radius: 14px; }"
            "QLineEdit { background: #FFFFFF; border: 1px solid #D5D1C8; border-radius: 8px; padding: 7px 10px; color: #18181B; }"
            "QLineEdit:focus { border-color: #D97757; }"
            "QCheckBox { spacing: 8px; background: transparent; }"
            "QPushButton { background: #EFECE6; color: #18181B; border: 1px solid #DCD8CF; border-radius: 9px; padding: 7px 16px; font-weight: 600; }"
            "QPushButton:hover { background: #E5E1D8; }"
            "QPushButton:disabled { background: #F2F0EB; color: #A1A1AA; border-color: #E7E4DD; }"
            "QPushButton#PrimaryBtn { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #D97757, stop:1 #C4603E); color: #FFFFFF; border: none; }"
            "QPushButton#PrimaryBtn:hover { background: #CE6A49; }"
            "QProgressBar { background: #ECEAE4; border: none; border-radius: 5px; height: 10px; }"
            "QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #D97757, stop:1 #E08A68); border-radius: 5px; }"
            "QTextEdit { background: #FAF9F6; border: 1px solid #E6E3DC; border-radius: 8px; padding: 6px; color: #3F3F46; }"
        )

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QFrame()
        side.setObjectName("SideBar")
        side.setFixedWidth(176)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(20, 24, 18, 20)
        sl.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(build_brand_pixmap(48))
        logo.setStyleSheet("background: transparent;")
        sl.addWidget(logo)
        t_name = QLabel(APP_NAME)
        t_name.setFont(QFont("Microsoft YaHei UI", 15, QFont.Bold))
        t_name.setStyleSheet("background: transparent; color: #18181B;")
        t_ver = QLabel(f"精简切号版安装向导\n{APP_VERSION}")
        t_ver.setFont(QFont("Microsoft YaHei UI", 8))
        t_ver.setStyleSheet("background: transparent; color: #71717A;")
        sl.addWidget(t_name)
        sl.addWidget(t_ver)
        sl.addSpacing(12)

        self._step_labels: list[QLabel] = []
        for title in ("1. 欢迎使用", "2. 路径与选项", "3. 正在安装", "4. 安装完成"):
            lbl = QLabel(title)
            lbl.setFont(QFont("Microsoft YaHei UI", 9))
            lbl.setStyleSheet("background: transparent; padding: 5px 8px; border-radius: 7px;")
            sl.addWidget(lbl)
            self._step_labels.append(lbl)
        sl.addStretch(1)
        foot_l = QLabel("无需管理员权限\n安全保留已有账号数据")
        foot_l.setFont(QFont("Microsoft YaHei UI", 7))
        foot_l.setStyleSheet("background: transparent; color: #8A8A94;")
        sl.addWidget(foot_l)
        root.addWidget(side)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(22, 22, 22, 18)
        rl.setSpacing(14)
        self.stack = QStackedWidget()
        rl.addWidget(self.stack, 1)

        # Page 0: 欢迎
        p0 = QFrame()
        p0.setObjectName("ContentCard")
        l0 = QVBoxLayout(p0)
        l0.setContentsMargins(22, 22, 22, 20)
        l0.setSpacing(12)
        h0 = QLabel("欢迎安装 Cduo")
        h0.setFont(QFont("Microsoft YaHei UI", 14, QFont.Bold))
        h0.setStyleSheet("background: transparent;")
        d0 = QLabel("Cduo 精简版专注于稳定可靠的 Claude 桌面版切换：")
        d0.setWordWrap(True)
        d0.setStyleSheet("background: transparent; color: #52525B;")
        l0.addWidget(h0)
        l0.addWidget(d0)
        for ft, fd in (
            ("稳定桌面切号", "隔离多账号登录态与 Cookies，严格校验账号身份后再确认切换。"),
            ("零联网、零 CLI 耦合", "不统计用量、不刷新令牌、不改动 Claude Code CLI 登录。"),
            ("本机备份与恢复", "每次切号前自动备份，失败可对称回滚或手动恢复历史版本。"),
            ("系统托盘快捷切号", "关闭窗口可缩到右下角托盘，并自动清理旧版计划任务。"),
        ):
            row = QLabel(f"<b style='color:#C4603E;'>●</b> <b>{ft}</b>　<span style='color:#66666E;'>{fd}</span>")
            row.setWordWrap(True)
            row.setStyleSheet("background: transparent; font-size: 12px;")
            l0.addWidget(row)
        l0.addStretch(1)
        self.stack.addWidget(p0)

        # Page 1: 路径与选项
        p1 = QFrame()
        p1.setObjectName("ContentCard")
        l1 = QVBoxLayout(p1)
        l1.setContentsMargins(22, 20, 22, 18)
        l1.setSpacing(11)
        h1 = QLabel("选择安装位置与快捷方式")
        h1.setFont(QFont("Microsoft YaHei UI", 13, QFont.Bold))
        h1.setStyleSheet("background: transparent;")
        l1.addWidget(h1)

        dir_lbl = QLabel("安装文件夹：")
        dir_lbl.setFont(QFont("Microsoft YaHei UI", 9, QFont.Bold))
        dir_lbl.setStyleSheet("background: transparent;")
        l1.addWidget(dir_lbl)

        dir_row = QHBoxLayout()
        self.dir_edit = QLineEdit(initial_dir or default_install_dir())
        btn_browse = QPushButton("浏览…")
        btn_browse.setFixedHeight(34)
        btn_browse.clicked.connect(self._browse_dir)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(btn_browse)
        l1.addLayout(dir_row)

        l1.addSpacing(4)
        self.cb_desktop = QCheckBox("创建桌面快捷方式")
        self.cb_desktop.setChecked(True)
        self.cb_start = QCheckBox("创建开始菜单快捷方式")
        self.cb_start.setChecked(True)
        self.cb_autostart = QCheckBox("开机自动启动 Cduo（启动后最小化到托盘）")
        self.cb_autostart.setChecked(False)
        for cb in (self.cb_desktop, self.cb_start, self.cb_autostart):
            l1.addWidget(cb)
        l1.addStretch(1)
        self.stack.addWidget(p1)

        # Page 2: 安装进度
        p2 = QFrame()
        p2.setObjectName("ContentCard")
        l2 = QVBoxLayout(p2)
        l2.setContentsMargins(22, 20, 22, 18)
        l2.setSpacing(10)
        h2 = QLabel("正在安装 Cduo…")
        h2.setFont(QFont("Microsoft YaHei UI", 13, QFont.Bold))
        h2.setStyleSheet("background: transparent;")
        self.prog_bar = QProgressBar()
        self.prog_bar.setRange(0, 100)
        self.prog_bar.setTextVisible(False)
        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setFont(QFont("Consolas", 8))
        l2.addWidget(h2)
        l2.addWidget(self.prog_bar)
        l2.addWidget(self.log_box, 1)
        self.stack.addWidget(p2)

        # Page 3: 完成
        p3 = QFrame()
        p3.setObjectName("ContentCard")
        l3 = QVBoxLayout(p3)
        l3.setContentsMargins(22, 24, 22, 20)
        l3.setSpacing(12)
        h3 = QLabel("✓  Cduo 安装完成！")
        h3.setFont(QFont("Microsoft YaHei UI", 14, QFont.Bold))
        h3.setStyleSheet("background: transparent; color: #059669;")
        self.done_summary = QLabel("")
        self.done_summary.setWordWrap(True)
        self.done_summary.setStyleSheet("background: transparent; color: #52525B;")
        tip3 = QLabel("需要卸载时，可在 Windows「设置 → 应用 → 已安装的应用」中随时卸载 Cduo。")
        tip3.setWordWrap(True)
        tip3.setStyleSheet(
            "background: #FAF8F4; border: 1px solid #EAE6DD; border-radius: 10px; padding: 10px 12px; color: #66666E; font-size: 11px;"
        )
        self.cb_launch = QCheckBox("完成并立即启动 Cduo")
        self.cb_launch.setChecked(True)
        self.cb_launch.setFont(QFont("Microsoft YaHei UI", 9, QFont.Bold))
        l3.addWidget(h3)
        l3.addWidget(self.done_summary)
        l3.addWidget(tip3)
        l3.addWidget(self.cb_launch)
        l3.addStretch(1)
        self.stack.addWidget(p3)

        nav = QHBoxLayout()
        nav.setSpacing(8)
        self.btn_back = QPushButton("上一步")
        self.btn_back.setFixedHeight(36)
        self.btn_back.clicked.connect(lambda: self.set_page(0))
        self.btn_next = QPushButton("下一步")
        self.btn_next.setObjectName("PrimaryBtn")
        self.btn_next.setFixedHeight(36)
        self.btn_next.clicked.connect(self._go_next)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.clicked.connect(self.close)
        nav.addWidget(self.btn_cancel)
        nav.addStretch(1)
        nav.addWidget(self.btn_back)
        nav.addWidget(self.btn_next)
        rl.addLayout(nav)
        root.addWidget(right, 1)
        self.set_page(0)

    def showEvent(self, event):
        super().showEvent(event)
        apply_win11_titlebar(self)

    def set_page(self, idx: int):
        self.stack.setCurrentIndex(idx)
        for i, lbl in enumerate(self._step_labels):
            if i == idx:
                lbl.setStyleSheet("background-color: #FFFFFF; color: #C4603E; font-weight: bold; padding: 6px 9px; border-radius: 8px;")
            elif i < idx:
                lbl.setStyleSheet("background: transparent; color: #059669; padding: 6px 9px; border-radius: 8px;")
            else:
                lbl.setStyleSheet("background: transparent; color: #71717A; padding: 6px 9px; border-radius: 8px;")
        if idx == 0:
            self.btn_back.hide(); self.btn_cancel.show(); self.btn_cancel.setEnabled(True)
            self.btn_next.setText("下一步"); self.btn_next.setEnabled(True)
        elif idx == 1:
            self.btn_back.show(); self.btn_back.setEnabled(True); self.btn_cancel.show(); self.btn_cancel.setEnabled(True)
            self.btn_next.setText("开始安装"); self.btn_next.setEnabled(True)
        elif idx == 2:
            self.btn_back.show(); self.btn_back.setEnabled(False); self.btn_cancel.setEnabled(False)
            self.btn_next.setText("安装中…"); self.btn_next.setEnabled(False)
        elif idx == 3:
            self.btn_back.hide(); self.btn_cancel.hide()
            self.btn_next.setText("完成"); self.btn_next.setEnabled(True)

    def _browse_dir(self):
        cur = self.dir_edit.text().strip() or default_install_dir()
        picked = QFileDialog.getExistingDirectory(self, "选择 Cduo 安装目录", cur)
        if picked:
            p = pathlib.Path(picked)
            if p.name.lower() != "cduo":
                p = p / "Cduo"
            self.dir_edit.setText(str(p))

    def _go_next(self):
        cur = self.stack.currentIndex()
        if cur == 0:
            self.set_page(1)
        elif cur == 1:
            if not self.dir_edit.text().strip():
                QMessageBox.warning(self, "路径无效", "请指定有效的安装目录。")
                return
            self._start_install()
        elif cur == 3:
            if self.cb_launch.isChecked() and self._installed_exe and pathlib.Path(self._installed_exe).exists():
                subprocess.Popen(["explorer.exe", self._installed_exe])
            self.close()

    def _start_install(self):
        self.set_page(2)
        self.log_box.clear()
        self.prog_bar.setValue(0)
        opts = {
            "install_dir": self.dir_edit.text().strip(),
            "shortcut_desktop": self.cb_desktop.isChecked(),
            "shortcut_start": self.cb_start.isChecked(),
            "autostart": self.cb_autostart.isChecked(),
        }
        self._worker = InstallWorker(opts)
        self._worker.log_sig.connect(self.log_box.append)
        self._worker.prog_sig.connect(self.prog_bar.setValue)
        self._worker.done_sig.connect(self._on_done)
        self._worker.start()

    def _on_done(self, ok: bool, detail: str):
        if not ok:
            QMessageBox.critical(self, "安装失败", f"安装过程中发生错误：\n{detail}")
            self.set_page(1)
            return
        self._installed_exe = detail
        self.done_summary.setText(f"主程序已安装到：\n{detail}")
        self.set_page(3)


def main():
    argv = sys.argv[1:]
    if "--silent" in argv:
        target_dir = default_install_dir()
        if "--dir" in argv:
            i = argv.index("--dir")
            if i + 1 < len(argv):
                target_dir = argv[i + 1]
        exe = perform_install({
            "install_dir": target_dir,
            "shortcut_desktop": True,
            "shortcut_start": True,
            "autostart": "--autostart" in argv,
        }, log_cb=lambda m: print(m, flush=True))
        if "--launch" in argv:
            subprocess.Popen(["explorer.exe", str(exe)])
        return

    shot_out = None
    shot_page = 0
    if "--screenshot" in argv:
        i = argv.index("--screenshot")
        if i + 1 < len(argv):
            shot_out = argv[i + 1]
    if "--page" in argv:
        i = argv.index("--page")
        if i + 1 < len(argv):
            shot_page = int(argv[i + 1])

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName(f"{APP_NAME} Setup")

    win = SetupWizardWindow()
    if shot_out:
        win.set_page(shot_page)
    win.show()

    if shot_out:
        def _grab():
            app.processEvents()
            win.grab().save(shot_out, "PNG")
            app.quit()
        QTimer.singleShot(250, _grab)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
