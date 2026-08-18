---
kind: dependency_management
name: 基于 uv + PyPI 清华镜像的 Python 依赖管理
category: dependency_management
scope:
    - '**'
source_files:
    - pyproject.toml
    - uv.lock
    - main.py
    - .gitignore
---

## 1. 使用的系统/工具

本项目采用 **uv**（Rust 实现的 Python 包管理器）作为唯一的依赖管理与环境管理工具，配合标准的 `pyproject.toml` 声明式配置与 `uv.lock` 锁定文件。
- 项目元数据与运行时依赖在 `pyproject.toml` 中声明，要求 Python ≥3.12。
- 依赖解析与版本锁定由 `uv.lock` 维护，包含所有直接依赖及其传递依赖的精确版本、来源 URL 和 SHA256 hash。
- 构建产物打包使用 `pyinstaller>=6.22.1`，将 PySide6 桌面应用打包为单可执行文件。
- 测试框架 `pytest>=9.1.1` 通过 `[tool.pytest.ini_options]` 配置，`pythonpath = ["."]` 使 `app` 包可直接导入。

## 2. 关键文件

- `pyproject.toml`：项目定义、Python 版本约束、依赖列表、PyTest 配置、自定义 index 源。
- `uv.lock`：完整依赖图锁定文件，记录每个包的版本、source（registry URL）、sdist/wheel 的 URL 及 sha256。
- `main.py`：应用入口，仅通过 `from PySide6.QtWidgets import QApplication` 等标准方式导入第三方库，无额外依赖加载逻辑。
- `.venv/`：uv 创建的项目虚拟环境目录（存在但不在版本控制内）。
- `scripts/build_macos.sh`：macOS 平台打包脚本（可能调用 pyinstaller）。
- `installer/setup.iss`：Inno Setup 安装脚本，用于生成 Windows 安装包，表明最终交付物是编译后的二进制而非源码。

## 3. 架构与约定

- **单一依赖源**：通过 `[[tool.uv.index]]` 将默认索引指向清华大学 PyPI 镜像 `https://pypi.tuna.tsinghua.edu.cn/simple/`，所有包均从此镜像拉取（见 `uv.lock` 中所有 `source.registry` 字段）。未配置私有 registry 或 `uv.config.toml` 中的认证信息。
- **最小化依赖**：仅声明三个顶层依赖：`pyside6`（GUI 框架）、`pyinstaller`（打包）、`pytest`（测试），其余均为传递依赖。没有引入额外的业务第三方库，核心功能（SQLite、备份、同步、主题）均由内置模块实现。
- **无 vendoring**：项目中不存在 `vendor/`、`third_party/` 或 `lib/` 等本地拷贝目录；所有第三方代码通过 uv 安装在 `.venv` 中，不纳入版本控制。
- **锁定粒度**：`uv.lock` 对每个 wheel/sdist 都记录了完整的 URL 和 sha256 hash，确保跨机器、跨时间可重现安装。
- **运行时代码零感知**：`main.py` 和 `app/` 下所有模块均以普通 `import` 方式使用第三方库，不动态加载、不检查依赖是否可用，依赖缺失会直接抛出 ImportError——这是 uv 管理的典型行为。

## 4. 约定与约束

- **Python 版本约束**：`requires-python = ">=3.12"`，所有依赖必须兼容该版本范围。
- **依赖版本策略**：使用宽松下限（`>=`）声明最低版本，具体解析结果由 `uv.lock` 固化；升级需通过 uv 命令重新解析并更新锁文件。
- **镜像优先**：所有包解析强制走清华镜像，若网络不可达则无法安装新依赖。
- **打包产物**：通过 pyinstaller 将应用打包为独立可执行文件，最终用户无需 Python 环境即可运行；`.venv` 不参与分发。
- **测试隔离**：pytest 通过 `pythonpath = ["."]` 将仓库根加入模块搜索路径，测试用例可直接 `from app import ...` 导入被测模块。
- **无私有源/令牌**：未发现任何私有 PyPI 服务器、`--index-url` 之外的认证配置或 `uv.config.toml`，全部依赖来自公开镜像。

总结：这是一个极简的 Python 桌面项目，依赖管理完全委托给 uv，通过 `pyproject.toml` + `uv.lock` + 清华镜像的组合实现声明式、可复现的依赖解析与安装，并通过 pyinstaller 产出独立可执行文件进行分发。