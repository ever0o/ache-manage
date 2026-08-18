---
kind: external_dependency
name: Inno Setup 安装程序制作工具
slug: inno-setup
category: external_dependency
category_hints:
    - vendor_identity
scope:
    - '**'
---

用于生成 Windows 安装包（`.exe`）。安装脚本位于 `installer/setup.iss`，语言包为 `installer/Languages/ChineseSimplified.isl`，产物输出到 `installer/Output/AcheManager-Setup-<版本>.exe`，包含简体中文向导、桌面快捷方式与卸载支持。