"""离屏 Qt GUI 与 IPC 契约测试（纳入仓库便于复核）。

覆盖：
- T28: DesktopLoginDialog 忙碌时禁止关闭/Esc
- T29: QLocalServer 真实 socket 分段发送 QUIT/SHOW 协议与忙碌拒退
- T31: 关闭 minimize_to_tray 后主窗口正常关闭并退出
- T35: 安装器版本与核心 cduo 版本一致
- T40: 异步检测线程运行期间请求外部退出返回 BUSY，内部退出延迟至线程结束
- G3: 托盘菜单与主窗口在 Claude 未运行/待启动确认/运行中状态下的文案一致
"""
import os
import pathlib
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
T = pathlib.Path(tempfile.mkdtemp(prefix="cduo-gui-test-"))
os.environ["CDUO_HOME"] = str(T / "home")
os.environ["CDUO_APP_SUPPORT"] = str(T / "as")
os.environ["CDUO_FAKE_DESKTOP"] = "1"
(T / "home").mkdir(parents=True, exist_ok=True)
(T / "as").mkdir(parents=True, exist_ok=True)

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import QByteArray, QEventLoop, QTimer
from PyQt5.QtGui import QCloseEvent
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

import cduo_setup_win as setup_m
import cduo_win_app as gui

QMessageBox.information = lambda *a, **k: QMessageBox.Ok

app = QApplication(sys.argv)
win = gui.CduoMainWindow(force_theme="light", headless_preview=True)

# T29a: 逻辑状态机 — 忙碌返回 BUSY，空闲返回 OK 并锁定退出
win._set_dialog_busy(True)
assert win._request_external_quit() == "BUSY", "T29 failed: BUSY expected while dialog busy"
win._set_dialog_busy(False)
win._busy = True
assert win._request_external_quit() == "BUSY", "T29 failed: BUSY expected while switching busy"
win._busy = False
assert win._request_external_quit() == "OK" and win._accepting_quit is True, "T29 failed: OK expected when idle"
win._accepting_quit = False
win._quitting = False
print("PASS T29a QUIT state machine returns BUSY while busy and OK when idle")

# T29b: 真实 QLocalServer/QLocalSocket 分段发送 "QU" + "IT\n"
sock_name = f"cduo-ipc-test-{os.getpid()}"
QLocalServer.removeServer(sock_name)
srv = QLocalServer()
assert srv.listen(sock_name), f"T29b listen failed: {srv.errorString()}"
gui.attach_ipc_server(srv, win)

cli = QLocalSocket()
cli.connectToServer(sock_name)
assert cli.waitForConnected(1000), "T29b client connect failed"
cli.write(QByteArray(b"QU"))
cli.flush()
for _ in range(5):
    app.processEvents()
    time.sleep(0.02)
assert not win._accepting_quit, "T29b fragmented 'QU' must not trigger quit prematurely"
cli.write(QByteArray(b"IT\n"))
cli.flush()
buf = bytearray()
t0 = time.time()
while b"\n" not in buf and time.time() - t0 < 2.0:
    app.processEvents()
    if cli.bytesAvailable():
        buf.extend(bytes(cli.readAll()))
    time.sleep(0.01)
cli.disconnectFromServer()
srv.close()
assert buf.decode("ascii", errors="ignore").strip() == "OK" and win._accepting_quit is True, f"T29b reply mismatch: {buf!r}"
win._accepting_quit = False
win._quitting = False
print("PASS T29b real QLocalServer handles fragmented QUIT frame properly")

# T40: 异步检测线程运行期间外部 QUIT 返回 BUSY，内部 _quit_app 延迟退出不销毁运行中线程
def _slow_detect():
    time.sleep(0.25)
    return {"ok": True}

slow_w = gui.TaskWorker(_slow_detect)
finished_flag = {"done": False}
def _on_slow_fin():
    if slow_w in win._workers:
        win._workers.remove(slow_w)
    finished_flag["done"] = True
slow_w.finished.connect(_on_slow_fin)
win._workers.append(slow_w)
slow_w.start()
assert win._request_external_quit() == "BUSY", "T40 failed: external QUIT must return BUSY while detect worker active"
win._quit_app()
assert win._quitting is True and not finished_flag["done"], "T40 failed: _quit_app should enter quitting while awaiting worker"
loop = QEventLoop()
QTimer.singleShot(800, loop.quit)
while not finished_flag["done"]:
    app.processEvents()
    time.sleep(0.02)
    if win._workers and not slow_w.isRunning():
        app.processEvents()
assert finished_flag["done"] and not win._workers, "T40 failed: worker did not finish cleanly"
win._accepting_quit = False
win._quitting = False
print("PASS T40a active detect worker blocks immediate external QUIT and drains cleanly")

# T40b: 生产分支超时保护（headless_preview=False，替身 QApplication.quit）——仍有工作线程时严禁强退
quit_calls = []
orig_q_quit = QApplication.quit
QApplication.quit = staticmethod(lambda: quit_calls.append(1))
orig_hp = win._headless_preview
win._headless_preview = False
dummy_w = object()
try:
    win._workers.append(dummy_w)
    win._accepting_quit = True
    win._quitting = True
    win._wait_workers_then_quit(retries_left=0)
    assert len(quit_calls) == 0 and win._quitting is False and win._accepting_quit is False, \
        f"T40b must NOT quit while worker alive on timeout: calls={quit_calls}, quitting={win._quitting}"
    win._workers.remove(dummy_w)
    win._wait_workers_then_quit(retries_left=0)
    assert len(quit_calls) == 1, f"T40b must quit once workers empty: calls={quit_calls}"
finally:
    QApplication.quit = orig_q_quit
    win._headless_preview = orig_hp
    if dummy_w in win._workers:
        win._workers.remove(dummy_w)
print("PASS T40b production timeout refuses quitting while worker still active")

# T28: DesktopLoginDialog 忙碌时 reject()/closeEvent 被阻止
dlg = gui.DesktopLoginDialog("A", "号A", parent=win)
dlg.show()
dlg._worker = object()
dlg.reject()
assert dlg.isVisible(), "T28 failed: reject() should be ignored while worker active"
ev = QCloseEvent()
dlg.closeEvent(ev)
assert not ev.isAccepted(), "T28 failed: closeEvent should be ignored while worker active"
dlg._worker = None
ev2 = QCloseEvent()
dlg.closeEvent(ev2)
assert ev2.isAccepted(), "T28 failed: closeEvent should accept once worker done"
print("PASS T28 DesktopLoginDialog blocks close/Esc while worker active")

# T31: 关闭 minimize_to_tray 后 closeEvent 接受关闭
win._minimize_to_tray = False
win.tray = None
ev3 = QCloseEvent()
win.closeEvent(ev3)
assert ev3.isAccepted(), "T31 failed: closeEvent should accept when minimize_to_tray disabled"
print("PASS T31 main window closes cleanly when minimize_to_tray disabled")

# G3: 托盘菜单与卡片文案一致（未运行时显示 [当前配置] 而非 [使用中]）
class _DummyTray:
    def __init__(self):
        self.tip = ""
    def setToolTip(self, s):
        self.tip = s
win.tray = _DummyTray()
win.tray_menu = QMenu()
win._busy = False
win._dialog_busy = False
win._snapshot = {
    "live_account": "A",
    "live_status": "configured",
    "accounts": [
        {"name": "A", "label": "号A", "desktop_current": True, "desktop_running_active": False, "desktop_pending_confirm": False, "snapshot_status": "valid"},
        {"name": "B", "label": "号B", "desktop_current": False, "desktop_running_active": False, "desktop_pending_confirm": True, "snapshot_status": "valid"},
    ],
}
win._rebuild_tray_menu()
texts = [a.text() for a in win.tray_menu.actions() if a.text()]
assert any("[当前配置]" in t for t in texts) and not any("[使用中]" in t for t in texts), f"G3 tray configured mismatch: {texts}"
assert any("[待启动确认]" in t for t in texts), f"G3 tray pending mismatch: {texts}"
assert "未运行" in win.tray.tip, f"G3 tray tooltip mismatch: {win.tray.tip}"
print("PASS G3 tray menu accurately distinguishes configured / pending_confirm / active")

# T35: build_win.ps1 单一版本源校验
ver_cduo = gui.cduo.VERSION
assert setup_m.read_app_version() == ver_cduo, f"T35 version mismatch: {setup_m.read_app_version()} != {ver_cduo}"
print(f"PASS T35 setup version matches core cduo version ({ver_cduo})")

# T54: 导出/导入账号弹窗与卡片导出信号契约检查
exp_dlg = gui.ExportAccountsDialog([
    {"name": "A", "label": "号A", "snapshot_status": "valid"},
    {"name": "B", "label": "号B", "snapshot_status": "missing", "snapshot_reason": "无快照"},
], preselect="A", parent=win)
assert exp_dlg._checks[0][1].isChecked() and exp_dlg._checks[0][1].isEnabled(), "T54 valid account A should be preselected"
assert not exp_dlg._checks[1][1].isEnabled() and not exp_dlg._checks[1][1].isChecked(), "T54 invalid account B should be disabled"
exp_dlg.close()

imp_dlg = gui.ImportAccountsDialog(parent=win)
bad_json = T / "bad_bundle.json"
bad_json.write_text('{"foo": 1}', encoding="utf-8")
assert imp_dlg.load_bundle_file(str(bad_json)) is False and not imp_dlg.ok_b.isEnabled(), "T54 bad bundle rejected"
good_json = T / "good_bundle.json"
import json as _json
good_json.write_text(_json.dumps({"format": gui.cduo.PORTABLE_FORMAT, "encrypted": True, "account_count": 2, "exported_at_iso": "2026-12-19 16:00"}), encoding="utf-8")
assert imp_dlg.load_bundle_file(str(good_json)) is True and imp_dlg.pw_row.isEnabled() and imp_dlg.ok_b.isEnabled(), "T54 encrypted bundle metadata recognized"
huge_json = T / "huge_bundle.json"
with open(huge_json, "wb") as _hf:
    _hf.seek(16 * 1024 * 1024 + 10)
    _hf.write(b"0")
assert imp_dlg.load_bundle_file(str(huge_json)) is False and not imp_dlg.ok_b.isEnabled(), "T54 huge file (>16MB) rejected"
imp_dlg.close()

# G3b: 托盘忙碌提示展示实际任务描述
win._busy = True
win._busy_label = "正在加密导出桌面账号…"
win._rebuild_tray_menu()
b_texts = [a.text() for a in win.tray_menu.actions() if a.text()]
assert any("正在加密导出桌面账号" in t for t in b_texts), f"G3b tray busy text mismatch: {b_texts}"
win._busy = False
win._busy_label = ""

card = gui.AccountCard(
    {"name": "A", "label": "号A", "desktop_current": True, "desktop_running_active": False, "desktop_pending_confirm": False, "snapshot_status": "valid"},
    theme=gui.THEMES["light"], busy=False,
)
_m, _acts = card._build_menu()
assert "exp" in _acts and _acts["exp"].isEnabled(), "T54 card menu includes enabled export action for valid snapshot"
print("PASS T54 Export/Import dialogs and card export action contracts")

shutil.rmtree(T, ignore_errors=True)
print("\n全部通过")
