---
kind: error_handling
name: PySide6 桌面应用错误处理：BusinessError + QMessageBox 用户反馈模式
category: error_handling
scope:
    - '**'
source_files:
    - app/services.py
    - app/ui/main_window.py
    - app/repository.py
    - app/sync.py
    - app/backup.py
    - app/attachments.py
    - app/database.py
    - main.py
---

## 1. 整体方案

该仓库是一个基于 PySide6 的 Python 桌面应用，错误处理采用「业务层抛出自定义异常 + UI 层捕获并弹出 QMessageBox」的分层策略。没有统一的异常中间件或全局 try/except 包裹；每个调用点按需捕获。

- 业务规则校验集中在 `app/services.py`，通过自定义异常 `BusinessError(ValueError)` 表达（如项目名空、工作项不存在、非法状态流转等）。
- 持久化与 I/O 层使用标准 Python 异常：`FileNotFoundError`、`OSError`、`sqlite3.Error`、`ValueError` 等。
- UI 层（`main_window.py` 及各对话框）是唯一的错误呈现层：所有对用户可见的错误都通过 `QMessageBox.warning/information/question` 以中文提示框展示。
- 后台定时任务（备份、提醒）对可恢复错误采取静默吞掉策略（`try: ... except OSError: pass`），避免干扰主循环。

## 2. 关键文件与位置

| 文件 | 职责 |
|---|---|
| `app/services.py` | 定义 `BusinessError`，在创建/更新/移动工作项时做参数与状态合法性校验并抛出 |
| `app/ui/main_window.py` | 唯一捕获 `BusinessError` 的位置，用 `QMessageBox.warning` 向用户展示错误信息 |
| `app/repository.py` | 数据库访问层；对非法表名抛 `ValueError`，导入时对 `sqlite3.Error` 静默跳过单行失败 |
| `app/sync.py` | Git 同步逻辑；I/O 失败返回字符串错误消息而非抛异常，供上层聚合日志 |
| `app/backup.py` | 备份 I/O；缺失文件抛 `FileNotFoundError`，复制失败捕获 `OSError` |
| `app/attachments.py` | 附件操作；缺失文件抛 `FileNotFoundError`，复制失败捕获 `OSError` |
| `app/database.py` | SQLite 连接与迁移；不对外抛异常，由调用方处理 `sqlite3.Error` |
| `app/ui/*.py` (各对话框) | 表单级输入校验直接弹出 `QMessageBox.warning`，不抛异常 |

## 3. 架构与约定

### 3.1 业务异常体系
`BusinessError` 继承自 `ValueError`，用于表达「业务规则不允许的操作」。所有业务入口函数（`create_project`、`update_work_item`、`change_status`、`move_item_to_column` 等）在参数为空、类型未知、状态不合法、目标列不允许等情况统一 `raise BusinessError("...中文消息...")`。这使 UI 层可以集中捕获同一类异常并统一提示。

### 3.2 UI 层捕获模式
`MainWindow._edit_item`、`_on_item_moved` 等方法中，调用 `services.*` 后紧跟 `try/except services.BusinessError as exc: QMessageBox.warning(self, "提示", str(exc))`。这是仓库中捕获业务异常的固定模板。

### 3.3 数据层异常策略
- `repository.export_table` 对不支持的表名直接 `raise ValueError(...)`，因为这是编程错误，不应被吞掉。
- `import_table_merged` 在逐行 INSERT 时 `except sqlite3.Error: continue`，将外键缺失等脏数据静默跳过，保证批量导入鲁棒性。
- `sync.py` 的 `_run_git` 将 `subprocess` 和 `OSError` 包装为 `(bool, str)` 返回值，上层再拼装成人类可读的错误字符串（如 `"git pull 失败：..."`），而不是向上抛异常。

### 3.4 后台任务的静默容错
`MainWindow._auto_backup_scheduled` 每小时触发 `backup.auto_backup()`，并用 `try/except OSError: pass` 忽略失败，确保定时任务不会中断应用运行。`sync.py` 的 `load_config` 也类似地捕获 `OSError, ValueError` 回退到默认配置。

### 3.5 无全局异常处理器
`main.py` 的 `main()` 仅初始化数据库、主题和用户向导后进入 `qt_app.exec()`，没有设置 `sys.excepthook` 或 Qt 级别的 `QApplication.exception` 捕获。未捕获异常会按 Python/Qt 默认行为崩溃。

## 4. 约定与约束

- **业务规则错误**必须通过 `services.BusinessError` 抛出，禁止在业务层直接使用裸 `Exception` 或 `RuntimeError`，以便 UI 层能精准捕获。
- **用户可见的错误提示**一律使用 `QMessageBox.warning`（错误）、`QMessageBox.information`（提示）、`QMessageBox.question`（确认），且标题统一为 `"提示"` 或语义化标题（如 `"无法移动"`、`"确认删除"`）。
- **I/O 可恢复错误**（文件不存在、网络超时、Git 命令失败）优先返回字符串错误消息或静默忽略，不向上传播；仅在不可恢复或编程错误时抛标准异常。
- **数据库层**不对单条记录失败中断整个事务，而是逐行捕获 `sqlite3.Error` 继续处理后续行。
- **对话框内输入校验**直接在对话框内部弹出 `QMessageBox.warning` 并阻止提交，不在模型层抛异常。
- 仓库中未发现 `try/finally` 资源清理模式、`contextlib` 上下文管理器、`logging` 模块的使用；错误主要通过弹窗和字符串日志传递。
- 测试目录 `tests/test_services.py` 存在但未见针对异常路径的断言，说明异常分支尚未被单元测试覆盖。