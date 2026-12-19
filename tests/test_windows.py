"""Windows 适配专项测试：Network/Cookies 路径、运行中 Cookies 独占锁处理、换号与回滚、
会话同步（含中文标题/归档索引/已删除跳过/保留字段）、进程路径过滤、代理与环境清理、文件锁。
全部使用临时假数据，不碰真实账号和真实桌面版。

运行：python tests/test_windows.py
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
import threading
import time

SRC = sys.argv[1] if len(sys.argv) > 1 else str(pathlib.Path(__file__).resolve().parent.parent / "cduo")
T = pathlib.Path(tempfile.mkdtemp(prefix="cduo-win-"))
H = T / "home"
AS = T / "appsupport"
PR = T / "projects"
for d in (H, AS, PR, AS / "Network"):
    d.mkdir(parents=True)

for k in ("CLAUDE_CODE_ENTRYPOINT", "__CFBundleIdentifier", "CLAUDE_CODE_ORGANIZATION_UUID"):
    os.environ.pop(k, None)
os.environ.update(
    CDUO_HOME=str(H),
    CDUO_APP_SUPPORT=str(AS),
    CDUO_FAKE_DESKTOP="1",
    CDUO_DRY_PING="1",
    CDUO_NO_NOTIFY="1",
    CDUO_RESUME_CHECK_WAIT="0",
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


def capture(fn, *a, **k):
    out, err, exited = io.StringIO(), io.StringIO(), False
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            fn(*a, **k)
        except SystemExit:
            exited = True
    return exited, out.getvalue(), err.getvalue()


def make_cookies_db(path: pathlib.Path, marker: str, org_blob: bytes | None = None, cols=None):
    with contextlib.suppress(FileNotFoundError):
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = cols or ("host_key", "name", "value", "encrypted_value", "path", "top_frame_site_key")
    con = sqlite3.connect(str(path))
    col_defs = ", ".join(f"{c} BLOB" if c == "encrypted_value" else f"{c} TEXT" for c in cols)
    con.execute(f"create table cookies ({col_defs})")
    con.execute("create table meta (k TEXT)")
    con.execute("insert into meta values (?)", (marker,))
    if org_blob is not None and {"host_key", "name", "encrypted_value"} <= set(cols):
        con.execute(
            "insert into cookies (host_key, name, value, encrypted_value, path, top_frame_site_key) values (?, ?, '', ?, '/', '')",
            (".claude.ai", "lastActiveOrg", org_blob),
        )
        con.execute(
            "insert into cookies (host_key, name, value, encrypted_value, path, top_frame_site_key) values (?, ?, '', ?, '/', '')",
            (".claude.ai", "sessionKey", b"v10validfakesession"),
        )
    con.commit()
    con.close()


def read_marker(path: pathlib.Path) -> str:
    con = sqlite3.connect(str(path))
    r = con.execute("select k from meta").fetchone()[0]
    con.close()
    return r


def read_org_blob(path: pathlib.Path) -> bytes | None:
    con = sqlite3.connect(str(path))
    r = con.execute("select encrypted_value from cookies where host_key='.claude.ai' and name='lastActiveOrg'").fetchone()
    con.close()
    return bytes(r[0]) if r else None


UA = "aaaaaaaa-0000-0000-0000-000000000001"
UB = "bbbbbbbb-0000-0000-0000-000000000002"
ORG1 = "cccccccc-0000-0000-0000-000000000003"
ORG2 = "dddddddd-0000-0000-0000-000000000004"

cfg = json.loads(json.dumps(m.DEFAULT_CONFIG))
cfg["projects_dirs"] = [str(PR)]
cfg["prewarm_enabled"] = False
cfg["accounts"] = [
    {"name": "A", "label": "主号", "account_uuid": UA, "org_uuid": ORG1, "cli_dir": str(H / "cli" / "A"), "owned": True},
    {"name": "B", "label": "副号", "account_uuid": UB, "org_uuid": ORG2, "cli_dir": str(H / "cli" / "B"), "owned": True},
]
m.save_config(cfg)
for a in cfg["accounts"]:
    pathlib.Path(a["cli_dir"]).mkdir(parents=True, exist_ok=True)

# ───── 1. Network/Cookies 路径检测、保存、清除、恢复与切换 ─────
net_cookies = AS / "Network" / "Cookies"
make_cookies_db(net_cookies, "live-A", org_blob=b"v10fakeorg1cipher")
(AS / "config.json").write_text(
    json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA", "keep": 42}),
    encoding="utf-8",
)
ok(m.cookie_dir() == AS / "Network" and m.cookie_db_path() == net_cookies, "Windows Network/Cookies path detected")
ok(m.desktop_compat_problems() == [], "Network/Cookies passes compat check")

m.save_profile("A")
ok((H / "desktop" / "A" / "Cookies").exists() and read_marker(H / "desktop" / "A" / "Cookies") == "live-A",
   "save_profile captures Network/Cookies")

# 准备 B 的快照
b_dir = H / "desktop" / "B"
b_dir.mkdir(parents=True, exist_ok=True)
(b_dir / "oauth.json").write_text(json.dumps({"lastKnownAccountUuid": UB, "oauth:tokenCacheV2": "tokB"}), encoding="utf-8")
make_cookies_db(b_dir / "Cookies", "snap-B", org_blob=b"v10fakeorg2cipher")

# clear_desktop_login 后 cookie_dir() 仍指向 Network/
m.clear_desktop_login()
ok(not net_cookies.exists() and m.cookie_dir() == AS / "Network",
   "clear_desktop_login removes Network/Cookies and keeps Network dir detection")

m.restore_profile("A")
ok(net_cookies.exists() and read_marker(net_cookies) == "live-A", "restore_profile writes back into Network/Cookies")

# 执行切换 A -> B
exited, out, err = capture(m.do_switch, cfg, "B")
ok(not exited and json.loads((AS / "config.json").read_text(encoding="utf-8"))["lastKnownAccountUuid"] == UB
   and read_marker(net_cookies) == "snap-B",
   f"do_switch switches config.json and Network/Cookies to B: {err}")

# 切换后学习组织 cookie（v10/v20）并固定
ok(m.learn_org_cookie(ORG2), "learn_org_cookie reads Network/Cookies (v10)")
make_cookies_db(net_cookies, "snap-B-v20", org_blob=b"v20fakeorg2cipher")
ok(m.learn_org_cookie(ORG2), "learn_org_cookie accepts v20 prefix")
make_cookies_db(net_cookies, "snap-B-other", org_blob=b"v10other")
m.pin_org_for(dict(cfg, pin_org=True), "B")
ok(read_org_blob(net_cookies) == b"v20fakeorg2cipher", "pin_org_for writes back into Network/Cookies when explicitly enabled")

# ───── 2. Windows 桌面版运行中锁定 Cookies：预检放行，退出后再严检 ─────
real_is_win = m.IS_WIN
real_pids = m.desktop_pids
real_quit = m.quit_desktop
real_launch = m.launch_desktop
real_cols = m._cookie_columns

app_state = {"running": True, "bad_schema_after_quit": True, "launched": False}
m.IS_WIN = True
m.desktop_pids = lambda: [9999] if app_state["running"] else []
m.quit_desktop = lambda timeout=40: app_state.__setitem__("running", False)
m.launch_desktop = lambda: app_state.__setitem__("launched", True)


def fake_cols(db):
    if app_state["running"]:
        return "LOCKED"
    return ["wrong_col"] if app_state["bad_schema_after_quit"] else ["host_key", "name", "encrypted_value"]


m._cookie_columns = fake_cols
ok(m.desktop_compat_problems(allow_locked=True) == [],
   "locked Cookies while Windows desktop running does not false-fail pre-check")
ok(len(m.desktop_compat_problems(allow_locked=False)) > 0,
   "allow_locked=False flags locked Cookies")

# 退出后表结构真的变了 -> 拒绝换号，不改文件，重新拉起桌面版
before_cfg_txt = (AS / "config.json").read_text(encoding="utf-8")
exited, out, err = capture(m.do_switch, cfg, "A")
ok(exited and "表结构" in err and (AS / "config.json").read_text(encoding="utf-8") == before_cfg_txt
   and app_state["launched"],
   f"bad Cookies schema detected after quit → refuses switch & relaunches: {err.strip()}")

# 退出后表结构正常 -> 正常完成切换 B -> A
app_state.update(running=True, bad_schema_after_quit=False, launched=False)
exited, out, err = capture(m.do_switch, cfg, "A")
ok(not exited and json.loads((AS / "config.json").read_text(encoding="utf-8"))["lastKnownAccountUuid"] == UA,
   f"valid Cookies after quit → switch succeeds: {err.strip()}")

m.IS_WIN = real_is_win
m.desktop_pids = real_pids
m.quit_desktop = real_quit
m.launch_desktop = real_launch
m._cookie_columns = real_cols

# ───── 3. 会话同步（中文标题 / 多账号多组织 / 归档索引 / 已删除 / 保留字段 / missing_only） ─────
sr = m.SESSIONS_ROOT
f_a1 = sr / UA / ORG1
f_b2 = sr / UB / ORG2
f_a1.mkdir(parents=True, exist_ok=True)
f_b2.mkdir(parents=True, exist_ok=True)

# 会话 1：只在 A/ORG1（含中文标题）
s1_id = "11111111-1111-1111-1111-111111111111"
(f_a1 / f"local_{s1_id}.json").write_text(
    json.dumps({"sessionId": f"local_{s1_id}", "cliSessionId": s1_id, "title": "Windows 适配讨论", "lastActivityAt": 2000, "isArchived": False}, ensure_ascii=False),
    encoding="utf-8",
)
# 会话 2：A/ORG1 较新，B/ORG2 较旧且有本地 remoteMcpServersConfig 需保留，且已归档
s2_id = "22222222-2222-2222-2222-222222222222"
(f_a1 / f"local_{s2_id}.json").write_text(
    json.dumps({"sessionId": f"local_{s2_id}", "cliSessionId": s2_id, "title": "新版标题", "lastActivityAt": 5000, "isArchived": True}, ensure_ascii=False),
    encoding="utf-8",
)
(f_b2 / f"local_{s2_id}.json").write_text(
    json.dumps({"sessionId": f"local_{s2_id}", "cliSessionId": s2_id, "title": "旧版标题", "lastActivityAt": 1000, "isArchived": False, "remoteMcpServersConfig": {"local": 1}}, ensure_ascii=False),
    encoding="utf-8",
)
# 会话 3：在 B/ORG2 被标记删除 -> 不应复活同步
s3_id = "33333333-3333-3333-3333-333333333333"
(f_a1 / f"local_{s3_id}.json").write_text(
    json.dumps({"sessionId": f"local_{s3_id}", "cliSessionId": s3_id, "title": "已删会话", "lastActivityAt": 9000}, ensure_ascii=False),
    encoding="utf-8",
)
(f_b2 / f"deleted_{s3_id}.json").write_text("{}", encoding="utf-8")

# missing_only=True：只补缺，不覆盖已有
res_m = m.sync_sessions(missing_only=True)
ok(res_m["folders"] == 4 and res_m["copied"] >= 3 and res_m["updated"] == 0 and res_m["skipped_deleted"] == 1,
   f"sync_sessions(missing_only=True) creates 4 org folders, copies missing, skips deleted: {res_m}")
ok(json.loads((f_b2 / f"local_{s2_id}.json").read_text(encoding="utf-8"))["title"] == "旧版标题",
   "missing_only=True does not overwrite existing session")
ok(json.loads((f_b2 / f"local_{s1_id}.json").read_text(encoding="utf-8"))["title"] == "Windows 适配讨论",
   "UTF-8 Chinese title preserved across sync")
ok(not (f_b2 / f"local_{s3_id}.json").exists(), "deleted session is not resurrected")

# 完整 sync_sessions：覆盖旧记录，保留 remoteMcpServersConfig，更新 archived-sessions.idx，生成备份
res_full = m.sync_sessions()
s2_b2 = json.loads((f_b2 / f"local_{s2_id}.json").read_text(encoding="utf-8"))
arch_b2 = json.loads((f_b2 / "archived-sessions.idx").read_text(encoding="utf-8"))
ok(res_full["updated"] == 1 and s2_b2["title"] == "新版标题" and s2_b2.get("remoteMcpServersConfig") == {"local": 1},
   f"full sync updates older session while preserving remoteMcpServersConfig: {res_full}")
ok(f"local_{s2_id}" in arch_b2.get("archived", []), f"archived-sessions.idx synced: {arch_b2}")
ok(bool(list(m.BACKUP.glob("*-sessions"))), "overwritten session backed up to *-sessions")

# ───── 4. Windows 进程匹配、代理、环境变量、org 匹配与文件锁 ─────
ok(m._is_win_desktop_exe(r"C:\Program Files\WindowsApps\Claude_6.28899.6.0_x64__pzs8sxrjxfjjc\app\claude.exe"),
   "matches MSIX Claude Desktop exe")
ok(m._is_win_desktop_exe(r"C:\Users\u\AppData\Local\AnthropicClaude\app-1.0.0\claude.exe"),
   "matches Squirrel Claude Desktop exe")
ok(not m._is_win_desktop_exe(r"C:\Users\u\AppData\Local\Claude-Data\claude_pzs8sxrjxfjjc\claude-code\2.1.330\abc\claude.exe"),
   "excludes desktop-bundled claude-code CLI exe")
ok(not m._is_win_desktop_exe(r"C:\Users\u\.local\bin\claude.exe"), "excludes standalone CLI exe")

ok(m._parse_win_proxy_server("127.0.0.1:7890") == "http://127.0.0.1:7890", "parses plain host:port proxy")
ok(m._parse_win_proxy_server("http=127.0.0.1:1080;https=127.0.0.1:7890") == "http://127.0.0.1:7890",
   "parses protocol-mapped Windows proxy (prefers https)")
ok(m._parse_win_proxy_server("http://127.0.0.1:8080") == "http://127.0.0.1:8080", "preserves scheme in proxy")

env = m.clean_env(dict(cfg, proxy="", claude_bin=r"C:\FakeBin\claude.exe"), cli_dir=str(H / "cli" / "A"))
path_val = next(v for k, v in env.items() if k.lower() == "path")
ok(env.get("CLAUDE_CONFIG_DIR") == str(H / "cli" / "A") and r"C:\FakeBin" in path_val.split(os.pathsep),
   "clean_env injects CLAUDE_CONFIG_DIR and uses os.pathsep for PATH")

# current_desktop_profile 在重复 account_uuid 时不再擅自猜测（G04）
dup_cfg = dict(cfg, accounts=[
    {"name": "A1", "account_uuid": UA, "org_uuid": ORG1},
    {"name": "A2", "account_uuid": UA, "org_uuid": ORG2},
])
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
ok(m.current_desktop_profile(dup_cfg, {}) is None and m._resolve_live_identity(dup_cfg)["status"] == "ambiguous_duplicate",
   "current_desktop_profile returns None on duplicate account_uuid (G04)")

# file_lock 非阻塞互斥 + 多线程串行
with m.file_lock("wintest", blocking=True) as got1:
    got2_holder = []

    def try_nb():
        with m.file_lock("wintest", blocking=False) as got2:
            got2_holder.append(got2)

    t = threading.Thread(target=try_nb)
    t.start()
    t.join()
    ok(got1 is True and got2_holder == [False], "file_lock non-blocking rejects contended lock")

# 无控制台（pythonw / PyInstaller --windowed）下 sys.stdout=None 加载 cduo 不报错
_old_out, _old_err = sys.stdout, sys.stderr
try:
    sys.stdout = None
    sys.stderr = None
    _ld2 = importlib.machinery.SourceFileLoader("cduo_headless_test", SRC)
    _sp2 = importlib.util.spec_from_loader("cduo_headless_test", _ld2)
    _m2 = importlib.util.module_from_spec(_sp2)
    _ld2.exec_module(_m2)
    _headless_ok = (_m2.TTY is False)
finally:
    sys.stdout, sys.stderr = _old_out, _old_err
ok(_headless_ok, "cduo loads cleanly when sys.stdout/stderr are None (windowed exe)")

# 导出 JSON 脱敏与结构校验
(H / "cli" / "A" / ".credentials.json").write_text(
    json.dumps({"claudeAiOauth": {"accessToken": "SECRET_ACCESS_TOKEN", "refreshToken": "SECRET_REFRESH", "expiresAt": int((time.time() + 3600) * 1000)}}),
    encoding="utf-8",
)
exp = m.build_export_data(cfg, st=m.load_state(), refresh=False)
exp_txt = json.dumps(exp, ensure_ascii=False)
ok("accounts" in exp and "sessions" in exp and "desktop" in exp and len(exp["accounts"]) == 2,
   "build_export_data returns complete structured payload")
ok("SECRET_ACCESS_TOKEN" not in exp_txt and "SECRET_REFRESH" not in exp_txt and "tokA" not in exp_txt,
   "build_export_data contains zero OAuth tokens or secrets")
ok(exp["accounts"][0]["cli_authorized"] is True and exp["sessions"]["folder_count"] == 4,
   f"build_export_data reports CLI auth and session counts accurately")

# ───── 5. Cookie sessionKey 健康检测、防覆盖、web_storage 隔离与 OAuth PKCE ─────
def make_real_cookies(path: pathlib.Path, names: list[tuple[str, str, int]]):
    with contextlib.suppress(FileNotFoundError):
        path.unlink()
    con = sqlite3.connect(str(path))
    con.execute("create table cookies (host_key TEXT, name TEXT, value TEXT, encrypted_value BLOB, path TEXT, expires_utc INTEGER)")
    for host, nm, exp_utc in names:
        con.execute("insert into cookies values (?, ?, '', ?, '/', ?)", (host, nm, b"v10dummy", exp_utc))
    con.commit()
    con.close()

future_utc = int((time.time() + 86400 * 30 + 11644473600) * 1e6)
past_utc = int((time.time() - 3600 + 11644473600) * 1e6)

ck_bad = T / "bad_cookies.db"
make_real_cookies(ck_bad, [(".claude.ai", "ssoState", future_utc), ("claude.ai", "__Host-signed-out-visit-2", future_utc)])
ok(m.cookie_session_health(ck_bad)["status"] == "missing_session_key", "detects signed-out Cookies missing sessionKey")

ck_exp = T / "exp_cookies.db"
make_real_cookies(ck_exp, [(".claude.ai", "sessionKey", past_utc)])
ok(m.cookie_session_health(ck_exp)["status"] == "expired", "detects expired sessionKey Cookie")

ck_ok = T / "ok_cookies.db"
make_real_cookies(ck_ok, [(".claude.ai", "sessionKey", future_utc), (".claude.ai", "lastActiveOrg", future_utc)])
ok(m.cookie_session_health(ck_ok)["status"] == "valid", "detects valid sessionKey Cookie")

# strict_cookies=True 拒绝保存缺少 sessionKey 的快照
shutil.copy2(ck_bad, net_cookies)
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA", "bootSideSessions": ["old"]}), encoding="utf-8")
strict_failed = False
try:
    m.save_profile("A", strict_cookies=True)
except RuntimeError as e:
    strict_failed = "sessionKey" in str(e)
ok(strict_failed, "save_profile(strict_cookies=True) refuses Cookies missing sessionKey")

# 非严格保存时，不覆盖已有的有效快照 Cookie
shutil.copy2(ck_ok, H / "desktop" / "A" / "Cookies")
m.save_profile("A", strict_cookies=False)
ok(m.cookie_session_health(H / "desktop" / "A" / "Cookies")["status"] == "valid",
   "non-strict save_profile preserves existing valid snapshot Cookies when live Cookies lack sessionKey")

# restore_profile 拒绝切换到缺少 sessionKey 的坏快照
shutil.copy2(ck_bad, H / "desktop" / "B" / "Cookies")
restore_blocked = False
try:
    m.restore_profile("B")
except RuntimeError as e:
    restore_blocked = "sessionKey" in str(e)
ok(restore_blocked, "restore_profile refuses switching to broken snapshot missing sessionKey")

# Local Storage / Session Storage 隔离保存与还原 + 清除 bootSideSessions
(AS / "Local Storage" / "leveldb").mkdir(parents=True, exist_ok=True)
(AS / "Local Storage" / "leveldb" / "000001.ldb").write_text("state-A", encoding="utf-8")
(AS / "Session Storage").mkdir(parents=True, exist_ok=True)
(AS / "Session Storage" / "000001.log").write_text("sess-A", encoding="utf-8")
shutil.copy2(ck_ok, net_cookies)
m.save_profile("A", strict_cookies=True)
(AS / "Local Storage" / "leveldb" / "000001.ldb").write_text("state-other", encoding="utf-8")
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UB, "oauth:tokenCacheV2": "tokB", "bootSideSessions": ["stale"]}), encoding="utf-8")
m.restore_profile("A")
restored_conf = json.loads((AS / "config.json").read_text(encoding="utf-8"))
ok((AS / "Local Storage" / "leveldb" / "000001.ldb").read_text(encoding="utf-8") == "state-A"
   and "bootSideSessions" not in restored_conf,
   "restore_profile restores Local Storage and clears stale bootSideSessions")

# OAuth 2.0 PKCE URL 生成校验
pkce = m.oauth_pkce_start()
ok("claude.ai/oauth/authorize" in pkce["auth_url"] and "code_challenge_method=S256" in pkce["auth_url"]
   and len(pkce["code_verifier"]) >= 40,
   "oauth_pkce_start generates valid S256 PKCE authorization URL")

# ───── 6. 跨机可迁移账号包：PC1(key1) 导出加密 -> PC2(key2) 导入重加密 ─────
import base64 as _b64
key_pc1 = b"1" * 32
key_pc2 = b"2" * 32
real_ls_key = m._win_local_state_aes_key
try:
    # 模拟 PC1 上的加密 oauth:tokenCacheV2 + v10 Cookies
    m._win_local_state_aes_key = lambda: key_pc1
    plain_tok = b'{"accessToken":"desktop-secret-123"}'
    enc_tok_pc1 = _b64.b64encode(m._aesgcm_encrypt_v10(plain_tok, key_pc1)).decode("ascii")
    (H / "desktop" / "A" / "oauth.json").write_text(
        json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": enc_tok_pc1}), encoding="utf-8"
    )
    con_ck = sqlite3.connect(str(H / "desktop" / "A" / "Cookies"))
    con_ck.execute("drop table if exists cookies")
    con_ck.execute("drop table if exists meta")
    con_ck.execute("create table cookies (host_key TEXT, name TEXT, value TEXT, encrypted_value BLOB, path TEXT, expires_utc INTEGER)")
    con_ck.execute("create table meta (key TEXT UNIQUE PRIMARY KEY, value TEXT)")
    con_ck.execute("insert into meta values ('version', '24')")
    con_ck.execute("insert into cookies values ('.claude.ai', 'sessionKey', '', ?, '/', ?)",
                   (m._aesgcm_encrypt_v10(b"H" * 32 + b"sk-ant-sid01-demo", key_pc1), future_utc))
    con_ck.commit(); con_ck.close()

    # 1) 默认纯桌面导出（不含 CLI 凭据，且不依赖 cli_dir）
    bundle_desk = m.export_portable_accounts(cfg, ["A"], passphrase="my-transfer-pass")
    ok(bundle_desk["format"] == m.PORTABLE_FORMAT and bundle_desk["encrypted"] is True and "desktop-secret-123" not in json.dumps(bundle_desk),
       "export_portable_accounts encrypts pure-desktop bundle with passphrase")

    # 2) 兼容旧版 include_cli=True 导出包
    bundle = m.export_portable_accounts(cfg, ["A"], passphrase="my-transfer-pass", include_cli=True)

    # 模拟 PC2（完全不同的 AES-256 密钥 key_pc2）导入（纯桌面默认与旧包兼容）
    m._win_local_state_aes_key = lambda: key_pc2
    wrong_pass_failed = False
    try:
        m.import_portable_accounts(cfg, bundle_desk, passphrase="wrong")
    except RuntimeError:
        wrong_pass_failed = True
    ok(wrong_pass_failed, "import_portable_accounts rejects wrong passphrase")

    # 纯桌面包导入：必须拒绝与现有账号 A 重复的 UUID（防 ambiguous_duplicate，T50）
    dup_err = ""
    try:
        m.import_portable_accounts(cfg, bundle_desk, passphrase="my-transfer-pass", overwrite=False)
    except RuntimeError as e:
        dup_err = str(e)
    ok("UUID" in dup_err and "重复" in dup_err, f"T50 duplicate UUID import rejected: {dup_err}")

    # 模拟干净的 PC2 配置（无账号 A）验证纯桌面导入与重加密
    pc2_cfg = {"accounts": [], "confirm_switch": True}
    res_desk = m.import_portable_accounts(pc2_cfg, bundle_desk, passphrase="my-transfer-pass", overwrite=False)
    imp_name = res_desk[0]["name"]
    ok(res_desk[0]["desktop"] and not res_desk[0]["cli"] and res_desk[0]["cookie_status"] == "valid"
       and "cli_dir" not in pc2_cfg["accounts"][0],
       f"pure desktop import succeeds without cli_dir on PC2: {res_desk}")

    # 验证覆盖导入 legacy 包（显式 import_cli=True）
    res_imp = m.import_portable_accounts(pc2_cfg, bundle, passphrase="my-transfer-pass", overwrite=True, import_cli=True)
    ok(res_imp[0]["desktop"] and res_imp[0]["cli"] and res_imp[0]["cookie_status"] == "valid",
       f"legacy bundle import with import_cli=True works: {res_imp}")

    # T49: 拒绝导出 v20 App-Bound Encryption 密文
    v20_err = ""
    try:
        m._decrypt_desktop_blob(b"v20" + b"0" * 40, key_pc1)
    except RuntimeError as e:
        v20_err = str(e)
    ok("v20" in v20_err, f"T49 explicit v20 rejection: {v20_err}")

    # T49b: 拒绝导出缺少快照或坏快照账号
    bad_exp_err = ""
    try:
        m.export_portable_accounts(cfg, ["B"], passphrase="pw1234", require_valid_desktop=True)
    except RuntimeError as e:
        bad_exp_err = str(e)
    ok(bool(bad_exp_err), f"T49b refuses exporting invalid/missing snapshot: {bad_exp_err}")

    # T51: 导入保存 config 失败时，已替换快照完整回滚
    (H / "desktop" / imp_name / "meta.json").write_text(json.dumps({"marker": "before-rollback"}), encoding="utf-8")
    orig_sc_51 = m.save_config
    m.save_config = lambda *a, **k: (_ for _ in ()).throw(OSError("cfg fail 51"))
    err_51 = ""
    try:
        m.import_portable_accounts(pc2_cfg, bundle_desk, passphrase="my-transfer-pass", overwrite=True)
    except RuntimeError as e:
        err_51 = str(e)
    finally:
        m.save_config = orig_sc_51
    meta_after_51 = json.loads((H / "desktop" / imp_name / "meta.json").read_text(encoding="utf-8"))
    ok("已回滚" in err_51 and meta_after_51.get("marker") == "before-rollback",
       f"T51 failed import rolls back swapped snapshot cleanly: {err_51} meta={meta_after_51}")

    # T52: 持 switch 锁时导出和导入均立即拒绝
    with m.file_lock("switch", blocking=False) as got_t52:
        ok(got_t52 is True, "T52 acquired lock")
        e52_exp = ""
        try:
            m.export_portable_accounts(cfg, ["A"], passphrase="pw1234")
        except RuntimeError as e:
            e52_exp = str(e)
        e52_imp = ""
        try:
            m.import_portable_accounts(pc2_cfg, bundle_desk, passphrase="my-transfer-pass", overwrite=True)
        except RuntimeError as e:
            e52_imp = str(e)
        ok(bool(e52_exp) and bool(e52_imp), f"T52 export/import respect switch lock: {e52_exp} / {e52_imp}")

    # 恢复 A 快照以便后续 T01-T48 验证，并验证 PC2 用 key_pc2 解密还原
    imp_oauth = json.loads((H / "desktop" / imp_name / "oauth.json").read_text(encoding="utf-8"))
    dec_tok_pc2 = m._aesgcm_decrypt_v10(_b64.b64decode(imp_oauth["oauth:tokenCacheV2"]), key_pc2)
    con_ck2 = sqlite3.connect(str(H / "desktop" / imp_name / "Cookies"))
    row_ck2 = con_ck2.execute("select encrypted_value from cookies where name='sessionKey'").fetchone()
    meta_ver = con_ck2.execute("select value from meta where key='version'").fetchone()
    con_ck2.close()
    dec_ck_pc2 = m._aesgcm_decrypt_v10(bytes(row_ck2[0]), key_pc2)
    ok(dec_tok_pc2 == plain_tok and dec_ck_pc2.endswith(b"sk-ant-sid01-demo") and meta_ver == ("24",),
       "PC2 re-encrypted desktop tokenCacheV2, sessionKey cookie, and meta table intact")

    # S1: 拒绝空口令或过短口令明文导出
    empty_pw_err = ""
    try:
        m.export_portable_accounts(cfg, ["A"], passphrase="")
    except RuntimeError as e:
        empty_pw_err = str(e)
    ok("6 位" in empty_pw_err, f"S1 empty passphrase rejected (no plaintext export): {empty_pw_err}")

    # T53: CLI cmd_export_account + cmd_import_account 往返（--password-env + 默认不覆盖）
    os.environ["CDUO_TEST_PW"] = "cli-pw-99"
    try:
        cli_bundle_p = T / "cli_exp.json"
        m.cmd_export_account(type("Args", (), {"names": ["A"], "output": str(cli_bundle_p), "password_env": "CDUO_TEST_PW", "allow_invalid": False})(), cfg)
        ok(cli_bundle_p.exists() and "desktop-secret-123" not in cli_bundle_p.read_text(encoding="utf-8"),
           "T53 CLI export-account writes encrypted bundle via env var")
        m._win_local_state_aes_key = lambda: key_pc1
        cli_cfg2 = {"accounts": []}
        m.cmd_import_account(type("Args", (), {"file": str(cli_bundle_p), "password_env": "CDUO_TEST_PW", "overwrite": False})(), cli_cfg2)
        ok(len(cli_cfg2["accounts"]) == 1 and "cli_dir" not in cli_cfg2["accounts"][0],
           f"T53 CLI import-account imports pure desktop account (default overwrite=False): {cli_cfg2}")
    finally:
        os.environ.pop("CDUO_TEST_PW", None)
finally:
    m._win_local_state_aes_key = real_ls_key

# ───── 7. v0.7.0 精简纯切号回归测试（T01-T20 核心覆盖） ─────
# 准备干净的 A/B 同组织双账号状态，所有 Cookie 均有合法未来过期时间
same_org_cfg = json.loads(json.dumps(m.DEFAULT_CONFIG))
same_org_cfg["pin_org"] = True          # 模拟旧配置仍保留 True
same_org_cfg["sync_cli_active"] = True  # 模拟旧配置仍保留 True
same_org_cfg["prewarm_enabled"] = True  # 模拟旧配置仍保留 True
same_org_cfg["auto_switch"] = "idle"    # 模拟旧配置仍保留 idle
same_org_cfg["accounts"] = [
    {"name": "A", "label": "号A", "account_uuid": UA, "org_uuid": ORG1},  # 无 cli_dir (T01)
    {"name": "B", "label": "号B", "account_uuid": UB, "org_uuid": ORG1},  # 同组织 (T04)
]
m.save_config(same_org_cfg)
for nm, uid, tok in (("A", UA, "tokA"), ("B", UB, "tokB")):
    pd = H / "desktop" / nm
    pd.mkdir(parents=True, exist_ok=True)
    (pd / "oauth.json").write_text(json.dumps({"lastKnownAccountUuid": uid, "oauth:tokenCacheV2": tok}), encoding="utf-8")
    make_real_cookies(pd / "Cookies", [(".claude.ai", "sessionKey", future_utc)])
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])

# T01/T02/T03/T04/T19：无 CLI、同组织、旧配置全开 -> 纯切号绝不触发 HTTP/CLI/pin_org/sync
called_side_effects = []
orig_http = m.http_json
orig_cli_sync = m.sync_active_cli_account
orig_pin = m.pin_org_for
orig_sync = m.sync_sessions
m.http_json = lambda *a, **k: called_side_effects.append("http")
m.sync_active_cli_account = lambda *a, **k: called_side_effects.append("cli_sync")
m.pin_org_for = lambda *a, **k: called_side_effects.append("pin_org")
m.sync_sessions = lambda *a, **k: called_side_effects.append("sync_sessions")
try:
    res_pure = m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)
    ok(res_pure["status"] == "confirmed" and not called_side_effects,
       f"T01/T03/T04/T19 pure switch ignores legacy flags and calls zero side effects: {res_pure}, calls={called_side_effects}")
    # 再次切同一个号 -> already_active（不虚报执行了切换）
    res_same = m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)
    ok(res_same["status"] == "already_active", f"already-active returns explicit status: {res_same}")
    # T20：cmd_tick 为无操作，不触发 HTTP
    capture(m.cmd_tick, type("Args", (), {"verbose": False})(), same_org_cfg)
    ok(not called_side_effects, f"T20 cmd_tick is harmless no-op with zero network calls: {called_side_effects}")
finally:
    m.http_json = orig_http
    m.sync_active_cli_account = orig_cli_sync
    m.pin_org_for = orig_pin
    m.sync_sessions = orig_sync

# T05：capture_desktop_account 拒绝 UUID 不匹配或与其他账号冲突
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])
cap_blocked = False
try:
    m.capture_desktop_account(same_org_cfg, "B")
except RuntimeError:
    cap_blocked = True
ok(cap_blocked, "T05 capture_desktop_account refuses overwriting B with A's live UUID")

# T06：restore_profile / switch_desktop_account 拒绝 UUID 与配置不匹配的快照
(H / "desktop" / "B" / "oauth.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
res_uuid_bad = m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)
ok(res_uuid_bad["status"] == "failed" and res_uuid_bad["reason"] == "uuid_mismatch",
   f"T06 switch refuses snapshot with mismatched UUID: {res_uuid_bad}")
(H / "desktop" / "B" / "oauth.json").write_text(json.dumps({"lastKnownAccountUuid": UB, "oauth:tokenCacheV2": "tokB"}), encoding="utf-8")

# T07：缺失或空 Cookies 文件 -> strict restore 明确拒绝
(H / "desktop" / "B" / "Cookies").unlink(missing_ok=True)
ok(m.cookie_session_health(H / "desktop" / "B" / "Cookies")["status"] == "missing", "T07 missing Cookies reported as 'missing'")
res_miss_ck = m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)
ok(res_miss_ck["status"] == "failed", f"T07 switch refuses missing Cookies snapshot: {res_miss_ck}")
make_real_cookies(H / "desktop" / "B" / "Cookies", [(".claude.ai", "sessionKey", future_utc)])

# T08：启动命令失败 -> 不记录 desktop_current 为 B
orig_launch = m.launch_desktop
m.launch_desktop = lambda: (_ for _ in ()).throw(RuntimeError("launch boom"))
try:
    m.update_state(lambda s: s.__setitem__("desktop_current", "A"))
    res_launch_fail = m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)
    ok(res_launch_fail["status"] == "failed" and m.load_state().get("desktop_current") != "B",
       f"T08 launch failure never records confirmed switch: {res_launch_fail}")
finally:
    m.launch_desktop = orig_launch

# T09：启动后登录态被清空 -> 返回 needs_login，不记录 desktop_current 为 B
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
def _wipe_on_launch():
    (AS / "config.json").write_text(json.dumps({}), encoding="utf-8")
m.launch_desktop = _wipe_on_launch
try:
    res_needs_login = m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)
    ok(res_needs_login["status"] == "needs_login" and m.load_state().get("desktop_current") != "B",
       f"T09 post-launch wiped login returns needs_login: {res_needs_login}")
finally:
    m.launch_desktop = orig_launch

# T10：启动后仍为原账号 UUID -> 返回 mismatch，不记录 desktop_current 为 B
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
def _revert_on_launch():
    (AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
m.launch_desktop = _revert_on_launch
try:
    res_mismatch = m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)
    ok(res_mismatch["status"] == "mismatch" and m.load_state().get("desktop_current") != "B",
       f"T10 post-launch reverted UUID returns mismatch: {res_mismatch}")
finally:
    m.launch_desktop = orig_launch

# T11：冷却保护拦截短时间内的连续切号
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
m.update_state(lambda s: s.__setitem__("last_switch", {"at": time.time(), "from": "B", "to": "A", "status": "confirmed"}))
res_cd = m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=10)
ok(res_cd["status"] == "failed" and res_cd["reason"] == "cooldown", f"T11 cooldown blocks rapid double switch: {res_cd}")

# T12：持锁状态下并发切号被立即拒绝
with m.file_lock("switch", blocking=True):
    holder = []
    t_lock = threading.Thread(target=lambda: holder.append(m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)))
    t_lock.start()
    t_lock.join()
    ok(holder and holder[0]["status"] == "failed" and holder[0]["reason"] == "busy",
       f"T12 concurrent switch rejected immediately when lock held: {holder}")

# T15/T16：备份失败中止切号；回滚失败绝不虚报已恢复
orig_bk = m.backup_desktop
m.backup_desktop = lambda tag: (_ for _ in ()).throw(OSError("disk full"))
try:
    (AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
    res_bk_fail = m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)
    ok(res_bk_fail["status"] == "failed" and json.loads((AS / "config.json").read_text(encoding="utf-8"))["lastKnownAccountUuid"] == UA,
       f"T15 backup failure aborts switch untouched: {res_bk_fail}")
finally:
    m.backup_desktop = orig_bk

orig_rp = m.restore_profile
orig_rb = m.restore_desktop_backup
m.restore_profile = lambda *a, **k: (_ for _ in ()).throw(OSError("write err"))
m.restore_desktop_backup = lambda *a, **k: (_ for _ in ()).throw(OSError("rollback err"))
try:
    (AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
    res_rb_fail = m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)
    ok(res_rb_fail["status"] == "failed" and "自动回滚失败" in res_rb_fail["message"] and "已自动恢复" not in res_rb_fail["message"],
       f"T16 failed rollback reports truthfully: {res_rb_fail}")
finally:
    m.restore_profile = orig_rp
    m.restore_desktop_backup = orig_rb

# 对称 web_storage 回滚：备份中不存在 Session Storage 时，恢复后需移除后来新增的目录
shutil.rmtree(AS / "Session Storage", ignore_errors=True)
bk_sym = m.backup_desktop("sym-test")
(AS / "Session Storage").mkdir(parents=True, exist_ok=True)
(AS / "Session Storage" / "extra.log").write_text("stale", encoding="utf-8")
m.restore_desktop_backup(bk_sym)
ok(not (AS / "Session Storage").exists(), "symmetric rollback removes web_storage dir absent in backup")

# T18：detect_desktop_status 绝不沿用过期 state['desktop_current']
(AS / "config.json").write_text(json.dumps({}), encoding="utf-8")
m.update_state(lambda s: s.__setitem__("desktop_current", "A"))
ds_empty = m.detect_desktop_status(same_org_cfg)
ok(ds_empty["live_account"] is None and ds_empty["live_status"] == "logged_out" and not any(a["desktop_current"] for a in ds_empty["accounts"]),
   f"T18 detect_desktop_status never falls back to stale desktop_current: {ds_empty['live_status']}")

# T13：_win_wait_cookies_unlocked 在持续占用超时时抛异常
real_open = open
def _locked_open(path, mode="r", *a, **k):
    if pathlib.Path(path) == net_cookies and mode == "r+b":
        raise PermissionError("locked by test")
    return real_open(path, mode, *a, **k)
make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])
import builtins as _bi
_bi.open = _locked_open
lock_timeout_raised = False
try:
    m._win_wait_cookies_unlocked(timeout=0.1)
except RuntimeError:
    lock_timeout_raised = True
finally:
    _bi.open = real_open
ok(lock_timeout_raised, "T13 _win_wait_cookies_unlocked raises RuntimeError on persistent lock timeout")

# T14：_copy_storage_dir 复制失败时绝不破坏目标目录原有内容
src_ws = T / "ws_src_fail"
dst_ws = T / "ws_dst_keep"
src_ws.mkdir(parents=True, exist_ok=True)
dst_ws.mkdir(parents=True, exist_ok=True)
(dst_ws / "keep.txt").write_text("original", encoding="utf-8")
orig_copytree = shutil.copytree
shutil.copytree = lambda *a, **k: (_ for _ in ()).throw(OSError("copy boom"))
copy_failed = False
try:
    m._copy_storage_dir(src_ws, dst_ws)
except OSError:
    copy_failed = True
finally:
    shutil.copytree = orig_copytree
ok(copy_failed and (dst_ws / "keep.txt").read_text(encoding="utf-8") == "original",
   "T14 _copy_storage_dir failure propagates and preserves existing target dir")

# ───── 8. 第二轮审查新增回归测试（T23-T36） ─────
# T23：启动失败后重新检测，绝不能将未运行的本地配置标为 active
m.launch_desktop = lambda: (_ for _ in ()).throw(RuntimeError("launch boom 2"))
try:
    (AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
    make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])
    m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)
    ds_after_fail = m.detect_desktop_status(same_org_cfg)
    ok(ds_after_fail["live_status"] == "pending_confirm"
       and not any(a["desktop_running_active"] for a in ds_after_fail["accounts"])
       and not any(a["desktop_current"] for a in ds_after_fail["accounts"]),
       f"T23 launch failure followed by detect_desktop_status is pending_confirm, not active: {ds_after_fail['live_status']}")
    # 模拟真实 Claude 进程已运行且身份一致 -> 用户点重新检测调用 resolve_pending_switch 解除待确认
    orig_pids_t = m.desktop_pids
    m.desktop_pids = lambda: [12345]
    try:
        resolved = m.resolve_pending_switch(same_org_cfg)
        ok(resolved and resolved.get("status") == "confirmed", f"G03 resolve_pending_switch confirms running target: {resolved}")
    finally:
        m.desktop_pids = orig_pids_t
finally:
    m.launch_desktop = orig_launch

# T24：UUID 存在但缺少 token 时，switch 绝不能返回 already_active
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UB}), encoding="utf-8")
res_no_tok = m.switch_desktop_account(same_org_cfg, "B", cooldown_sec=0)
ok(res_no_tok["status"] == "failed" and res_no_tok["reason"] == "missing_token",
   f"T24 missing token never returns already_active: {res_no_tok}")

# T25：已有 15 份备份时恢复最旧备份，源备份不被自动清理且恢复成功
shutil.rmtree(m.BACKUP, ignore_errors=True)
m.BACKUP.mkdir(parents=True, exist_ok=True)
for i in range(15):
    bd = m.BACKUP / f"20260101-0000{i:02d}-to-A"
    bd.mkdir()
    (bd / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": f"tokOld{i}"}), encoding="utf-8")
    make_real_cookies(bd / "Cookies", [(".claude.ai", "sessionKey", future_utc)])
oldest_name = "20260101-000000-to-A"
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UB, "oauth:tokenCacheV2": "tokB"}), encoding="utf-8")
make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])
res_old_bk = m.restore_desktop_from_backup(same_org_cfg, oldest_name)
ok(res_old_bk["backup"] == oldest_name
   and (m.BACKUP / oldest_name).exists()
   and (m.BACKUP / oldest_name / "config.json").exists()
   and json.loads((AS / "config.json").read_text(encoding="utf-8"))["oauth:tokenCacheV2"] == "tokOld0",
   f"T25 restoring oldest of 15 backups succeeds without deleting source: {res_old_bk}")

# T26：手动恢复中途失败时，自动回滚回恢复前保护备份
target_bk_t26 = next(p.name for p in m.list_desktop_backups() if "before-restore" not in p.name)
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokBeforeRestore"}), encoding="utf-8")
orig_rdb = m.restore_desktop_backup
def _fail_first_restore(src_p):
    if "before-restore" not in str(src_p):
        (AS / "config.json").write_text(json.dumps({"broken": True}), encoding="utf-8")
        raise OSError("restore mid-fail")
    orig_rdb(src_p)
m.restore_desktop_backup = _fail_first_restore
try:
    t26_err = ""
    try:
        m.restore_desktop_from_backup(same_org_cfg, target_bk_t26)
    except RuntimeError as e:
        t26_err = str(e)
    ok("已自动回滚" in t26_err and json.loads((AS / "config.json").read_text(encoding="utf-8")).get("oauth:tokenCacheV2") == "tokBeforeRestore",
       f"T26 manual restore mid-failure rolls back cleanly: {t26_err}")
finally:
    m.restore_desktop_backup = orig_rdb

# T27：prepare_desktop_login 清空后若出错（或中途失败），自动回滚回原登录
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokBeforeLogin"}), encoding="utf-8")
make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])
orig_clr = m.clear_desktop_login
def _fail_clear():
    orig_clr()
    raise OSError("clear mid-fail")
m.clear_desktop_login = _fail_clear
try:
    t27_err = ""
    try:
        m.prepare_desktop_login(same_org_cfg, "B")
    except RuntimeError as e:
        t27_err = str(e)
    ok("已恢复原登录" in t27_err and json.loads((AS / "config.json").read_text(encoding="utf-8")).get("oauth:tokenCacheV2") == "tokBeforeLogin",
       f"T27 prepare_desktop_login mid-failure rolls back cleanly: {t27_err}")
finally:
    m.clear_desktop_login = orig_clr

# T30：cmd_remove 保存配置失败时，已归档快照自动回退
snap_b = H / "desktop" / "B"
orig_sc = m.save_config
m.save_config = lambda *a, **k: (_ for _ in ()).throw(OSError("cfg write fail"))
try:
    exited_rm, _o, err_rm = capture(m.cmd_remove, type("Args", (), {"name": "B", "force": True})(), json.loads(json.dumps(same_org_cfg)))
    ok(exited_rm and snap_b.exists() and (snap_b / "oauth.json").exists(), f"T30 cmd_remove rolls back archived snapshot on config write failure: {err_rm}")
finally:
    m.save_config = orig_sc

# T32：单个账号 meta.json 损坏不导致 detect_desktop_status 崩溃
(H / "desktop" / "B" / "meta.json").write_text("{corrupt-json", encoding="utf-8")
ds_corrupt_meta = m.detect_desktop_status(same_org_cfg)
ok(len(ds_corrupt_meta["accounts"]) == 2 and any("元数据损坏" in a.get("meta_error", "") for a in ds_corrupt_meta["accounts"]),
   "T32 corrupt meta.json degrades only that account without crashing detection")

# T33：所有已移除命令均被 main() 明确拒绝（退出码 2 且提示已移除/停用）
import subprocess as _sp
removed_bad = []
for rcmd in ("login", "login-desktop", "ping", "sync", "pin-org", "agents", "resume", "export", "setup", "config"):
    pr = _sp.run([sys.executable, SRC, rcmd], capture_output=True, text=True, encoding="utf-8", errors="replace")
    combined_out = (pr.stdout or "") + (pr.stderr or "")
    if pr.returncode != 2 or not any(k in combined_out for k in ("移除", "停用", "不再支持", "精简")):
        removed_bad.append((rcmd, pr.returncode, combined_out.strip()[:60]))
ok(not removed_bad, f"T33 all removed CLI commands exit with code 2 and explicit message: {removed_bad}")

# T36：install_dir 校验拒绝驱动器根目录、公共父目录 D:\APP 与非空无关 Cduo 目录
sys.path.insert(0, str(pathlib.Path(SRC).resolve().parent))
import cduo_setup_win as _setup_mod
rejected = []
for bad_d in (r"D:\\", r"D:\APP", str(pathlib.Path.home())):
    try:
        _setup_mod.validate_install_dir(bad_d)
    except RuntimeError:
        rejected.append(bad_d)
ok(len(rejected) == 3, f"T36 validate_install_dir rejects unsafe dirs: {rejected}")
unrelated_cduo = T / "unrelated_parent" / "Cduo"
unrelated_cduo.mkdir(parents=True, exist_ok=True)
(unrelated_cduo / "notes.txt").write_text("unrelated", encoding="utf-8")
try:
    _setup_mod.validate_install_dir(str(unrelated_cduo))
    ok(False, "T36 should reject non-empty unrelated dir even when named Cduo")
except RuntimeError:
    ok(True, "T36 rejects non-empty unrelated dir named Cduo")
empty_cduo = T / "empty_parent" / "Cduo"
ok(_setup_mod.validate_install_dir(str(empty_cduo)).name.lower() == "cduo", "T36 allows fresh Cduo dir")

# T37：手动恢复后 Claude 启动但登录态被清空 -> 绝不能记录 confirmed
bk_t37 = m.BACKUP / "20260103-000000-to-B"
bk_t37.mkdir(parents=True, exist_ok=True)
(bk_t37 / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UB, "oauth:tokenCacheV2": "tokB37"}), encoding="utf-8")
make_real_cookies(bk_t37 / "Cookies", [(".claude.ai", "sessionKey", future_utc)])
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA37"}), encoding="utf-8")
make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])
orig_launch_t37 = m.launch_desktop
orig_quit_t37 = m.quit_desktop
orig_wait_t37 = m._win_wait_desktop_started
orig_fake_t37 = m.FAKE_DESKTOP
orig_pids_t37 = m.desktop_pids
run_37 = {"on": True}
def _wipe_on_launch():
    run_37["on"] = True
    (AS / "config.json").write_text(json.dumps({}), encoding="utf-8")
m.quit_desktop = lambda: run_37.__setitem__("on", False)
m.launch_desktop = _wipe_on_launch
m._win_wait_desktop_started = lambda timeout=15.0: True
m.FAKE_DESKTOP = False
m.desktop_pids = lambda: ([999] if run_37["on"] else [])
try:
    res_t37 = m.restore_desktop_from_backup(same_org_cfg, bk_t37.name)
    st_t37 = m.load_state()
    ok(res_t37["status"] == "needs_login" and not st_t37.get("desktop_current"),
       f"T37 restore post-launch logout never records confirmed: {res_t37} state={st_t37}")
finally:
    m.launch_desktop = orig_launch_t37
    m.quit_desktop = orig_quit_t37
    m._win_wait_desktop_started = orig_wait_t37
    m.FAKE_DESKTOP = orig_fake_t37
    m.desktop_pids = orig_pids_t37

# T38：手动恢复后 Claude 启动但 UUID 变成另一账号 -> 返回 mismatch 且清除 desktop_current
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA38"}), encoding="utf-8")
make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])
run_38 = {"on": True}
def _revert_on_launch():
    run_38["on"] = True
    (AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA38"}), encoding="utf-8")
m.quit_desktop = lambda: run_38.__setitem__("on", False)
m.launch_desktop = _revert_on_launch
m._win_wait_desktop_started = lambda timeout=15.0: True
m.FAKE_DESKTOP = False
m.desktop_pids = lambda: ([888] if run_38["on"] else [])
try:
    res_t38 = m.restore_desktop_from_backup(same_org_cfg, bk_t37.name)
    st_t38 = m.load_state()
    ok(res_t38["status"] == "mismatch" and not st_t38.get("desktop_current"),
       f"T38 restore post-launch UUID change returns mismatch: {res_t38} state={st_t38}")
finally:
    m.launch_desktop = orig_launch_t37
    m.quit_desktop = orig_quit_t37
    m._win_wait_desktop_started = orig_wait_t37
    m.FAKE_DESKTOP = orig_fake_t37
    m.desktop_pids = orig_pids_t37

# T39：resolve_pending_switch 并发竞态保护（旧检测提交前已有新切换 B，绝不能覆盖 B）
m.update_state(lambda s: (
    s.__setitem__("last_switch", {"id": "sw-old-A", "at": 100.0, "from": "B", "to": "A", "status": "pending_confirm"}),
    s.pop("desktop_current", None),
))
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA39"}), encoding="utf-8")
orig_upd_39 = m.update_state
orig_pids_39 = m.desktop_pids
m.desktop_pids = lambda: [777]
raced_injected = {"done": False}
def _racy_update(fn):
    if not raced_injected["done"]:
        raced_injected["done"] = True
        orig_upd_39(lambda s: (
            s.__setitem__("last_switch", {"id": "sw-new-B", "at": 200.0, "from": "A", "to": "B", "status": "launch_failed"}),
            s.pop("desktop_current", None),
        ))
    return orig_upd_39(fn)
m.update_state = _racy_update
try:
    m.resolve_pending_switch(same_org_cfg)
    st_39 = m.load_state()
    ls_39 = st_39.get("last_switch") or {}
    ok(ls_39.get("id") == "sw-new-B" and ls_39.get("status") == "launch_failed" and not st_39.get("desktop_current"),
       f"T39 stale resolve_pending_switch does not overwrite newer switch B: {st_39}")
finally:
    m.update_state = orig_upd_39
    m.desktop_pids = orig_pids_39

# T41：手动恢复与准备登录的保护备份创建失败 -> 不改动原登录且恢复启动 Claude
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA41"}), encoding="utf-8")
make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])
orig_bk_41 = m.backup_desktop
orig_pids_41 = m.desktop_pids
orig_launch_41 = m.launch_desktop
orig_quit_41 = m.quit_desktop
relaunched_41 = []
running_41 = {"v": True}
m.desktop_pids = lambda: ([555] if running_41["v"] else [])
m.quit_desktop = lambda: running_41.__setitem__("v", False)
m.launch_desktop = lambda: (relaunched_41.append("relaunch"), running_41.__setitem__("v", True))
m.backup_desktop = lambda *a, **k: (_ for _ in ()).throw(OSError("no space"))
try:
    err_r41 = ""
    try:
        m.restore_desktop_from_backup(same_org_cfg, bk_t37.name)
    except RuntimeError as e:
        err_r41 = str(e)
    err_p41 = ""
    try:
        m.prepare_desktop_login(same_org_cfg, "B")
    except RuntimeError as e:
        err_p41 = str(e)
    ok(bool(err_r41) and bool(err_p41)
       and json.loads((AS / "config.json").read_text(encoding="utf-8"))["oauth:tokenCacheV2"] == "tokA41"
       and len(relaunched_41) == 2,
       f"T41 guard backup failure leaves live data untouched and relaunches Claude: {relaunched_41} / {err_r41} / {err_p41}")
finally:
    m.backup_desktop = orig_bk_41
    m.desktop_pids = orig_pids_41
    m.launch_desktop = orig_launch_41
    m.quit_desktop = orig_quit_41

# T42：15 份备份恢复最旧一份且启动失败 -> 源备份仍完整存在
shutil.rmtree(m.BACKUP, ignore_errors=True)
m.BACKUP.mkdir(parents=True, exist_ok=True)
for i in range(15):
    bd = m.BACKUP / f"20260104-0000{i:02d}-to-A"
    bd.mkdir()
    (bd / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": f"tok42_{i}"}), encoding="utf-8")
    make_real_cookies(bd / "Cookies", [(".claude.ai", "sessionKey", future_utc)])
oldest_42 = "20260104-000000-to-A"
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UB, "oauth:tokenCacheV2": "tokB42"}), encoding="utf-8")
make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])
orig_launch_42 = m.launch_desktop
orig_quit_42 = m.quit_desktop
orig_pids_42 = m.desktop_pids
orig_fake_42 = m.FAKE_DESKTOP
m.FAKE_DESKTOP = False
m.desktop_pids = lambda: []
m.quit_desktop = lambda: None
m.launch_desktop = lambda: (_ for _ in ()).throw(OSError("launch boom 42"))
try:
    res_42 = m.restore_desktop_from_backup(same_org_cfg, oldest_42)
    ok(res_42["status"] == "launch_timeout" and (m.BACKUP / oldest_42 / "config.json").exists(),
       f"T42 source backup survives even when launch fails: {res_42}")
finally:
    m.launch_desktop = orig_launch_42
    m.quit_desktop = orig_quit_42
    m.desktop_pids = orig_pids_42
    m.FAKE_DESKTOP = orig_fake_42

# T43：cmd_remove 保存配置失败且回退移动也失败 -> 明确报告真实归档位置而非“已回退”
snap_b_43 = H / "desktop" / "B"
orig_sc_43 = m.save_config
orig_mv_43 = shutil.move
mv_calls_43 = {"n": 0}
def _fail_second_move(src, dst):
    mv_calls_43["n"] += 1
    if mv_calls_43["n"] >= 2:
        raise OSError("move back denied")
    return orig_mv_43(src, dst)
m.save_config = lambda *a, **k: (_ for _ in ()).throw(OSError("cfg write fail 43"))
shutil.move = _fail_second_move
try:
    exited_43, _o43, err_43 = capture(m.cmd_remove, type("Args", (), {"name": "B", "force": True})(), json.loads(json.dumps(same_org_cfg)))
    ok(exited_43 and "已回退快照" not in err_43 and "快照回退失败" in err_43 and "removed" in err_43,
       f"T43 failed rollback reports truthful archive path: {err_43}")
    # 恢复测试目录快照供后续用例
    for rp in (H / "removed").glob("*-B"):
        orig_mv_43(str(rp), str(snap_b_43))
finally:
    m.save_config = orig_sc_43
    shutil.move = orig_mv_43

# T44：校验 build_win.ps1、install_win.ps1 与生成的 uninstall.ps1 通过 PowerShell AST 语法解析
t44_dir = T / "ps_ast_check" / "Cduo"
t44_dir.mkdir(parents=True, exist_ok=True)
uninst_p = _setup_mod._write_uninstall_script(t44_dir, t44_dir / "install_manifest.json")
ps_files = [
    str(pathlib.Path(SRC).resolve().parent / "build_win.ps1"),
    str(pathlib.Path(SRC).resolve().parent / "install_win.ps1"),
    str(uninst_p),
]
parse_script = (
    "$errs = @(); "
    "foreach ($f in @(" + ",".join("'" + p.replace("'", "''") + "'" for p in ps_files) + ")) { "
    "$tok=$null; $perr=$null; [void][System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$tok, [ref]$perr); "
    "if ($perr -and $perr.Count -gt 0) { $errs += ($f + ': ' + ($perr | Out-String)) } }; "
    "if ($errs.Count -gt 0) { Write-Error ($errs -join \"`n\"); exit 1 } else { Write-Host 'PS_AST_OK' }"
)
pr_ast = _sp.run(["powershell", "-NoProfile", "-Command", parse_script], capture_output=True, text=True, encoding="utf-8", errors="replace")
ok(pr_ast.returncode == 0 and "PS_AST_OK" in (pr_ast.stdout or ""), f"T44 PowerShell AST check passed: {pr_ast.stdout} {pr_ast.stderr}")

# T45：校验 cduo 顶层非基础导入模块均被 build_win.ps1 的 $HiddenImports 覆盖（防止冻结包缺 uuid 等模块）
import ast as _ast
_cduo_tree = _ast.parse(pathlib.Path(SRC).read_text(encoding="utf-8"))
_top_mods = set()
for _n in _cduo_tree.body:
    if isinstance(_n, _ast.Import):
        for _a in _n.names:
            _top_mods.add(_a.name.split(".")[0])
    elif isinstance(_n, _ast.ImportFrom) and _n.module and _n.module != "__future__":
        _top_mods.add(_n.module.split(".")[0])
_build_txt = (pathlib.Path(SRC).resolve().parent / "build_win.ps1").read_text(encoding="utf-8")
_hi_missing = [
    md for md in sorted(_top_mods - {"contextlib", "datetime", "json", "os", "pathlib", "re", "shutil", "signal", "subprocess", "sys", "time", "ctypes"})
    if f'"{md}"' not in _build_txt and f'"{md}.' not in _build_txt
]
ok(not _hi_missing, f"T45 build_win.ps1 HiddenImports covers all cduo top-level imports: {_hi_missing}")
ok('"cryptography"' in _build_txt.split("$Excludes")[0] and '"cryptography"' not in _build_txt.split("$Excludes")[1].split(")")[0],
   "T45 build_win.ps1 bundles cryptography and does not exclude it")

# T46：手动恢复后二次身份读取漂移为其他账号 C -> 必须返回 mismatch 而非 confirmed C
UC = "cccccccc-3333-3333-3333-333333333333"
cfg_abc = dict(same_org_cfg, accounts=[
    {"name": "A", "label": "号A", "account_uuid": UA},
    {"name": "B", "label": "号B", "account_uuid": UB},
    {"name": "C", "label": "号C", "account_uuid": UC},
])
bk_t46 = m.BACKUP / "20260105-000000-to-B"
bk_t46.mkdir(parents=True, exist_ok=True)
(bk_t46 / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UB, "oauth:tokenCacheV2": "tokB46"}), encoding="utf-8")
make_real_cookies(bk_t46 / "Cookies", [(".claude.ai", "sessionKey", future_utc)])
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA46"}), encoding="utf-8")
make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])
orig_ver_46 = m._verify_active_identity
orig_launch_46 = m.launch_desktop
orig_quit_46 = m.quit_desktop
orig_pids_46 = m.desktop_pids
orig_wait_46 = m._win_wait_desktop_started
orig_fake_46 = m.FAKE_DESKTOP
m.FAKE_DESKTOP = False
m.desktop_pids = lambda: []
m.quit_desktop = lambda: None
m.launch_desktop = lambda: None
m._win_wait_desktop_started = lambda timeout=15.0: True
def _drift_after_verify(exp_uid, timeout=5.0):
    (AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UC, "oauth:tokenCacheV2": "tokC46"}), encoding="utf-8")
    return ("confirmed", "")
m._verify_active_identity = _drift_after_verify
try:
    res_46 = m.restore_desktop_from_backup(cfg_abc, bk_t46.name)
    st_46 = m.load_state()
    ok(res_46["status"] == "mismatch" and res_46["account"] is None and not st_46.get("desktop_current"),
       f"T46 restore rejects identity drift between checks: {res_46} state={st_46}")
finally:
    m._verify_active_identity = orig_ver_46
    m.launch_desktop = orig_launch_46
    m.quit_desktop = orig_quit_46
    m.desktop_pids = orig_pids_46
    m._win_wait_desktop_started = orig_wait_46
    m.FAKE_DESKTOP = orig_fake_46

# T47：恢复返回 pending_confirm 时保留 target_name='B'，后续 Claude 正常运行 B 重新检测可解除为 confirmed
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA47"}), encoding="utf-8")
make_real_cookies(net_cookies, [(".claude.ai", "sessionKey", future_utc)])
m.FAKE_DESKTOP = False
m.desktop_pids = lambda: []
m.quit_desktop = lambda: None
m.launch_desktop = lambda: None
m._win_wait_desktop_started = lambda timeout=15.0: True
m._verify_active_identity = lambda exp_uid, timeout=5.0: ("pending_confirm", "暂不可读")
try:
    res_47 = m.restore_desktop_from_backup(cfg_abc, bk_t46.name)
    ls_47 = m.load_state().get("last_switch") or {}
    ok(res_47["status"] == "pending_confirm" and ls_47.get("to") == "B",
       f"T47 pending restore preserves target B: {res_47} ls={ls_47}")
    m.desktop_pids = lambda: [6543]
    resolved_47 = m.resolve_pending_switch(cfg_abc)
    ok(resolved_47 and resolved_47.get("status") == "confirmed" and m.load_state().get("desktop_current") == "B",
       f"T47 recheck after pending restore confirms B: {resolved_47}")
finally:
    m._verify_active_identity = orig_ver_46
    m.launch_desktop = orig_launch_46
    m.quit_desktop = orig_quit_46
    m.desktop_pids = orig_pids_46
    m._win_wait_desktop_started = orig_wait_46
    m.FAKE_DESKTOP = orig_fake_46

# T48：恢复 config.json 损坏的备份 -> 关闭 Claude 或写入前即拒绝，原登录完好
bk_t48 = m.BACKUP / "20260106-000000-bad"
bk_t48.mkdir(parents=True, exist_ok=True)
(bk_t48 / "config.json").write_text("{bad-json", encoding="utf-8")
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA48"}), encoding="utf-8")
quit_48 = []
orig_quit_48 = m.quit_desktop
m.quit_desktop = lambda: quit_48.append("quit")
try:
    err_48 = ""
    try:
        m.restore_desktop_from_backup(cfg_abc, bk_t48.name)
    except RuntimeError as e:
        err_48 = str(e)
    ok("已损坏" in err_48 and not quit_48 and json.loads((AS / "config.json").read_text(encoding="utf-8"))["oauth:tokenCacheV2"] == "tokA48",
       f"T48 corrupt backup rejected before quitting Claude: {err_48}")
finally:
    m.quit_desktop = orig_quit_48

# G05：非严格自动保存遇到缺失 sessionKey 时，整份保留原健康快照（不混拼新 oauth.json）
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokNEW_SHOULD_NOT_MIX"}), encoding="utf-8")
make_real_cookies(net_cookies, [(".claude.ai", "ssoState", future_utc)])
(H / "desktop" / "A" / "oauth.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokOLD_CLEAN"}), encoding="utf-8")
make_real_cookies(H / "desktop" / "A" / "Cookies", [(".claude.ai", "sessionKey", future_utc)])
m.save_profile("A", account_uuid_expected=UA, strict_cookies=False)
ok(json.loads((H / "desktop" / "A" / "oauth.json").read_text(encoding="utf-8"))["oauth:tokenCacheV2"] == "tokOLD_CLEAN",
   "G05 non-strict save keeps entire previous valid snapshot without mixing new oauth.json")

# G04：重复 UUID 配置在统一入口下返回 ambiguous_duplicate（不擅自选第一个）
dup_uid_cfg = dict(same_org_cfg, accounts=[
    {"name": "X1", "account_uuid": UA},
    {"name": "X2", "account_uuid": UA},
])
(AS / "config.json").write_text(json.dumps({"lastKnownAccountUuid": UA, "oauth:tokenCacheV2": "tokA"}), encoding="utf-8")
ok(m._resolve_live_identity(dup_uid_cfg)["status"] == "ambiguous_duplicate"
   and m.current_desktop_profile(dup_uid_cfg, {}) is None,
   "G04 duplicate UUIDs return ambiguous_duplicate across unified helper")

shutil.rmtree(T, ignore_errors=True)
print(f"\n{'全部通过' if not FAILS else f'{len(FAILS)} 项失败'}")
sys.exit(1 if FAILS else 0)
