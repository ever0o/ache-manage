# API 参考

<cite>
**本文引用的文件**
- [main.py](file://main.py)
- [app/__init__.py](file://app/__init__.py)
- [app/models.py](file://app/models.py)
- [app/database.py](file://app/database.py)
- [app/repository.py](file://app/repository.py)
- [app/services.py](file://app/services.py)
- [app/attachments.py](file://app/attachments.py)
- [tests/test_services.py](file://tests/test_services.py)
- [tests/conftest.py](file://tests/conftest.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能注意事项](#性能注意事项)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录：函数签名与使用示例](#附录函数签名与使用示例)

## 简介
本 API 参考面向 Ache-Manager 的开发者，覆盖数据访问层（Repository）、业务逻辑层（Services）、数据模型（Models）以及附件管理（Attachments）。文档提供完整的公共接口说明、参数与返回值类型、错误码与异常处理、查询条件构建与统计接口，并附带时序图、类图和流程图帮助理解。

## 项目结构
Ache-Manager 采用分层架构：
- 入口与初始化：main.py
- 应用包工具：app/__init__.py（资源路径解析）
- 数据模型：app/models.py（User、Project、WorkItem、Attachment 及状态常量）
- 数据库连接与迁移：app/database.py
- 数据访问层（Repository）：app/repository.py（CRUD、查询过滤、统计、同步导出导入）
- 业务逻辑层（Services）：app/services.py（状态流转、规则校验、活动日志记录）
- 附件管理：app/attachments.py（文件复制、打开、清理）
- 测试：tests/*（验证业务规则、统计口径、查询过滤等）

```mermaid
graph TB
main["main.py"] --> db_init["database.init()"]
main --> repo_get_setting["repository.get_setting()"]
main --> ui_main_window["ui.MainWindow"]
subgraph "应用模块"
models["models.py"]
database["database.py"]
repository["repository.py"]
services["services.py"]
attachments["attachments.py"]
end
main --> services
main --> repository
services --> repository
services --> attachments
repository --> database
repository --> models
attachments --> repository
attachments --> models
```

图表来源
- [main.py:18-38](file://main.py#L18-L38)
- [app/database.py:73-85](file://app/database.py#L73-L85)
- [app/repository.py:10-12](file://app/repository.py#L10-L12)
- [app/services.py:8-13](file://app/services.py#L8-L13)
- [app/attachments.py:9-10](file://app/attachments.py#L9-L10)

章节来源
- [main.py:18-38](file://main.py#L18-L38)
- [app/__init__.py:6-18](file://app/__init__.py#L6-L18)

## 核心组件
- 数据模型（Models）
  - User、Project、WorkItem、Attachment 四个核心实体，提供 from_row 构造方法；WorkItem 提供 is_completed、is_overdue 属性。
  - 状态与优先级常量：TYPE_LABELS、PRIORITY_LABELS、STATUS_LABELS、TYPE_STATUSES、DEFAULT_STATUS、COMPLETED_STATUSES、DOING_STATUSES、BOARD_COLUMNS、STATUS_TO_COLUMN。
- 数据库（Database）
  - SQLite 连接管理、外键启用、schema 版本与迁移脚本执行。
- 数据访问层（Repository）
  - 用户、项目、工作项、附件、设置的全量 CRUD。
  - 工作项查询过滤：project_id、types、priority、keyword、only_open，支持按更新时间或截止日期+优先级排序。
  - 统计接口：项目状态计数、每日完成数、区间完成数、仪表盘统计。
  - 全量导出/合并导入：用于 Git 多端同步。
- 业务逻辑层（Services）
  - 项目创建/更新/删除（含级联清理附件）。
  - 工作项创建/更新/删除，包含标题、描述、优先级、截止日期、状态变更。
  - 状态流转校验：基于 TYPE_STATUSES 的合法转移，维护 finished_at，自动记录 activity_log（started/completed/reopened/updated）。
  - 看板列拖拽：按列映射目标状态，禁止需求/任务进入“已关闭”列。
- 附件管理（Attachments）
  - 文件复制到独立目录、同名冲突自动加序号、删除文件与记录、系统默认程序打开。

章节来源
- [app/models.py:68-157](file://app/models.py#L68-L157)
- [app/database.py:73-120](file://app/database.py#L73-L120)
- [app/repository.py:25-427](file://app/repository.py#L25-L427)
- [app/services.py:16-137](file://app/services.py#L16-L137)
- [app/attachments.py:15-59](file://app/attachments.py#L15-L59)

## 架构总览
```mermaid
sequenceDiagram
participant UI as "界面层"
participant SVC as "业务层(services)"
participant REPO as "数据访问层(repository)"
participant DB as "数据库(database)"
participant ATT as "附件(attachments)"
UI->>SVC : 调用 create_work_item(...)
SVC->>REPO : create_work_item(...)
REPO->>DB : INSERT work_items
DB-->>REPO : 返回新ID
REPO-->>SVC : WorkItem
SVC->>REPO : log_activity(project_id, item_id, "created")
SVC-->>UI : 返回 WorkItem
UI->>SVC : 调用 change_status(item_id, new_status)
SVC->>REPO : get_work_item(item_id)
REPO->>DB : SELECT work_items
DB-->>REPO : WorkItem
REPO-->>SVC : WorkItem
SVC->>SVC : 校验状态流转(TYPE_STATUSES)
alt 进入完成态
SVC->>REPO : set_status(..., finished_at=now)
else 从完成态退回
SVC->>REPO : set_status(..., finished_at=None)
end
SVC->>REPO : log_activity(..., action in {started, completed, reopened, updated})
SVC-->>UI : 返回最新 WorkItem
```

图表来源
- [app/services.py:50-115](file://app/services.py#L50-L115)
- [app/repository.py:154-199](file://app/repository.py#L154-L199)
- [app/repository.py:211-219](file://app/repository.py#L211-L219)

## 详细组件分析

### 数据模型（Models）
- User
  - 字段：id、name、title、avatar_path、created_at
  - 方法：from_row(row) -> User
- Project
  - 字段：id、name、description、created_at、updated_at
  - 方法：from_row(row) -> Project
- WorkItem
  - 字段：id、project_id、type、title、description、status、priority、deadline、created_at、updated_at、finished_at、project_name、attachment_count
  - 方法：from_row(row) -> WorkItem
  - 属性：
    - is_completed: bool（状态在 COMPLETED_STATUSES 中）
    - is_overdue: bool（有截止日期且未完成且早于今天）
- Attachment
  - 字段：id、work_item_id、file_name、saved_path、file_size、created_at
  - 方法：from_row(row) -> Attachment

```mermaid
classDiagram
class User {
+int id
+string name
+string title
+string avatar_path
+string created_at
+from_row(row) User
}
class Project {
+int id
+string name
+string description
+string created_at
+string updated_at
+from_row(row) Project
}
class WorkItem {
+int id
+int project_id
+string type
+string title
+string description
+string status
+string priority
+string deadline
+string created_at
+string updated_at
+string finished_at
+string project_name
+int attachment_count
+from_row(row) WorkItem
+is_completed bool
+is_overdue bool
}
class Attachment {
+int id
+int work_item_id
+string file_name
+string saved_path
+int file_size
+string created_at
+from_row(row) Attachment
}
WorkItem --> Project : "关联 project_id"
Attachment --> WorkItem : "关联 work_item_id"
```

图表来源
- [app/models.py:68-157](file://app/models.py#L68-L157)

章节来源
- [app/models.py:68-157](file://app/models.py#L68-L157)

### 数据访问层（Repository）API
- 用户
  - get_user() -> Optional[User]
  - create_user(name, title="", avatar_path="") -> User
  - update_user(user_id, name, title, avatar_path) -> None
- 项目
  - list_projects() -> list[Project]
  - get_project(project_id) -> Optional[Project]
  - count_work_items(project_id) -> int
  - create_project(name, description="") -> Project
  - update_project(project_id, name, description) -> None
  - delete_project(project_id) -> None
- 工作项
  - list_work_items(project_id=None, types=None, priority=None, keyword=None, only_open=False, order="updated") -> list[WorkItem]
  - get_work_item(item_id) -> Optional[WorkItem]
  - create_work_item(project_id, type_, title, description="", status="todo", priority="medium", deadline=None) -> WorkItem
  - update_work_item_fields(item_id, **fields) -> None
  - set_status(item_id, status, finished_at) -> None
  - delete_work_item(item_id) -> None
- 操作日志
  - log_activity(project_id, work_item_id, action, occurred_on=None) -> None
  - activity_items_on(day, action) -> list[WorkItem]
  - activity_entries_on(day) -> list
  - activity_entries_between(start_day, end_day, action=None) -> list
- 统计
  - project_status_counts() -> dict
  - daily_completed_counts(since_day) -> dict[str, int]
  - count_completed_between(start_day, end_day) -> int
  - dashboard_stats() -> dict
- 附件
  - list_attachments(work_item_id) -> list[Attachment]
  - add_attachment(work_item_id, file_name, saved_path, file_size) -> Attachment
  - delete_attachment_row(attachment_id) -> None
- 设置
  - get_setting(key, default="") -> str
  - set_setting(key, value) -> None
- 同步导出/导入
  - export_table(table) -> list[dict]
  - import_table_merged(table, rows) -> tuple[int, int]

查询条件构建
- _build_filter(project_id, types, priority, keyword, only_open) 生成 WHERE 子句与参数列表，支持 IN、LIKE、NOT IN 组合。
- list_work_items 支持两种排序：
  - order="updated"：按更新时间倒序
  - order="deadline"：按截止日期升序（空截止优先），再按优先级等级，最后更新时间倒序

统计口径
- 完成状态集合：COMPLETED_STATUSES = {"done", "resolved", "closed"}
- 进行中状态集合：DOING_STATUSES = {"doing", "fixing"}

章节来源
- [app/repository.py:25-427](file://app/repository.py#L25-L427)

### 业务逻辑层（Services）API
- 项目
  - create_project(name, description="") -> Project（名称非空校验）
  - update_project(project_id, name, description) -> None（名称非空校验）
  - delete_project(project_id) -> None（先清理附件文件，再删除项目）
- 工作项
  - create_work_item(project_id, type_, title, description="", status=None, priority="medium", deadline=None) -> WorkItem
    - 校验：标题非空、类型合法、状态与类型匹配（默认状态来自 DEFAULT_STATUS）
    - 创建后记录 activity_log("created")
  - update_work_item(item_id, title, description, priority, deadline, status) -> WorkItem
    - 校验：标题非空、工作项存在
    - 更新基础字段；若状态变化则调用 change_status
    - 记录 activity_log("updated")
  - change_status(item_id, new_status) -> WorkItem
    - 校验：工作项存在、状态在 TYPE_STATUSES[type_] 中
    - 维护 finished_at：进入完成态写入当前时间，从完成态退回清空
    - 自动记录 activity_log：started/completed/reopened/updated
  - move_item_to_column(item_id, column_key) -> WorkItem
    - 根据列映射确定目标状态；需求/任务禁止进入“已关闭”列
    - 若目标状态等于当前状态直接返回，否则调用 change_status
  - delete_work_item(item_id) -> None（清理附件文件后删除）
- 业务错误
  - BusinessError(ValueError)：非法状态流转、未知类型、标题为空等

```mermaid
flowchart TD
Start(["开始"]) --> ValidateTitle["校验标题非空"]
ValidateTitle --> TitleOK{"标题有效?"}
TitleOK --> |否| RaiseErr["抛出 BusinessError('标题不能为空')"]
TitleOK --> |是| CheckType["校验类型合法"]
CheckType --> TypeOK{"类型合法?"}
TypeOK --> |否| RaiseTypeErr["抛出 BusinessError('未知的工作项类型')"]
TypeOK --> |是| SetStatus["设置默认状态或校验传入状态"]
SetStatus --> StatusOK{"状态与类型匹配?"}
StatusOK --> |否| RaiseStatusErr["抛出 BusinessError('状态与类型不匹配')"]
StatusOK --> |是| CreateItem["创建工作项"]
CreateItem --> LogCreated["记录 activity_log('created')"]
LogCreated --> End(["结束"])
```

图表来源
- [app/services.py:50-65](file://app/services.py#L50-L65)

章节来源
- [app/services.py:16-137](file://app/services.py#L16-L137)

### 附件管理（Attachments）API
- add_attachment(work_item_id, src_path) -> Attachment
  - 复制文件到 app_dir/attachments/work_item_id 目录，同名自动加序号，写入数据库
- remove_attachment(att) -> None
  - 删除物理文件（忽略不存在）并删除数据库记录
- open_attachment(att) -> bool
  - 使用系统默认程序打开文件（Windows 下 os.startfile）
- cleanup_item_files(work_item_id) -> None
  - 删除工作项对应附件目录

章节来源
- [app/attachments.py:15-59](file://app/attachments.py#L15-L59)

### 数据库（Database）API
- init(db_path=None) -> sqlite3.Connection
  - 创建/切换连接，启用外键，执行迁移
- get_conn() -> sqlite3.Connection
- db_path() -> Path | None
- close() -> None
- 迁移脚本 MIGRATIONS：users、projects、work_items、activity_log、attachments、settings 表结构与索引

章节来源
- [app/database.py:73-120](file://app/database.py#L73-L120)

## 依赖关系分析
- Services 依赖 Repository 与 Attachments，封装业务规则与状态机。
- Repository 依赖 Database 与 Models，负责 SQL 与对象映射。
- Attachments 依赖 Repository 与 Models，负责文件与记录的协调。
- main.py 作为入口，初始化数据库、主题、首次用户向导，并启动主窗口。

```mermaid
graph LR
main["main.py"] --> svc["services.py"]
main --> repo["repository.py"]
svc --> repo
svc --> att["attachments.py"]
repo --> db["database.py"]
repo --> mod["models.py"]
att --> repo
att --> mod
```

图表来源
- [main.py:18-38](file://main.py#L18-L38)
- [app/services.py:8-13](file://app/services.py#L8-L13)
- [app/repository.py:9-12](file://app/repository.py#L9-L12)
- [app/attachments.py:9-10](file://app/attachments.py#L9-L10)

章节来源
- [main.py:18-38](file://main.py#L18-L38)
- [app/services.py:8-13](file://app/services.py#L8-L13)
- [app/repository.py:9-12](file://app/repository.py#L9-L12)
- [app/attachments.py:9-10](file://app/attachments.py#L9-L10)

## 性能注意事项
- 查询优化
  - list_work_items 使用预定义 JOIN 与动态 WHERE，避免 N+1；order="deadline" 使用 CASE 表达式进行优先级排序。
  - 索引：work_items.project_id、activity_log.occurred_on、attachments.work_item_id。
- 批量操作
  - 删除项目时先遍历其工作项清理附件文件，注意大数据量时的 I/O 开销；可考虑异步或批处理策略。
- 统计查询
  - dashboard_stats 与 daily_completed_counts 使用聚合与 DISTINCT，确保日期范围合理以避免全表扫描。
- 事务与提交
  - Repository 在每个写操作后显式 commit，保证一致性但可能影响批量写入性能；必要时可在上层合并多次写入。

## 故障排查指南
- 常见异常与原因
  - BusinessError("项目名不能为空")：create/update_project 时 name 为空或仅空白字符。
  - BusinessError("标题不能为空")：create/update_work_item 时 title 为空或仅空白字符。
  - BusinessError("未知的工作项类型: ...")：传入 type_ 不在 TYPE_STATUSES。
  - BusinessError("状态与类型不匹配")：传入 status 不在 TYPE_STATUSES[type_]。
  - BusinessError("工作项不存在")：update/change/move/delete 时 item_id 不存在。
  - BusinessError("非法状态流转")：new_status 不在 TYPE_STATUSES[item.type]。
  - BusinessError("该类型工作项不允许拖入此列")：move_item_to_column 目标列为 closed 且类型为 requirement/task。
  - FileNotFoundError("文件不存在: ...")：add_attachment 源文件不存在。
  - ValueError("不支持的同步表: ...")：export_table 传入未支持的表名。
- 排查步骤
  - 确认传入参数是否符合约束（类型、状态、必填字段）。
  - 检查数据库是否存在对应记录（get_* 返回 None 的情况）。
  - 核对状态机：TYPE_STATUSES 与 BOARD_COLUMNS 映射是否满足业务规则。
  - 检查附件路径与权限，确保文件可复制与打开。
  - 查看 activity_log 记录，确认状态流转与动作是否符合预期。

章节来源
- [app/services.py:16-137](file://app/services.py#L16-L137)
- [app/attachments.py:21-59](file://app/attachments.py#L21-L59)
- [app/repository.py:382-388](file://app/repository.py#L382-L388)

## 结论
Ache-Manager 通过清晰的分层设计将数据访问、业务规则与附件管理解耦，提供了完善的 CRUD、查询过滤、统计与同步能力。Services 层的状态机与规则校验保证了数据一致性与业务正确性。开发者可基于本参考快速集成与扩展功能，遵循错误处理与性能建议以获得稳定高效的实现。

## 附录：函数签名与使用示例

### 数据访问层（Repository）
- 用户
  - get_user() -> Optional[User]
  - create_user(name: str, title: str = "", avatar_path: str = "") -> User
  - update_user(user_id: int, name: str, title: str, avatar_path: str) -> None
- 项目
  - list_projects() -> list[Project]
  - get_project(project_id: int) -> Optional[Project]
  - count_work_items(project_id: int) -> int
  - create_project(name: str, description: str = "") -> Project
  - update_project(project_id: int, name: str, description: str) -> None
  - delete_project(project_id: int) -> None
- 工作项
  - list_work_items(project_id=None, types=None, priority=None, keyword=None, only_open=False, order="updated") -> list[WorkItem]
  - get_work_item(item_id: int) -> Optional[WorkItem]
  - create_work_item(project_id: int, type_: str, title: str, description: str = "", status: str = "todo", priority: str = "medium", deadline: Optional[str] = None) -> WorkItem
  - update_work_item_fields(item_id: int, **fields) -> None
  - set_status(item_id: int, status: str, finished_at: Optional[str]) -> None
  - delete_work_item(item_id: int) -> None
- 操作日志
  - log_activity(project_id: int, work_item_id: int, action: str, occurred_on: Optional[str] = None) -> None
  - activity_items_on(day: str, action: str) -> list[WorkItem]
  - activity_entries_on(day: str) -> list
  - activity_entries_between(start_day: str, end_day: str, action: Optional[str] = None) -> list
- 统计
  - project_status_counts() -> dict
  - daily_completed_counts(since_day: str) -> dict[str, int]
  - count_completed_between(start_day: str, end_day: str) -> int
  - dashboard_stats() -> dict
- 附件
  - list_attachments(work_item_id: int) -> list[Attachment]
  - add_attachment(work_item_id: int, file_name: str, saved_path: str, file_size: int) -> Attachment
  - delete_attachment_row(attachment_id: int) -> None
- 设置
  - get_setting(key: str, default: str = "") -> str
  - set_setting(key: str, value: str) -> None
- 同步导出/导入
  - export_table(table: str) -> list[dict]
  - import_table_merged(table: str, rows: list[dict]) -> tuple[int, int]

使用示例（概念性）
- 创建工作项并设置截止日期与优先级：
  - 调用 create_work_item(project_id, "task", "新功能", priority="urgent", deadline="2025-01-01")
- 按类型与关键字筛选：
  - list_work_items(types=["bug"], keyword="登录失败")
- 获取仪表盘统计：
  - dashboard_stats() 返回项目数、进行中数量、本周完成数、超期数

章节来源
- [app/repository.py:25-427](file://app/repository.py#L25-L427)

### 业务逻辑层（Services）
- create_project(name: str, description: str = "") -> Project
- update_project(project_id: int, name: str, description: str) -> None
- delete_project(project_id: int) -> None
- create_work_item(project_id: int, type_: str, title: str, description: str = "", status: Optional[str] = None, priority: str = "medium", deadline: Optional[str] = None) -> WorkItem
- update_work_item(item_id: int, title: str, description: str, priority: str, deadline: Optional[str], status: str) -> WorkItem
- change_status(item_id: int, new_status: str) -> WorkItem
- move_item_to_column(item_id: int, column_key: str) -> WorkItem
- delete_work_item(item_id: int) -> None

使用示例（概念性）
- 创建任务并进入进行中：
  - item = create_work_item(project_id, "task", "实现登录")
  - change_status(item.id, "doing")
- 看板拖拽：
  - move_item_to_column(item.id, "done")

章节来源
- [app/services.py:26-137](file://app/services.py#L26-L137)

### 数据模型（Models）
- User(id, name, title, avatar_path, created_at)
- Project(id, name, description, created_at, updated_at)
- WorkItem(id, project_id, type, title, description, status, priority, deadline, created_at, updated_at, finished_at, project_name="", attachment_count=0)
  - is_completed: bool
  - is_overdue: bool
- Attachment(id, work_item_id, file_name, saved_path, file_size, created_at)

使用示例（概念性）
- 判断工作项是否超期：
  - if work_item.is_overdue: 标记为超期

章节来源
- [app/models.py:68-157](file://app/models.py#L68-L157)

### 附件管理（Attachments）
- add_attachment(work_item_id: int, src_path: str | Path) -> Attachment
- remove_attachment(att: Attachment) -> None
- open_attachment(att: Attachment) -> bool
- cleanup_item_files(work_item_id: int) -> None

使用示例（概念性）
- 添加附件：
  - add_attachment(item.id, "/path/to/file.pdf")
- 删除附件：
  - remove_attachment(attachment)

章节来源
- [app/attachments.py:15-59](file://app/attachments.py#L15-L59)

### 数据库（Database）
- init(db_path=None) -> sqlite3.Connection
- get_conn() -> sqlite3.Connection
- db_path() -> Path | None
- close() -> None

使用示例（概念性）
- 初始化数据库：
  - database.init()
- 获取连接：
  - conn = database.get_conn()

章节来源
- [app/database.py:73-120](file://app/database.py#L73-L120)

### 错误码与异常处理指南
- BusinessError
  - 触发场景：项目名称为空、标题为空、未知类型、状态与类型不匹配、工作项不存在、非法状态流转、不允许拖入列。
  - 处理建议：捕获 BusinessError 并向用户提示具体原因；在单元测试中验证异常分支。
- FileNotFoundError
  - 触发场景：附件源文件不存在。
  - 处理建议：检查路径与权限，提示用户选择有效文件。
- ValueError
  - 触发场景：同步导出表名不支持。
  - 处理建议：仅允许 SYNC_TABLES 中的表名。

章节来源
- [app/services.py:16-137](file://app/services.py#L16-L137)
- [app/attachments.py:21-59](file://app/attachments.py#L21-L59)
- [app/repository.py:382-388](file://app/repository.py#L382-L388)