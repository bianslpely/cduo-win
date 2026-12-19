<div align="center">

<img src="assets/cduo.png" width="80" alt="Cduo Logo">

# Cduo for Windows

Claude 桌面版多账号切换工具，支持加密导出和导入。

<p>
  简体中文 · <a href="./README.en.md">English</a>
</p>

<p>
  <a href="https://github.com/bianslpely/cduo-win/releases/latest">
    <img src="https://img.shields.io/github/v/release/bianslpely/cduo-win?label=release&color=D97757" alt="Latest Release">
  </a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011%20(x64)-0078D6" alt="Platform">
  <img src="https://img.shields.io/badge/python-3.9%2B-3776AB" alt="Python">
  <a href="./LICENSE">
    <img src="https://img.shields.io/github/license/bianslpely/cduo-win?color=2DA44E" alt="License">
  </a>
</p>

</div>

这个仓库改自 [cccignore/cduo](https://github.com/cccignore/cduo)，专门给 Windows 10 和 11 上的 Claude 桌面版用。只保留切换账号和跨电脑导出导入两件事，不统计用量，不碰 Claude Code CLI 登录，也不挂后台监控任务。软件只读写本地文件，不联网。

<p align="center">
  <img src="docs/win-light.png" width="420" alt="Cduo 浅色主题">
  <img src="docs/win-dark.png" width="420" alt="Cduo 深色主题">
</p>

## 它做什么

每次切号时，Cduo 会关掉 Claude 桌面版，先备份当前登录态，再写入目标账号快照，最后重启 Claude 并核对账号有没有对上。写入中途出错会自动回滚，几个操作也不会同时抢着改同一份文件。

右上角的「重新检测」只读本地状态，不卡切号。主界面和系统托盘都会把三种状态分开标明：Claude 正在运行且账号对得上时显示使用中，Claude 没开时显示当前配置，重启后没确认成功时显示待启动确认。

导出功能只打包桌面版登录态和 Cookies，不包含 CLI 凭据和历史用量。为了避免明文凭据外泄，导出时必须设一个至少 6 位的口令，用 AES-256-GCM 加密成 `.json` 文件。导入端会拦截超过 16 MB 的文件，再用目标电脑自己的 Windows 加密密钥重新封装。遇到同名账号默认自动重命名，不覆盖原有账号；遇到重复 UUID 会停下来提示。如果原账号用的是 Chromium App-Bound Encryption 密文，目前无法跨机解密，需要在新电脑上手动登录一次。

安装时会拦住盘符根目录、`D:\APP` 这类公共父目录，以及已经有其他无关文件的目录。卸载只删安装清单里记录的文件，默认保留 `~/.cduo` 里保存的账号数据。

<p align="center">
  <img src="docs/win-export.png" width="380" alt="加密导出账号弹窗">
  <img src="docs/win-import.png" width="420" alt="导入账号弹窗">
</p>

## 安装

去 [Releases 页面](https://github.com/bianslpely/cduo-win/releases/latest) 下载就行，不需要本机装 Python。

| 文件 | 用途 |
|---|---|
| `Cduo-Setup-0.7.1.exe` | 图形化安装向导，支持自选目录、快捷方式和开机自启 |
| `Cduo.exe` | 单文件便携版，双击直接打开 |
| `SHA256SUMS.txt` | 用于核对安装包校验值 |

如果想静默安装到指定目录并直接启动，可以运行下面这行命令：

```powershell
.\Cduo-Setup-0.7.1.exe --silent --dir "D:\APP\Cduo" --launch
```

想自己校验文件完整性，用 PowerShell 算一下哈希，和 `SHA256SUMS.txt` 对一下即可：

```powershell
Get-FileHash -Algorithm SHA256 .\Cduo-Setup-0.7.1.exe
Get-FileHash -Algorithm SHA256 .\Cduo.exe
```

也可以从源码打包。本机需要 Windows 10/11、Python 3.9 以上，以及 `PyQt5`、`cryptography`、`PyInstaller`，重新生成图标还要用到 `Pillow`。

```powershell
git clone https://github.com/bianslpely/cduo-win.git
cd cduo-win
powershell -ExecutionPolicy Bypass -File .\build_win.ps1 -WithSetup
```

如果不想自己点安装向导，也可以直接跑安装脚本：

```powershell
powershell -ExecutionPolicy Bypass -File .\install_win.ps1 -InstallDir "D:\APP\Cduo" -Launch
```

## 怎么用

先在 Claude 桌面版登录第一个号，打开 Cduo 点「添加账号」，勾选把当前登录保存成快照。再点一次「添加账号」，选桌面登录向导。Cduo 会先备份第一个号，然后用未登录状态打开 Claude，登录完第二个号再保存一次。之后点卡片上的按钮，或者右键右下角托盘图标，就能直接来回切。平时换号都走 Cduo，不要在 Claude 里点退出登录，不然服务端可能把原来的会话直接作废。

要把账号带到另一台 Windows 电脑，点底部的「导出账号」，或者点某张卡片右上角的 `⋯` 选导出。勾选状态正常的快照，设一个至少 6 位的口令，存成 `.json` 文件。把文件发过去时，口令最好走另一个渠道给对方。对方电脑上要先至少开过一次 Claude 桌面版，好让系统生成本地密钥，然后再打开 Cduo 点「导入账号」并输入口令。默认遇到同名账号会自动改名，不会盖掉原有的号。

## 命令行

打包版用 `Cduo.exe --cli <命令>`，源码目录直接运行 `python cduo <命令>`。目前保留的命令如下：

```powershell
cduo status [--json] [--cached]
cduo switch [name] [--no-relaunch]
cduo add <name> [--label "显示名"]
cduo capture <name>
cduo desktop-login <name>
cduo restore [name|latest]
cduo rename <name> <label>
cduo remove <name> [--force]
cduo doctor

# 导出和导入不支持在命令行直接写 --password，改用环境变量或交互输入
$env:CDUO_PASS = "your-passphrase"
cduo export-account [names...] -o accounts.json --password-env CDUO_PASS
cduo import-account accounts.json --password-env CDUO_PASS [--overwrite]
```

以前的 `login`、`login-desktop`、`ping`、`sync`、`pin-org`、`agents`、`resume`、`export`、`setup`、`config` 已经下线，调用时会直接返回退出码 2。

## 升级与卸载

如果你现在装的是 `0.7.0-win`，直接运行 `Cduo-Setup-0.7.1.exe` 覆盖安装就行，安装器会先让旧程序正常退出，账号数据照常留着。如果是从 `0.6.0-win` 或更早的版本升上来，先在托盘右键把旧版退出，因为老的卸载脚本会直接强杀进程并延迟删掉整个安装目录；新版安装器也会顺手检查并清掉遗留的 `CduoTick` 计划任务。

不需要的时候，在 Windows 设置的应用列表里直接卸载，或者运行安装目录里的 `uninstall.ps1`。卸载默认不动 `~/.cduo`。

## 兼容与测试

程序会自动寻找 MSIX 版 `%LOCALAPPDATA%\Claude-Data\claude_*`、旧版 MSIX 以及 `%APPDATA%\Claude` 里的数据，兼容 `Network\Cookies` 和根目录 `Cookies`。判断 Claude 进程时比对完整路径，不会误关终端里的 Claude Code CLI。账号配置、快照、备份和日志都放在 `%USERPROFILE%\.cduo\` 下面。

本地跑测试：

```powershell
python tests/test_core.py
python tests/test_multi.py
python tests/test_resume.py
python tests/test_windows.py
python tests/test_gui_contracts.py
```

## 说明与许可

原项目是 [cccignore/cduo](https://github.com/cccignore/cduo)，仓库里还保留着原来的 macOS 脚本。这是一个个人开源小工具，和 Anthropic 没关系，也不往外部服务器传任何东西。请只管你自己的账号，导出文件和口令也要分开放好。Claude 桌面版大版本更新后可能会改内部文件格式，Cduo 切号前会先检查结构并留一份备份，真遇到异常可以在「备份与恢复」里退回去。

代码使用 [MIT](./LICENSE) 协议。
