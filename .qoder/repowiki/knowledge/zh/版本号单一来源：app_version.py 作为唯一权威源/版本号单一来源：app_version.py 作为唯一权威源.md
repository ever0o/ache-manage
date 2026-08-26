---
kind: design
name: 版本号单一来源：app/version.py 作为唯一权威源
source: session
category: adr
---

# 版本号单一来源：app/version.py 作为唯一权威源

_来源：3d3bdba → ff43ab0 提交周期内记录的编码计划——内容为规划时意图，实现可能滞后或有出入。_

**状态：** accepted

## 背景
此前版本不一致：pyproject.toml 为 0.1.0，installer/setup.iss 为 1.2.0，且运行时无版本可读，导致发布与展示混乱。

## 决策驱动
- 单一事实来源
- 减少发版出错概率
- 运行时可获取版本

## 备选方案
- **从 pyproject.toml 动态读取版本** — 优点：集中管理；缺点：运行时需解析 TOML；setup.iss 无法直接读取 Python 工程元数据
- **在 app/version.py 定义 APP_VERSION 常量，同步到 pyproject.toml 与 setup.iss** — 优点：Python 侧可直接 import；CI/发版脚本可校验一致性；setup.iss 只需保持相同字符串；缺点：需人工或脚本维护三处同步
- **各模块各自硬编码版本** — 优点：简单；缺点：已证明会导致不一致，不可接受

## 决策
新增 app/version.py 定义 APP_VERSION、GITHUB_REPO、is_frozen()、install_dir()，main.py 通过 qt_app.setApplicationVersion(APP_VERSION) 暴露给 Qt；pyproject.toml version 与 installer/setup.iss 的 MyAppVersion 必须与之保持一致，发版清单中要求两处同步修改。

## 影响
发版时需递增 app/version.py 与 setup.iss 版本号；后续可在 CI 中加入版本一致性校验以避免再次出现不一致。