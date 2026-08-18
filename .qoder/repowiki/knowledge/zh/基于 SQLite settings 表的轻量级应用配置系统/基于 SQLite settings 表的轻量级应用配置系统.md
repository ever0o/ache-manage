---
kind: configuration_system
name: 基于 SQLite settings 表的轻量级应用配置系统
category: configuration_system
scope:
    - '**'
source_files:
    - app/database.py
    - app/repository.py
    - app/theme.py
    - main.py
---

## 1. 采用的方案

Ache-Manager 没有使用独立的配置文件（如 YAML/TOML/JSON）或环境变量来管理运行时配置，而是将全部应用设置持久化到内置的 **SQLite 数据库**中，通过 `settings` 表以 key-value 形式存储。该设计把“配置”与“业务数据”统一放在同一份本地数据库中，由 `app/database.py` 负责建库、迁移和连接管理，`app/repository.py` 暴露统一的 `get_setting` / `set_setting` 接口。

## 2. 关键文件

- `app/database.py`：定义数据库路径 `APP_DIR = Path.home() / ".ache-manager"`、默认数据库 `ache.db`、schema 版本 `SCHEMA_VERSION = 1` 以及包含 `settings` 表的迁移脚本；提供 `init()` / `get_conn()` / `_migrate()`。
- `app/repository.py`：实现 `get_setting(key, default="")` 与 `set_setting(key, value)`，封装对 `settings` 表的读取与写入（使用 `INSERT ... ON CONFLICT(key) DO UPDATE SET value=excluded.value` 实现 upsert）。
- `main.py`：启动入口，调用 `database.init()`、`apply_theme(repository.get_setting("theme", "light"))`，并检查 `repository.get_user()` 决定是否运行首次用户向导。
- `app/theme.py`：主题加载器，根据 `repository.get_setting("theme", "light")` 返回的值选择 `ui/styles.qss` 或 `ui/styles_dark.qss`。
- `pyproject.toml`：仅声明项目元信息与依赖，不包含任何应用级配置项。

## 3. 架构与约定

- **单一持久化源**：所有可变的运行时配置（当前已知为 `theme`）都存储在 SQLite 的 `settings` 表中，键名为字符串（如 `"theme"`），值为字符串。
- **默认值策略**：读取配置时通过 `get_setting(key, default)` 的第二个参数提供默认值；例如 `main.py` 中以 `"light"` 作为 theme 的默认值，`UserDialog` 等 UI 组件也通过相同方式获取默认行为。
- **无外部配置文件**：仓库中没有 `config/`、`.env`、`*.yaml`、`*.toml` 等配置文件；`pyproject.toml` 仅用于构建与测试工具配置，不被应用运行时读取。
- **无环境变量注入**：代码未出现 `os.environ`、`python-dotenv`、`pydantic-settings` 等模式；所有配置均通过 `repository.get_setting` 访问。
- **Schema 迁移驱动**：新增配置键不需要修改代码结构，只需在业务层调用 `set_setting` 写入即可；数据库 schema 通过 `MIGRATIONS` 字典集中管理。
- **资源路径解析**：主题样式表路径通过 `resource_path`（由 PyInstaller 打包后正确解析）定位，而非硬编码绝对路径。

## 4. 约定与约束

- 配置键是纯字符串，目前唯一使用的键是 `"theme"`，取值限定为 `"light"` 或 `"dark"`（由 `theme.THEMES` 字典白名单控制，未知值回退到 `"light"`）。
- 配置值统一为字符串类型；如需扩展布尔、数字等类型，需在读写层自行序列化/反序列化。
- 数据库文件位于用户主目录下的 `.ache-manager/ache.db`，随用户账户隔离；备份模块会针对该目录进行自动备份。
- 新增配置项应遵循现有模式：通过 `repository.set_setting(key, value)` 写入，并通过 `repository.get_setting(key, default)` 读取，避免绕过 repository 直接操作数据库。
- 由于配置与业务数据同库存储，删除数据库即丢失所有用户设置；这既是约束也是设计取舍——简化了部署与同步复杂度。