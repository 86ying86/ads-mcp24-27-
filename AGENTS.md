# ADSmcp 开发约定

修改前阅读 [贡献指南](CONTRIBUTING.md)、[开发指南](docs/DEVELOPMENT.md) 和[兼容契约](docs/COMPATIBILITY_CONTRACT.md)。调整约定时先改文档，再改实现。

## 目录与命名

- `mcp/` 放 Rust 前端和协议实现，`compat/` 放 Python worker 与 GUI 插件。
- `tools/` 放安装、构建和验收脚本，Python 文件使用小写下划线命名。回归测试放在 `tests/test_*.py`，合成数据放在 `tests/fixtures/`。
- `docs/` 记录使用方法、版本边界和验证结果，`docs_corpus/guides/` 放项目原创指南。新增公开文件须同步更新 `distribution/source-files.txt`。
- `work/engineering/` 存放本地工具链和独立验收目录。每次验收使用独立的前缀和随机后缀。构建产物放在 `mcp/target/`，运行包放在 `dist/`。保留失败证据、正在使用的程序与依赖，清理已有文件前须经维护者同意。

## 验证

- 按改动范围运行对应平台的单测、`python tools/verify_docs_links.py` 和 `python tools/export_source.py --check-only`。分别记录通过、失败和跳过的项目。
- 安装验收使用独立 HOME、工作目录和自建进程。不得默认操作用户已有工程、GUI 会话或客户端配置。离线测试和 ADS 实机结果分开记录。
- Windows 权限测试仅操作本次测试创建的对象。保留所有者、继承权限及链接检查。禁止将凭据、许可地址和用户工程写入代码或公开日志。
