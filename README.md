# Ache Manager

一个基于 Python + PySide6 的桌面项目管理工具，面向小型团队与个人开发者：全员连接同一个 MySQL 数据库，用看板管理工作项，用仪表盘和时间轴回顾进度，工作项可指派到人、按人过滤，数据实时共享、无需任何同步操作。

## 功能特性

### 团队协作
- **数据实时共享**：所有成员连接同一个 MySQL 数据库，任何人的改动即时可见
- **登录鉴权**：启动后选择自己的成员档案并输入密码登录；密码以 pbkdf2 加盐哈希存储；旧版本迁移来的成员首次登录时设置密码；本人可在侧栏修改密码，管理员可在团队管理中重置成员密码；团队第一位成员自动成为管理员（创建时设置密码）
- **项目授权可见**：项目及其工作项仅对被分配的成员可见（看板 / 列表 / 仪表盘 / 每日进度 / 到期提醒全部按授权过滤）；管理员在「新建 / 编辑项目」对话框中勾选项目成员，不受可见性限制；成员自己新建的项目自动对自己可见；升级时既有成员默认分配到既有项目，不会出现数据突然看不到的情况
- **成员档案**：登录窗口选择自己的档案；本机记忆当前登录成员；管理员可新增 / 编辑 / 删除成员；成员分角色，内置「管理员」角色不可删除，其余角色可自定义增删改；非管理员仅可查看团队名单
- **团队管理**：管理员可新增 / 编辑 / 删除成员、重置成员密码；成员分角色，非管理员仅可查看团队名单
- **工作项指派**：新建 / 编辑 / 批量编辑均支持指派人（可留空 = 未指派）
- **操作人追溯**：记录创建人，每次状态流转 / 修改记录操作人
- **按人过滤**：顶部过滤条支持 全部 / 我的 / 未指派 / 指定成员

### 仪表盘
- 用户信息卡片（姓名、职位，可随时编辑）
- 统计卡：项目总数、进行中、超期，以及「我的进行中 / 我的超期」
- 跨项目未完成工作项统一列表（负责人列、支持「只看我的」、双击编辑、一键跳转所属项目）
- 近一年完成热力图（仿 GitHub 贡献图，随主题自适应配色）

### 每日进度
- 活动时间轴：按天聚合展示所有改动（开始 / 完成 / 重开 / 更新），标注操作人
- 范围筛选（近 7 / 30 / 90 天）、动作类型筛选与成员筛选
- 统计卡片汇总范围内各类改动数量

### 项目管理
- 卡片式项目总览：工作项统计、完成进度条，单击选中、双击打开看板
- 项目内支持两种视图：
  - **泳道看板**：列 = 状态（待处理 / 进行中 / 已完成 / 已关闭），行 = 泳道（按类型 / 优先级 / 不分组），卡片可拖拽流转状态，卡片显示指派人
  - **列表视图**：表格形式筛选浏览
- 工作项支持：需求 / 任务 / Bug 三种类型，四级优先级，截止日期与超期提醒，描述、附件
- 单条新建与**批量新建**（每行一条标题）

### 提醒与备份
- 系统托盘常驻，截止日期到期提醒（notifier）
- 自动定时备份：每小时检查，当日未备份则用 `mysqldump` 备份一次，仅保留最近 7 份

### 软件更新
- 启动后自动后台检查新版本（基于 GitHub Releases API），也可手动点侧栏「检查更新」
- 发现新版后点击查看更新日志，确认后后台下载安装包，自动退出并以静默方式升级（本机配置在 `~/.ache-manager` 不受影响）
- 支持「跳过此版本」，跳过的版本不再自动提示

### 主题
- 亮色 / 暗色双主题一键切换，全部控件适配（QSS）

## 技术栈

| 组件 | 选型 |
|---|---|
| 语言 | Python 3.12 |
| GUI | PySide6 (Qt 6) |
| 存储 | MySQL（PyMySQL 驱动，自带 schema 版本迁移，自动建库） |
| 环境管理 | uv（清华源） |
| 打包 | PyInstaller + Inno Setup（Windows 安装程序） |
| 测试 | pytest（需可用的 MySQL 测试库）+ 离屏冒烟测试 |

## 目录结构

```
ache-manager/
├── main.py                 # 程序入口（读 config.ini 连库 → 首次引导建管理员 → 登录 → 主窗口）
├── config.example.ini      # 配置模板（已提交）；复制为 config.ini 后填写
├── config.ini              # 实际配置（含明文密码，已被 .gitignore 忽略）
├── app/
│   ├── models.py           # 数据模型与业务常量（类型/状态/看板列）
│   ├── config.py           # config.ini 解析（连接参数 + 引导账号）
│   ├── database.py         # MySQL 连接管理、建表与 schema 迁移
│   ├── repository.py       # 数据访问层（所有 SQL 集中于此）
│   ├── errors.py           # 业务异常基类（BusinessError / PasswordNotSet）
│   ├── permissions.py      # 权限点定义（唯一来源，含 platform_only 标记）
│   ├── auth.py             # 鉴权内核（AuthContext / require / 可见性解析）
│   ├── services.py         # 业务逻辑层（写操作鉴权、状态流转、活动日志记录）
│   ├── attachments.py      # 附件落盘与清理
│   ├── backup.py           # 自动备份（mysqldump）
│   ├── notifier.py         # 托盘到期提醒
│   ├── updater.py          # 软件更新（GitHub Releases 检查/下载/静默安装）
│   ├── version.py          # 版本号单一来源
│   ├── theme.py            # 亮/暗主题加载
│   └── ui/                 # 界面层
│       ├── main_window.py  # 主窗口：导航 + 多视图 stack + 负责人过滤
│       ├── dashboard_view.py / daily_view.py / projects_view.py / team_view.py
│       ├── board_view.py   # 泳道看板（拖拽）
│       ├── list_view.py    # 列表视图
│       ├── heatmap_widget.py
│       ├── login_dialog.py # 登录窗口（用户名 + 密码）与设置 / 修改密码对话框
│       ├── role_dialog.py  # 角色管理对话框（管理员）
│       ├── *_dialog.py     # 各类对话框（项目/工作项/批量/成员）
│       └── styles.qss / styles_dark.qss
├── tests/                  # 单元测试（pytest，指向 MySQL 测试库）
├── tools/
│   ├── smoke_test.py       # 离屏冒烟测试（覆盖 UI 构建与交互）
│   ├── import_sqlite.py    # 1.x 旧 SQLite 数据一键导入 MySQL
│   └── make_icon.py        # 图标生成
├── installer/              # Inno Setup 安装脚本与中文语言包
├── 计划书/                 # 各版本规划文档（索引见其 README.md）
└── scripts/build_macos.sh  # macOS 打包脚本
```

## 快速开始

### 开发运行

```bash
# 安装依赖（需要 uv）
uv sync

# 首次克隆后创建本地配置（config.ini 不入库）
cp config.example.ini config.ini

# 运行
uv run python main.py
```

### 配置数据库连接

数据库连接信息**只在 `config.ini` 中维护，软件内不提供配置界面**。该文件含明文密码，已列入 `.gitignore`；仓库里只提交模板 `config.example.ini`。

| 环境 | 配置文件位置 | 如何得到 |
|---|---|---|
| 开发运行 | 项目根目录 `config.ini` | `cp config.example.ini config.ini`（未手动复制时首次启动也会自动生成） |
| 安装运行 | 与 `ache-manager.exe` 同级，如 `C:\Program Files\AcheManager\config.ini` | 安装程序自动由模板生成，需管理员权限修改 |

升级安装不会覆盖已有的 `config.ini`（安装脚本带 `onlyifdoesntexist`）。

```ini
[database]
host = 192.168.1.10      ; MySQL 服务器 IP 或域名
port = 3306
user = root
password = 你的密码       ; 含 % ; # 等字符无需转义
database = ache_manager  ; 不存在时自动创建

[bootstrap]
enabled = true           ; 仅当库中一个成员都没有时生效
username = admin
password = admin@123456  ; 初始密码，首次登录后强制修改
name = 系统管理员
title = 管理员
```

修改后重启软件生效；配置错误或连不上数据库时，软件会弹出提示并告知配置文件完整路径，然后退出。

> ⚠️ 不要把真实密码写进 `config.example.ini`。变更配置项结构时，请同步修改 `config.example.ini` 与 `app/config.py` 的内置兜底模板 `_DEFAULT_CONTENT`（后者仅打包后脱离仓库运行时使用）。

### 登录

启动后出现登录窗口，**填写用户名和密码**登录：

- **全新团队库**：首次启动按 `[bootstrap]` 自动创建管理员账号，用它登录后会立即要求修改密码。
- **已有成员**：成员账号由管理员在「团队管理 → 新增成员」中创建，需填写**全团队唯一的登录用户名**；新成员首次登录时自行设置密码。
- 登录用户名与显示姓名是两个独立字段：姓名允许重复，用户名不允许。
- 忘记密码时由管理员在「团队管理 → 重置密码」处理。

### 测试

```bash
uv run pytest tests/ -q         # 单元测试
uv run python tools/smoke_test.py  # UI 冒烟测试（offscreen）
```

测试默认连接 `127.0.0.1:3306` 的 `ache_manager_test` 库（自动建库，用例前清空数据），可用环境变量覆盖：

```powershell
$env:TEST_MYSQL_HOST='192.168.x.x'; $env:TEST_MYSQL_USER='root'; $env:TEST_MYSQL_PASSWORD='你的密码'
uv run pytest tests/ -q
```

## 团队部署

1. 准备一台可被全员访问的 MySQL 服务（8.0 或 5.7 均可），账号需有建库权限（首次自动建库）
2. 第一位成员启动应用，填写连接并**创建自己的成员档案 + 设置登录密码**（自动成为管理员）
3. 管理员在「团队管理」中为其余成员建档并分配角色；也可由成员本人在登录窗口首次登录时设置密码（旧版本迁移来的成员同样首次登录时设置）
4. 管理员在「新建 / 编辑项目」中为每个项目勾选可见成员；未勾选的成员看不到该项目及其工作项（管理员不受限）
5. 完成——所有人看到同一份数据，无需任何同步操作

> 建议为数据库账号做最小授权：日常使用只需该库的读写权限；建库仅首次需要。

## 从 1.x 旧版本迁移

1.x 使用本地 SQLite + Git 同步，2.0 已全面切换为 MySQL。迁移步骤：

```bash
# 默认读取 ~/.ache-manager/ache.db
uv run python tools/import_sqlite.py

# 指定旧库路径；并把旧数据的创建人/指派人/操作人记为指定成员
uv run python tools/import_sqlite.py --sqlite 旧库.db --as-user 张三
```

- 保留原自增 id，项目 / 工作项 / 附件 / 日志的外键关系原样迁移
- 幂等：目标库中已存在的 id 自动跳过，可重复执行
- 附件文件会复制到本机附件目录并重写路径，文件缺失则仅迁移记录

> 多名成员各自迁移时，建议仅由一人导入项目与工作项数据，避免重复。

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

1. **递增版本号**（多处保持一致）：`app/version.py` 的 `APP_VERSION`、`pyproject.toml`、`installer/setup.iss` 的 `MyAppVersion`、`scripts/build_macos.sh` 的 `VERSION`
2. **构建安装包**：
   - Windows：`uv run pyinstaller ache-manager.spec` → `ISCC.exe installer\setup.iss`
   - macOS：`bash scripts/build_macos.sh`
3. **发布 GitHub Release**：tag 填 `v2.x.y`（与版本号一致），正文写更新日志（会展示在更新对话框中），附件上传 `installer/Output/AcheManager-Setup-2.x.y.exe`（macOS 附 dmg）

> 首次使用前，需将 `app/version.py` 中的 `GITHUB_REPO` 占位符替换为真实仓库（`owner/repo`）。仓库需为 public 或 Release 资产可公开下载。
> 静默升级会触发一次 UAC 提权弹窗（默认安装到 Program Files，系统行为无法避免）。

## 数据存储

| 内容 | 位置 |
|---|---|
| 业务数据 | 团队共享的 MySQL 数据库（连接信息见 `config.ini`） |
| 连接配置 | `config.ini`（开发：项目根目录；安装：exe 同级目录）；模板 `config.example.ini` 入库，实际配置不入库 |
| 本机状态 | `~/.ache-manager/local_state.json`（当前登录成员 id） |
| 附件文件 | `~/.ache-manager/attachments/`（按工作项分目录） |
| 自动备份 | `~/.ache-manager/backups/`（mysqldump 导出，保留最近 7 份） |

卸载程序不会删除以上数据。

> 注意：数据库共享，但**附件文件本体存在各成员本机**。A 添加的附件，B 的机器上没有文件本体（数据库里只有元数据）。如需全员可见附件，可将 `attachments` 目录指向共享盘（后续版本计划支持配置化）。

## 版本历史

- **2.0.0**（开发中，尚未发布）：团队协作版——存储全面切换为 MySQL（弃用 SQLite 与 Git 同步），多成员实时共享数据；工作项指派、按人过滤、操作人追溯；团队管理模块（成员分角色，内置管理员 + 自定义角色，仅管理员可管理成员与角色）；登录鉴权改为**用户名 + 密码**（pbkdf2 加盐哈希，登录用户名全库唯一，首次登录设密 / 改密 / 管理员重置密码）；项目按成员授权可见，看板 / 列表 / 仪表盘 / 每日进度 / 到期提醒全部按授权过滤，管理员在项目对话框中分配项目成员；升级时既有成员默认分配到既有项目，数据平滑过渡；数据库连接改由 `config.ini` 维护（**移除软件内配库界面与首次启动配库引导**），全新数据库首次启动按 `[bootstrap]` 段自动创建管理员并强制首次改密；提供旧 SQLite 数据迁移工具 `tools/import_sqlite.py`；**权限内核与鉴权加固**（原规划的 2.0.1 阶段，已定不单独占版本号而并入本版本）——新增 `permissions.py`（21 个权限点，代码为唯一来源，含 `platform_only` 标记）与 `auth.py`（`AuthContext` / `require()` / 可见性解析），全部写操作在 service 层校验权限点与项目归属，界面隐藏按钮不再是唯一防线；补齐三个安全缺口（项目增删改无鉴权、工作项操作不校验项目归属、可见性缓存不随授权变更重算）。**行为收紧**：普通成员不再能删除项目、不再能分配项目成员，对未参与的项目连改名与查看都被拒，也不再能操作未授权项目的工作项（新建项目、编辑自己参与的项目照常可用）
- **1.3.0**：新增软件自动更新（GitHub Releases 检查 + 静默下载升级）、每日进度时间轴展示工作项开始/结束时间
- **1.2.0**：新增 Git 多端同步（同步管理页、JSON 快照合并导入）
- **1.1.0**：界面全面重构与暗色主题适配、卡片式项目管理、活动时间轴、Inno Setup 安装程序
- **1.0.0**：首个可用版本（看板 / 列表 / 仪表盘 / 备份 / 提醒）
