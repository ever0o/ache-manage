---
kind: external_dependency
name: SQLite 本地数据库
slug: sqlite
category: external_dependency
category_hints:
    - vendor_identity
scope:
    - '**'
---

应用数据持久化使用 Python 内置 sqlite3，数据库文件位于 `~/.ache-manager/ache.db`，自带 schema 版本迁移机制。备份模块将数据库快照至 `~/.ache-manager/backups/`，保留最近 7 份。