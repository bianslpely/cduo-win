<div align="center">

<img src="assets/cduo.png" width="84" alt="Cduo Logo">

# Cduo for Windows

**专注稳定的 Claude 桌面版多账号切换工具，支持跨机加密导出与导入**

<p>
  <strong>简体中文</strong> · <a href="./README.en.md">English</a>
</p>

<p>
  <a href="https://github.com/bianslpely/cduo-win/releases/latest">
    <img src="https://img.shields.io/github/v/release/bianslpely/cduo-win?label=release&color=D97757" alt="Latest Release">
  </a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011%20(x64)-0078D6" alt="Platform">
  <img src="https://img.shields.io/badge/python-3.9%2B%20(from%20source)-3776AB" alt="Python">
  <a href="./LICENSE">
    <img src="https://img.shields.io/github/license/bianslpely/cduo-win?color=2DA44E" alt="License">
  </a>
</p>

</div>

> 本仓库基于 [cccignore/cduo](https://github.com/cccignore/cduo) 适配并重构 Windows 客户端。`v0.7.1-win` 采用精简纯桌面切号定位：**不包含**用量统计、5h/7d 进度环、CLI/OAuth 授权、自动切号、预热与会话同步，零联网、零 CLI 凭据耦合、零后台监控计划任务。

<p align="center">
  <img src="docs/win-light.png" width="420" alt="Cduo 浅色主题">
  <img src="docs/win-dark.png" width="420" alt="Cduo 深色主题">
</p>

---

## 核心特性

- **纯桌面版一键切号**：独立卡片 + 系统托盘快捷菜单，自动关闭 Claude 桌面版、备份当前登录态、写入目标快照、重启并二次校验实际账号身份。
- **诚实准确的状态显示**：右上角提供纯本地只读的 **「重新检测」** 按钮（不联网、不阻塞切号），主卡片与托盘统一区分 `● 使用中`（运行中且匹配）、`当前配置`（Claude 未运行）与 `待启动确认`。
- **稳健的并发与回滚保护**：
  - 统一身份判定入口，拒绝重复 UUID 猜测及缺 token 误判 `already_active`；
  - 切换、恢复、登录准备与导入导出共用非阻塞文件互斥锁（`~/.cduo/.switch.lock`）；
  - 恢复前先校验备份 `config.json` 可读性并保护源备份不被清理，失败自动对称回滚；
  - 工作线程未结束时禁止退出销毁运行中 `QThread`，支持单实例 `QUIT` / `SHOW` 通信协议。
- **跨机加密导出 / 导入账号包（`.json`）**：
  - 仅包含桌面版登录态与 `Cookies`（`cduo-account-bundle-v1`），不含 CLI 凭据与用量数据；
  - **强制设置至少 6 位传输口令**（PBKDF2-HMAC-SHA256 200,000 次迭代 + AES-256-GCM 加密，禁止明文导出）；
  - 导入时自动校验文件大小上限（16 MB），使用目标电脑 Claude 桌面版 `Local State` / Windows DPAPI 密钥重新封装；
  - GUI 与 CLI 统一**默认不覆盖**（遇同名账号自动重命名），防重复 UUID 并具备失败完整回滚；
  - 检测到 Chromium App-Bound Encryption（`v20`）密文时明确拒止并提示在目标机手动登录。
- **安全安装与卸载**：拒绝盘符根目录、公共父目录（如 `D:\APP`）及非空无关目录；卸载仅删除 `install_manifest.json` 白名单文件，默认完整保留 `~/.cduo` 用户数据。

<p align="center">
  <img src="docs/win-export.png" width="380" alt="加密导出账号弹窗">
  <img src="docs/win-import.png" width="420" alt="导入账号弹窗">
</p>

---

## 快速安装

### 方式一：下载安装包（推荐，无需 Python）

前往 [Releases 页面](https://github.com/bianslpely/cduo-win/releases/latest) 下载：

| 文件 | 说明 |
|---|---|
| **`Cduo-Setup-0.7.1.exe`** | 四步图形化安装向导（推荐：自选目录、桌面/开始菜单快捷方式、可选开机自启） |
| **`Cduo.exe`** | 单文件便携版，双击直接运行 |
| **`SHA256SUMS.txt`** | 用于核对下载产物完整性的 SHA-256 校验值 |

静默安装到指定目录并立即启动：

```powershell
.\Cduo-Setup-0.7.1.exe --silent --dir "D:\APP\Cduo" --launch
```

校验文件完整性：

```powershell
Get-FileHash -Algorithm SHA256 .\Cduo-Setup-0.7.1.exe
Get-FileHash -Algorithm SHA256 .\Cduo.exe
```

### 方式二：从源码构建

环境要求：Windows 10/11 (x64)、Python 3.9+，以及构建依赖 `PyQt5`、`cryptography`、`PyInstaller`（制作图标需 `Pillow`）。

```powershell
git clone https://github.com/bianslpely/cduo-win.git
cd cduo-win

# 构建独立 Cduo.exe 与图形安装向导 Cduo-Setup-0.7.1.exe
powershell -ExecutionPolicy Bypass -File .\build_win.ps1 -WithSetup

# 或直接安装到指定目录
powershell -ExecutionPolicy Bypass -File .\install_win.ps1 -InstallDir "D:\APP\Cduo" -Launch
```

---

## 使用指南

### 1. 添加账号与切换

1. 先在 Claude 桌面版登录第一个账号，打开 Cduo 点击 **「添加账号」** 并勾选保存当前登录快照。
2. 再次点击 **「添加账号」**，使用 **「桌面登录向导」**（Cduo 会先备份当前账号，再以未登录状态打开 Claude 官方登录页），登录第二个账号并保存快照。
3. 之后直接点击卡片上的 **「切换到此号」**，或右键系统托盘图标快速切换。

> **提示**：换号请一律通过 Cduo，不要在 Claude 窗口内手动点击「退出登录」，否则服务端可能会使旧会话失效。

### 2. 导出与导入账号（跨电脑迁移）

- **导出**：点击底部 **「导出账号」**（或卡片右上角 `⋯ → 导出此账号 (.json)…`），勾选快照正常的账号，设置**至少 6 位传输口令**并保存 `.json` 文件。
- **分享**：发送加密后的 `.json` 文件，并通过其他渠道单独告知口令。
- **导入**：目标电脑需**先至少启动一次 Claude 桌面版**（用于初始化 `Local State`），随后在 Cduo 中点击 **「导入账号」**，选择 `.json` 并输入口令即可。默认遇到同名账号自动重命名，不覆盖现有账号。

### 3. 命令行（可选）

打包版可通过 `Cduo.exe --cli <子命令>` 调用，源码环境直接运行 `python cduo <子命令>`。`v0.7.1-win` 仅保留以下命令：

```powershell
cduo status [--json] [--cached]               # 本地检测桌面账号状态（不联网）
cduo switch [name] [--no-relaunch]            # 切换桌面版账号
cduo add <name> [--label "显示名"]             # 添加桌面账号
cduo capture <name>                           # 严格校验并保存当前桌面登录快照
cduo desktop-login <name>                     # 备份当前后打开 Claude 官方登录页
cduo restore [name|latest]                    # 列出或恢复桌面登录备份
cduo rename <name> <label>                    # 修改账号显示名称
cduo remove <name> [--force]                  # 移除账号（快照归档至 ~/.cduo/removed/）
cduo doctor                                   # 本地环境与快照健康自检

# 加密导出 / 导入（禁止命令行明文 --password，请使用环境变量或交互隐藏输入）
$env:CDUO_PASS = "your-passphrase"
cduo export-account [names...] -o accounts.json --password-env CDUO_PASS
cduo import-account accounts.json --password-env CDUO_PASS [--overwrite]
```

已按精简范围停用的旧命令（调用将直接返回退出码 `2`）：`login`、`login-desktop`、`ping`、`sync`、`pin-org`、`agents`、`resume`、`export`、`setup`、`config`。

---

## 升级与卸载

- **从 `0.7.0-win` 升级**：直接运行 `Cduo-Setup-0.7.1.exe`，安装器会通过单实例 `QUIT` 协议优雅退出旧版，自动保留 `~/.cduo` 数据。
- **从 `0.6.0-win` 或更早版本升级**：旧版 `uninstall.ps1` 含强杀与延迟整目录删除逻辑，请先从托盘右键退出旧版并确认 `~/.cduo` 完好后再安装新版；新安装器会自动检查并清理遗留 `CduoTick` 计划任务。
- **卸载**：前往 Windows **「设置 → 应用 → 已安装的应用」** 卸载 Cduo，或运行安装目录下的 `uninstall.ps1`。卸载脚本使用白名单、`-LiteralPath` 与 UTF-8 BOM 编码，默认保留 `~/.cduo` 用户数据。

---

## 兼容说明与目录结构

- 自动识别 MSIX 版（`%LOCALAPPDATA%\Claude-Data\claude_*`）、旧版 MSIX 以及传统安装（`%APPDATA%\Claude`）的数据目录，并兼容 `Network\Cookies` 与根目录 `Cookies`。
- 精确区分桌面版 `claude.exe` 与终端/内置 `claude-code` CLI 子进程，切号不会误杀 CLI。
- 用户数据全部保存在 `%USERPROFILE%\.cduo\`（`config.json`、`desktop\`、`backup\`、`removed\`、`logs\`）。
- 若要运行仓库测试套件：

```powershell
python tests/test_core.py
python tests/test_multi.py
python tests/test_resume.py
python tests/test_windows.py
python tests/test_gui_contracts.py
```

---

## 致谢与免责声明

- **上游项目**：感谢 [cccignore/cduo](https://github.com/cccignore/cduo) 提供原始设计与 macOS 版本实现（仓库内仍保留上游 macOS 脚本供参考）。
- **隐私与安全**：Cduo 为个人开源工具，与 Anthropic 无官方关联。程序仅在本机读写文件，不联网、不上传任何数据。请仅用于管理你本人合法拥有的账号，并妥善保管加密导出包及传输口令。
- **稳定性提示**：Claude Desktop 大版本更新可能调整本地存储结构；Cduo 在每次切换前会检查文件结构并自动备份，若遇到异常可通过「备份与恢复」回退。

## 许可证

[MIT](./LICENSE)
