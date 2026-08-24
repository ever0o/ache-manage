# Ache Manager

一个基于 Python + PySide6 的 Windows 桌面项目管理工具，面向个人开发者：用看板管理工作项，用仪表盘和时间轴回顾进度，用 Git 在多台设备之间同步数据。

## 功能特性

### 仪表盘
- 用户信息卡片（姓名、职位，可随时编辑）
- 跨项目未完成工作项统一列表（支持双击编辑、一键跳转所属项目）
- 近一年完成热力图（仿 GitHub 贡献图，随主题自适应配色）

### 每日进度
- 活动时间轴：按天聚合展示所有改动（开始 / 完成 / 重开 / 更新）
- 范围筛选（近 7 / 30 / 90 天）与动作类型筛选
- 统计卡片汇总范围内各类改动数量

### 项目管理
- 卡片式项目总览：工作项统计、完成进度条，单击选中、双击打开看板
- 项目内支持两种视图：
  - **泳道看板**：列 = 状态（待处理 / 进行中 / 已完成 / 已关闭），行 = 泳道（按类型 / 优先级 / 不分组），卡片可拖拽流转状态
  - **列表视图**：表格形式筛选浏览
- 工作项支持：需求 / 任务 / Bug 三种类型，四级优先级，截止日期与超期提醒，描述、附件
- 单条新建与**批量新建**（每行一条标题）

### 提醒与备份
- 系统托盘常驻，截止日期到期提醒（notifier）
- 自动定时备份：每小时检查，当日未备份则备份一次，仅保留最近 7 份

### 软件更新
- 启动后自动后台检查新版本（基于 GitHub Releases API），也可手动点侧栏「检查更新」
- 发现新版后点击查看更新日志，确认后后台下载安装包，自动退出并以静默方式升级（用户数据在 `~/.ache-manager` 不受影响）
- 支持「跳过此版本」，跳过的版本不再自动提示

### 主题
- 亮色 / 暗色双主题一键切换，全部控件适配（QSS）

### Git 多端同步
- 数据以 JSON 快照（按表拆分）形式存入本地 git 仓库，推送到私有远程仓库实现多端同步
- 合并策略：按 id 取并集；项目 / 工作项冲突时 `updated_at` 新者胜；冲突损坏的快照文件自动跳过并告警

## 技术栈

| 组件 | 选型 |
|---|---|
| 语言 | Python 3.12 |
| GUI | PySide6 (Qt 6) |
| 存储 | SQLite（自带 schema 版本迁移） |
| 环境管理 | uv（清华源） |
| 打包 | PyInstaller + Inno Setup（Windows 安装程序） |
| 测试 | pytest + 离屏冒烟测试 |

## 目录结构

```
ache-manager/
├── main.py                 # 程序入口
├── app/
│   ├── models.py           # 数据模型与业务常量（类型/状态/看板列）
│   ├── database.py         # SQLite 连接与 schema 迁移
│   ├── repository.py       # 数据访问层（所有 SQL 集中于此）
│   ├── services.py         # 业务逻辑层（状态流转、活动日志记录）
│   ├── backup.py           # 自动备份
│   ├── notifier.py         # 托盘到期提醒
│   ├── sync.py             # Git 多端同步（JSON 快照 + git 命令）
│   ├── updater.py          # 软件更新（GitHub Releases 检查/下载/静默安装）
│   ├── version.py          # 版本号单一来源
│   ├── theme.py            # 亮/暗主题加载
│   └── ui/                 # 界面层
│       ├── main_window.py  # 主窗口：导航 + 多视图 stack
│       ├── dashboard_view.py / daily_view.py / projects_view.py / sync_view.py
│       ├── board_view.py   # 泳道看板（拖拽）
│       ├── list_view.py    # 列表视图
│       ├── heatmap_widget.py
│       ├── *_dialog.py     # 各类对话框（项目/工作项/批量/用户）
│       └── styles.qss / styles_dark.qss
├── tests/                  # 单元测试（pytest）
├── tools/
│   ├── smoke_test.py       # 离屏冒烟测试（覆盖 UI 构建与交互）
│   └── make_icon.py        # 图标生成
├── installer/              # Inno Setup 安装脚本与中文语言包
└── scripts/build_macos.sh  # macOS 打包脚本
```

## 快速开始

### 开发运行

```bash
# 安装依赖（需要 uv）
uv sync

# 运行
uv run python main.py
```

### 测试

```bash
uv run pytest tests/ -q        # 单元测试
uv run python tools/smoke_test.py   # UI 冒烟测试（offscreen）
```

## 打包发布

### Windows 安装程序（.exe）

```powershell
# 1. PyInstaller 打包
uv run pyinstaller --noconfirm --windowed --icon app/assets/icon.ico `
  --name ache-manager `
  --add-data "app/ui/styles.qss;app/ui" `
  --add-data "app/ui/styles_dark.qss;app/ui" `
  --add-data "app/assets/icon.ico;app/assets" main.py

# 2. Inno Setup 编译安装程序（需安装 Inno Setup 6）
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer\setup.iss
```

产物：`installer/Output/AcheManager-Setup-<版本>.exe`（简体中文安装向导，含桌面快捷方式与卸载支持）。

### macOS（.app / .dmg）

需要在 macOS 上执行（PyInstaller 不支持交叉编译）：

```bash
bash scripts/build_macos.sh
```

产物：`dist/Ache Manager.app` 与 `dist/AcheManager-<版本>-macos.dmg`。

### 发版流程（供应用内自动更新识别）

应用通过 GitHub Releases 检查新版本：请求仓库的 `releases/latest`，用 `tag_name` 与本地版本比较，并下载匹配的附件（Windows 选 `*Setup*.exe`，macOS 选 `.dmg`）。发布新版本时按以下步骤：

1. **递增版本号**（两处保持一致）：`app/version.py` 的 `APP_VERSION` 与 `installer/setup.iss` 的 `MyAppVersion`（macOS 另需 `scripts/build_macos.sh` 的 `VERSION`）
2. **构建安装包**：
   - Windows：`uv run pyinstaller ache-manager.spec` → `ISCC.exe installer\setup.iss`
   - macOS：`bash scripts/build_macos.sh`
3. **发布 GitHub Release**：tag 填 `v1.x.y`（与版本号一致），正文写更新日志（会展示在更新对话框中），附件上传 `installer/Output/AcheManager-Setup-1.x.y.exe`（macOS 附 dmg）

> 首次使用前，需将 `app/version.py` 中的 `GITHUB_REPO` 占位符替换为真实仓库（`owner/repo`）。仓库需为 public 或 Release 资产可公开下载。
> 静默升级会触发一次 UAC 提权弹窗（默认安装到 Program Files，系统行为无法避免）。

## 数据存储

| 内容 | 位置 |
|---|---|
| 数据库 | `~/.ache-manager/ache.db`（SQLite） |
| 自动备份 | `~/.ache-manager/backups/`（保留最近 7 份） |
| 同步配置 | `~/.ache-manager/sync_config.json` |
| 同步仓库 | 自定义，默认 `~/.ache-manager/sync-repo` |

卸载程序不会删除以上数据。

## 多端同步使用说明

1. 准备一个**私有** Git 远程仓库（GitHub / Gitee 等），本机 git 配好认证（SSH key 或 token）
2. 打开「同步管理」页：填写本地同步目录、远程仓库地址、分支、提交身份，保存
3. 首次使用点击「初始化仓库」，再「提交并推送」上传当前数据
4. 另一台设备安装本程序后，填写相同配置 → 初始化仓库 → 「拉取并合并」
5. 日常：改完数据「提交并推送」，换设备前先「拉取并合并」

> 注意：附件仅同步元数据，附件文件本体不进入 Git。

## 版本历史

- **1.3.0**：新增软件自动更新（GitHub Releases 检查 + 静默下载升级）、每日进度时间轴展示工作项开始/结束时间
- **1.2.0**：新增 Git 多端同步（同步管理页、JSON 快照合并导入）
- **1.1.0**：界面全面重构与暗色主题适配、卡片式项目管理、活动时间轴、Inno Setup 安装程序
- **1.0.0**：首个可用版本（看板 / 列表 / 仪表盘 / 备份 / 提醒）
