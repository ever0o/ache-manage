---
kind: design
name: 通过 Inno Setup 静默安装实现应用自动更新
source: session
category: adr
---

# 通过 Inno Setup 静默安装实现应用自动更新

_来源：3d3bdba → ff43ab0 提交周期内记录的编码计划——内容为规划时意图，实现可能滞后或有出入。_

**状态：** accepted

## 背景
应用需要支持后台检查 GitHub Releases、下载并自动升级。Windows 下无法直接覆盖运行中的 exe 文件，自行替换二进制极易失败；同时需要跨平台（Windows/macOS）处理安装包与静默参数。

## 决策驱动
- 可靠性（避免运行时文件覆盖失败）
- 跨平台一致性
- 用户数据隔离（~/.ache-manager 不受影响）

## 备选方案
- **应用内直接替换二进制文件** _（已否决）_ — 优点：无需额外工具链；缺点：Windows 无法覆盖运行中 exe；macOS 包结构复杂；需处理权限和进程锁定
- **Inno Setup 静默安装 + QProcess.startDetached** — 优点：由安装程序引擎可靠处理文件替换；支持 /SILENT /NORESTART 静默参数；[Run] 段可配置安装后重启；UAC 提权由系统统一处理；缺点：发版流程增加 ISCC 步骤；默认 Program Files 目录触发 UAC 弹窗
- **第三方自更新框架（如 PyUpdater/PyUpdater-like）** — 优点：功能丰富；缺点：引入额外依赖；本项目已用标准库 urllib + QThread 实现核心逻辑，无需重型框架

## 决策
采用 Inno Setup 生成安装包，通过 QProcess.startDetached 启动静默安装程序（/SILEIT /NORESTART），由安装程序的 [Run] 段负责安装完成后重启应用；用户数据目录 ~/.ache-manager 不在覆盖范围内，确保升级安全。

## 影响
发版流程需在 README 中补充递增版本号、构建 pyinstaller 产物、调用 ISCC 打包、上传 Release 资产等步骤；Windows 静默安装会触发一次 UAC 提权弹窗（系统行为，无法避免）；开发模式非 frozen 环境下点击更新会提示仅在正式安装版可用。