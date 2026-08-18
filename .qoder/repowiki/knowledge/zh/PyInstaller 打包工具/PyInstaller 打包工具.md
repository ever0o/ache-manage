---
kind: external_dependency
name: PyInstaller 打包工具
slug: pyinstaller
category: external_dependency
category_hints:
    - vendor_identity
scope:
    - '**'
---

用于将 Python 应用打包为独立可执行文件。Windows 构建命令使用 `--noconfirm --windowed --icon app/assets/icon.ico`，并通过 `--add-data` 注入 QSS 样式文件和图标资源。