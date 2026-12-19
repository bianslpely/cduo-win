"""精简版反向回归测试：验证自动续跑、预热、额度请求、会话同步与组织固定不会在切号中被触发。

全部使用临时假数据，不碰真实账号和真实桌面版。
运行：python tests/test_resume.py
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import shutil
import sqlite3
import sys
import tempfile
import time

SRC = sys.argv[1] if len(sys.argv) > 1 else str(pathlib.Path(__file__).resolve().parent.parent / "cduo")
T = pathlib.Path(tempfile.mkdtemp(prefix="cduo-resume-off-"))
H = T / "home"
AS = T / "appsupport"
for d in (H, AS, AS / "Network"):
    d.mkdir(parents=True)

for k in ("CLAUDE_CODE_ENTRYPOINT", "__CFBundleIdentifier", "CLAUDE_CODE_ORGANIZATION_UUID"):
    os.environ.pop(k, None)
os.environ.update(
    CDUO_HOME=str(H),
    CDUO_APP_SUPPORT=str(AS),
    CDUO_FAKE_DESKTOP="1",
    CDUO_DRY_PING="1",
    CDUO_NO_NOTIFY="1",
)

ld = importlib.machinery.SourceFileLoader("cduo", SRC)
spec = importlib.util.spec_from_loader("cduo", ld)
m = importlib.util.module_from_spec(spec)
ld.exec_module(m)

FAILS = []


def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def make_ck(db: pathlib.Path):
    future_utc = int((time.time() + 86400 * 30 + 11644473600) * 1e6)
    con = sqlite3.connect(str(db))
    con.execute("create table cookies (host_key TEXT, name TEXT, value TEXT, encrypted_value BLOB, path TEXT, expires_utc INTEGER)")
    con.execute("insert into cookies values ('.claude.ai', 'sessionKey', '', ?, '/', ?)", (b"v10ok", future_utc))
    con.commit()
    con.close()


UA = "aaaaaaaa-0000-0000-0000-000000000001"
UB = "bbbbbbbb-0000-0000-0000-000000000002"
ORG = "cccccccc-0000-0000-0000-000000000003"
cfg = json.loads(json.dumps(m.DEFAULT_CONFIG))
cfg.update(auto_resume=True, prewarm_enabled=True, pin_org=True, sync_cli_active=True, auto_switch="idle")
cfg["accounts"] = [
    {"name": "A", "label": "A", "account_uuid": UA, "org_uuid": ORG},
    {"name": "B", "label": "B", "account_uuid": UB, "org_uuid": ORG},
]
m.save_config(cfg)

for nm, uid, tok in (("A", UA, "tokA"), ("B", UB, "tokB")):
    pd = H / "desktop" / nm
    pd.mkdir(parents=True, exist_ok=True)
    (pd / "oauth.json").write_text(json.dumps({"lastKnownAccountUuid": uid, "oauth:tokenCacheV2": tok}), encoding="utf-8")
    make_ck(pd / "Cookies")

(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
make_ck(AS / "Network" / "Cookies")

side_effects = []
orig_queue = m.queue_resume
orig_ping = m.do_ping
orig_http = m.http_json
orig_sync = m.sync_sessions
orig_pin = m.pin_org_for
orig_cli = m.sync_active_cli_account
m.queue_resume = lambda *a, **k: side_effects.append("queue_resume")
m.do_ping = lambda *a, **k: side_effects.append("ping")
m.http_json = lambda *a, **k: side_effects.append("http")
m.sync_sessions = lambda *a, **k: side_effects.append("sync_sessions")
m.pin_org_for = lambda *a, **k: side_effects.append("pin_org")
m.sync_active_cli_account = lambda *a, **k: side_effects.append("cli_sync")

try:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        m.do_switch(cfg, "B", resume=True)
    ok(not side_effects, f"do_switch triggers zero resume/ping/http/sync/pin_org/cli_sync even with legacy flags true: {side_effects}")
    ok(not m.RESUME_Q.exists(), "no resume queue file created during switch")
    ok(json.loads((AS / "config.json").read_text(encoding="utf-8"))["lastKnownAccountUuid"] == UB,
       "pure switch moved live config.json to B")
finally:
    m.queue_resume = orig_queue
    m.do_ping = orig_ping
    m.http_json = orig_http
    m.sync_sessions = orig_sync
    m.pin_org_for = orig_pin
    m.sync_active_cli_account = orig_cli

shutil.rmtree(T, ignore_errors=True)
print(f"\n{'全部通过' if not FAILS else f'{len(FAILS)} 项失败'}")
sys.exit(1 if FAILS else 0)
