---
kind: external_dependency
name: PySide6 (Qt 6) GUI 框架
slug: pyside6
category: external_dependency
category_hints:
    - vendor_identity
    - client_constraint
scope:
    - '**'
---

项目使用 PySide6（Qt 6）构建 Windows 桌面 GUI，通过 `QApplication` + `QIcon` 启动主窗口，界面样式由 QSS 文件（`app/ui/styles.qss`、`styles_dark.qss`）提供亮/暗双主题。
- 打包时通过 PyInstaller 的 `--windowed` 模式生成无控制台窗口
- 运行环境约束：Windows 平台；需系统安装 VC++ 运行库与 Qt 6 所需的 ICU 等 DLL；避免 Anaconda 解释器预加载冲突的运行库 DLL（见 `.python-version` 锁定 CPython 3.13）
- 测试使用 offscreen 模式（`tools/smoke_test.py`）进行 UI 冒烟