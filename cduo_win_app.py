"""Cduo Windows 精简纯切号客户端（PyQt5 Windows 11 风格 + 系统托盘）。

仅保留核心桌面版切号能力（不联网、不统计用量、不修改 Claude Code CLI 凭据）：
- 实时本地检测 Claude 桌面版当前登录账号与各快照健康状态
- 独立账号卡片 + 一键切号 + 切换阶段进度提示 + 严格身份确认（拒绝假成功）
- 添加账号 / 官方桌面版登录向导（禁止 UUID 越权覆盖）
- 账号重命名 / 移除 / 本机备份与对称恢复 / 环境自检 / 浅色与深色主题
- 系统托盘快捷切号（与主面板共用统一忙碌锁）
- 支持 PyInstaller 单文件打包，--tick 为无操作兼容入口
"""
from __future__ import annotations

import contextlib
import ctypes
import datetime as dt
import importlib.machinery
import importlib.util
import io
import json
import math
import os
import pathlib
import re
import subprocess
import sys
import winreg

# Windows --windowed / pythonw.exe 无控制台启动时 sys.stdout / sys.stderr 为 None，提前兜底
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from PyQt5.QtCore import (
    QByteArray,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QThread,
    QTimer,
    pyqtSignal,
)
from PyQt5.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


# ───────────────────────── 核心模块加载 ─────────────────────────

def _resource_root() -> pathlib.Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return pathlib.Path(sys._MEIPASS)
    return pathlib.Path(__file__).resolve().parent


def load_cduo():
    root = _resource_root()
    src = root / "cduo"
    if not src.exists():
        alt = pathlib.Path(sys.executable).resolve().parent / "cduo"
        if alt.exists():
            src = alt
    loader = importlib.machinery.SourceFileLoader("cduo", str(src))
    spec = importlib.util.spec_from_loader("cduo", loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["cduo"] = mod
    loader.exec_module(mod)
    return mod


cduo = load_cduo()


# ───────────────────────── 主题配色与 Windows 11 DWM ─────────────────────────

THEMES = {
    "light": {
        "dark": False,
        "bg": "#F7F6F2",
        "surface": "#FFFFFF",
        "surface_active": "#FFFDFB",
        "border": "#E7E4DD",
        "border_hover": "#CFCAC0",
        "border_strong": "#D5D1C8",
        "active_border": "#D97757",
        "text": "#18181B",
        "subtext": "#66666E",
        "muted": "#96969F",
        "btn_bg": "#F1EFEA",
        "btn_hover": "#E6E3DC",
        "btn_text": "#18181B",
        "btn_disabled_bg": "#F4F3EF",
        "btn_disabled_text": "#A1A1AA",
        "accent": "#D97757",
        "accent_end": "#C4603E",
        "accent_hover": "#CE6A49",
        "accent_text": "#FFFFFF",
        "badge_cur_bg": "#EAF2FF",
        "badge_cur_text": "#1D64D8",
        "badge_ok_bg": "#ECFDF5",
        "badge_ok_text": "#059669",
        "badge_warn_bg": "#FEF3C7",
        "badge_warn_text": "#B45309",
        "badge_err_bg": "#FEE2E2",
        "badge_err_text": "#DC2626",
        "badge_neutral_bg": "#F2F1ED",
        "badge_neutral_text": "#71717A",
        "banner_bg": "#FDF2EC",
        "banner_text": "#9C4221",
        "banner_border": "#F5D4C3",
        "ok_bg": "#ECFDF5",
        "ok_text": "#065F46",
        "ok_border": "#A7F3D0",
        "err_bg": "#FEF2F2",
        "err_text": "#991B1B",
        "err_border": "#FECACA",
        "info_bg": "#EFF6FF",
        "info_text": "#1E40AF",
        "info_border": "#BFDBFE",
        "divider": "#EEEDE8",
        "input_bg": "#FFFFFF",
        "pill_bg": "#F2F0EB",
        "menu_bg": "#FFFFFF",
        "menu_hover": "#F3F1EC",
        "menu_border": "#DCD8CF",
        "shadow_alpha": 16,
    },
    "dark": {
        "dark": True,
        "bg": "#111114",
        "surface": "#1B1B20",
        "surface_active": "#211C1A",
        "border": "#2A2A33",
        "border_hover": "#3D3D4A",
        "border_strong": "#3A3A46",
        "active_border": "#E08463",
        "text": "#F4F4F5",
        "subtext": "#A1A1AA",
        "muted": "#71717A",
        "btn_bg": "#26262E",
        "btn_hover": "#32323C",
        "btn_text": "#F4F4F5",
        "btn_disabled_bg": "#212128",
        "btn_disabled_text": "#63636D",
        "accent": "#E08463",
        "accent_end": "#C96745",
        "accent_hover": "#EA9171",
        "accent_text": "#FFFFFF",
        "badge_cur_bg": "#1A2B48",
        "badge_cur_text": "#7CB5FF",
        "badge_ok_bg": "#132E25",
        "badge_ok_text": "#34D399",
        "badge_warn_bg": "#362A14",
        "badge_warn_text": "#FBBF24",
        "badge_err_bg": "#3F1D24",
        "badge_err_text": "#F87171",
        "badge_neutral_bg": "#27272E",
        "badge_neutral_text": "#A1A1AA",
        "banner_bg": "#2B1E18",
        "banner_text": "#F5B599",
        "banner_border": "#4A3126",
        "ok_bg": "#112921",
        "ok_text": "#6EE7B7",
        "ok_border": "#1F4D3C",
        "err_bg": "#32171D",
        "err_text": "#FCA5A5",
        "err_border": "#5A2530",
        "info_bg": "#17253B",
        "info_text": "#93C5FD",
        "info_border": "#264066",
        "divider": "#26262E",
        "input_bg": "#16161B",
        "pill_bg": "#25252D",
        "menu_bg": "#1E1E24",
        "menu_hover": "#2B2B34",
        "menu_border": "#383844",
        "shadow_alpha": 0,
    },
}

AVATAR_PALETTE = [
    ("#FCEEE8", "#C2532D", "#3A231B", "#F5A585"),
    ("#EAF2FF", "#1D64D8", "#1B2A44", "#7CB5FF"),
    ("#ECFDF5", "#047857", "#143026", "#34D399"),
    ("#FEF3C7", "#B45309", "#362A14", "#FBBF24"),
    ("#F3E8FF", "#7E22CE", "#2D1D3D", "#C084FC"),
    ("#F1F5F9", "#334155", "#242B35", "#94A3B8"),
]


def avatar_colors(name: str, dark: bool) -> tuple[str, str]:
    idx = sum(ord(ch) for ch in (name or "a")) % len(AVATAR_PALETTE)
    l_bg, l_fg, d_bg, d_fg = AVATAR_PALETTE[idx]
    return (d_bg, d_fg) if dark else (l_bg, l_fg)


def windows_prefers_dark() -> bool:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as k:
            val, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
            return int(val) == 0
    except Exception:
        return False


def apply_win11_titlebar(widget: QWidget, theme: dict) -> None:
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        dark_val = ctypes.c_int(1 if theme["dark"] else 0)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark_val), ctypes.sizeof(dark_val))
        c = QColor(theme["bg"])
        colorref = ctypes.c_int((c.blue() << 16) | (c.green() << 8) | c.red())
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colorref), ctypes.sizeof(colorref))
        tc = QColor(theme["text"])
        tref = ctypes.c_int((tc.blue() << 16) | (tc.green() << 8) | tc.red())
        dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(tref), ctypes.sizeof(tref))
    except Exception:
        pass


def apply_win11_rounded_popup(widget: QWidget, theme: dict) -> None:
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        pref = ctypes.c_int(2)
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        dark_val = ctypes.c_int(1 if theme["dark"] else 0)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark_val), ctypes.sizeof(dark_val))
    except Exception:
        pass


def style_menu(menu: QMenu, theme: dict) -> QMenu:
    menu.setAttribute(Qt.WA_TranslucentBackground, False)
    menu.setFont(QFont("Microsoft YaHei UI", 9))
    menu.setStyleSheet(
        f"QMenu {{ background-color: {theme['menu_bg']}; color: {theme['text']}; "
        f"  border: 1px solid {theme['menu_border']}; padding: 6px; }}"
        f"QMenu::item {{ background-color: transparent; color: {theme['text']}; "
        f"  padding: 7px 14px 7px 12px; margin: 1px 0; border-radius: 6px; }}"
        f"QMenu::item:selected {{ background-color: {theme['menu_hover']}; color: {theme['text']}; }}"
        f"QMenu::item:disabled {{ color: {theme['muted']}; }}"
        f"QMenu::separator {{ height: 1px; background-color: {theme['divider']}; margin: 5px 8px; }}"
        f"QMenu::icon {{ padding-left: 4px; }}"
    )
    menu.aboutToShow.connect(lambda m=menu, t=theme: apply_win11_rounded_popup(m, t))
    return menu


def make_styled_menu(theme: dict) -> QMenu:
    return style_menu(QMenu(None), theme)


class ThemedDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._dlg_theme = (
            parent._theme()
            if (parent is not None and hasattr(parent, "_theme"))
            else THEMES["dark" if windows_prefers_dark() else "light"]
        )
        t = self._dlg_theme
        self.setStyleSheet(
            f"QDialog {{ background-color: {t['bg']}; color: {t['text']}; font-family: 'Microsoft YaHei UI'; }}"
            f"QLabel {{ color: {t['text']}; background: transparent; }}"
            f"QCheckBox {{ color: {t['text']}; spacing: 7px; background: transparent; }}"
            f"QLineEdit, QTextEdit, QListWidget {{"
            f"  background-color: {t['input_bg']}; color: {t['text']};"
            f"  border: 1px solid {t['border_strong']}; border-radius: 8px; padding: 6px 9px;"
            f"}}"
            f"QLineEdit:focus, QTextEdit:focus {{ border-color: {t['accent']}; }}"
            f"QPushButton {{"
            f"  background-color: {t['btn_bg']}; color: {t['btn_text']};"
            f"  border: 1px solid {t['border']}; border-radius: 8px; padding: 6px 14px;"
            f"}}"
            f"QPushButton:hover {{ background-color: {t['btn_hover']}; }}"
            f"QPushButton:disabled {{ background-color: {t['btn_disabled_bg']}; color: {t['btn_disabled_text']}; }}"
            f"QPushButton#DlgPrimary {{"
            f"  background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {t['accent']}, stop:1 {t['accent_end']});"
            f"  color: {t['accent_text']}; border: none; font-weight: bold;"
            f"}}"
            f"QPushButton#DlgPrimary:hover {{ background: {t['accent_hover']}; }}"
        )

    def showEvent(self, event):
        super().showEvent(event)
        apply_win11_titlebar(self, self._dlg_theme)


# ───────────────────────── 纯矢量自绘图标 ─────────────────────────

def build_brand_pixmap(size: int = 64) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)

    margin = size * 0.04
    rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    grad = QLinearGradient(0, margin, size, size - margin)
    grad.setColorAt(0.0, QColor("#E07E5A"))
    grad.setColorAt(1.0, QColor("#B44E32"))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(rect, size * 0.26, size * 0.26)

    stroke = max(1.8, size * 0.075)
    r = size * 0.195
    offset = size * 0.13
    cy = size / 2.0
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 250), stroke))
    p.drawEllipse(QRectF(size / 2.0 - offset - r, cy - r, 2 * r, 2 * r))
    p.setPen(QPen(QColor(255, 255, 255, 192), stroke))
    p.drawEllipse(QRectF(size / 2.0 + offset - r, cy - r, 2 * r, 2 * r))
    p.end()
    return pm


def build_app_icon() -> QIcon:
    ico_file = _resource_root() / "assets" / "cduo.ico"
    if ico_file.exists():
        return QIcon(str(ico_file))
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128):
        icon.addPixmap(build_brand_pixmap(sz))
    return icon


def vector_icon(kind: str, color: str, size: int = 16) -> QIcon:
    """绘制高清晰抗锯齿单色图标（已移除几何失真的旧刷新图标）。"""
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(QPen(QColor(color), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)

    s = float(size)
    m = s * 0.16

    if kind == "moon":
        outer_p = QPainterPath()
        outer_p.addEllipse(QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60))
        cut_p = QPainterPath()
        cut_p.addEllipse(QRectF(s * 0.38, s * 0.14, s * 0.52, s * 0.52))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawPath(outer_p.subtracted(cut_p))
    elif kind == "sun":
        cx, cy, r = s * 0.5, s * 0.5, s * 0.18
        p.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
        for deg in range(0, 360, 45):
            rad = math.radians(deg)
            p.drawLine(
                QPointF(cx + math.cos(rad) * s * 0.29, cy + math.sin(rad) * s * 0.29),
                QPointF(cx + math.cos(rad) * s * 0.38, cy + math.sin(rad) * s * 0.38),
            )
    elif kind == "settings":
        ys = (s * 0.28, s * 0.50, s * 0.72)
        knobs = (s * 0.35, s * 0.66, s * 0.44)
        kr = s * 0.095
        for y, kx in zip(ys, knobs):
            p.drawLine(QPointF(m, y), QPointF(kx - kr, y))
            p.drawLine(QPointF(kx + kr, y), QPointF(s - m, y))
            p.drawEllipse(QRectF(kx - kr, y - kr, 2 * kr, 2 * kr))
    elif kind == "switch":
        y1, y2 = s * 0.34, s * 0.66
        p.drawLine(QPointF(m, y1), QPointF(s - m, y1))
        p.drawLine(QPointF(s - m - s * 0.16, y1 - s * 0.14), QPointF(s - m, y1))
        p.drawLine(QPointF(s - m - s * 0.16, y1 + s * 0.14), QPointF(s - m, y1))
        p.drawLine(QPointF(s - m, y2), QPointF(m, y2))
        p.drawLine(QPointF(m + s * 0.16, y2 - s * 0.14), QPointF(m, y2))
        p.drawLine(QPointF(m + s * 0.16, y2 + s * 0.14), QPointF(m, y2))
    elif kind == "plus":
        c = s * 0.5
        p.drawLine(QPointF(c, m + 1), QPointF(c, s - m - 1))
        p.drawLine(QPointF(m + 1, c), QPointF(s - m - 1, c))
    elif kind == "restore":
        rect = QRectF(m, m, s - 2 * m, s - 2 * m)
        p.drawArc(rect, 150 * 16, -290 * 16)
        p.drawLine(QPointF(m, s * 0.24), QPointF(m, s * 0.44))
        p.drawLine(QPointF(m, s * 0.44), QPointF(m + s * 0.18, s * 0.44))
        p.drawLine(QPointF(s * 0.5, s * 0.36), QPointF(s * 0.5, s * 0.54))
        p.drawLine(QPointF(s * 0.5, s * 0.54), QPointF(s * 0.64, s * 0.60))
    elif kind == "doctor":
        pts = [
            QPointF(m, s * 0.54),
            QPointF(s * 0.32, s * 0.54),
            QPointF(s * 0.43, s * 0.24),
            QPointF(s * 0.57, s * 0.78),
            QPointF(s * 0.68, s * 0.54),
            QPointF(s - m, s * 0.54),
        ]
        for a, b in zip(pts, pts[1:]):
            p.drawLine(a, b)
    elif kind == "export":
        cx = s * 0.5
        p.drawLine(QPointF(cx, s * 0.62), QPointF(cx, m + 1))
        p.drawLine(QPointF(cx - s * 0.16, m + s * 0.18), QPointF(cx, m + 1))
        p.drawLine(QPointF(cx + s * 0.16, m + s * 0.18), QPointF(cx, m + 1))
        p.drawLine(QPointF(m, s * 0.62), QPointF(m, s - m))
        p.drawLine(QPointF(m, s - m), QPointF(s - m, s - m))
        p.drawLine(QPointF(s - m, s - m), QPointF(s - m, s * 0.62))
    elif kind == "import":
        cx = s * 0.5
        p.drawLine(QPointF(cx, m + 1), QPointF(cx, s * 0.62))
        p.drawLine(QPointF(cx - s * 0.16, s * 0.45), QPointF(cx, s * 0.62))
        p.drawLine(QPointF(cx + s * 0.16, s * 0.45), QPointF(cx, s * 0.62))
        p.drawLine(QPointF(m, s * 0.62), QPointF(m, s - m))
        p.drawLine(QPointF(m, s - m), QPointF(s - m, s - m))
        p.drawLine(QPointF(s - m, s - m), QPointF(s - m, s * 0.62))
    elif kind == "more":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        r = s * 0.085
        for x in (s * 0.24, s * 0.50, s * 0.76):
            p.drawEllipse(QPointF(x, s * 0.5), r, r)
    p.end()
    return QIcon(pm)


def add_soft_shadow(widget: QWidget, alpha: int = 16, blur: int = 18, y_off: int = 3) -> None:
    if alpha <= 0:
        widget.setGraphicsEffect(None)
        return
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, y_off)
    eff.setColor(QColor(20, 18, 15, alpha))
    widget.setGraphicsEffect(eff)


# ───────────────────────── 后台线程与开机自启 ─────────────────────────

def run_captured(fn, *args, **kwargs):
    out, err = io.StringIO(), io.StringIO()
    ok = True
    res = None
    err_msg = ""
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            res = fn(*args, **kwargs)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            if code != 0:
                ok = False
                err_msg = (err.getvalue() or out.getvalue()).strip() or f"操作失败（退出码 {code}）"
        except Exception as e:
            ok = False
            err_msg = str(e) or type(e).__name__
    ansi_re = re.compile(r"\x1b\[[0-9;]*m")
    return ok, res, ansi_re.sub("", out.getvalue()).strip(), ansi_re.sub("", err_msg or err.getvalue()).strip()


class TaskWorker(QThread):
    """通用后台线程：业务结果走 result_ready，引用清理由原生 QThread.finished 驱动（S04）。"""
    progress = pyqtSignal(str, str)
    result_ready = pyqtSignal(bool, object, str, str)

    def __init__(self, fn, *args, pass_progress: bool = False, **kwargs):
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self._pass_progress = pass_progress

    def run(self):
        kw = dict(self._kwargs)
        if self._pass_progress:
            kw["progress_cb"] = lambda code, text: self.progress.emit(code, text)
        ok, res, out_txt, err_txt = run_captured(self._fn, *self._args, **kw)
        self.result_ready.emit(ok, res, out_txt, err_txt)


def win_autostart_enabled() -> bool:
    if sys.platform != "win32":
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            val, _ = winreg.QueryValueEx(k, "Cduo")
            return bool(val)
    except OSError:
        return False


def set_win_autostart(enabled: bool) -> None:
    if sys.platform != "win32":
        return
    run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            if getattr(sys, "frozen", False):
                cmd = f'"{sys.executable}" --minimized'
            else:
                pyw = pathlib.Path(sys.executable).with_name("pythonw.exe")
                exe = str(pyw) if pyw.exists() else sys.executable
                cmd = f'"{exe}" "{os.path.abspath(__file__)}" --minimized'
            winreg.SetValueEx(k, "Cduo", 0, winreg.REG_SZ, cmd)
        else:
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteValue(k, "Cduo")


# ───────────────────────── 精简账号卡片 ─────────────────────────

SNAPSHOT_BADGES = {
    "valid": ("快照正常", "badge_ok_bg", "badge_ok_text", "桌面快照正常，可随时切换"),
    "missing": ("待登录", "badge_neutral_bg", "badge_neutral_text", "尚未保存桌面登录快照"),
    "missing_session_key": ("快照失效", "badge_err_bg", "badge_err_text", "缺少 sessionKey 登录 Cookie，请重新登录"),
    "expired": ("已过期", "badge_warn_bg", "badge_warn_text", "登录 Cookie 已过期，请重新登录"),
    "corrupt": ("快照损坏", "badge_err_bg", "badge_err_text", "快照文件损坏，请重新登录并保存"),
    "uuid_mismatch": ("身份不符", "badge_err_bg", "badge_err_text", "快照 UUID 与账号配置不一致"),
    "locked": ("被占用", "badge_warn_bg", "badge_warn_text", "快照文件正被占用，请稍候重检"),
    "unknown": ("状态未知", "badge_warn_bg", "badge_warn_text", "快照不含可识别的登录 Cookie，请重新登录"),
}


class AccountCard(QFrame):
    switch_clicked = pyqtSignal(str)
    login_desktop_clicked = pyqtSignal(str)
    capture_clicked = pyqtSignal(str)
    rename_clicked = pyqtSignal(str)
    export_clicked = pyqtSignal(str)
    remove_clicked = pyqtSignal(str)

    def __init__(self, acct: dict, theme: dict, busy: bool, parent=None):
        super().__init__(parent)
        self.acct = acct
        self.name = acct["name"]
        self._theme = theme
        self._action_widgets: list[QPushButton] = []
        self.setObjectName("AccountCard")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(232)

        st_code = acct.get("snapshot_status") or "missing"
        is_cur = bool(acct.get("desktop_current"))
        is_valid = (st_code == "valid")

        card_bg = theme["surface_active"] if is_cur else theme["surface"]
        border_col = theme["active_border"] if is_cur else theme["border"]
        hover_border = theme["active_border"] if is_cur else theme["border_hover"]
        border_w = 2 if is_cur else 1
        self.setStyleSheet(
            f"QFrame#AccountCard {{ background-color: {card_bg}; border: {border_w}px solid {border_col}; border-radius: 15px; }}"
            f"QFrame#AccountCard:hover {{ border-color: {hover_border}; }}"
        )
        add_soft_shadow(self, alpha=theme["shadow_alpha"], blur=16, y_off=3)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 13, 14, 13)
        root.setSpacing(8)

        # 顶行：彩色首字母头像 + 完整账号名 + ⋯ 菜单（独立一行，避免长账号名被裁切）
        top = QHBoxLayout()
        top.setSpacing(8)

        av_bg, av_fg = avatar_colors(acct["label"] or acct["name"], theme["dark"])
        avatar = QLabel((acct["label"] or acct["name"] or "C").strip()[:1].upper())
        avatar.setFixedSize(28, 28)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setFont(QFont("Microsoft YaHei UI", 9, QFont.Bold))
        avatar.setStyleSheet(f"background-color: {av_bg}; color: {av_fg}; border: none; border-radius: 14px;")
        top.addWidget(avatar)

        name_lbl = QLabel(acct["label"])
        name_lbl.setFont(QFont("Microsoft YaHei UI", 10, QFont.Bold))
        name_lbl.setStyleSheet(f"color: {theme['text']}; border: none; background: transparent;")
        tip_parts = [acct["name"]]
        if acct.get("email"):
            tip_parts.append(acct["email"])
        if acct.get("account_uuid"):
            tip_parts.append(f"UUID: {acct['account_uuid'][:8]}…")
        name_lbl.setToolTip(" · ".join(tip_parts))
        top.addWidget(name_lbl, 1)

        self.more_btn = QPushButton()
        self.more_btn.setIcon(vector_icon("more", theme["subtext"], 14))
        self.more_btn.setIconSize(QSize(14, 14))
        self.more_btn.setFixedSize(26, 26)
        self.more_btn.setEnabled(not busy)
        self.more_btn.setCursor(Qt.PointingHandCursor)
        self.more_btn.setToolTip("更多操作")
        self.more_btn.setStyleSheet(
            f"QPushButton {{ border: none; border-radius: 13px; background: {theme['pill_bg']}; }}"
            f"QPushButton:hover {{ background: {theme['btn_hover']}; }}"
            f"QPushButton:disabled {{ background: {theme['btn_disabled_bg']}; }}"
        )
        self.more_btn.clicked.connect(lambda: self._open_menu(self.more_btn))
        top.addWidget(self.more_btn)
        self._action_widgets.append(self.more_btn)
        root.addLayout(top)

        # 第二行：状态徽章 + 简短说明（区分 运行中/已配置未运行/待启动确认，S01）
        is_running_active = bool(acct.get("desktop_running_active"))
        is_pending = bool(acct.get("desktop_pending_confirm"))
        status_row = QHBoxLayout()
        status_row.setSpacing(7)
        if is_pending:
            status_row.addWidget(self._make_badge("待启动确认", theme["badge_warn_bg"], theme["badge_warn_text"]))
            desc_text = "配置已更新，Claude 尚未运行"
        elif is_running_active and is_valid:
            status_row.addWidget(self._make_badge("● 使用中", theme["badge_cur_bg"], theme["badge_cur_text"]))
            desc_text = "运行中 · 快照正常"
        elif is_cur and is_valid:
            status_row.addWidget(self._make_badge("当前配置", theme["badge_cur_bg"], theme["badge_cur_text"]))
            desc_text = "已选定 · Claude 未运行"
        else:
            btxt, bbg_k, bfg_k, _ = SNAPSHOT_BADGES.get(st_code, SNAPSHOT_BADGES["unknown"])
            status_row.addWidget(self._make_badge(btxt, theme[bbg_k], theme[bfg_k]))
            _, _, _, default_desc = SNAPSHOT_BADGES.get(st_code, SNAPSHOT_BADGES["unknown"])
            desc_text = acct.get("snapshot_reason") if (not is_valid and acct.get("snapshot_reason")) else ("快照可切换" if is_valid else default_desc)
        desc_lbl = QLabel(desc_text)
        desc_lbl.setWordWrap(True)
        desc_lbl.setFont(QFont("Microsoft YaHei UI", 8))
        desc_color = theme["subtext"] if is_valid else (theme["badge_err_text"] if st_code in ("missing_session_key", "corrupt", "uuid_mismatch") else theme["subtext"])
        desc_lbl.setStyleSheet(f"color: {desc_color}; border: none; background: transparent;")
        status_row.addWidget(desc_lbl, 1)
        root.addLayout(status_row)

        # 第三行：邮箱（自动省略号防裁切）与保存时间分行显示
        meta_lines = []
        if acct.get("email"):
            meta_lines.append(acct["email"])
        if acct.get("saved_at"):
            meta_lines.append(f"快照保存于 {dt.datetime.fromtimestamp(acct['saved_at']):%Y-%m-%d %H:%M}")
        if not meta_lines:
            meta_lines.append("仅本地桌面账号快照")
        sub_lbl = QLabel("\n".join(meta_lines))
        sub_lbl.setWordWrap(True)
        sub_lbl.setFont(QFont("Microsoft YaHei UI", 7))
        sub_lbl.setStyleSheet(f"color: {theme['muted']}; border: none; background: transparent;")
        root.addWidget(sub_lbl)

        # 底部：唯一核心操作按钮
        btn = QPushButton()
        btn.setFixedHeight(36)
        btn.setFont(QFont("Microsoft YaHei UI", 9, QFont.DemiBold))
        if is_cur and is_valid:
            btn.setText("当前使用中" if is_running_active else "当前配置")
            btn.setEnabled(False)
            btn.setStyleSheet(
                f"QPushButton {{ background: {theme['btn_disabled_bg']}; color: {theme['btn_disabled_text']}; "
                f"border: none; border-radius: 10px; }}"
            )
        elif is_cur and not is_valid:
            btn.setText("保存当前登录快照")
            btn.setEnabled(not busy)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {theme['accent']}, stop:1 {theme['accent_end']}); "
                f"color: {theme['accent_text']}; border: none; border-radius: 10px; }}"
                f"QPushButton:hover {{ background: {theme['accent_hover']}; }}"
                f"QPushButton:disabled {{ background: {theme['btn_disabled_bg']}; color: {theme['btn_disabled_text']}; }}"
            )
            btn.clicked.connect(lambda: self.capture_clicked.emit(self.name))
            self._action_widgets.append(btn)
        elif is_valid:
            btn.setText(" 切换到此号")
            btn.setIcon(vector_icon("switch", theme["accent_text"], 14))
            btn.setIconSize(QSize(14, 14))
            btn.setEnabled(not busy)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {theme['accent']}, stop:1 {theme['accent_end']}); "
                f"color: {theme['accent_text']}; border: none; border-radius: 10px; }}"
                f"QPushButton:hover {{ background: {theme['accent_hover']}; }}"
                f"QPushButton:disabled {{ background: {theme['btn_disabled_bg']}; color: {theme['btn_disabled_text']}; }}"
            )
            btn.clicked.connect(lambda: self.switch_clicked.emit(self.name))
            self._action_widgets.append(btn)
        else:
            btn.setText("登录并保存")
            btn.setEnabled(not busy)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ background: {theme['btn_bg']}; color: {theme['btn_text']}; "
                f"border: none; border-radius: 10px; }}"
                f"QPushButton:hover {{ background: {theme['btn_hover']}; }}"
                f"QPushButton:disabled {{ background: {theme['btn_disabled_bg']}; color: {theme['btn_disabled_text']}; }}"
            )
            btn.clicked.connect(lambda: self.login_desktop_clicked.emit(self.name))
            self._action_widgets.append(btn)
        root.addWidget(btn)

    def set_busy(self, busy: bool) -> None:
        for w in self._action_widgets:
            w.setEnabled(not busy)

    def _make_badge(self, text: str, bg: str, fg: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setFont(QFont("Microsoft YaHei UI", 7, QFont.DemiBold))
        lbl.setStyleSheet(f"background: {bg}; color: {fg}; border: none; border-radius: 9px; padding: 2px 8px;")
        return lbl

    def _build_menu(self) -> tuple[QMenu, dict]:
        t = self._theme
        menu = make_styled_menu(t)
        a_cap = menu.addAction(vector_icon("restore", t["subtext"], 14), "保存当前桌面登录到此账号")
        a_login = menu.addAction(vector_icon("switch", t["subtext"], 14), "打开桌面登录向导（重新登录）")
        a_exp = menu.addAction(vector_icon("export", t["subtext"], 14), "导出此账号 (.json)…")
        a_exp.setEnabled(self.acct.get("snapshot_status") == "valid")
        menu.addSeparator()
        a_ren = menu.addAction("修改显示名称")
        a_rem = menu.addAction("移除账号")
        return menu, {"cap": a_cap, "login": a_login, "exp": a_exp, "ren": a_ren, "rem": a_rem}

    def _menu_popup_pos(self, anchor: QPushButton, menu: QMenu) -> QPoint:
        sh = menu.sizeHint()
        p = anchor.mapToGlobal(QPoint(anchor.width() - sh.width(), anchor.height() + 4))
        scr = QApplication.screenAt(anchor.mapToGlobal(QPoint(0, 0))) or QApplication.primaryScreen()
        if scr:
            g = scr.availableGeometry()
            x = max(g.left() + 8, min(p.x(), g.right() - sh.width() - 8))
            y = max(g.top() + 8, min(p.y(), g.bottom() - sh.height() - 8))
            return QPoint(x, y)
        return p

    def _open_menu(self, anchor: QPushButton):
        menu, acts = self._build_menu()
        act = menu.exec_(self._menu_popup_pos(anchor, menu))
        if act == acts["cap"]:
            self.capture_clicked.emit(self.name)
        elif act == acts["login"]:
            self.login_desktop_clicked.emit(self.name)
        elif act == acts["exp"]:
            self.export_clicked.emit(self.name)
        elif act == acts["ren"]:
            self.rename_clicked.emit(self.name)
        elif act == acts["rem"]:
            self.remove_clicked.emit(self.name)


class ExportAccountsDialog(ThemedDialog):
    """导出可跨机迁移的桌面账号包（.json，PBKDF2 + AES-256-GCM 口令加密，不含 CLI 与用量数据）。"""

    def __init__(self, accounts: list[dict], preselect: str | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("导出桌面账号 (.json)")
        self.setMinimumWidth(490)
        self._accounts = accounts
        self._checks: list[tuple[str, QCheckBox]] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        intro = QLabel("勾选要导出给另一台 Windows 电脑使用的账号（仅含桌面版登录态与 Cookies，不含 CLI 凭据与用量数据）：")
        intro.setFont(QFont("Microsoft YaHei UI", 8))
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {self._dlg_theme['subtext']};")
        lay.addWidget(intro)

        list_box = QFrame()
        list_box.setStyleSheet(
            f"QFrame {{ background: {self._dlg_theme['input_bg']}; border: 1px solid {self._dlg_theme['border']}; border-radius: 10px; }}"
        )
        lb_lay = QVBoxLayout(list_box)
        lb_lay.setContentsMargins(12, 10, 12, 10)
        lb_lay.setSpacing(6)
        valid_any = False
        for a in accounts:
            is_valid = a.get("snapshot_status") == "valid"
            if is_valid:
                valid_any = True
            st_lbl = "快照正常" if is_valid else (a.get("snapshot_reason") or a.get("snapshot_status") or "不可用")
            disp = f"{a['label']}（{a['name']}）" if a['label'] != a['name'] else a['label']
            title = f"{disp}  —  {st_lbl}"
            cb = QCheckBox(title)
            cb.setFont(QFont("Microsoft YaHei UI", 9))
            cb.setEnabled(is_valid)
            cb.setChecked(is_valid and (preselect is None or a["name"] == preselect))
            lb_lay.addWidget(cb)
            self._checks.append((a["name"], cb))
        if not accounts:
            empty_l = QLabel("当前还没有任何账号可导出。")
            empty_l.setStyleSheet(f"color: {self._dlg_theme['muted']}; border: none;")
            lb_lay.addWidget(empty_l)
        elif not valid_any:
            warn_l = QLabel("当前没有可用的健康快照，请先完成登录并保存快照后再导出。")
            warn_l.setWordWrap(True)
            warn_l.setStyleSheet(f"color: {self._dlg_theme['badge_err_text']}; border: none; font-size: 11px;")
            lb_lay.addWidget(warn_l)
        lay.addWidget(list_box)

        form = QFormLayout()
        form.setSpacing(8)
        self.pw_edit = QLineEdit()
        self.pw_edit.setFont(QFont("Microsoft YaHei UI", 9))
        self.pw_edit.setEchoMode(QLineEdit.Password)
        self.pw_edit.setPlaceholderText("必填，至少 6 位（AES-256）")
        self.pw2_edit = QLineEdit()
        self.pw2_edit.setFont(QFont("Microsoft YaHei UI", 9))
        self.pw2_edit.setEchoMode(QLineEdit.Password)
        self.pw2_edit.setPlaceholderText("再次输入口令确认")
        form.addRow("传输口令：", self.pw_edit)
        form.addRow("确认口令：", self.pw2_edit)
        lay.addLayout(form)

        sec_hint = QLabel("安全要求：导出必须设置至少 6 位加密口令（禁止明文导出）；目标电脑需先启动一次 Claude 桌面版以初始化 Local State。")
        sec_hint.setWordWrap(True)
        sec_hint.setStyleSheet(f"color: {self._dlg_theme['muted']}; font-size: 11px;")
        lay.addWidget(sec_hint)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        ok_b = btns.button(QDialogButtonBox.Ok)
        ok_b.setText("选择保存位置并导出…")
        ok_b.setObjectName("DlgPrimary")
        ok_b.setEnabled(valid_any)
        btns.button(QDialogButtonBox.Cancel).setText("取消")
        btns.accepted.connect(self._validate_and_accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        self._result: dict | None = None

    def _validate_and_accept(self):
        names = [n for n, cb in self._checks if cb.isChecked() and cb.isEnabled()]
        if not names:
            QMessageBox.warning(self, "未选择账号", "请至少勾选一个快照正常的账号。")
            return
        pw = self.pw_edit.text()
        pw2 = self.pw2_edit.text()
        if len(pw) < 6:
            QMessageBox.warning(self, "必须设置加密口令", "为防止桌面登录凭据明文泄露，导出时必须设置至少 6 位传输加密口令。")
            return
        if pw != pw2:
            QMessageBox.warning(self, "口令不一致", "两次输入的传输口令不一致，请重新核对。")
            return
        default_name = f"cduo-accounts-{dt.datetime.now():%Y%m%d}.json"
        out_path, _ = QFileDialog.getSaveFileName(self, "保存账号导出包", str(pathlib.Path.home() / "Desktop" / default_name), "Cduo 账号包 (*.json)")
        if not out_path:
            return
        self._result = {"names": names, "passphrase": pw, "output_path": out_path}
        self.accept()

    def result_values(self) -> dict | None:
        return self._result


class ImportAccountsDialog(ThemedDialog):
    """导入跨机桌面账号包（.json），自动识别加密状态并安全重加密到本地 DPAPI / Local State。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("导入桌面账号 (.json)")
        self.setMinimumWidth(490)
        self._bundle: dict | None = None
        self._meta: dict | None = None
        self._result: dict | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        intro = QLabel("选择从其他 Windows 电脑导出的 Cduo 账号包（.json），将使用本机 Claude 加密密钥重新封装：")
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {self._dlg_theme['subtext']}; font-size: 11px;")
        lay.addWidget(intro)

        file_row = QHBoxLayout()
        self.file_edit = QLineEdit()
        self.file_edit.setFont(QFont("Microsoft YaHei UI", 9))
        self.file_edit.setReadOnly(True)
        self.file_edit.setPlaceholderText("请选择 .json 账号包文件…")
        self.btn_pick = QPushButton("浏览…")
        self.btn_pick.clicked.connect(self._pick_file)
        file_row.addWidget(self.file_edit, 1)
        file_row.addWidget(self.btn_pick)
        lay.addLayout(file_row)

        self.meta_lbl = QLabel("尚未选择导入文件。")
        self.meta_lbl.setWordWrap(True)
        self.meta_lbl.setStyleSheet(f"color: {self._dlg_theme['muted']}; font-size: 11px;")
        lay.addWidget(self.meta_lbl)

        self.pw_row = QWidget()
        pw_form = QFormLayout(self.pw_row)
        pw_form.setContentsMargins(0, 0, 0, 0)
        self.pw_edit = QLineEdit()
        self.pw_edit.setFont(QFont("Microsoft YaHei UI", 9))
        self.pw_edit.setEchoMode(QLineEdit.Password)
        self.pw_edit.setPlaceholderText("输入导出时设置的传输口令")
        pw_form.addRow("解密口令：", self.pw_edit)
        self.pw_row.setEnabled(False)
        lay.addWidget(self.pw_row)

        self.rb_rename = QRadioButton("遇到同名账号时自动重命名（推荐，保留原有账号）")
        self.rb_overwrite = QRadioButton("覆盖同名账号（仅更新本地快照，不改动当前运行中的 Claude）")
        self.rb_rename.setFont(QFont("Microsoft YaHei UI", 9))
        self.rb_overwrite.setFont(QFont("Microsoft YaHei UI", 9))
        self.rb_rename.setChecked(True)
        lay.addWidget(self.rb_rename)
        lay.addWidget(self.rb_overwrite)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok_b = btns.button(QDialogButtonBox.Ok)
        self.ok_b.setText("开始导入")
        self.ok_b.setObjectName("DlgPrimary")
        self.ok_b.setEnabled(False)
        btns.button(QDialogButtonBox.Cancel).setText("取消")
        btns.accepted.connect(self._validate_and_accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def load_bundle_file(self, path: str) -> bool:
        try:
            fp = pathlib.Path(path)
            if not fp.exists() or not fp.is_file():
                raise RuntimeError("所选文件不存在。")
            if fp.stat().st_size > 16 * 1024 * 1024:
                raise RuntimeError("文件超过 16 MB 上限，已拒绝读取以防界面卡顿。")
            raw = cduo.read_json(fp, None)
            meta = cduo.inspect_portable_bundle(raw)
        except Exception as e:
            self._bundle = None
            self._meta = None
            self.file_edit.setText(path)
            self.meta_lbl.setText(f"无法解析：{e}")
            self.meta_lbl.setStyleSheet(f"color: {self._dlg_theme['badge_err_text']}; font-size: 11px;")
            self.pw_row.setEnabled(False)
            self.ok_b.setEnabled(False)
            return False
        self._bundle = raw
        self._meta = meta
        self.file_edit.setText(path)
        self.file_edit.setToolTip(path)
        self.file_edit.setCursorPosition(0)
        enc_txt = "AES-256-GCM 口令加密" if meta["encrypted"] else "未加密明文包"
        t_txt = f" · 导出于 {meta['exported_at_iso']}" if meta.get("exported_at_iso") else ""
        self.meta_lbl.setText(f"已识别 Cduo 账号包：{meta['account_count']} 个账号 · {enc_txt}{t_txt}")
        self.meta_lbl.setStyleSheet(f"color: {self._dlg_theme['ok_text']}; font-size: 11px;")
        self.pw_row.setEnabled(meta["encrypted"])
        if not meta["encrypted"]:
            self.pw_edit.clear()
        self.ok_b.setEnabled(True)
        return True

    def _pick_file(self):
        fp, _ = QFileDialog.getOpenFileName(self, "选择 Cduo 账号包", str(pathlib.Path.home() / "Desktop"), "Cduo 账号包 (*.json)")
        if fp:
            self.load_bundle_file(fp)

    def _validate_and_accept(self):
        if not self._bundle or not self._meta:
            QMessageBox.warning(self, "未选择文件", "请先选择一个有效的 Cduo 账号包 (.json)。")
            return
        pw = self.pw_edit.text() if self._meta["encrypted"] else ""
        if self._meta["encrypted"] and not pw:
            QMessageBox.warning(self, "需要口令", "该账号包已加密，请输入导出时设置的传输口令。")
            return
        self._result = {
            "bundle": self._bundle,
            "passphrase": pw,
            "overwrite": self.rb_overwrite.isChecked(),
        }
        self.accept()

    def result_values(self) -> dict | None:
        return self._result


# ───────────────────────── 功能弹窗 ─────────────────────────

class AddAccountDialog(ThemedDialog):
    def __init__(self, unmanaged_desktop: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("添加桌面账号")
        self.setMinimumWidth(390)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("字母/数字/-/_，如 work、acc2")
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText("显示名称（可留空）")
        form.addRow("账号短名：", self.name_edit)
        form.addRow("显示备注：", self.label_edit)
        lay.addLayout(form)

        self.cb_capture = QCheckBox("把 Claude 桌面版当前登录直接保存为该账号快照")
        self.cb_capture.setChecked(unmanaged_desktop)
        lay.addWidget(self.cb_capture)

        self.cb_login_wizard = QCheckBox("添加后打开「桌面登录向导」（适合登录第二个新号）")
        self.cb_login_wizard.setChecked(not unmanaged_desktop)
        lay.addWidget(self.cb_login_wizard)

        self.cb_capture.toggled.connect(lambda c: self.cb_login_wizard.setChecked(False) if c else None)
        self.cb_login_wizard.toggled.connect(lambda c: self.cb_capture.setChecked(False) if c else None)

        hint = QLabel("仅管理 Claude 桌面版登录快照，不联网、不读取或修改 Claude Code CLI 凭据。")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {self._dlg_theme['subtext']}; font-size: 11px;")
        lay.addWidget(hint)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        ok_b = btns.button(QDialogButtonBox.Ok)
        ok_b.setText("确定添加")
        ok_b.setObjectName("DlgPrimary")
        btns.button(QDialogButtonBox.Cancel).setText("取消")
        btns.accepted.connect(self._validate_and_accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _validate_and_accept(self):
        name = self.name_edit.text().strip()
        if not re.match(r"^[A-Za-z0-9_-]{1,16}$", name):
            QMessageBox.warning(self, "格式不正确", "账号短名只能包含字母、数字、- 和 _，长度 1～16。")
            return
        cfg = cduo.load_config()
        if any(a["name"] == name for a in cfg["accounts"]):
            QMessageBox.warning(self, "账号已存在", f"已存在名为 {name} 的账号，请换一个短名。")
            return
        self.accept()

    def values(self) -> dict:
        name = self.name_edit.text().strip()
        return {
            "name": name,
            "label": self.label_edit.text().strip() or name,
            "capture_now": self.cb_capture.isChecked(),
            "open_wizard": self.cb_login_wizard.isChecked(),
        }


class DesktopLoginDialog(ThemedDialog):
    """官方桌面版两步登录向导（禁止 UUID 越权覆盖已有账号）。"""

    def __init__(self, acct_name: str, acct_label: str, parent=None):
        super().__init__(parent)
        self.acct_name = acct_name
        self.acct_label = acct_label
        self.saved = False
        self._worker: TaskWorker | None = None
        self.setWindowTitle(f"登录并保存【{acct_label}】")
        self.setMinimumWidth(440)

        t = self._dlg_theme
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(12)

        intro = QLabel(
            f"请按以下两步保存【{acct_label}】的桌面版登录快照（过程中请勿在 Claude 内点击「退出登录」）：\n\n"
            f"1. 点击第一步，Cduo 会先安全备份/保存当前账号，再以未登录状态打开 Claude 桌面版。\n"
            f"2. 在 Claude 中登录【{acct_label}】并进入聊天主界面，等约 20 秒（或右键右下角 Claude 托盘图标退出确保 Cookie 落盘），再点击第二步保存。"
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)

        self.status_lbl = QLabel("正在检测桌面版当前登录状态…")
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setStyleSheet(
            f"padding: 9px 12px; border-radius: 9px; background: {t['surface']}; border: 1px solid {t['border']};"
        )
        lay.addWidget(self.status_lbl)

        self.btn_step1 = QPushButton("1. 备份当前并打开 Claude 登录页")
        self.btn_step1.setFixedHeight(36)
        self.btn_step1.clicked.connect(self._run_step1)
        lay.addWidget(self.btn_step1)

        self.btn_step2 = QPushButton(f"2. 我已登录【{acct_label}】，严格校验并保存快照")
        self.btn_step2.setObjectName("DlgPrimary")
        self.btn_step2.setFixedHeight(36)
        self.btn_step2.clicked.connect(self._run_step2)
        lay.addWidget(self.btn_step2)

        self.btn_close = QPushButton("关闭")
        self.btn_close.clicked.connect(self.reject)
        lay.addWidget(self.btn_close)

        self._poll = QTimer(self)
        self._poll.timeout.connect(self._check_uid)
        self._poll.start(2000)
        self._check_uid()

    def _is_working(self) -> bool:
        return self._worker is not None

    def reject(self):
        if self._is_working():
            QMessageBox.information(self, "正在执行操作", "当前正在处理登录或保存快照，请等待完成后再关闭。")
            return
        self._poll.stop()
        super().reject()

    def closeEvent(self, event):
        if self._is_working():
            QMessageBox.information(self, "正在执行操作", "当前正在处理登录或保存快照，请等待完成后再关闭。")
            event.ignore()
            return
        self._poll.stop()
        super().closeEvent(event)

    def _check_uid(self):
        if self._is_working():
            return
        try:
            uid = cduo.desktop_account_uuid()
            if not uid:
                self.status_lbl.setText("当前桌面版处于未登录状态，请在 Claude 窗口中完成登录…")
                return
            cfg = cduo.load_config()
            acct = next((x for x in cfg["accounts"] if x["name"] == self.acct_name), {})
            other = next((x.get("label") or x["name"] for x in cfg["accounts"] if x["name"] != self.acct_name and x.get("account_uuid") == uid), None)
            if other:
                self.status_lbl.setText(f"⚠ 当前桌面版登录的是【{other}】（{uid[:8]}…），请先切到【{self.acct_label}】后再保存。")
            elif acct.get("account_uuid") and acct["account_uuid"] != uid:
                self.status_lbl.setText(f"⚠ 当前账号 UUID（{uid[:8]}…）与【{self.acct_label}】绑定身份不一致，保存将被拒绝。")
            else:
                self.status_lbl.setText(f"✓ 检测到目标账号登录标识（{uid[:8]}…），可点击第二步保存快照。")
        except Exception as e:
            self.status_lbl.setText(f"检测当前登录状态失败：{e}")

    def _set_busy(self, busy: bool, msg: str = ""):
        self.btn_step1.setEnabled(not busy)
        self.btn_step2.setEnabled(not busy)
        self.btn_close.setEnabled(not busy)
        p = self.parent()
        if p is not None and hasattr(p, "_set_dialog_busy"):
            p._set_dialog_busy(busy)
        if msg:
            self.status_lbl.setText(msg)

    def _launch_dialog_worker(self, fn, on_result, busy_msg: str):
        self._set_busy(True, busy_msg)
        w = TaskWorker(fn, pass_progress=True)
        self._worker = w
        w.progress.connect(lambda _c, txt: self.status_lbl.setText(txt))
        w.result_ready.connect(on_result)

        def _cleanup():
            if self._worker is w:
                self._worker = None
            w.deleteLater()
            self._set_busy(False)

        w.finished.connect(_cleanup)
        w.start()

    def _run_step1(self):
        if self._is_working():
            return
        self._launch_dialog_worker(
            lambda progress_cb=None: cduo.prepare_desktop_login(cduo.load_config(), self.acct_name, progress_cb=progress_cb),
            self._on_step1_done,
            "正在关闭 Claude、备份当前登录并打开登录页…",
        )

    def _on_step1_done(self, ok: bool, res, _out: str, err: str):
        if not ok:
            QMessageBox.critical(self, "准备登录页失败", err or "无法重置 Claude 桌面版登录。")
            return
        msg = res.get("message") if isinstance(res, dict) else "✓ Claude 已以未登录状态打开，请完成登录后点击第二步。"
        self.status_lbl.setText(msg)

    def _run_step2(self):
        if self._is_working():
            return
        try:
            uid = cduo.desktop_account_uuid()
        except Exception as e:
            QMessageBox.warning(self, "读取登录状态失败", str(e))
            return
        if not uid:
            QMessageBox.warning(self, "尚未检测到登录", "桌面版目前仍未检测到登录信息。请先完成登录后再试。")
            return
        self._launch_dialog_worker(
            lambda progress_cb=None: cduo.capture_desktop_account(cduo.load_config(), self.acct_name, progress_cb=progress_cb),
            self._on_step2_done,
            "正在关闭 Claude、校验登录 Cookie 并保存快照…",
        )

    def _on_step2_done(self, ok: bool, res, _out: str, err: str):
        if not ok:
            QMessageBox.critical(self, "保存快照失败", err or "保存失败。")
            return
        self.saved = True
        warn = (res or {}).get("relaunch_warning") if isinstance(res, dict) else ""
        msg = f"已成功保存【{self.acct_label}】的桌面版登录快照！"
        if warn:
            msg += f"\n\n提示：{warn}"
        QMessageBox.information(self, "保存成功", msg)
        # 等待原生线程结束后再关闭弹窗，避免销毁运行中 QThread
        self._poll.stop()
        QTimer.singleShot(50, self.accept)


class RestoreDialog(ThemedDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("备份与恢复桌面版登录")
        self.setMinimumSize(470, 340)
        self.selected_backup: str | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        tip = QLabel("每次切换、保存快照前都会自动备份到 ~/.cduo/backup/。若登录异常可选择备份恢复：")
        tip.setWordWrap(True)
        tip.setStyleSheet(f"color: {self._dlg_theme['subtext']}; font-size: 11px;")
        lay.addWidget(tip)

        cfg = cduo.load_config()
        bks = list(reversed(cduo.list_desktop_backups()))
        self.list_w = QListWidget()
        if not bks:
            empty_it = QListWidgetItem("当前暂无可用备份（首次切换或保存快照时会自动创建）")
            empty_it.setFlags(Qt.NoItemFlags)
            self.list_w.addItem(empty_it)
        else:
            for p in bks:
                try:
                    uid = (cduo.read_json(p / "config.json", {}) or {}).get("lastKnownAccountUuid")
                except Exception:
                    uid = None
                who = next((cduo.lbl(cfg, a["name"]) for a in cfg["accounts"] if uid and a.get("account_uuid") == uid), None)
                it = QListWidgetItem(f"{p.name}    [{who or (uid[:8] + '…' if uid else '未登录')}]")
                it.setData(Qt.UserRole, p.name)
                self.list_w.addItem(it)
            self.list_w.setCurrentRow(0)
        lay.addWidget(self.list_w, 1)

        row = QHBoxLayout()
        btn_latest = QPushButton("恢复最近一次备份")
        btn_sel = QPushButton("恢复选中备份")
        btn_sel.setObjectName("DlgPrimary")
        btn_cancel = QPushButton("取消")
        btn_latest.setEnabled(bool(bks))
        btn_sel.setEnabled(bool(bks))
        btn_latest.clicked.connect(lambda: self._pick("latest"))
        btn_sel.clicked.connect(self._pick_selected)
        btn_cancel.clicked.connect(self.reject)
        row.addWidget(btn_latest)
        row.addWidget(btn_sel)
        row.addStretch()
        row.addWidget(btn_cancel)
        lay.addLayout(row)

    def _pick(self, name: str):
        self.selected_backup = name
        self.accept()

    def _pick_selected(self):
        it = self.list_w.currentItem()
        if it:
            self.selected_backup = it.data(Qt.UserRole)
            self.accept()


class DoctorDialog(ThemedDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("环境与快照自检")
        self.setMinimumSize(540, 380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(QFont("Consolas", 9))
        ok, _r, out, err = run_captured(cduo.cmd_doctor, None, cduo.load_config())
        self.text.setPlainText(out or err or ("自检完成" if ok else "自检失败"))
        lay.addWidget(self.text, 1)

        row = QHBoxLayout()
        btn_copy = QPushButton("复制诊断结果")
        btn_close = QPushButton("关闭")
        btn_close.setObjectName("DlgPrimary")
        btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.text.toPlainText()))
        btn_close.clicked.connect(self.accept)
        row.addWidget(btn_copy)
        row.addStretch()
        row.addWidget(btn_close)
        lay.addLayout(row)


class SettingsDialog(ThemedDialog):
    def __init__(self, cfg: dict, minimize_to_tray: bool, autostart_enabled: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cduo 设置")
        self.setMinimumWidth(410)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(11)

        self.cb_confirm = QCheckBox("点击切换按钮前弹出确认提示")
        self.cb_confirm.setChecked(bool(cfg.get("confirm_switch", True)))
        lay.addWidget(self.cb_confirm)

        self.cb_tray = QCheckBox("关闭主窗口时最小化到右下角系统托盘")
        self.cb_tray.setChecked(minimize_to_tray)
        lay.addWidget(self.cb_tray)

        self.cb_autostart = QCheckBox("开机自动启动 Cduo（启动后最小化到托盘）")
        self.cb_autostart.setChecked(autostart_enabled)
        lay.addWidget(self.cb_autostart)

        note = QLabel("精简版仅执行本地桌面版账号切换，不会联网、不监控用量、也不会修改 Claude Code CLI 登录。")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {self._dlg_theme['subtext']}; font-size: 11px;")
        lay.addWidget(note)

        tools = QHBoxLayout()
        btn_doc = QPushButton("环境与快照自检")
        btn_doc.clicked.connect(lambda: DoctorDialog(parent=self).exec_())
        btn_dir = QPushButton("打开数据目录 (~/.cduo)")
        btn_dir.clicked.connect(lambda: os.startfile(str(cduo.CDUO)) if cduo.CDUO.exists() else None)
        tools.addWidget(btn_doc)
        tools.addWidget(btn_dir)
        tools.addStretch()
        lay.addLayout(tools)

        btns = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        save_b = btns.button(QDialogButtonBox.Save)
        save_b.setText("保存设置")
        save_b.setObjectName("DlgPrimary")
        btns.button(QDialogButtonBox.Cancel).setText("取消")
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def result_values(self) -> dict:
        return {
            "confirm_switch": self.cb_confirm.isChecked(),
            "minimize_to_tray": self.cb_tray.isChecked(),
            "autostart_enabled": self.cb_autostart.isChecked(),
        }


# ───────────────────────── 主窗口 + 系统托盘 ─────────────────────────

class CduoMainWindow(QMainWindow):
    def __init__(self, force_theme: str | None = None, headless_preview: bool = False):
        super().__init__()
        self._headless_preview = headless_preview
        self._busy = False
        self._busy_label = ""
        self._dialog_busy = False
        self._accepting_quit = False
        self._quitting = False
        self._detect_seq = 0
        self._workers: list[TaskWorker] = []
        self._cards: list[AccountCard] = []
        self._snapshot: dict = {}
        self._notice: tuple[str, str] | None = None
        self._theme_name = force_theme or ("dark" if windows_prefers_dark() else "light")
        startup_cfg_err = ""
        try:
            self._minimize_to_tray = bool((cduo.load_config() if cduo.CONFIG.exists() else {}).get("win_minimize_to_tray", True))
        except Exception as e:
            self._minimize_to_tray = True
            startup_cfg_err = f"读取配置失败：{e}"
        self._initial_sized = False

        self.setWindowTitle("Cduo")
        self.setWindowIcon(build_app_icon())
        self.resize(552, 438)
        self.setMinimumSize(520, 380)

        self._build_ui()
        self._apply_theme()
        self._setup_tray()
        if startup_cfg_err:
            self._set_notice("err", startup_cfg_err)

        # 启动时同步做一次快速本地渲染（截图模式直接可见）；后续「重新检测」走异步线程不阻塞 UI
        if self._headless_preview:
            try:
                self._render_snapshot(cduo.detect_desktop_status(cduo.load_config()))
            except Exception as e:
                self._set_notice("err", f"本地检测失败：{e}")
        else:
            self.detect_local()
            self._hb_timer = QTimer(self)
            self._hb_timer.timeout.connect(self._heartbeat)
            self._hb_timer.start(10000)
            self._heartbeat()

    def showEvent(self, event):
        super().showEvent(event)
        apply_win11_titlebar(self, self._theme())

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(12)

        # 1. 精简顶栏（右上角改用清晰的「重新检测」文字按钮）
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        self.logo_lbl = QLabel()
        self.logo_lbl.setPixmap(build_brand_pixmap(38))
        self.logo_lbl.setFixedSize(38, 38)
        hdr.addWidget(self.logo_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t_row = QHBoxLayout()
        t_row.setSpacing(8)
        self.title_lbl = QLabel("Cduo")
        self.title_lbl.setFont(QFont("Microsoft YaHei UI", 13, QFont.Bold))
        self.status_pill = QLabel("Claude 未运行")
        self.status_pill.setFont(QFont("Microsoft YaHei UI", 7, QFont.DemiBold))
        t_row.addWidget(self.title_lbl)
        t_row.addWidget(self.status_pill)
        t_row.addStretch()

        self.subtitle_lbl = QLabel("桌面版账号切换")
        self.subtitle_lbl.setFont(QFont("Microsoft YaHei UI", 8))
        title_col.addLayout(t_row)
        title_col.addWidget(self.subtitle_lbl)
        hdr.addLayout(title_col, 1)

        self.btn_detect = QPushButton("重新检测")
        self.btn_detect.setObjectName("DetectBtn")
        self.btn_detect.setFixedHeight(32)
        self.btn_detect.setCursor(Qt.PointingHandCursor)
        self.btn_detect.setFont(QFont("Microsoft YaHei UI", 8, QFont.DemiBold))
        self.btn_detect.setToolTip("仅读取本机桌面版当前登录账号与快照状态（不联网）")
        self.btn_detect.clicked.connect(lambda: self.detect_local(user_triggered=True))

        self.btn_theme = self._icon_btn("切换浅色/深色主题")
        self.btn_theme.clicked.connect(self._toggle_theme)
        self.btn_settings = self._icon_btn("设置与环境自检")
        self.btn_settings.clicked.connect(self._open_settings)
        hdr.addWidget(self.btn_detect)
        hdr.addWidget(self.btn_theme)
        hdr.addWidget(self.btn_settings)
        outer.addLayout(hdr)

        # 2. 状态/进度横幅（忙碌阶段、未纳管、切号结果反馈）
        self.banner = QFrame()
        self.banner.setObjectName("Banner")
        b_lay = QHBoxLayout(self.banner)
        b_lay.setContentsMargins(13, 9, 13, 9)
        self.banner_lbl = QLabel("")
        self.banner_lbl.setWordWrap(True)
        self.banner_lbl.setFont(QFont("Microsoft YaHei UI", 8))
        b_lay.addWidget(self.banner_lbl, 1)
        self.banner.hide()
        outer.addWidget(self.banner)

        # 3. 账号卡片区（紧凑贴合内容）
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cards_host = QWidget()
        self.cards_host.setStyleSheet("background: transparent;")
        self.cards_grid = QGridLayout(self.cards_host)
        self.cards_grid.setContentsMargins(2, 2, 2, 6)
        self.cards_grid.setSpacing(12)
        self.scroll.setWidget(self.cards_host)
        outer.addWidget(self.scroll, 1)

        # 4. 紧凑底栏操作面板（2×2 清晰布局：添加 / 备份恢复 / 导入账号 / 导出账号）
        self.act_frame = QFrame()
        self.act_frame.setObjectName("ActionPanel")
        act_lay = QGridLayout(self.act_frame)
        act_lay.setContentsMargins(10, 10, 10, 10)
        act_lay.setHorizontalSpacing(10)
        act_lay.setVerticalSpacing(8)

        self.btn_add = QPushButton(" 添加账号")
        self.btn_restore = QPushButton(" 备份与恢复")
        self.btn_import = QPushButton(" 导入账号")
        self.btn_export = QPushButton(" 导出账号")
        for idx, b in enumerate((self.btn_add, self.btn_restore, self.btn_import, self.btn_export)):
            b.setObjectName("SecondaryActionBtn")
            b.setFixedHeight(34)
            b.setCursor(Qt.PointingHandCursor)
            b.setFont(QFont("Microsoft YaHei UI", 9, QFont.DemiBold))
            act_lay.addWidget(b, idx // 2, idx % 2)
        self.btn_add.clicked.connect(self._open_add_dialog)
        self.btn_restore.clicked.connect(self._open_restore_dialog)
        self.btn_import.clicked.connect(self._open_import_dialog)
        self.btn_export.clicked.connect(lambda: self._open_export_dialog(None))
        outer.addWidget(self.act_frame)

        # 5. 底栏版本信息
        self.footer_lbl = QLabel("")
        self.footer_lbl.setFont(QFont("Microsoft YaHei UI", 8))
        outer.addWidget(self.footer_lbl)

    def _icon_btn(self, tip: str) -> QPushButton:
        b = QPushButton()
        b.setObjectName("IconBtn")
        b.setFixedSize(32, 32)
        b.setIconSize(QSize(16, 16))
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip(tip)
        return b

    def _theme(self) -> dict:
        return THEMES[self._theme_name]

    def _apply_theme(self):
        t = self._theme()
        apply_win11_titlebar(self, t)
        self.setStyleSheet(
            f"QMainWindow, QWidget {{ background-color: {t['bg']}; color: {t['text']}; font-family: 'Microsoft YaHei UI'; }}"
            f"QScrollArea {{ background: transparent; }}"
            f"QPushButton#DetectBtn {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; border-radius: 16px; padding: 0 12px; }}"
            f"QPushButton#DetectBtn:hover {{ background: {t['btn_hover']}; }}"
            f"QPushButton#DetectBtn:disabled {{ background: {t['btn_disabled_bg']}; color: {t['btn_disabled_text']}; }}"
            f"QPushButton#IconBtn {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 16px; }}"
            f"QPushButton#IconBtn:hover {{ background: {t['btn_hover']}; }}"
            f"QFrame#ActionPanel {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 14px; }}"
            f"QPushButton#SecondaryActionBtn {{ background: {t['btn_bg']}; color: {t['btn_text']}; border: none; border-radius: 10px; }}"
            f"QPushButton#SecondaryActionBtn:hover {{ background: {t['btn_hover']}; }}"
            f"QPushButton#SecondaryActionBtn:disabled {{ background: {t['btn_disabled_bg']}; color: {t['btn_disabled_text']}; }}"
            f"QScrollBar:vertical {{ background: transparent; width: 6px; margin: 4px 0; }}"
            f"QScrollBar::handle:vertical {{ background: {t['border_strong']}; border-radius: 3px; min-height: 24px; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}"
        )
        add_soft_shadow(self.act_frame, alpha=t["shadow_alpha"], blur=16, y_off=2)
        self.btn_theme.setIcon(vector_icon("sun" if t["dark"] else "moon", t["text"], 16))
        self.btn_settings.setIcon(vector_icon("settings", t["text"], 16))
        self.btn_add.setIcon(vector_icon("plus", t["btn_text"], 14))
        self.btn_restore.setIcon(vector_icon("restore", t["btn_text"], 14))
        self.btn_import.setIcon(vector_icon("import", t["btn_text"], 14))
        self.btn_export.setIcon(vector_icon("export", t["btn_text"], 14))
        for b in (self.btn_add, self.btn_restore, self.btn_import, self.btn_export):
            b.setIconSize(QSize(14, 14))
        if getattr(self, "tray_menu", None) is not None:
            style_menu(self.tray_menu, t)
        self.title_lbl.setStyleSheet(f"color: {t['text']};")
        self.subtitle_lbl.setStyleSheet(f"color: {t['subtext']};")
        self.footer_lbl.setStyleSheet(f"color: {t['muted']}; padding-left: 2px;")
        self._style_banner()

    def _style_banner(self):
        t = self._theme()
        if not self._notice:
            self.banner.hide()
            return
        kind, text = self._notice
        palette = {
            "ok": (t["ok_bg"], t["ok_text"], t["ok_border"]),
            "err": (t["err_bg"], t["err_text"], t["err_border"]),
            "info": (t["info_bg"], t["info_text"], t["info_border"]),
            "warn": (t["banner_bg"], t["banner_text"], t["banner_border"]),
        }
        bg, fg, bd = palette.get(kind, palette["info"])
        self.banner.setStyleSheet(f"QFrame#Banner {{ background: {bg}; border: 1px solid {bd}; border-radius: 11px; }}")
        self.banner_lbl.setStyleSheet(f"color: {fg}; background: transparent; border: none;")
        self.banner_lbl.setText(text)
        self.banner.show()

    def _set_notice(self, kind: str, text: str) -> None:
        self._notice = (kind, text)
        self._style_banner()

    def _clear_notice(self) -> None:
        self._notice = None
        self.banner.hide()

    def _toggle_theme(self):
        self._theme_name = "light" if self._theme_name == "dark" else "dark"
        self._apply_theme()
        if self._snapshot:
            self._render_snapshot(self._snapshot)

    # ── 系统托盘 ──

    def _setup_tray(self):
        if self._headless_preview or not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = None
            return
        self.tray = QSystemTrayIcon(build_app_icon(), self)
        self.tray.setToolTip("Cduo — 桌面版账号切换")
        self.tray_menu = make_styled_menu(self._theme())
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _rebuild_tray_menu(self):
        if not self.tray:
            return
        self.tray_menu.clear()
        accts = self._snapshot.get("accounts") or []
        live_name = self._snapshot.get("live_account")
        live_status = self._snapshot.get("live_status")
        cur_item = next((a for a in accts if a["name"] == live_name), None)
        if self._busy_any():
            btxt = self._busy_label or "正在执行后台操作…"
            hdr = self.tray_menu.addAction(btxt)
            hdr.setEnabled(False)
            self.tray.setToolTip(f"Cduo · {btxt}")
        elif cur_item and live_status == "active":
            hdr = self.tray_menu.addAction(f"当前运行：{cur_item['label']}")
            hdr.setEnabled(False)
            self.tray.setToolTip(f"Cduo · 运行中：{cur_item['label']}")
        elif cur_item and live_status == "configured":
            hdr = self.tray_menu.addAction(f"当前配置：{cur_item['label']}（未运行）")
            hdr.setEnabled(False)
            self.tray.setToolTip(f"Cduo · 当前配置 {cur_item['label']}（未运行）")
        elif cur_item and live_status == "pending_confirm":
            hdr = self.tray_menu.addAction(f"待启动确认：{cur_item['label']}")
            hdr.setEnabled(False)
            self.tray.setToolTip(f"Cduo · 待启动确认 {cur_item['label']}")
        elif live_status == "unmanaged":
            hdr = self.tray_menu.addAction("当前：未纳管账号")
            hdr.setEnabled(False)
            self.tray.setToolTip("Cduo · 当前账号未纳管")
        else:
            hdr = self.tray_menu.addAction("当前：未登录或无法识别")
            hdr.setEnabled(False)
            self.tray.setToolTip("Cduo · 未登录")
        self.tray_menu.addSeparator()

        for a in accts:
            if a.get("desktop_pending_confirm"):
                act = self.tray_menu.addAction(f"● {a['label']} [待启动确认]")
                act.setEnabled(False)
            elif a.get("desktop_running_active"):
                act = self.tray_menu.addAction(f"● {a['label']} [使用中]")
                act.setEnabled(False)
            elif a.get("desktop_current"):
                act = self.tray_menu.addAction(f"○ {a['label']} [当前配置]")
                act.setEnabled(False)
            elif a.get("snapshot_status") == "valid":
                act = self.tray_menu.addAction(f"切换到 {a['label']}")
                act.setEnabled(not self._busy_any())
                act.triggered.connect(lambda _=False, n=a["name"]: self._confirm_and_switch(n))
            else:
                act = self.tray_menu.addAction(f"登录并保存 {a['label']}")
                act.setEnabled(not self._busy_any())
                act.triggered.connect(lambda _=False, n=a["name"]: self._open_desktop_login(n))

        if accts:
            self.tray_menu.addSeparator()
        a_det = self.tray_menu.addAction("重新检测")
        a_det.setEnabled(not self._busy_any())
        a_det.triggered.connect(lambda: self.detect_local(user_triggered=True))

        a_bk = self.tray_menu.addAction("备份与恢复…")
        a_bk.setEnabled(not self._busy_any())
        a_bk.triggered.connect(self._open_restore_dialog)

        self.tray_menu.addSeparator()
        a_show = self.tray_menu.addAction("打开主面板")
        a_show.triggered.connect(self.bring_to_front)
        a_quit = self.tray_menu.addAction("退出 Cduo")
        a_quit.triggered.connect(self._quit_app)

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if self.isVisible() and not self.isMinimized():
                self.activateWindow()
                self.raise_()
            else:
                self.bring_to_front()

    def bring_to_front(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _busy_any(self) -> bool:
        return self._busy or self._dialog_busy

    def _has_active_workers(self) -> bool:
        return bool(self._workers)

    def _set_dialog_busy(self, busy: bool) -> None:
        self._dialog_busy = busy
        self._set_busy_controls(self._busy_any())
        self._rebuild_tray_menu()

    def _wait_workers_then_quit(self, retries_left: int = 160) -> None:
        """等待异步检测等后台线程自然结束后再退出 Qt 应用；超时仍未结束时取消退出，绝不销毁运行中线程（S2）。"""
        if not self._workers:
            if self.tray:
                self.tray.hide()
            if not self._headless_preview:
                QApplication.quit()
            return
        if retries_left <= 0:
            self._accepting_quit = False
            self._quitting = False
            self._set_busy_controls(self._busy_any())
            if self.tray:
                self.tray.show()
            if not self.isVisible():
                self.show()
            self._set_notice("warn", "后台本地检测仍未结束，已取消本次退出，请稍后再试。")
            return
        QTimer.singleShot(50, lambda: self._wait_workers_then_quit(retries_left - 1))

    def closeEvent(self, event):
        if self._busy_any() and not self._quitting:
            QMessageBox.information(self, "正在执行操作", "当前正在切换或保存账号，请等待完成后再关闭。")
            event.ignore()
            return
        if not self._quitting and self._minimize_to_tray and self.tray and self.tray.isVisible():
            self.hide()
            self.tray.showMessage("Cduo 已最小化到托盘", "右键托盘图标可随时切换账号。", QSystemTrayIcon.Information, 2200)
            event.ignore()
            return
        self._accepting_quit = True
        self._quitting = True
        self._set_busy_controls(True)
        if self.tray:
            self.tray.hide()
        with contextlib.suppress(OSError):
            (cduo.CDUO / ".menubar_alive").unlink()
        event.accept()
        # G08/S3: 不驻留托盘时等待所有后台线程结束后显式退出应用
        if not self._headless_preview:
            if self._workers:
                self._wait_workers_then_quit()
            else:
                QApplication.quit()

    def _request_external_quit(self) -> str:
        """响应安装器/卸载器单实例 QUIT 请求：切号/保存或检测线程运行中均返回 BUSY（S06/S3）。"""
        if self._busy_any() or self._has_active_workers():
            return "BUSY"
        self._accepting_quit = True
        self._quitting = True
        self._set_busy_controls(True)
        QTimer.singleShot(80, self._quit_app_force)
        return "OK"

    def _quit_app_force(self):
        if not self._quitting:
            return
        if self._workers:
            self._wait_workers_then_quit()
            return
        self.close()
        if not self._headless_preview:
            QApplication.quit()

    def _quit_app(self):
        if self._busy_any():
            QMessageBox.information(self, "正在执行操作", "当前正在切换或保存账号，请等待完成后再退出。")
            return
        self._accepting_quit = True
        self._quitting = True
        self._set_busy_controls(True)
        if self._workers:
            self._set_notice("info", "正在等待本地检测完成后安全退出…")
            self._wait_workers_then_quit()
            return
        self.close()
        if not self._headless_preview:
            QApplication.quit()

    def _heartbeat(self):
        with contextlib.suppress(OSError):
            cduo.CDUO.mkdir(parents=True, exist_ok=True)
            (cduo.CDUO / ".menubar_alive").touch()

    # ── 异步本地检测与渲染（G02/G09） ──

    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                w = item.widget()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())
                item.layout().deleteLater()

    def detect_local(self, user_triggered: bool = False):
        if self._busy_any() or self._accepting_quit:
            if user_triggered:
                QMessageBox.information(self, "正在忙碌", "当前正在执行切换/保存/恢复或退出操作，请稍候。")
            return
        self._detect_seq += 1
        seq = self._detect_seq

        def _job():
            cfg = cduo.load_config()
            if user_triggered:
                cduo.resolve_pending_switch(cfg)
            return cduo.detect_desktop_status(cfg)

        if self._headless_preview:
            try:
                self._on_detect_done(seq, user_triggered, True, _job(), "", "")
            except Exception as e:
                self._on_detect_done(seq, user_triggered, False, None, "", str(e))
            return

        w = TaskWorker(_job)
        w.result_ready.connect(lambda ok, res, out, err, sq=seq, ut=user_triggered: self._on_detect_done(sq, ut, ok, res, out, err))
        w.finished.connect(lambda ww=w: (self._workers.remove(ww) if ww in self._workers else None, ww.deleteLater()))
        self._workers.append(w)
        w.start()

    def _on_detect_done(self, seq: int, user_triggered: bool, ok: bool, snap, _out: str, err: str):
        # 丢弃过期检测结果或切号期间到达的结果（G02）
        if seq != self._detect_seq or self._busy_any() or self._accepting_quit:
            return
        if not ok or not isinstance(snap, dict):
            self._set_notice("err", f"本地检测失败：{err or '未知错误'}")
            return
        if user_triggered:
            ls = snap.get("live_status")
            if ls == "active":
                who = next((a["label"] for a in snap["accounts"] if a["name"] == snap["live_account"]), snap["live_account"])
                self._set_notice("info", f"已完成本地检测：当前运行账号为【{who}】（不联网，未改动凭据）。")
            elif ls == "configured":
                who = next((a["label"] for a in snap["accounts"] if a["name"] == snap["live_account"]), snap["live_account"])
                self._set_notice("info", f"本地配置为【{who}】，Claude 桌面版当前未运行。")
            elif ls == "pending_confirm":
                self._set_notice("warn", snap.get("live_error") or "上次切换尚未确认启动运行。")
            elif ls == "unmanaged":
                self._set_notice("warn", f"检测到未纳管账号（{(snap.get('live_uuid') or '')[:8]}…），可点击「添加账号」保存后再切换。")
            elif ls in ("missing_token", "corrupt_config", "no_desktop_data", "ambiguous_duplicate"):
                self._set_notice("warn", snap.get("live_error") or "无法识别桌面版登录状态。")
            else:
                self._set_notice("warn", "当前 Claude 桌面版未登录，请选择账号卡片上的「登录并保存」或切到可用快照。")
        elif snap.get("live_status") in ("unmanaged", "missing_token", "corrupt_config", "no_desktop_data", "ambiguous_duplicate", "pending_confirm"):
            self._set_notice("warn", snap.get("live_error") or f"检测到未纳管账号（{(snap.get('live_uuid') or '')[:8]}…），请先添加并保存。")
        self._render_snapshot(snap)

    def _render_snapshot(self, snap: dict):
        self._snapshot = snap
        t = self._theme()
        accts = snap["accounts"]

        if snap["app_running"]:
            self.status_pill.setText("● Claude 运行中")
            self.status_pill.setStyleSheet(
                f"background: {t['badge_ok_bg']}; color: {t['badge_ok_text']}; border-radius: 9px; padding: 2px 8px;"
            )
        else:
            self.status_pill.setText("● Claude 未运行")
            self.status_pill.setStyleSheet(
                f"background: {t['badge_neutral_bg']}; color: {t['badge_neutral_text']}; border-radius: 9px; padding: 2px 8px;"
            )

        ver_s = f" · Claude {snap['app_version']}" if snap.get("app_version") else ""
        self.subtitle_lbl.setText(f"纯桌面版切换 · {len(accts)} 个账号{ver_s}")

        self._clear_layout(self.cards_grid)
        self._cards = []
        if not accts:
            empty = QFrame()
            empty.setStyleSheet(
                f"background: {t['surface']}; border: 1px dashed {t['border_strong']}; border-radius: 15px;"
            )
            el = QVBoxLayout(empty)
            el.setContentsMargins(22, 24, 22, 24)
            el.setSpacing(9)
            title = QLabel("还没有添加账号")
            title.setAlignment(Qt.AlignCenter)
            title.setFont(QFont("Microsoft YaHei UI", 11, QFont.Bold))
            title.setStyleSheet(f"border: none; color: {t['text']}; background: transparent;")
            desc = QLabel(
                "点击下方「添加账号」，保存两个及以上 Claude 桌面版账号的登录快照后，即可一键切换。"
            )
            desc.setWordWrap(True)
            desc.setAlignment(Qt.AlignCenter)
            desc.setStyleSheet(f"border: none; color: {t['subtext']}; background: transparent;")
            el.addWidget(title)
            el.addWidget(desc)
            self.cards_grid.addWidget(empty, 0, 0, 1, 2)
            self.scroll.setMinimumHeight(140)
        else:
            for idx, a in enumerate(accts):
                card = AccountCard(a, theme=t, busy=self._busy, parent=self.cards_host)
                card.switch_clicked.connect(self._confirm_and_switch)
                card.login_desktop_clicked.connect(self._open_desktop_login)
                card.capture_clicked.connect(self._capture_account)
                card.rename_clicked.connect(self._rename_account)
                card.export_clicked.connect(self._open_export_dialog)
                card.remove_clicked.connect(self._remove_account)
                self._cards.append(card)
                self.cards_grid.addWidget(card, idx // 2, idx % 2)
            rows = (len(accts) + 1) // 2
            for r_i in range(rows + 2):
                self.cards_grid.setRowStretch(r_i, 0)
            self.cards_grid.setRowStretch(rows, 1)
            self.scroll.setMinimumHeight(184 if rows == 1 else min(380, rows * 190))

        checked = snap.get("checked_at")
        chk_txt = f"本地检测于 {dt.datetime.fromtimestamp(checked):%H:%M:%S}" if checked else ""
        self.footer_lbl.setText(f"Cduo {snap['version']}  ·  仅本地切号（不联网、不改 CLI）  ·  {chk_txt}")
        self.footer_lbl.setToolTip(f"数据目录：{cduo.CDUO}")

        if not self._initial_sized:
            self._initial_sized = True
            rows = max(1, (len(accts) + 1) // 2) if accts else 1
            card_h = 188 if rows == 1 else min(380, rows * 194)
            banner_h = 52 if not self.banner.isHidden() else 0
            self.resize(552, min(720, max(424, 78 + banner_h + card_h + 106 + 30)))

        self._set_busy_controls(self._busy)
        self._rebuild_tray_menu()

    # ── 统一忙碌互斥控制 ──

    def _set_busy_controls(self, busy: bool) -> None:
        self.btn_detect.setEnabled(not busy)
        self.btn_add.setEnabled(not busy)
        self.btn_restore.setEnabled(not busy)
        self.btn_import.setEnabled(not busy)
        self.btn_export.setEnabled(not busy)
        self.btn_export.setToolTip("导出桌面账号登录包 (.json) 到其他 Windows 电脑")
        self.btn_import.setToolTip("从 Cduo 账号包 (.json) 导入桌面账号并自动重加密")
        bk_n = (self._snapshot or {}).get("backup_count", 0)
        self.btn_restore.setToolTip(f"已有 {bk_n} 份本地登录备份" if bk_n else "暂无备份（切号或保存时会自动创建）")
        for c in self._cards:
            c.set_busy(busy)

    def _guard_not_busy(self) -> bool:
        if self._accepting_quit:
            return False
        if self._busy_any():
            QMessageBox.information(self, "正在忙碌", "当前正在执行切换、保存或恢复操作，请等待完成后再试。")
            return False
        return True

    def _start_worker(self, fn, on_done, busy_text: str, pass_progress: bool = False):
        if not self._guard_not_busy():
            return
        self._detect_seq += 1  # 使进行中的旧检测结果失效（G02）
        self._busy = True
        self._busy_label = busy_text
        self._set_busy_controls(True)
        self._set_notice("info", busy_text)
        self._rebuild_tray_menu()

        w = TaskWorker(fn, pass_progress=pass_progress)
        if pass_progress:
            w.progress.connect(lambda _code, txt: self._set_notice("info", txt))

        def _on_res(ok, res, out, err):
            self._busy = False
            self._busy_label = ""
            self._set_busy_controls(self._busy_any())
            on_done(ok, res, out, err)

        def _cleanup():
            if w in self._workers:
                self._workers.remove(w)
            w.deleteLater()

        w.result_ready.connect(_on_res)
        w.finished.connect(_cleanup)
        self._workers.append(w)
        w.start()

    # ── 交互动作 ──

    def _confirm_and_switch(self, target: str):
        if not self._guard_not_busy():
            return
        cfg = cduo.load_config()
        tgt_label = cduo.lbl(cfg, target)
        if cfg.get("confirm_switch", True):
            ans = QMessageBox.question(
                self,
                "确认切换账号",
                f"确定切换到【{tgt_label}】吗？\n\n"
                "Cduo 将关闭 Claude 桌面版、备份当前登录、写入目标快照并重新启动 Claude。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if ans != QMessageBox.Yes:
                return
        self._start_worker(
            lambda progress_cb=None: cduo.switch_desktop_account(cduo.load_config(), target, relaunch=True, progress_cb=progress_cb),
            self._on_switch_done,
            busy_text=f"正在准备切换到【{tgt_label}】…",
            pass_progress=True,
        )

    def _safe_detect_snapshot(self, context_label: str = "状态检测") -> tuple[dict | None, str]:
        """统一安全检测入口：检测异常时不覆盖已有界面状态，也不掩盖主操作原始错误（G9）。"""
        try:
            return cduo.detect_desktop_status(cduo.load_config()), ""
        except Exception as e:
            return (self._snapshot or None), f"{context_label}失败：{e}"

    def _on_switch_done(self, ok: bool, res, _out: str, err: str):
        snap, det_err = self._safe_detect_snapshot("切换后状态检测")
        if not ok:
            msg = err or "切换失败，请查看自检信息。"
            if det_err:
                msg = f"{msg}（{det_err}）"
            self._set_notice("err", msg)
            if snap:
                self._render_snapshot(snap)
            QMessageBox.critical(self, "切换失败", msg)
            return
        st_code = res.get("status") if isinstance(res, dict) else "failed"
        msg = res.get("message") if isinstance(res, dict) else str(res or "")
        if det_err:
            msg = f"{msg}（{det_err}）"
        if st_code == "confirmed":
            self._set_notice("ok", msg)
            if self.tray and not self.isVisible():
                self.tray.showMessage("切换已完成", msg, QSystemTrayIcon.Information, 3500)
        elif st_code == "already_active":
            self._set_notice("info", msg)
        elif st_code == "pending_confirm":
            self._set_notice("warn", msg)
            QMessageBox.information(self, "已启动，等待确认", msg)
        else:
            self._set_notice("err", msg)
            QMessageBox.warning(self, "切换未确认成功", msg)
        if snap:
            self._render_snapshot(snap)

    def _safe_detect_refresh(self, label: str = "状态检测") -> None:
        snap, det_err = self._safe_detect_snapshot(label)
        if det_err:
            self._set_notice("warn", det_err)
        if snap:
            self._render_snapshot(snap)

    def _open_add_dialog(self):
        if not self._guard_not_busy():
            return
        snap, det_err = self._safe_detect_snapshot("读取桌面状态")
        if det_err:
            QMessageBox.warning(self, "无法读取状态", det_err)
            return
        unmanaged = (snap or {}).get("live_status") == "unmanaged"
        dlg = AddAccountDialog(unmanaged_desktop=unmanaged, parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        vals = dlg.values()
        try:
            cfg = cduo.load_config()
            cfg["accounts"].append({"name": vals["name"], "label": vals["label"]})
            cduo.save_config(cfg)
        except Exception as e:
            QMessageBox.critical(self, "添加账号失败", f"读写配置失败：{e}")
            return
        self._safe_detect_refresh("添加后检测")
        if vals["capture_now"]:
            self._capture_account(vals["name"])
        elif vals["open_wizard"]:
            self._open_desktop_login(vals["name"])

    def _open_desktop_login(self, name: str):
        if not self._guard_not_busy():
            return
        try:
            cfg = cduo.load_config()
            label = cduo.lbl(cfg, name)
        except Exception as e:
            QMessageBox.critical(self, "读取配置失败", str(e))
            return
        dlg = DesktopLoginDialog(name, label, parent=self)
        dlg.exec_()
        self.detect_local()

    def _capture_account(self, name: str):
        if not self._guard_not_busy():
            return
        try:
            cfg = cduo.load_config()
            label = cduo.lbl(cfg, name)
        except Exception as e:
            QMessageBox.critical(self, "读取配置失败", str(e))
            return
        ans = QMessageBox.question(
            self,
            "保存当前桌面登录",
            f"将把 Claude 桌面版当前登录保存为【{label}】的快照（期间 Claude 会关闭并重启一次）。是否继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ans != QMessageBox.Yes:
            return
        self._start_worker(
            lambda progress_cb=None: cduo.capture_desktop_account(cduo.load_config(), name, progress_cb=progress_cb),
            lambda ok, res, _o, err: self._on_capture_done(ok, label, res, err),
            busy_text=f"正在校验并保存【{label}】的桌面快照…",
            pass_progress=True,
        )

    def _on_capture_done(self, ok: bool, label: str, res, err: str):
        snap, det_err = self._safe_detect_snapshot("保存后状态检测")
        if not ok:
            msg = err or "保存快照失败。"
            if det_err:
                msg = f"{msg}（{det_err}）"
            self._set_notice("err", msg)
            if snap:
                self._render_snapshot(snap)
            QMessageBox.critical(self, "保存失败", msg)
            return
        warn = (res or {}).get("relaunch_warning") if isinstance(res, dict) else ""
        msg = f"已保存【{label}】的桌面登录快照。" + (f" {warn}" if warn else "") + (f"（{det_err}）" if det_err else "")
        self._set_notice("warn" if (warn or det_err) else "ok", msg)
        if snap:
            self._render_snapshot(snap)

    def _rename_account(self, name: str):
        if not self._guard_not_busy():
            return
        try:
            cfg = cduo.load_config()
            old = cduo.lbl(cfg, name)
        except Exception as e:
            QMessageBox.critical(self, "读取配置失败", str(e))
            return
        new_lbl, ok = QInputDialog.getText(self, "修改显示名称", f"为账号 {name} 设置显示名称：", text=old)
        if ok and new_lbl.strip():
            try:
                acct = cduo.get_account(cfg, name)
                acct["label"] = new_lbl.strip()[:24]
                cduo.save_config(cfg)
            except Exception as e:
                QMessageBox.critical(self, "保存名称失败", f"写入配置失败：{e}")
                return
            self._safe_detect_refresh("重命名后检测")

    def _remove_account(self, name: str):
        if not self._guard_not_busy():
            return
        try:
            cfg = cduo.load_config()
            label = cduo.lbl(cfg, name)
        except Exception as e:
            QMessageBox.critical(self, "读取配置失败", str(e))
            return
        ans = QMessageBox.question(
            self,
            "移除账号",
            f"确定不再让 Cduo 管理【{label}】（{name}）吗？\n\n桌面快照会移入备份目录，不会删除你的 Claude 账号数据。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        ok, _r, _o, err = run_captured(cduo.cmd_remove, type("Args", (), {"name": name, "force": False})(), cfg)
        if not ok:
            QMessageBox.warning(self, "无法移除", err)
            return
        self._set_notice("info", f"已移除账号【{label}】，其快照已归档至 ~/.cduo/removed/。")
        self._safe_detect_refresh("移除后检测")

    def _open_restore_dialog(self):
        if not self._guard_not_busy():
            return
        dlg = RestoreDialog(parent=self)
        if dlg.exec_() != QDialog.Accepted or not dlg.selected_backup:
            return
        bk_name = dlg.selected_backup
        ans = QMessageBox.question(
            self,
            "确认恢复备份",
            f"确定将 Claude 桌面版恢复到【{bk_name}】吗？\n期间 Claude 会关闭并重新启动一次。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ans != QMessageBox.Yes:
            return
        self._start_worker(
            lambda progress_cb=None: cduo.restore_desktop_from_backup(cduo.load_config(), bk_name, progress_cb=progress_cb),
            self._on_restore_done,
            busy_text=f"正在恢复备份 {bk_name}…",
            pass_progress=True,
        )

    def _on_restore_done(self, ok: bool, res, _o: str, err: str):
        snap, det_err = self._safe_detect_snapshot("恢复后状态检测")
        if not ok:
            msg = err or "恢复备份失败。"
            if det_err:
                msg = f"{msg}（{det_err}）"
            self._set_notice("err", msg)
            if snap:
                self._render_snapshot(snap)
            QMessageBox.critical(self, "恢复失败", msg)
            return
        bk = (res or {}).get("backup", "") if isinstance(res, dict) else ""
        st_code = (res or {}).get("status", "") if isinstance(res, dict) else ""
        detail = (res or {}).get("detail", "") if isinstance(res, dict) else ""
        warn = (res or {}).get("relaunch_warning", "") if isinstance(res, dict) else ""
        extra = f"（{det_err}）" if det_err else ""
        if st_code == "confirmed":
            msg = f"已恢复到备份 {bk}，并确认本机登录配置正常。" + (f" {warn}" if warn else "") + extra
            self._set_notice("warn" if (warn or det_err) else "ok", msg)
        elif st_code == "confirmed_unmanaged":
            msg = f"已恢复到备份 {bk}（该备份对应未纳管账号，请按需在主界面「添加账号」）。" + (f" {warn}" if warn else "") + extra
            self._set_notice("warn" if (warn or det_err) else "info", msg)
        elif st_code in ("launch_timeout", "pending_confirm"):
            msg = f"本地配置已恢复到 {bk}，等待确认启动结果。{detail or warn}{extra}"
            self._set_notice("warn", msg)
            QMessageBox.information(self, "已恢复配置，等待确认", msg)
        else:
            msg = f"本地配置已恢复到 {bk}，但启动后未确认登录有效：{detail or warn or st_code}{extra}"
            self._set_notice("err", msg)
            QMessageBox.warning(self, "恢复后登录未确认", msg)
        if snap:
            self._render_snapshot(snap)

    def _open_export_dialog(self, preselect: str | None = None):
        if not self._guard_not_busy():
            return
        snap, det_err = self._safe_detect_snapshot("读取账号快照状态")
        if det_err:
            QMessageBox.warning(self, "无法读取状态", det_err)
            return
        accts = (snap or {}).get("accounts") or []
        dlg = ExportAccountsDialog(accts, preselect=preselect, parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        vals = dlg.result_values()
        if not vals:
            return

        def _do_export():
            cfg = cduo.load_config()
            bundle = cduo.export_portable_accounts(
                cfg,
                vals["names"],
                passphrase=vals["passphrase"],
                include_desktop=True,
                include_cli=False,
                require_valid_desktop=True,
            )
            out_p = pathlib.Path(vals["output_path"])
            out_p.parent.mkdir(parents=True, exist_ok=True)
            tmp_p = out_p.with_name(f".{out_p.name}.tmp.{os.getpid()}")
            try:
                tmp_p.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                cduo._atomic_replace(tmp_p, out_p)
            finally:
                with contextlib.suppress(OSError):
                    if tmp_p.exists():
                        tmp_p.unlink()
            return {"count": len(vals["names"]), "path": str(out_p), "encrypted": bool(vals["passphrase"])}

        self._start_worker(
            _do_export,
            self._on_export_done,
            busy_text="正在解密并打包桌面账号导出文件…",
            pass_progress=False,
        )

    def _on_export_done(self, ok: bool, res, _o: str, err: str):
        if not ok:
            self._set_notice("err", f"导出失败：{err}")
            QMessageBox.critical(self, "导出失败", err or "导出账号失败。")
            return
        cnt = (res or {}).get("count", 0)
        path = (res or {}).get("path", "")
        enc_txt = "已使用 AES-256-GCM 口令加密" if (res or {}).get("encrypted") else "未加密（明文含凭据，请妥善保管）"
        msg = f"已导出 {cnt} 个桌面账号到 {path}（{enc_txt}）。"
        self._set_notice("ok", msg)
        QMessageBox.information(self, "导出完成", msg)

    def _open_import_dialog(self):
        if not self._guard_not_busy():
            return
        dlg = ImportAccountsDialog(parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        vals = dlg.result_values()
        if not vals:
            return

        def _do_import():
            cfg = cduo.load_config()
            return cduo.import_portable_accounts(
                cfg,
                vals["bundle"],
                passphrase=vals["passphrase"],
                overwrite=vals["overwrite"],
                import_cli=False,
            )

        self._start_worker(
            _do_import,
            self._on_import_done,
            busy_text="正在解密并安全导入桌面账号…",
            pass_progress=False,
        )

    def _on_import_done(self, ok: bool, res, _o: str, err: str):
        snap, det_err = self._safe_detect_snapshot("导入后状态检测")
        if not ok:
            msg = f"导入失败：{err}" + (f"（{det_err}）" if det_err else "")
            self._set_notice("err", msg)
            if snap:
                self._render_snapshot(snap)
            QMessageBox.critical(self, "导入失败", msg)
            return
        rows = res if isinstance(res, list) else []
        lines = []
        any_warn = False
        for r in rows:
            st = r.get("cookie_status")
            if st == "valid":
                st_txt = "快照正常"
            else:
                any_warn = True
                st_txt = f"需注意：{r.get('cookie_reason') or st}"
            mode_txt = "（覆盖）" if r.get("overwritten") else ""
            lines.append(f"• {r.get('label')}（{r.get('name')}）{mode_txt} — {st_txt}")
        summary = f"已导入 {len(rows)} 个桌面账号：\n" + "\n".join(lines)
        if det_err:
            summary += f"\n（{det_err}）"
        self._set_notice("warn" if (any_warn or det_err) else "ok", f"已导入 {len(rows)} 个桌面账号。" + ("部分快照状态异常，请查看弹窗。" if any_warn else ""))
        if snap:
            self._render_snapshot(snap)
        QMessageBox.information(self, "导入完成", summary)

    def _open_settings(self):
        if not self._guard_not_busy():
            return
        try:
            cfg = cduo.load_config()
        except Exception as e:
            QMessageBox.critical(self, "读取配置失败", str(e))
            return
        auto_on = win_autostart_enabled()
        dlg = SettingsDialog(cfg, self._minimize_to_tray, auto_on, parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        v = dlg.result_values()
        cfg["confirm_switch"] = v["confirm_switch"]
        cfg["win_minimize_to_tray"] = v["minimize_to_tray"]
        try:
            cduo.save_config(cfg)
        except Exception as e:
            QMessageBox.critical(self, "保存设置失败", f"写入配置失败：{e}")
            return
        self._minimize_to_tray = v["minimize_to_tray"]
        if v["autostart_enabled"] != auto_on:
            with contextlib.suppress(Exception):
                set_win_autostart(v["autostart_enabled"])
        self._set_notice("ok", "设置已保存。")
        self._safe_detect_refresh("保存设置后检测")


# ───────────────────────── 入口分发与单实例控制 ─────────────────────────

SINGLE_INSTANCE_KEY = "cduo-win-app-single-v1"


def attach_ipc_server(server: QLocalServer, win: CduoMainWindow) -> None:
    """挂载单实例 QLocalServer 协议处理：按换行符完整分帧，支持分段发送 QUIT/SHOW（G6）。"""
    def _on_new_conn():
        conn = server.nextPendingConnection()
        if not conn:
            return
        buf = bytearray()

        def _handle_line():
            if conn.bytesAvailable():
                buf.extend(bytes(conn.readAll()))
            if b"\n" not in buf and len(buf) < 1024:
                return
            text = bytes(buf).splitlines()[0].decode("utf-8", errors="ignore") if buf else ""
            cmd = text.strip().upper()
            if cmd == "QUIT":
                reply = win._request_external_quit()
                conn.write(QByteArray((reply + "\n").encode("ascii")))
                conn.flush()
                conn.waitForBytesWritten(300)
            else:
                conn.write(QByteArray(b"OK\n"))
                conn.flush()
                conn.waitForBytesWritten(200)
                win.bring_to_front()
            conn.disconnectFromServer()

        conn.readyRead.connect(_handle_line)
        if conn.bytesAvailable():
            _handle_line()

    server.newConnection.connect(_on_new_conn)


def main():
    argv = sys.argv[1:]
    # 旧版计划任务 --tick 兼容：直接空操作退出，不弹窗、不联网
    if argv and argv[0] == "--tick":
        return

    if argv and argv[0] == "--cli":
        sys.argv = [sys.argv[0]] + argv[1:]
        cduo.main()
        return

    screenshot_out = None
    screenshot_menu_out = None
    force_theme = None
    if "--screenshot" in argv:
        i = argv.index("--screenshot")
        if i + 1 < len(argv):
            screenshot_out = argv[i + 1]
    if "--screenshot-menu" in argv:
        i = argv.index("--screenshot-menu")
        if i + 1 < len(argv):
            screenshot_menu_out = argv[i + 1]
    if "--dark" in argv:
        force_theme = "dark"
    elif "--light" in argv:
        force_theme = "light"

    any_shot = bool(screenshot_out or screenshot_menu_out)

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName("Cduo")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(build_app_icon())

    server = None
    if not any_shot:
        sock = QLocalSocket()
        sock.connectToServer(SINGLE_INSTANCE_KEY)
        if sock.waitForConnected(250):
            sock.write(QByteArray(b"SHOW\n"))
            sock.flush()
            sock.waitForBytesWritten(250)
            sock.disconnectFromServer()
            return
        QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
        server = QLocalServer()
        if not server.listen(SINGLE_INSTANCE_KEY):
            with contextlib.suppress(Exception):
                cduo.log(f"single-instance listen failed: {server.errorString()}")
            server = None

    win = CduoMainWindow(force_theme=force_theme, headless_preview=any_shot)

    if server is not None:
        attach_ipc_server(server, win)

    if "--minimized" in argv and not any_shot and win.tray:
        win.hide()
    else:
        win.show()

    if any_shot:
        def _grab_and_exit():
            win.detect_local()
            app.processEvents()
            if screenshot_out:
                win.grab().save(screenshot_out, "PNG")
            if screenshot_menu_out and win._cards:
                card = win._cards[-1]
                menu, _acts = card._build_menu()
                pos = card._menu_popup_pos(card.more_btn, menu)
                menu.popup(pos)
                app.processEvents()
                base_pm = win.grab()
                menu_pm = menu.grab()
                rel = menu.mapToGlobal(QPoint(0, 0)) - win.mapToGlobal(QPoint(0, 0))
                p = QPainter(base_pm)
                p.drawPixmap(rel, menu_pm)
                p.end()
                base_pm.save(screenshot_menu_out, "PNG")
                menu.close()
            win._quitting = True
            app.quit()
        QTimer.singleShot(300, _grab_and_exit)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
