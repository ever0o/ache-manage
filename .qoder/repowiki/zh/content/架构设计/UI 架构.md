# UI 架构

<cite>
**本文引用的文件**
- [main.py](file://main.py)
- [app/ui/main_window.py](file://app/ui/main_window.py)
- [app/theme.py](file://app/theme.py)
- [app/ui/board_view.py](file://app/ui/board_view.py)
- [app/ui/list_view.py](file://app/ui/list_view.py)
- [app/ui/dashboard_view.py](file://app/ui/dashboard_view.py)
- [app/ui/projects_view.py](file://app/ui/projects_view.py)
- [app/ui/daily_view.py](file://app/ui/daily_view.py)
- [app/ui/sync_view.py](file://app/ui/sync_view.py)
- [app/models.py](file://app/models.py)
- [app/ui/styles.qss](file://app/ui/styles.qss)
- [app/ui/heatmap_widget.py](file://app/ui/heatmap_widget.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能考量](#性能考量)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录](#附录)

## 简介
本文件系统化梳理 Ache-Manager 的 UI 架构，聚焦基于 PySide6 的 GUI 设计、主窗口布局与导航、视图职责划分、信号槽通信、事件处理流程、主题与样式管理、视图模式切换机制、可复用性与扩展点，以及开发最佳实践与性能优化建议。目标是帮助开发者快速理解并在此基础上进行界面扩展和功能定制。

## 项目结构
UI 层位于 app/ui 目录下，采用“按功能视图拆分”的组织方式：每个主要页面或交互区域对应一个独立的 QWidget 子类；主窗口负责组合、导航与全局状态；主题系统独立于视图，通过 QSS 文件集中管理外观。

```mermaid
graph TB
main["main.py<br/>程序入口"] --> mw["MainWindow<br/>主窗口"]
mw --> nav["左侧导航 QListWidget"]
mw --> stack["QStackedWidget<br/>多视图容器"]
stack --> dash["DashboardView<br/>仪表盘"]
stack --> daily["DailyView<br/>每日进度"]
stack --> projects["ProjectsView<br/>项目管理"]
stack --> sync["SyncView<br/>同步管理"]
mw --> project_page["项目页容器<br/>顶部工具栏 + 内容区"]
project_page --> content_stack["QStackedWidget<br/>看板/列表切换"]
content_stack --> board["BoardView<br/>泳道看板"]
content_stack --> listv["ListView<br/>表格列表"]
mw --> theme_btn["主题切换按钮"]
theme_btn --> theme_mod["theme.py<br/>apply_theme()"]
theme_mod --> qss_light["styles.qss"]
theme_mod --> qss_dark["styles_dark.qss"]
```

图表来源
- [main.py:18-38](file://main.py#L18-L38)
- [app/ui/main_window.py:146-204](file://app/ui/main_window.py#L146-L204)
- [app/theme.py:9-22](file://app/theme.py#L9-L22)

章节来源
- [main.py:18-38](file://main.py#L18-L38)
- [app/ui/main_window.py:146-204](file://app/ui/main_window.py#L146-L204)
- [app/theme.py:9-22](file://app/theme.py#L9-L22)

## 核心组件
- 主窗口 MainWindow：组织左侧导航与右侧多视图，维护当前导航项、项目选择、筛选条件、视图模式（看板/列表），统一刷新数据，连接各子视图的信号到业务逻辑。
- 仪表盘 DashboardView：展示用户信息、统计概览、跨项目未完成工作项清单、完成热力图。
- 每日进度 DailyView：支持时间范围与动作筛选，统计卡片与按天聚合的活动时间轴。
- 项目管理 ProjectsView：项目卡片网格，显示统计与完成进度，支持选中、打开看板、编辑与删除。
- 看板 BoardView：泳道看板，列=状态，行=泳道分组（类型/优先级/全部），卡片支持拖拽变更状态、双击编辑、右键菜单。
- 列表 ListView：以表格形式展示当前项目的工作项，支持排序、双击编辑、右键菜单。
- 同步管理 SyncView：配置 Git 同步仓库、执行初始化/拉取/推送/导出/导入，输出运行日志。
- 主题系统 theme.py：加载亮色/暗色 QSS 样式表并应用到 QApplication。
- 模型 models.py：定义常量（类型、优先级、状态、看板列映射）与数据类（User、Project、WorkItem、Attachment）。

章节来源
- [app/ui/main_window.py:33-68](file://app/ui/main_window.py#L33-L68)
- [app/ui/dashboard_view.py:46-131](file://app/ui/dashboard_view.py#L46-L131)
- [app/ui/daily_view.py:140-206](file://app/ui/daily_view.py#L140-L206)
- [app/ui/projects_view.py:102-150](file://app/ui/projects_view.py#L102-L150)
- [app/ui/board_view.py:199-232](file://app/ui/board_view.py#L199-L232)
- [app/ui/list_view.py:21-45](file://app/ui/list_view.py#L21-L45)
- [app/ui/sync_view.py:14-42](file://app/ui/sync_view.py#L14-L42)
- [app/theme.py:9-22](file://app/theme.py#L9-L22)
- [app/models.py:8-63](file://app/models.py#L8-L63)

## 架构总览
整体采用“主窗口协调 + 视图解耦 + 信号槽通信”的分层架构：
- 主窗口作为编排者，持有导航状态、项目上下文、筛选条件，调用 repository/services 获取数据并下发给视图。
- 视图仅关注自身数据的渲染与用户交互，通过自定义 Signal 将操作上报给主窗口。
- 主题系统通过 QSS 统一管理外观，主窗口提供切换入口。
- 定时任务（提醒、备份）由主窗口驱动，使用 QTimer 触发。

```mermaid
sequenceDiagram
participant App as "QApplication"
participant MW as "MainWindow"
participant Nav as "导航 QListWidget"
participant Stack as "QStackedWidget"
participant View as "具体视图(Dashboard/Daily/Projects/Sync)"
participant Repo as "repository/services"
App->>MW : 启动并 show()
Nav->>MW : currentRowChanged(row)
MW->>MW : navigate(nav)
MW->>Stack : setCurrentIndex(index)
MW->>View : set_data()/refresh_current()
View-->>MW : edit_requested / delete_requested / item_moved
MW->>Repo : 更新/删除/移动工作项
Repo-->>MW : 成功/异常
MW-->>View : refresh_current()
```

图表来源
- [app/ui/main_window.py:245-283](file://app/ui/main_window.py#L245-L283)
- [app/ui/main_window.py:351-395](file://app/ui/main_window.py#L351-L395)
- [app/ui/board_view.py:297-305](file://app/ui/board_view.py#L297-L305)

章节来源
- [app/ui/main_window.py:245-283](file://app/ui/main_window.py#L245-L283)
- [app/ui/main_window.py:351-395](file://app/ui/main_window.py#L351-L395)
- [app/ui/board_view.py:297-305](file://app/ui/board_view.py#L297-L305)

## 详细组件分析

### 主窗口 MainWindow：布局管理与导航控制
- 布局结构：左侧固定宽度导航栏（QListWidget），右侧为 QStackedWidget 承载多个页面；项目页内部再嵌套顶部工具栏与内容区（看板/列表切换）。
- 导航控制：navigate() 根据字符串或项目 ID 切换页面，并同步左侧导航高亮；当进入项目页时，同时设置内容区看板/列表视图索引。
- 刷新策略：refresh_current() 根据当前导航项决定刷新哪个视图；项目页会读取筛选条件（类型、优先级、关键词）后调用 repository.list_work_items，并将结果下发给看板与列表。
- 事件处理：
  - 导航点击 -> _on_nav_changed -> navigate()
  - 项目下拉框变化 -> _on_project_combo_changed -> navigate(project_id)
  - 视图模式切换 -> _on_view_mode_changed -> 切换内容区索引或自动进入首个项目
  - 筛选变化 -> _on_filter_changed -> 更新过滤状态并刷新
  - 看板拖放 -> _on_item_moved -> services.change_status()
  - 编辑/删除 -> 弹出对话框或确认框，调用 services.update/delete，成功后刷新
- 主题切换：_toggle_theme() 读取当前主题，写入设置，调用 apply_theme() 并更新按钮文案。
- 托盘与提醒：构建系统托盘菜单，定时检查到期/超期工作项并通过托盘通知。

```mermaid
flowchart TD
Start(["用户操作"]) --> NavClick{"导航点击?"}
NavClick --> |是| Navigate["navigate(nav)"]
NavClick --> |否| ProjectBar{"项目工具栏操作?"}
ProjectBar --> |视图切换| SwitchView["_on_view_mode_changed()"]
ProjectBar --> |筛选变化| FilterChange["_on_filter_changed()"]
Navigate --> Refresh["refresh_current()"]
SwitchView --> Refresh
FilterChange --> Refresh
Refresh --> UpdateViews["更新看板/列表数据"]
UpdateViews --> End(["完成"])
```

图表来源
- [app/ui/main_window.py:245-283](file://app/ui/main_window.py#L245-L283)
- [app/ui/main_window.py:361-395](file://app/ui/main_window.py#L361-L395)

章节来源
- [app/ui/main_window.py:146-204](file://app/ui/main_window.py#L146-L204)
- [app/ui/main_window.py:245-283](file://app/ui/main_window.py#L245-L283)
- [app/ui/main_window.py:351-395](file://app/ui/main_window.py#L351-L395)
- [app/ui/main_window.py:523-532](file://app/ui/main_window.py#L523-L532)

### 看板视图 BoardView：泳道与拖拽
- 数据结构：维护 items 列表与 id→item 映射；支持三种泳道分组（类型、优先级、全部）。
- 渲染：_rebuild() 清空网格，生成列头与泳道行，为每个 DropCell 添加 CardWidget；列头显示计数。
- 拖拽实现：
  - 卡片按下鼠标左键并移动超过阈值 -> 创建 QDrag，携带 item_id 的 MIME 数据。
  - 放置区 DropCell 在 dragEnterEvent 中校验 can_drop(item_id, column_key)，接受拖放并高亮。
  - dropEvent 解析 item_id 并发射 dropped(item_id, column_key)。
  - BoardView._on_dropped 计算目标状态，若有效则发射 item_moved(item_id, target_status)。
- 交互：双击卡片 -> edit_requested；右键菜单 -> edit/delete。

```mermaid
classDiagram
class BoardView {
+set_grouping(grouping)
+set_items(items)
+can_drop(item_id, column_key) bool
-_rebuild()
-_on_dropped(item_id, column_key)
<<Signal>> item_moved
<<Signal>> edit_requested
<<Signal>> delete_requested
}
class CardWidget {
-_item
-_board
-mousePressEvent()
-mouseMoveEvent()
-_start_drag()
-mouseDoubleClickEvent()
-contextMenuEvent()
}
class DropCell {
+dropped(item_id, column_key)
-dragEnterEvent()
-dragLeaveEvent()
-dragMoveEvent()
-dropEvent()
}
BoardView --> CardWidget : "创建/管理"
BoardView --> DropCell : "布局/接收拖放"
CardWidget --> BoardView : "emit edit/delete"
DropCell --> BoardView : "emit dropped"
```

图表来源
- [app/ui/board_view.py:46-129](file://app/ui/board_view.py#L46-L129)
- [app/ui/board_view.py:131-197](file://app/ui/board_view.py#L131-L197)
- [app/ui/board_view.py:199-305](file://app/ui/board_view.py#L199-L305)

章节来源
- [app/ui/board_view.py:199-305](file://app/ui/board_view.py#L199-L305)

### 列表视图 ListView：表格展示与交互
- 使用 QStandardItemModel 与 QTableView 展示工作项，启用排序、单行选择、禁止编辑。
- set_items() 将 WorkItem 转换为行数据，标注超期颜色，设置列宽。
- 交互：双击行 -> edit_requested；右键菜单 -> edit/delete。

章节来源
- [app/ui/list_view.py:21-101](file://app/ui/list_view.py#L21-L101)

### 仪表盘 DashboardView：概览与跳转
- 用户信息卡：头像、姓名、职位、起始日期；统计卡片显示项目总数、进行中、本周完成、已超期。
- 跨项目未完成清单：表格展示项目名、类型、标题、状态、优先级、截止日期；双击行 -> edit_item_requested；“打开选中项目” -> jump_project_requested。
- 热力图：HeatmapWidget 展示近 12 个月完成量。

章节来源
- [app/ui/dashboard_view.py:46-185](file://app/ui/dashboard_view.py#L46-L185)
- [app/ui/heatmap_widget.py:19-117](file://app/ui/heatmap_widget.py#L19-L117)

### 每日进度 DailyView：筛选与时间轴
- 筛选：时间范围（近7/30/90天）、动作（开始/完成/重开/更新）。
- 统计卡片：按动作计数。
- 时间轴：按天分组，每天一个节点，显示改动摘要与条目列表（限制每页最多显示条数）。

章节来源
- [app/ui/daily_view.py:140-253](file://app/ui/daily_view.py#L140-L253)

### 项目管理 ProjectsView：项目卡片与操作
- 项目卡片：名称、描述、统计（共/待办/进行中/已完成）、完成进度条、“打开看板”按钮。
- 网格布局：两列等宽，滚动区域承载卡片。
- 交互：单击选中（用于编辑/删除），双击或“打开看板” -> open_requested(project_id)。

章节来源
- [app/ui/projects_view.py:16-100](file://app/ui/projects_view.py#L16-L100)
- [app/ui/projects_view.py:102-212](file://app/ui/projects_view.py#L102-L212)

### 同步管理 SyncView：Git 同步与快照
- 配置：本地仓库目录、远程地址、分支、提交身份。
- 操作：初始化仓库、拉取并合并、提交并推送、仅导出快照、仅导入快照。
- 日志：只读文本框输出运行日志。
- 状态：显示 git 可用性、仓库初始化状态、远程配置、上次同步时间。
- 数据变更：导入导致数据变化时发射 data_changed，主窗口据此刷新。

章节来源
- [app/ui/sync_view.py:14-236](file://app/ui/sync_view.py#L14-L236)

### 主题系统与样式管理
- 主题切换：应用层提供 apply_theme(app, name)，从 THEMES 字典中选择 QSS 路径并设置到 QApplication。
- 样式文件：styles.qss（亮色）与 styles_dark.qss（暗色）集中定义控件外观、颜色、边框、圆角、字体等。
- 主窗口提供“切换暗色/亮色”按钮，保存设置并即时生效。

章节来源
- [app/theme.py:9-22](file://app/theme.py#L9-L22)
- [app/ui/main_window.py:523-532](file://app/ui/main_window.py#L523-L532)
- [app/ui/styles.qss:1-229](file://app/ui/styles.qss#L1-L229)

### 视图模式切换的实现原理
- 项目页顶部提供“看板/列表”单选按钮组（QButtonGroup），idClicked 连接到 _on_view_mode_changed。
- 若已在项目页，直接切换内容区 QStackedWidget 索引；若不在项目页，自动跳转到第一个项目并切换视图，保证切换始终生效。
- 切换后调用 refresh_current() 重新渲染数据。

章节来源
- [app/ui/main_window.py:89-108](file://app/ui/main_window.py#L89-L108)
- [app/ui/main_window.py:372-383](file://app/ui/main_window.py#L372-L383)
- [app/ui/main_window.py:245-262](file://app/ui/main_window.py#L245-L262)

### Qt 信号槽机制在组件间通信中的应用
- 视图向主窗口上报操作：edit_requested、delete_requested、item_moved、open_requested、create_requested、data_changed 等。
- 主窗口连接这些信号到业务方法，执行业务逻辑后再刷新视图，形成单向数据流。
- 示例：看板拖拽 -> DropCell.dropped -> BoardView.item_moved -> MainWindow._on_item_moved -> services.change_status -> refresh_current。

章节来源
- [app/ui/board_view.py:199-205](file://app/ui/board_view.py#L199-L205)
- [app/ui/board_view.py:297-305](file://app/ui/board_view.py#L297-L305)
- [app/ui/main_window.py:207-221](file://app/ui/main_window.py#L207-L221)
- [app/ui/main_window.py:503-508](file://app/ui/main_window.py#L503-L508)

### 事件处理流程与用户交互响应机制
- 键盘/鼠标事件在各视图中捕获并转化为高层语义操作（如双击编辑、右键删除、拖拽移动）。
- 主窗口统一处理业务错误（如 BusinessError），通过 QMessageBox 提示用户。
- 定时任务（提醒、备份）通过 QTimer 周期触发，避免阻塞 UI。

章节来源
- [app/ui/main_window.py:547-567](file://app/ui/main_window.py#L547-L567)
- [app/ui/main_window.py:478-501](file://app/ui/main_window.py#L478-L501)

### UI 组件的可复用性设计与扩展机制
- 视图组件均为独立 QWidget，职责单一，易于替换或扩展（例如新增一种视图只需继承 QWidget 并接入导航）。
- 通过信号槽解耦视图与主窗口，新增操作只需在视图定义新信号并在主窗口连接。
- 主题系统通过 QSS 集中管理样式，新增控件可通过 objectName 或类型选择器统一风格。
- 模型常量（类型、优先级、状态、看板列映射）集中在 models.py，便于统一扩展。

章节来源
- [app/models.py:8-63](file://app/models.py#L8-L63)
- [app/ui/main_window.py:207-221](file://app/ui/main_window.py#L207-L221)
- [app/ui/styles.qss:1-229](file://app/ui/styles.qss#L1-L229)

## 依赖关系分析
- 主窗口依赖：
  - 视图：DashboardView、DailyView、ProjectsView、SyncView、BoardView、ListView
  - 主题：apply_theme
  - 业务：repository、services、backup、notifier
- 看板依赖：models 中的常量与映射（BOARD_COLUMNS、STATUS_TO_COLUMN、column_status_map）
- 仪表盘依赖：models 中的 User、WorkItem 及标签映射
- 同步视图依赖：sync 模块（git 操作、配置读写）

```mermaid
graph LR
MW["MainWindow"] --> DV["DashboardView"]
MW --> DLY["DailyView"]
MW --> PV["ProjectsView"]
MW --> SV["SyncView"]
MW --> BV["BoardView"]
MW --> LV["ListView"]
BV --> M["models.py"]
DV --> M
DLY --> M
PV --> M
MW --> TH["theme.apply_theme"]
MW --> RS["repository/services"]
SV --> SY["sync"]
```

图表来源
- [app/ui/main_window.py:19-28](file://app/ui/main_window.py#L19-L28)
- [app/ui/board_view.py:12-15](file://app/ui/board_view.py#L12-L15)
- [app/ui/dashboard_view.py:14-17](file://app/ui/dashboard_view.py#L14-L17)
- [app/ui/daily_view.py:14-15](file://app/ui/daily_view.py#L14-L15)
- [app/ui/projects_view.py:11-12](file://app/ui/projects_view.py#L11-L12)
- [app/ui/sync_view.py:11-12](file://app/ui/sync_view.py#L11-L12)

章节来源
- [app/ui/main_window.py:19-28](file://app/ui/main_window.py#L19-L28)
- [app/ui/board_view.py:12-15](file://app/ui/board_view.py#L12-L15)
- [app/ui/dashboard_view.py:14-17](file://app/ui/dashboard_view.py#L14-L17)
- [app/ui/daily_view.py:14-15](file://app/ui/daily_view.py#L14-L15)
- [app/ui/projects_view.py:11-12](file://app/ui/projects_view.py#L11-L12)
- [app/ui/sync_view.py:11-12](file://app/ui/sync_view.py#L11-L12)

## 性能考量
- 视图重建开销：看板与列表在每次筛选变化时重建数据，建议在大数据集下考虑分页或虚拟列表以减少渲染压力。
- 拖拽性能：看板拖拽过程中频繁 style().unpolish/polish 可能带来开销，可在高频场景下减少样式刷新或使用更轻量的高亮方式。
- 热力图绘制：HeatmapWidget 自绘大量单元格，注意在大数据月份范围内合理限制显示范围或延迟绘制。
- 定时器频率：提醒与备份每小时触发一次，属于低频任务，对 UI 影响较小。
- 表格排序：ListView 启用排序，大量数据时排序成本较高，可考虑后台线程排序或增量更新。

[本节为通用性能讨论，不直接分析具体文件]

## 故障排查指南
- 主题样式加载失败：apply_theme 捕获 OSError 并打印错误，若样式未生效请检查 QSS 路径与权限。
- 拖拽无效：确认 DropCell 的 acceptProposedAction 被调用且 can_drop 返回 True；检查 MIME 类型是否匹配。
- 视图未刷新：确认主窗口 refresh_current() 被调用，且当前导航项正确；检查筛选条件是否正确更新。
- 同步失败：检查 Git 命令是否可用、本地仓库是否初始化、远程地址是否正确；查看 SyncView 日志定位问题。
- 业务异常：编辑/删除/移动工作项时若抛出 BusinessError，主窗口会以消息框提示；请检查业务规则与数据一致性。

章节来源
- [app/theme.py:15-22](file://app/theme.py#L15-L22)
- [app/ui/board_view.py:169-197](file://app/ui/board_view.py#L169-L197)
- [app/ui/main_window.py:478-508](file://app/ui/main_window.py#L478-L508)
- [app/ui/sync_view.py:149-217](file://app/ui/sync_view.py#L149-L217)

## 结论
Ache-Manager 的 UI 架构以主窗口为核心编排者，通过清晰的视图职责划分与信号槽通信实现了解耦与可扩展性。主题系统集中管理样式，视图模式切换灵活易用。遵循本文的最佳实践与性能建议，开发者可以高效地进行界面扩展与功能定制。

[本节为总结性内容，不直接分析具体文件]

## 附录
- 开发最佳实践
  - 保持视图职责单一，复杂交互拆分为子组件。
  - 使用信号槽进行组件间通信，避免直接耦合。
  - 通过 models.py 集中管理业务常量与数据类，确保一致性。
  - 使用 QSS 统一外观，新增控件应设置合适的 objectName 以便样式覆盖。
  - 对大数据集采用分页、懒加载或虚拟列表提升性能。
  - 对用户操作提供明确反馈（消息框、状态提示、日志）。
- 性能优化建议
  - 减少不必要的样式刷新与重绘。
  - 将耗时计算移至后台线程，避免阻塞 UI。
  - 合理使用定时器与事件节流。
  - 对表格与看板进行增量更新而非全量重建。

[本节为通用指导，不直接分析具体文件]