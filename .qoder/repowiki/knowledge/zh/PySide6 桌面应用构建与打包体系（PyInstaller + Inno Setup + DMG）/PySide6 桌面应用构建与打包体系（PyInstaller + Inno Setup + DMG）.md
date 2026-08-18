---
kind: build_system
name: PySide6 桌面应用构建与打包体系（PyInstaller + Inno Setup + DMG）
category: build_system
scope:
    - '**'
source_files:
    - pyproject.toml
    - uv.lock
    - scripts/build_macos.sh
    - installer/setup.iss
    - installer/Languages/ChineseSimplified.isl
    - main.py
---

## 1. 使用的系统与工具

本项目是一个基于 PySide6 的 Python 桌面应用，构建与发布流程围绕以下工具链组织：

- **依赖与包管理**：使用 `uv`（配合 `pyproject.toml` 与 `uv.lock`），并通过清华镜像源安装。运行时依赖为 `pyside6>=6.11.1`，开发/构建依赖包含 `pyinstaller>=6.22.1` 与 `pytest>=9.1.1`。
- **Windows 打包**：通过 [Inno Setup](https://jrsoftware.org/isinfo.php) 脚本 `installer/setup.iss` 生成安装包；入口可执行文件名为 `ache-manager.exe`，由 PyInstaller 产出到 `dist/ache-manager/`。
- **macOS 打包**：通过 `scripts/build_macos.sh` 在 macOS 上运行，先使用系统 `sips`/`iconutil` 将 `app/assets/icon.ico` 转换为 `.icns`，再用 PyInstaller 打包为 `Ache Manager.app`，最后用 `hdiutil` 生成 `AcheManager-<版本>-macos.dmg`。
- **测试**：使用 pytest，`pyproject.toml` 中配置 `pythonpath = ["."]`，测试入口位于 `tests/`。

## 2. 关键文件

| 文件 | 作用 |
|---|---|
| `pyproject.toml` | 项目元数据、Python 版本约束（>=3.12）、依赖声明、uv 镜像源、pytest 配置 |
| `uv.lock` | uv 锁定的依赖树 |
| `main.py` | 应用单一入口，被 PyInstaller 直接打包 |
| `scripts/build_macos.sh` | macOS 平台一键构建脚本（依赖转换 → PyInstaller → DMG） |
| `installer/setup.iss` | Windows Inno Setup 安装脚本 |
| `installer/Languages/ChineseSimplified.isl` | Inno Setup 中文本地化消息 |
| `tools/smoke_test.py` | 轻量冒烟测试工具 |

## 3. 架构与约定

### 3.1 版本管理
版本号以硬编码形式出现在多处：
- `pyproject.toml` 中 `version = "0.1.0"`（项目元数据）
- `scripts/build_macos.sh` 中 `VERSION="1.2.0"`
- `installer/setup.iss` 中 `MyAppVersion "1.2.0"`
当前存在项目元数据版本与发布版本不一致的情况，说明发布流程尚未实现单点版本同步。

### 3.2 资源打包约定
PyInstaller 通过 `--add-data` 显式注入静态资源：样式表 `app/ui/styles.qss`、`app/ui/styles_dark.qss` 以及图标 `app/assets/icon.ico`。这意味着应用代码不能以相对路径直接访问这些资源，必须依赖 PyInstaller 的运行时资源解析机制。

### 3.3 平台差异化构建
- **Windows**：构建产物位于 `dist/ache-manager/`，由 Inno Setup 打包成 `AcheManager-Setup-<版本>.exe`，安装目录默认 `{autopf}\AcheManager`，并创建程序组与桌面快捷方式。
- **macOS**：构建产物为 `dist/Ache Manager.app` 和 `dist/AcheManager-<版本>-macos.dmg`；脚本自动从 Windows 风格的 `.ico` 生成 macOS 所需的 `.icns`（含多分辨率及 @2x 变体）。

### 3.4 依赖环境探测
`build_macos.sh` 优先检测 `uv` 是否可用，若存在则使用 `uv sync` + `uv run pyinstaller`；否则回退到 `python3 -m pip install`，保证在无 uv 的环境下仍可构建。

## 4. 约定与约束

- **Python 版本约束**：`requires-python = ">=3.12"`，所有构建必须在 Python 3.12+ 环境下进行。
- **PyInstaller 入口**：构建脚本固定以 `main.py` 作为 PyInstaller 入口，且使用 `--windowed` 模式（GUI 应用不显示控制台）。
- **Inno Setup 构建命令**：注释中明确指定 `ISCC.exe installer\setup.iss`，需在有 Inno Setup 的 Windows 环境中执行。
- **DMG 命名规范**：输出文件名格式固定为 `AcheManager-<版本>-macos.dmg`，由脚本中的 `VERSION` 变量决定。
- **压缩策略**：Inno Setup 使用 `Compression=lzma2/max` 与 `SolidCompression=yes`，追求最大压缩比。
- **无 CI/CD 配置**：仓库未包含 GitHub Actions、GitLab CI 等流水线文件，构建目前为手动触发。
- **无 Dockerfile**：仓库未提供容器化构建方案。
- **Makefile**：仓库根目录不存在 Makefile，跨平台构建差异由 shell 脚本与 Inno Setup 各自承担。

## 5. 总结

该项目的构建体系是典型的“Python GUI 桌面应用”手工流水线：`pyproject.toml` 声明依赖，PyInstaller 负责将 Python 解释器、依赖库与应用代码打包为平台原生可执行文件，再分别通过 Inno Setup（Windows）与 `hdiutil`（macOS）生成最终安装包。当前主要不足在于版本号分散维护、缺少统一的构建入口（如 Makefile 或 cross-platform 脚本）以及没有自动化 CI 流水线。