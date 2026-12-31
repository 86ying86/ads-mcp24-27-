# Windows 安装与排错

Windows x64 的 GNU Release ZIP 已在 ADS 2024、2025 和 2027 上通过本地 Python 会话实测。
完整构建号和解释器版本见[版本矩阵](VERSION_MATRIX.md#windows-x64)，安装、文档索引和 GUI 的实测范围见[验证记录](VALIDATION.md)。

## 构建与准备

使用 Windows x64、Rust stable MSVC 工具链、Visual Studio C++ Build Tools，以及 Python 3.12+
作为安装/文档构建驱动。ADS SDK 始终使用所选 ADS 自带 Python；无须为 SDK 自建 venv。
先确认 ADS 自身可以正常启动并使用用户已有许可。以下命令在 PowerShell 中从源码根目录运行：

```powershell
cargo build --manifest-path mcp/Cargo.toml --release --locked
py -3 -m pip install --target work/runtime-dependencies -r tools/dependencies.txt
py -3 tools/setup_runtime.py discover
```

发现顺序涵盖 HPEESOF_DIR、已登记安装、当前用户/本机的 32/64 位卸载注册表项，以及
Program Files 下的 Keysight/Agilent ADS 候选目录。只读扫描，不启动候选程序。
每个候选必须具有有效的 `config/de_ver.cfg` 完整构建号及本地 Python；文件夹名称不决定版本。
自定义磁盘目录未被发现时，显式传入 `--ads-root`，或用 `tools/discover_ads.py --root <目录>` 检查。

```powershell
py -3 tools/setup_runtime.py --ads-root 'D:\EDA\ADS2025' --binary "$PWD\mcp\target\release\ads-mcp-classic.exe" --dependencies "$PWD\work\runtime-dependencies" --check-only
py -3 tools/setup_runtime.py --ads-root 'D:\EDA\ADS2025' --binary "$PWD\mcp\target\release\ads-mcp-classic.exe" --dependencies "$PWD\work\runtime-dependencies"
```

路径仅为示例。多个安装并存时必须明确选根目录，不自动选“最新版”。若只发现一个安装，可省略
`--ads-root`。同一构建号的多份安装会全部列出，但当前安装配置按构建号管理，只能登记其中一份；
更换时先卸载旧配置，不覆盖另一个根目录。对不同构建号重复安装，分别使用对应解释器和本机手册。
Windows Python 路径探测覆盖 `<ADS>/tools/python/python.exe`、`<ADS>/tools/python/bin/python.exe`、
`.tools/python/python.exe`、`.tools/bin/python.exe` 与 `python/python.exe`；其他布局用 `--python` 指定并通过实际导入检查。

standalone ZIP 包解压后可省略 `--binary`；先从包根目录执行安装。
安装器生成 `%USERPROFILE%\.config\ads-mcp\mcp-<完整构建号>.json`，不会改写客户端配置。
自定义 `--home` 时配置与缓存写入该目录；日常 GUI 会话应使用 ADS 实际采用的同一用户 HOME。

## 客户端与真实 SDK 验收

按安装输出的实际配置文件生成客户端配置，命令参数使用 JSON/TOML 字符串，保留包含空格的路径：

```powershell
py -3 tools/client_config.py --config "$env:USERPROFILE\.config\ads-mcp\mcp-623.update2.3.json" --client vscode
```

可将 `vscode` 换为 `codex`、`claude`、`pi`、`deepseek` 或 `generic`，合并方法见[客户端说明](CLIENTS.md)。
重启选定 ADS 后由 agent 调用 `list_sessions`，核对 PID/工作区并明确选择会话，再调用
`connect_session` 和 `execute_python` 查询 `sys.version`、`de.version()` 与活动工作区。
也应在独立测试工程检查本地模式、保存重开和仿真；不以“能列出工具”替代这些检查。

源码包含可直接在 Windows 运行的原生 ACL/命名管道回归和 Rust Job Object 子进程清理回归：

```powershell
$env:PYTHONPATH = "$PWD\work\runtime-dependencies"
py -3 -m unittest discover -s tests -p test_windows_support.py -v
py -3 -m unittest discover -s tests -p test_protocol_pipe.py -v
py -3 -m unittest discover -s tests -p test_release_artifacts.py -v
cargo test --manifest-path mcp/Cargo.toml --workspace --locked
```

Linux 的 `matrix.sh`/Xvfb 工具不作为 Windows 入口。默认不会运行已有用户 GUI 的自动化测试。
卸载：`py -3 tools/setup_runtime.py uninstall --ads-root 'D:\EDA\ADS2025'`；本机缓存保留。

## 从源码验收 Windows ZIP

在源码根目录准备好构建工具和运行依赖后，用以下命令检查本机构建的运行包。把示例路径换成已安装并可正常使用的 ADS 根目录。

```powershell
cargo fetch --manifest-path mcp/Cargo.toml --locked
py -3 tools/package_release.py
py -3 tools/check_package.py --ads-root 'D:\EDA\ADS2027' --keep
```

Windows 默认读取打包时在 `dist` 目录生成的 `ads_mcp_bridge-windows-x86_64.zip`，可用 `--archive` 指定其他可信的本机包。
验收脚本会执行包内程序，在独立的 HOME 和工作目录中安装两次，检查索引复用、MCP 握手、八个工具的名称、
本地 SDK、包内 RPyC 路径和文档调用，最后卸载测试配置并检查其他条目仍然存在。全程不连接已有 GUI。

首次读取本机手册并生成索引可能需要几分钟。Windows 验收脚本默认每次安装最多等待 900 秒，
可用 `--install-timeout` 指定正整数秒数。这个参数只影响验收脚本等待安装完成的时间，SDK 初始化及 MCP 调用期限保持原值。

`--keep` 保留本轮解包目录、日志和测试 HOME，失败时默认保留。执行结果中 `test_directory` 指向本轮目录。
本地报告和索引可能包含路径或本机手册内容，请勿随源码或运行包分发。

## 会话密钥权限

当 `list_sessions` 能发现 GUI，但 `connect_session` 报 `Private DACL permits inheritance`
或额外主体有权限时，先以运行 ADS 的同一 Windows 用户执行只读检查。

```powershell
py -3 tools/windows_session_acl.py
```

确认需要修复后，关闭 ADS，避免同时创建会话文件。执行以下命令，再启动 ADS 并重新连接。

```powershell
py -3 tools/windows_session_acl.py --repair
py -3 tools/windows_session_acl.py
```

工具仅处理当前用户的 `~/hpeesof/de/sessions/keys` 目录及其直属 .key 文件，
关闭继承，只给所有者和 SYSTEM 完全控制权。它不读取密钥内容，不修改许可或父目录。
遇到链接、异常条目或其他所有者时停止。首次启动前目录可能尚未生成。
权限修复不能撤销已经发生的读取。如怀疑密钥泄露，结束旧会话后重新启动 ADS 生成新密钥。
若重新启动客户端后权限再次变化，检查外部程序对目录权限的改写，保留连接时的安全校验。

## 平台边界

Windows 会话存活与安装身份使用进程句柄和实际映像路径。worker 在导入 ADS 前加入
kill-on-close Job Object；创建或分配失败则拒绝启动，不降级为无法回收的进程树。
服务凭据使用当前用户与 SYSTEM 的受保护 DACL；遇到外部所有者、额外访问授权或重解析路径时拒绝使用。
这不是限制同一用户下不可信程序的沙箱。

有 TLS-PSK API 时沿用 TLS-PSK。旧 Python 使用带双向 SHA-256 nonce 认证的本机命名管道，
不以明文 TCP 代替；服务端在认证前核验连接为本机客户端。命名管道不与官方客户端互通，使用本项目 worker。
平台机制参考 [Microsoft Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
及 [Windows named pipes](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipes)。
Windows ADS 的实际 Python 布局、DLL 依赖、GUI 线程和官方 provider ACL 仍需逐版实机确认。
MSVC 和 GNU 是不同构建目标；交叉构建成功不等于 MSVC/ADS 实机通过。

文档由本机对应 ADS 安装生成；不随源码或 ZIP 分发。并发读者占用索引导致 Windows 拒绝替换时，
安装失败保留上一索引，结束文档请求后重试。首次生成和复用均应在实机检查。
